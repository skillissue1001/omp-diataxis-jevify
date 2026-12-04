# Diátaxis-Jevify Reference

On-demand API reference and runnable recipes for `diataxis_jevify.py` and the vendored
`omp-jevify` harness (`jv`). Read `SKILL.md` first for operating modes, method selection, and
governance rules.

## Helper API (`diataxis_jevify.py`)

### Inventory and deterministic signals

| Symbol | Purpose |
|---|---|
| `dj.scan_docs(root, globs=None, *, skip_dirs=DEFAULT_SKIP_DIRS)` | Sorted POSIX relative Markdown paths under `root`. |
| `dj.markdown_sections(text)` | Fence-aware heading splitter returning 1-based inclusive `{key, level, heading, line, end_line, text}` sections. |
| `dj.diataxis_signals(text, *, path=None)` | Deterministic signal counts: `ordered_steps`, `shell_blocks`, `table_count`, `tutorial_cues`, `howto_headings`, `reference_headings`, `explanation_cues`, `first_person_opinions`, `explicit_quadrant_headings`, `mixed_heading_collision`, `looks_like_index`, `edge_case`. |
| `dj.doc_units(root, paths=None, *, granularity="document"\|"section", globs=None)` | Span-bound unit mapping (`file`, `line`, `end_line`, `heading`, `sha256`, `text`, `signals`) compatible with `jv.extraction`. |
| `dj.deterministic_facts(units, *, Q=None)` | Wraps `jv.facts` to return `(remaining_units, settled_rows, report)`, settling `empty` and `index_or_meta` units without model calls and warning on empty text. |
| `dj.render_doc_state(unit)` | Renders a unit with line span, deterministic signals, and explicit untrusted-data framing. |
| `dj.load_reference(name)` | Loads vendored `quadrants`, `compass`, or `anti-patterns` Markdown reference text. |

`globs` on `scan_docs` and `doc_units` implements explicit-mode `Path.glob(pattern, case_sensitive=(os.name != "nt"))` (Python >=3.13) over regular files enumerated by the junction-safe walker, with two deliberate rules: (1) on Windows it follows explicit `case_sensitive=False` rather than upstream v0.3.2 / default `Path.glob` (selecting Unicode case-fold literals like `\u212a`, `\u017f`, `\u212b`, Deseret, `\u0130`, `\u0131` and selecting nothing for Win32 trailing dot/space aliases `a.md.`/`a.md ` so results depend only on enumerated names and the pattern across NTFS, case-sensitive NTFS dirs, and SMB); (2) any pattern with a `..` segment raises `ValueError` (alongside empty/dot-only patterns; anchored patterns raise `NotImplementedError`).

### Frozen Diátaxis rubrics and policy

| Symbol | Questions |
|---|---|
| `dj.compass_rubric()` | `axis_content` (`action`, `cognition`, `mixed`, `insufficient`), `axis_context` (`acquisition`, `application`, `mixed`, `insufficient`), `quadrant` (`tutorial`, `how_to`, `reference`, `explanation`, `mixed_mode`, `index_or_meta`, `insufficient`). |
| `dj.antipattern_rubric(expected_quadrant=None)` | `violation` (`compliant`, `tutorial_with_explanation`, `how_to_that_teaches`, `reference_with_narrative`, `explanation_with_procedures`, `mixed_mode`, `wrong_quadrant`, `insufficient`), `blur_zone` (`yes`), `severity` (`scale`: `minor_leak`, `section_split_needed`, `full_rewrite_or_split`). |
| `dj.split_plan_rubric()` | `target_quadrant` (`tutorial`, `how_to`, `reference`, `explanation`, `keep_as_index`, `split_further`, `insufficient`), `extract_to_new_doc` (`yes`). |
| `dj.doc_drift_rubric()` | `alignment` (`supported`, `contradicted`, `stale`, `insufficient`), `quadrant_fit` (`pure`, `leaks_other_quadrant`, `insufficient`). |
| `dj.generate_gate_rubric()` | `request_quadrant` (`tutorial`, `how_to`, `reference`, `explanation`, `mixed_request_refuse_or_split`, `ambiguous_ask_user`). |
| `dj.default_policy(Q, *, top=0.7, margin=0.2, band=(0.3, 0.7), spread=0.25)` | Conservative pre-pilot `jv.policy` across all questions in `Q`. |

### Post-judge verification and durable review

| Symbol | Purpose |
|---|---|
| `dj.compass_consistency(rows, *, min_confidence=0.7)` | Deterministic check enforcing `COMPASS_TABLE` (`action+acquisition -> tutorial`, `action+application -> how_to`, `cognition+application -> reference`, `cognition+acquisition -> explanation`). Escalates contradictions, errors, low confidence, `mixed`/`insufficient`, and `provenance_unknown`. |
| `dj.audit_summary(rows, *, min_confidence=0.7)` | Aggregates pure quadrant counts, `missing_quadrants`, `imbalances`, `violations`, `compass_contradictions`, and `unresolved_keys`. Always sets `grants_authority: False`. |
| `dj.open_review_inbox(review_dir, manifest, rows, *, Q, policy, question, root=None, keys=None)` | Creates or reopens a durable `jv.review_queue` directory bound to frozen source spans and rubric hash. |

## Recipes

### Recipe 1: Doc-set Compass inventory and balance audit

```python
import diataxis_jevify as dj
jv = dj.jv

ROOT = "."
Q = dj.compass_rubric()
units = dj.doc_units(ROOT, globs=["docs/**/*.md", "README.md"], granularity="document")
judge_units, settled_rows, fact_report = dj.deterministic_facts(units, Q=Q)

# Keep deterministically settled empty/index docs out of the classifier.
report = {}
states = jv.states(judge_units, dj.render_doc_state, report=report)
manifest = jv.extraction(judge_units, states, outcomes=report, root=ROOT)

qhash = jv.freeze(Q, "/tmp/diataxis-compass-q.json")
policy = dj.default_policy(Q)

# On Oh My Pi: dj.bind_host(judge_batch), then pilot with jv.sample + jv.run + jv.pilot_check.
# jv.remaining() narrows the states, so build a second manifest for the sweep subset; jv.run refuses
# a manifest whose state IDs do not match the states it is handed.
sample = jv.sample(states, n=min(10, len(states)))
pilot_rows = await jv.run(sample, Q, intent="Diataxis pilot")
todo, reused = jv.remaining(states, pilot_rows, Q)
todo_manifest = jv.extraction({uid: judge_units[uid] for uid in todo}, todo, outcomes=report, root=ROOT)
sweep_rows = await jv.run(todo, Q, intent="Diataxis sweep", extraction=todo_manifest)
flags = jv.flag(sweep_rows, report=report)
contradictions = dj.compass_consistency(list(reused) + list(sweep_rows) + settled_rows)
summary = dj.audit_summary(list(reused) + list(sweep_rows) + settled_rows)
```

Read every file in `contradictions`, `summary["unresolved_keys"]`, and `flags` before
reporting quadrant compliance or proposing splits.

### Recipe 2: Anti-pattern sweep with durable review inbox

```python
Q = dj.antipattern_rubric(expected_quadrant="reference")
jv.freeze(Q, "/tmp/diataxis-antipattern-q.json")
policy = dj.default_policy(Q)

# After judging and binding `rows` against `manifest`:
# flagged_keys = [r["id"] for r in rows if not r.get("error") and r.get("violation") != "compliant"]
# dj.open_review_inbox(
#     "/tmp/diataxis-review-inbox",
#     manifest,
#     rows,
#     Q=Q,
#     policy=policy,
#     question="violation",
#     root=ROOT,
#     keys=flagged_keys,
# )
```

Adjudicate every item with `jv.review_questions` and `jv.adjudicate` after reading the full
source span. Check `jv.review_status("/tmp/diataxis-review-inbox", Q=Q)` before proposing
edits; remember `grants_authority` is always `False`.

### Recipe 3: Mixed-mode document restructuring plan

When Recipe 1 or `diataxis_signals()["mixed_heading_collision"]` flags a document as mixed
mode (common for `README.md`, `getting-started.md`, or monolithic `guide.md` files), switch
to section granularity:

```python
units = dj.doc_units(ROOT, paths=["docs/monolith.md"], granularity="section")
report = {}
states = jv.states(units, dj.render_doc_state, report=report)
manifest = jv.extraction(units, states, outcomes=report, root=ROOT)
Q = dj.split_plan_rubric()
```

Present the confirmed per-section split plan (one target file per Diátaxis quadrant, plus
cross-links) for user approval before moving prose.

### Recipe 4: Documentation-to-contract drift with quadrant fit

Combine `jv.prepare_documentation` (from vendored `workflows.py`) with `dj.doc_drift_rubric()`
when checking whether doc claims still match the implementation AND stay inside their
quadrant:

1. Run deterministic checks first (executable examples, CLI `--help`, schema tests).
2. Pair remaining prose claims with their exact doc span and code/contract span at one git
   snapshot.
3. Freeze `Q = dj.doc_drift_rubric()`. Escalate `contradicted`, `stale`, `insufficient`, and
   `leaks_other_quadrant`. Read both cited files before proposing any doc change.

### Recipe 5: Pre-generation quadrant gate

Before authoring new documentation from an ambiguous or broad prompt, apply
`dj.generate_gate_rubric()` (or run the two Compass questions directly):

- Single pure quadrant requested -> write strictly inside that quadrant's rules in
  `references/quadrants.md`.
- `mixed_request_refuse_or_split` -> refuse to blend quadrants and propose a split list
  (e.g., Tutorial + How-to + Reference + Explanation).
- `ambiguous_ask_user` -> state your Compass classification with confidence and evidence and
  confirm the target quadrant before writing.

## Runtime notes (Oh My Pi vs Perplexity Computer / Claude Code / Codex)

- **Oh My Pi:** Supports `%load skill://omp-diataxis-jevify/diataxis_jevify.py`, native
  `jv.run` / `judge_batch()`, and `jv.adopt` if OMP's `jevify-notice` fires. `%load` runs the module
  as a separate module, so it cannot see the session's `judge_batch`; call
  `dj.bind_host(judge_batch, completion=completion, wait=wait)` once after loading or `jv.run` fails
  with `judge submission failed: 'judge_batch'`.
- **Perplexity Computer / Claude Code / Codex:** Import `diataxis_jevify.py` directly from
  Python for zero-dependency deterministic inventory, signal extraction, Compass validation,
  balance summaries, and durable `jv.review_queue` tracking. For bulk semantic classification
  on Perplexity Computer, bind structured outputs from your batch classifier (such as
  Decider) via `jv.adopt(answers_by_key, states, Q, extraction=manifest)`, or read small doc
  sets directly.
