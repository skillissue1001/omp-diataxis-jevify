---
name: omp-diataxis-jevify
description: "Diátaxis rubric-first documentation classification, doc-set auditing, anti-pattern detection, mixed-mode split planning, and doc-to-contract drift review built on omp-jevify (jv) and vendoring keithpatton/diataxis-agent-skill. Enforces quadrant purity across tutorials, how-to guides, reference, and explanation with deterministic pre-checks, frozen rubrics, source-bound review inboxes, and refusal-as-success. Use when auditing a docs folder, classifying docs by Diátaxis quadrant, restructuring mixed-mode docs, checking documentation drift against code, or gating new doc generation."
license: CC-BY-SA-4.0
metadata:
  version: 0.4.0
  upstream_jevify: https://github.com/ericjuta/omp-jevify/tree/main/skills/jevify
  upstream_diataxis: https://github.com/keithpatton/diataxis-agent-skill
---

# Diátaxis-Jevify

Diátaxis-Jevify pairs the [Diátaxis framework](https://diataxis.fr) governance rules from
vendored `keithpatton/diataxis-agent-skill` with the method-first, receipt-bound rubric
workflow from `ericjuta/omp-jevify`.

A classifier score is never proof of documentation compliance or permission to rewrite files.
Refusal with explanation is a valid, successful outcome whenever single-quadrant purity
cannot be maintained.

## Operating modes

Infer or confirm one operating mode before acting:

- **classify**: Place each document or section on the two-axis Diátaxis Compass (Action vs
  Cognition, Acquisition vs Application) with confidence and cited text evidence.
- **audit**: Inventory an entire documentation set, classify each unit, detect the 5 named
  anti-patterns, report missing quadrants and imbalances, and escalate mixed-mode files.
- **restructure**: Split mixed-mode documentation at section granularity, map each section to
  one target quadrant, confirm every split against source text, and present a split plan
  before moving content.
- **drift**: Compare concrete documentation promises against implementation/contract source
  at one snapshot while checking quadrant fit.
- **generate**: Create a new document only after verifying a single target quadrant.

### Generate mode policy

Before generating new documentation, one of these must hold:

1. The user explicitly specifies a single target quadrant ("write a How-to guide for X"), OR
2. You classify the request with the Diátaxis Compass, state confidence and evidence, and
   receive confirmation.

If a request asks to mix quadrants in one document (for example, "write a tutorial that also
includes the full API reference and architecture rationale"), refuse blending and propose
separate single-quadrant documents.

## Choose the method first

Loading this skill never requires invoking a batch judge:

1. **Deterministic structural checks first:** Run `dj.scan_docs`, `dj.doc_units`,
   `dj.diataxis_signals`, and `dj.deterministic_facts` to inventory every file/section,
   settle empty docs and pure link indexes without model calls, and spot obvious
   multi-quadrant heading collisions or edge-case files (`README.md`, `FAQ.md`,
   `getting-started.md`).
2. **Direct reading for small doc sets:** For roughly 1 to 10 short documents, read them
   directly and apply the vendored Compass and Anti-Patterns checklists
   (`references/compass.md`, `references/quadrants.md`, `references/anti-patterns.md`).
3. **Rubric-bound batch classification for larger doc sets:** Use `dj` + `jv` when auditing
   many independently judgeable docs or sections. Always pilot, freeze the rubric hash,
   cover the full declared scope, check Compass axis-vs-quadrant consistency, and confirm
   every flagged or mixed unit by reading the actual source.

## Loading the helper

In Oh My Pi (its own eval cell):

```python
%load skill://omp-diataxis-jevify/diataxis_jevify.py
```

In Perplexity Computer, Claude Code, Codex, or plain Python:

```python
import sys
sys.path.insert(0, "/path/to/omp-diataxis-jevify/skills/omp-diataxis-jevify")
import diataxis_jevify as dj
jv = dj.jv
```

`diataxis_jevify.py` needs only the Python standard library and works offline for inventory,
signal extraction, rubric construction, `jv.freeze`, `jv.extraction`, `jv.policy`,
`jv.adopt`, `jv.flag`, `dj.compass_consistency`, `dj.audit_summary`, and durable
`jv.review_queue` adjudication.

Judging needs the session's batch judge, and `%load` cannot wire it: the harness is a module of its
own, so call `dj.bind_host(judge_batch, completion=completion, wait=wait)` once after loading, or the
first `jv.run` fails with `judge submission failed: 'judge_batch'`. On a host with no judge, read
small sets directly or bind structured answers with `jv.adopt`.

Read [reference.md](reference.md) on demand for full helper APIs and runnable recipes.

## Glob and path contract

- `dj.scan_docs(..., globs=...)` and `dj.doc_units(..., globs=...)` match `Path.glob(pattern, case_sensitive=(os.name != "nt"))` on Python >=3.13, restricted to regular files and to names enumerated by the junction-safe walker (skipping `skip_dirs`, symlinks, and Windows junctions).
- **Deliberate divergence from upstream v0.3.2 / default `Path.glob` (`case_sensitive=None`) on Windows:** on Windows, upstream v0.3.2 and default `Path.glob` select nothing for Unicode case-fold literals (`\u212a` Kelvin, `\u017f` long s, `\u212b` Angstrom, Deseret `\U00010400`/`\U00010428`, `\u0130` dotted I, `\u0131` dotless i), while explicit mode (`case_sensitive=False`) selects the case-fold match. For Win32 trailing dot/space aliases (`a.md.`, `a.md `), upstream v0.3.2 and default `Path.glob` select the aliased file, while explicit mode selects nothing. Matching depends only on enumerated names and the pattern, so results are identical across NTFS, case-sensitive NTFS directories, and SMB.
- **Deliberate deviation from `Path.glob` for `..`:** any pattern containing a `..` segment (`..`, `../`, `docs/..`, `docs/../a.md`, `docs/sub/../a.md`, `**/..`, `docs/**/../a.md`) raises `ValueError`, alongside empty/dot-only patterns. Anchored patterns raise `NotImplementedError`.
- **Read and write error semantics:** on a `FileNotFoundError` at a document or citation read site, `os.lstat` classifies the path (absent errors skip during walks or expire citations; faults such as dead UNC shares raise; if `os.lstat` succeeds, the original `FileNotFoundError` raises). Cache and ledger writes publish atomically via temp file + 4-attempt `PermissionError` retry on replace and cleanup unlink, always preserving the original exception; any temp left after 4 denied cleanups stays hidden (`.*.tmp`) and unselected by scans.

## The Diátaxis Compass and frozen rubrics

| Content informs | Serves user's | Quadrant |
|---|---|---|
| Action (doing) | Acquisition (study) | **Tutorial** |
| Action (doing) | Application (work) | **How-to Guide** |
| Cognition (knowing) | Application (work) | **Reference** |
| Cognition (knowing) | Acquisition (study) | **Explanation** |

Pre-built rubrics in `diataxis_jevify.py`:

- `dj.compass_rubric()`: Two-axis `axis_content` + `axis_context` + `quadrant` (with explicit
  `mixed_mode`, `index_or_meta`, and `insufficient`). Always run `dj.compass_consistency(rows)`
  after judging so axis-vs-quadrant contradictions are escalated automatically.
- `dj.antipattern_rubric(expected_quadrant=None)`: Detects `tutorial_with_explanation`,
  `how_to_that_teaches`, `reference_with_narrative`, `explanation_with_procedures`,
  `mixed_mode`, and `wrong_quadrant`, plus adjacent `blur_zone` and remediation `severity`.
- `dj.split_plan_rubric()`: Section-level routing (`target_quadrant` + `extract_to_new_doc`)
  over fence-aware `dj.doc_units(root, granularity="section")`.
- `dj.doc_drift_rubric()`: Pairwise documentation claim vs code contract `alignment` plus
  `quadrant_fit`.
- `dj.generate_gate_rubric()`: Enforces Generate Mode Policy before authoring.

## Workflow when running a Diátaxis-Jevify sweep

1. **Declare scope and granularity.** Inventory files deterministically with
   `dj.doc_units(root, granularity="document" | "section")`. Never elide or silently drop
   files; bind every unit and state with `jv.extraction(units, states, outcomes=report, root=root)`.
2. **Settle deterministic facts first.** Call `dj.deterministic_facts(units)` so empty files
   and pure navigation indexes do not waste judge calls.
3. **Select and freeze the rubric + policy.** Freeze `Q` with `jv.freeze(Q, path)` and freeze
   conservative escalation bounds with `dj.default_policy(Q)` (default `top=0.7`, `margin=0.2`,
   `band=(0.3, 0.7)`). Never tune thresholds after seeing scores to force a clean audit.
4. **Pilot before sweeping.** Judge a representative sample (including obvious pure docs and
   known mixed-mode edge cases like `README.md`), inspect findings against actual text, and
   run `jv.pilot_check`. If the flag, uncertainty, or catch-all rate exceeds ~40%, stop and
   read directly or adjust granularity (for example, switch from document to section level).
5. **Run full scope and check invariants.** Judge every remaining unit under the same frozen
   hash. Run `jv.flag(rows, report=report)` AND `dj.compass_consistency(rows)`. Never count
   errored, low-confidence, `insufficient`, `mixed_mode`, or `provenance_unknown` rows as
   compliant.
6. **Confirm in source and adjudicate in a durable inbox.** Read every flagged, mixed-mode,
   contradicted, or anti-pattern source span in full. Record `confirmed`, `overturned`, or
   `unresolved` decisions via `dj.open_review_inbox` + `jv.adjudicate`. Review status always
   reports `grants_authority: False`: confirmation never grants permission to edit or delete.
7. **Re-audit after authorized edits.** After an authorized split or rewrite, re-inventory and
   re-check against the same frozen rubric hash before claiming quadrant compliance.

## Output requirements

Every classification or violation report must include:

- **Quadrant** (or `mixed_mode` / `index_or_meta` / `insufficient`)
- **Confidence** (`high`, `medium`, or `low`)
- **Evidence**: exact file path, line span, and specific structural or textual signals
- Every finding must cite that evidence; never present a model probability as accuracy or quality.
- **Accounting**: chosen method, declared scope, deterministic-settled vs judged vs manually
  verified counts, errors/unknown provenance, compass contradictions, quadrant balance, and
  unresolved items kept strictly separate from source-confirmed conclusions.

## Vendored Diátaxis references

- [Quadrant characteristics](references/quadrants.md)
- [Diátaxis Compass decision tree](references/compass.md)
- [Anti-patterns and positive counterexamples](references/anti-patterns.md)

## Attribution and license

- Diátaxis framework by Daniele Procida ([diataxis.fr](https://diataxis.fr),
  [evildmp/diataxis-documentation-framework](https://github.com/evildmp/diataxis-documentation-framework)),
  CC-BY-SA-4.0.
- Vendored Diátaxis Agent Skill by Keith Patton
  ([keithpatton/diataxis-agent-skill](https://github.com/keithpatton/diataxis-agent-skill)),
  CC-BY-SA-4.0.
- Rubric harness (`jevify.py`, `evidence.py`, `workflows.py`) adapted from Eric Juta's
  [omp-jevify](https://github.com/ericjuta/omp-jevify), MIT License.
- This Diátaxis-derived skill document and rubrics are distributed under CC-BY-SA-4.0.
