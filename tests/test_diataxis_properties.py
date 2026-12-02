"""Stdlib-only shrinking property-based test suite for omp-diataxis-jevify.

Covers invariants INV-D1..INV-D19 and regression checks CE-D1..CE-D13:
  INV-D1  Section partition: non-empty Markdown sections cover [1..N] contiguously.
  INV-D2  audit_summary soundness (CE-D1): flagged mixed/low-conf rows never count as pure.
  INV-D3  Authority isolation: grants_authority is ALWAYS False; tampered True refused.
  INV-D4  Content-addressed expiration: editing cited source OR rubric expires settlement.
  INV-D5  Deterministic idempotence & CRLF invariance: LF and CRLF match identically.
  INV-D6  Strict span validity (CE-D3): <=0, inverted, bool, or >line_count refused.
  INV-D7  Strict provenance mode (CE-D5): allow_unknown_provenance=False excludes unknown rows.
  INV-D8  CommonMark 4.5 fence rule (CE-D2): 4+ space indented backticks never swallow headings.
  INV-D9  Cross-platform bundle lock & evidence safety (CE-D4): contention + symlink/escape refusal.
  INV-D10 Deterministic-facts conservation: |settled| + |remaining| == |units|, disjoint.
  INV-D11 Include-text signal parity (CE-D6): section signals identical with include_text=False/True.
  INV-D12 Strict finite confidence (CE-D7): NaN/Inf/None/bool/out-of-range fail closed.
  INV-D13 Duplicate-ID & spoofed-rule safety (CE-D8): duplicate IDs don't collapse; no rule bypass.
  INV-D14 Atomic export refusal (CE-D9): drifted rubric writes zero output file.
  INV-D15 Empty-cited & path-traversal refusal (CE-D10): cited=[] and ../escape raise ValueError.
  INV-D16 Canonical line-splitting parity (CE-D12): U+2028/U+2029 do not desync parser & spans.
  INV-D17 Portable verifying-trace DocCache (CE-D13): rel_posix keys, pruning, 1-byte invalidation.
  INV-D18 All 5 rubrics freeze cleanly & build valid policies with matching qhash.
  INV-D19 Adjudication state-machine walk: pending -> decided -> settled -> stale_source/stale_rubric.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "omp-diataxis-jevify"
if str(SKILL_DIR) not in sys.path:
    sys.path.insert(0, str(SKILL_DIR))

import diataxis_jevify as dj  # noqa: E402
import evidence as ev  # noqa: E402
import jevify as jv_mod  # noqa: E402

jv = dj.jv


def _shrink_value(val, prop):
    """Minimal deterministic shrinker for lists/tuples/ints/strings."""
    if isinstance(val, list) and len(val) > 1:
        for i in range(len(val)):
            cand = val[:i] + val[i + 1 :]
            try:
                prop(cand)
            except AssertionError:
                return _shrink_value(cand, prop)
    elif isinstance(val, int) and not isinstance(val, bool) and val > 0:
        for cand in (0, val // 2, val - 1):
            if cand == val:
                continue
            try:
                prop(cand)
            except AssertionError:
                return _shrink_value(cand, prop)
    return val


def _forall(gen, prop, *, trials: int = 80, seed: int = 1) -> None:
    rng = random.Random(seed)
    for t in range(trials):
        sample = gen(rng)
        try:
            prop(sample)
        except AssertionError as exc:
            minimal = _shrink_value(sample, prop)
            raise AssertionError(
                f"Property failed on trial {t} (seed={seed}); shrunk={minimal!r}: {exc}"
            ) from exc


class TestDiataxisProperties(unittest.TestCase):
    def test_inv_d1_d5_d16_section_partition_crlf_and_unicode_sep(self) -> None:
        vocab = [
            "# Top", "## Sub", "### Deep", "Prose line.", "alpha\u2028beta",
            "1. First step", "- [Doc](a.md)", "| A | B |", "| --- | --- |",
            "```python", "~~~bash", "```", "~~~", "    ```not-fence", "",
        ]

        def prop(lines: list[str]) -> None:
            lf = "\n".join(lines) + "\n"
            crlf = "\r\n".join(lines) + "\r\n"
            s_lf, sig_lf = dj.parse_markdown(lf)
            s_cr, sig_cr = dj.parse_markdown(crlf)
            self.assertEqual(s_lf, s_cr)
            self.assertEqual(sig_lf, sig_cr)
            self.assertEqual(sig_lf["line_count"], len(lines))
            self.assertEqual(s_lf[0]["line"], 1)
            self.assertEqual(s_lf[-1]["end_line"], len(lines))
            for a, b in zip(s_lf, s_lf[1:]):
                self.assertEqual(a["end_line"] + 1, b["line"])
                self.assertLessEqual(a["line"], a["end_line"])

        _forall(lambda r: [r.choice(vocab) for _ in range(r.randint(1, 10))], prop, trials=120, seed=101)

    def test_inv_d8_ce_d2_commonmark_four_space_fence_never_swallows_headings(self) -> None:
        fences = ("```", "````", "~~~", "~~~~")
        titles = ("API Reference", "Why It Works", "How to Deploy", "Tutorial Steps")

        def prop(case: tuple[int, str, str]) -> None:
            n_sp, fence, title = case
            md = f"# Intro\n\n{' ' * n_sp}{fence}python\n{' ' * n_sp}x = 1\n\n## {title}\n\nBody.\n"
            secs, sigs = dj.parse_markdown(md)
            self.assertIn(title, sigs["headings"])
            self.assertEqual(len(secs), 2)

        _forall(lambda r: (r.randint(4, 10), r.choice(fences), r.choice(titles)), prop, trials=60, seed=102)

    def test_inv_d2_d3_d7_d12_d13_consistency_and_summary_soundness(self) -> None:
        axes_c = ("action", "cognition", "mixed", "insufficient", None)
        axes_x = ("acquisition", "application", "mixed", "insufficient", None)
        quads = ("tutorial", "how_to", "reference", "explanation", "mixed_mode", "insufficient", None)
        confs = (0.2, 0.69, 0.7, 0.95, float("nan"), float("inf"), float("-inf"), None, True, -0.1, 1.5, "high")

        def prop(case) -> None:
            c, x, q, cc, xc, qc, unk = case
            row = {
                "id": "docs/sample.md",
                "axis_content": c, "axis_content.conf": cc,
                "axis_context": x, "axis_context.conf": xc,
                "quadrant": q, "quadrant.conf": qc,
                "provenance_unknown": unk,
            }
            for allow_unk in (True, False):
                issues = dj.compass_consistency([row], min_confidence=0.7, allow_unknown_provenance=allow_unk)
                summ = dj.audit_summary([row], min_confidence=0.7, allow_unknown_provenance=allow_unk)
                self.assertFalse(summ["grants_authority"])
                pure = sum(summ["quadrants"].values())
                if issues:
                    self.assertEqual(pure, 0)
                    self.assertIn("docs/sample.md", summ["unresolved_keys"])
                else:
                    self.assertEqual(pure, 1)
                    self.assertEqual(summ["unresolved_keys"], [])

        _forall(
            lambda r: (r.choice(axes_c), r.choice(axes_x), r.choice(quads), r.choice(confs), r.choice(confs), r.choice(confs), r.choice((True, False))),
            prop, trials=250, seed=103,
        )

        # CE-D8: duplicate IDs never collapse & spoofed rule:link_index cannot bypass
        good = {"id": "dup.md", "axis_content": "cognition", "axis_content.conf": 0.95,
                "axis_context": "application", "axis_context.conf": 0.95, "quadrant": "reference", "quadrant.conf": 0.95}
        bad = {"id": "dup.md", "axis_content": "mixed", "axis_content.conf": 0.95,
               "axis_context": "application", "axis_context.conf": 0.95, "quadrant": "reference", "quadrant.conf": 0.95}
        summ = dj.audit_summary([good, bad], min_confidence=0.7)
        self.assertEqual(summ["quadrants"]["reference"], 1)
        self.assertIn("dup.md", summ["unresolved_keys"])
        spoof = {"id": "idx.md", "quadrant": "index_or_meta", "quadrant.conf": 0.1,
                 "settled_by": "rule:link_index", "provenance_unknown": True}
        self.assertTrue(dj.compass_consistency([spoof], min_confidence=0.7))

    def test_inv_d6_d15_d16_spans_empty_cited_and_traversal_refused(self) -> None:
        Q = dj.compass_rubric()
        qh = jv.qhash(Q)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            doc = root / "docs" / "a.md"
            doc.parent.mkdir(parents=True)
            doc.write_text("# L1\nalpha\u2028beta\nL3\n", encoding="utf-8")
            sha = hashlib.sha256(doc.read_bytes()).hexdigest()

            def _status_for(entries: list[dict], *, grants: bool = False) -> dict:
                lp = root / "ledger.json"
                lp.write_text(json.dumps({
                    "schema": "diataxis-adjudications/1", "grants_authority": grants,
                    "review": {"qhash": qh, "root": str(root), "settled": True},
                    "entries": entries,
                }), encoding="utf-8")
                return dj.adjudications_status(lp, Q=Q, root=root)

            # CE-D3 / CE-D12: invalid spans including bool and >3 lines on 3-line U+2028 file
            for s, e in ((-5, -1), (0, 1), (3, 1), (1, 4), (1, 99), (True, 2), (1, False)):
                with self.assertRaises(ValueError):
                    _status_for([{"item": "i1", "qhash": qh, "decision": "confirmed",
                                  "cited": [{"file": "docs/a.md", "file_sha256": sha, "start": s, "end": e}]}])

            # CE-D10: empty cited on decided entry refused
            with self.assertRaises(ValueError):
                _status_for([{"item": "i1", "qhash": qh, "decision": "confirmed", "cited": []}])

            # CE-D10: path traversal & absolute paths refused
            for bad_path in ("../escape.md", "docs/../../escape.md", "/etc/passwd", "docs\\a.md", ""):
                with self.assertRaises(ValueError):
                    _status_for([{"item": "i1", "qhash": qh, "decision": "confirmed",
                                  "cited": [{"file": bad_path, "file_sha256": sha, "start": 1, "end": 1}]}])

            # INV-D3: tampered grants_authority=True refused
            with self.assertRaises(ValueError):
                _status_for([{"item": "i1", "qhash": qh, "decision": "confirmed",
                              "cited": [{"file": "docs/a.md", "file_sha256": sha, "start": 1, "end": 3}]}], grants=True)

            # Valid span passes cleanly
            ok = _status_for([{"item": "i1", "qhash": qh, "decision": "confirmed",
                               "cited": [{"file": "docs/a.md", "file_sha256": sha, "start": 1, "end": 3}]}])
            self.assertTrue(ok["settled"])
            self.assertFalse(ok["grants_authority"])

    def test_inv_d9_ce_d4_cross_platform_bundle_lock_and_evidence_safety(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            b1 = jv_mod._JvBundle(root / "bundle")
            b2 = jv_mod._JvBundle(root / "bundle")
            b1.acquire(wait=0.0)
            try:
                with self.assertRaises(RuntimeError):
                    b2.acquire(wait=0.05)
            finally:
                b1.release()
            b2.acquire(wait=0.0)
            b2.release()

            # evidence._read and _publish work cross-platform and refuse traversal
            (root / "src.txt").write_bytes(b"hello evidence\n")
            self.assertEqual(ev._read(root, "src.txt", 1024), b"hello evidence\n")
            ev._publish(root, "sub/out.bin", b"immutable")
            self.assertEqual(ev._read(root, "sub/out.bin", 1024), b"immutable")
            ev._publish(root, "sub/out.bin", b"immutable")  # idempotent identical bytes
            with self.assertRaises(ValueError):
                ev._publish(root, "sub/out.bin", b"conflicting")
            with self.assertRaises(ValueError):
                ev._read(root, "../outside.txt", 1024)

    def test_inv_d10_d11_d17_facts_conservation_and_portable_cache_coherency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.md").write_text("# How to Deploy\n\n1. Run step.\n\n## API Reference\n\n| K | V |\n|---|---|\n| x | 1 |\n", encoding="utf-8")
            (root / "b.md").write_text("# Index\n\n- [A](a.md)\n- [B](b.md)\n- [C](c.md)\n", encoding="utf-8")
            (root / "empty.md").write_text("", encoding="utf-8")

            # INV-D11 (CE-D6): section signals match identically with include_text=True/False
            u_txt = dj.doc_units(root, granularity="section", include_text=True)
            u_meta = dj.doc_units(root, granularity="section", include_text=False)
            self.assertEqual(set(u_txt), set(u_meta))
            for uid in u_txt:
                self.assertEqual(u_meta[uid]["signals"], u_txt[uid]["signals"])

            # INV-D10: deterministic_facts conservation
            docs = dj.doc_units(root, granularity="document")
            rem, settled, _ = dj.deterministic_facts(docs, Q=dj.compass_rubric())
            s_ids = {r["id"] for r in settled}
            self.assertEqual(len(rem) + len(settled), len(docs))
            self.assertEqual(set(rem) & s_ids, set())
            self.assertEqual(set(rem) | s_ids, set(docs))

            # INV-D17 (CE-D13): portable cache keys, pruning, and 1-byte mutation invalidation
            cp = root / "cache.json"
            c1 = dj.DocCache(cp)
            before = dj.doc_units(root, granularity="document", cache=c1, include_text=False)
            c1.save()
            raw = cp.read_text(encoding="utf-8")
            self.assertNotIn(str(root.resolve()), raw)

            c2 = dj.DocCache(cp)
            warm = dj.doc_units(root, granularity="document", cache=c2, include_text=False)
            self.assertEqual(warm, before)
            self.assertEqual(c2.hits, 3)
            self.assertEqual(c2.misses, 0)

            # Mutate 1 byte -> immediate cache miss + new sha256
            (root / "a.md").write_text((root / "a.md").read_text(encoding="utf-8") + "\n", encoding="utf-8")
            after = dj.doc_units(root, granularity="document", cache=c2, include_text=False)
            self.assertNotEqual(after["a.md"]["sha256"], before["a.md"]["sha256"])
            self.assertEqual(c2.misses, 1)

            # Delete file -> pruned on full scan
            (root / "b.md").unlink()
            dj.doc_units(root, granularity="document", cache=c2, include_text=False)
            c2.save()
            self.assertNotIn("b.md", cp.read_text(encoding="utf-8"))

    def test_inv_d4_d14_d18_d19_rubrics_and_adjudication_state_machine(self) -> None:
        for Q in (dj.compass_rubric(), dj.antipattern_rubric(), dj.antipattern_rubric("reference"),
                  dj.split_plan_rubric(), dj.doc_drift_rubric(), dj.generate_gate_rubric()):
            self.assertEqual(dj.default_policy(Q)["qhash"], jv.qhash(Q))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "docs").mkdir()
            (root / "docs" / "m.md").write_text("# Mixed\n\nTutorial and reference.\n", encoding="utf-8")
            units = dj.doc_units(root)
            states = jv.states(units, dj.render_doc_state)
            manifest = jv.extraction(units, states, root=root)
            Q = dj.compass_rubric()
            rows = jv.adopt({
                "docs/m.md": {
                    "axis_content": {"type": "choice", "choice": "mixed", "confidence": 0.9, "probabilities": {"mixed": 0.9}},
                    "axis_context": {"type": "choice", "choice": "mixed", "confidence": 0.9, "probabilities": {"mixed": 0.9}},
                    "quadrant": {"type": "choice", "choice": "mixed_mode", "confidence": 0.9, "probabilities": {"mixed_mode": 0.9}},
                }
            }, states, Q, extraction=manifest)
            rdir = root / "inbox"
            dj.open_review_inbox(rdir, manifest, rows, Q=Q, policy=dj.default_policy(Q), question="quadrant", root=root)
            out = root / "ledger.json"
            # Pending -> export refused, zero file written
            with self.assertRaises(ValueError):
                dj.export_adjudications(rdir, out, Q=Q, root=root)
            self.assertFalse(out.exists())
            # Adjudicate -> export succeeds -> settled
            asked = jv.review_questions(str(rdir), Q=Q, root=str(root), limit=5)
            decisions = [{
                "item": iid, "fingerprint": b["fingerprint"], "view": b["view"],
                "verdict": "confirmed", "evidence": [b["citation"]], "note": "checked",
            } for iid, b in asked["bindings"].items()]
            jv.adjudicate(str(rdir), decisions, Q=Q, reviewer={"kind": "human", "id": "pbt"}, root=str(root))
            dj.export_adjudications(rdir, out, Q=Q, root=root)
            st1 = dj.adjudications_status(out, Q=Q, root=root)
            self.assertTrue(st1["settled"])
            # Drifted rubric -> export refused without writing file (CE-D9) & status expires
            Q2 = dj.compass_rubric()
            Q2["quadrant"]["criteria"].pop("insufficient")
            drifted_out = root / "drifted.json"
            with self.assertRaises(ValueError):
                dj.export_adjudications(rdir, drifted_out, Q=Q2, root=root)
            self.assertFalse(drifted_out.exists())
            st2 = dj.adjudications_status(out, Q=Q2, root=root)
            self.assertFalse(st2["settled"])
            self.assertTrue(st2["rubric_changed"])
            # Mutate source -> stale_source & unsettled
            (root / "docs" / "m.md").write_text("# Updated\n", encoding="utf-8")
            st3 = dj.adjudications_status(out, Q=Q, root=root)
            self.assertFalse(st3["settled"])
            self.assertEqual(set(st3["expired"].values()), {"stale_source"})

    def test_r2_regressions_all_probes(self) -> None:
        import concurrent.futures, contextlib, errno, io, stat, time, types
        from unittest.mock import patch

        # CLAUDE-R1-08, NEON-R1-06, GPT-R1-13: provenance parity, missing quadrant, index_or_meta invalid axes, 10**400 conf
        row_unk = {"id": "r.md", "axis_content": "cognition", "axis_content.conf": 0.95,
                   "axis_context": "application", "axis_context.conf": 0.95,
                   "quadrant": "reference", "quadrant.conf": 0.95, "provenance_unknown": True}
        self.assertEqual(dj.compass_consistency([row_unk]), [])
        self.assertEqual(dj.audit_summary([row_unk])["quadrants"]["reference"], 1)
        self.assertTrue(dj.compass_consistency([row_unk], allow_unknown_provenance=False))
        self.assertEqual(dj.audit_summary([row_unk], allow_unknown_provenance=False)["quadrants"]["reference"], 0)
        self.assertIn("r.md", dj.audit_summary([row_unk], allow_unknown_provenance=False)["unresolved_keys"])
        self.assertIn("miss.md", dj.audit_summary([{"id": "miss.md"}])["unresolved_keys"])
        idx_bad = {"id": "idx.md", "axis_content": "mixed", "axis_content.conf": 0.95,
                   "axis_context": "mixed", "axis_context.conf": 0.95, "quadrant": "index_or_meta", "quadrant.conf": 0.95}
        self.assertIn("idx.md", dj.audit_summary([idx_bad])["unresolved_keys"])
        big_row = {**row_unk, "id": "big.md", "quadrant.conf": 10**400}
        s_big = dj.audit_summary([big_row])
        self.assertEqual(s_big["quadrants"]["reference"], 0)
        self.assertEqual(s_big["unresolved_keys"], ["big.md"])

        # CLAUDE-R1-09, NEON-R1-04, CL-R1-20: indented headings, C#, UTF-8 BOM, linear regexes
        sig = dj.diataxis_signals("\ufeff# C#\n\n   ## API Reference ###\n\n+ [Doc](a.md)\n")
        self.assertEqual(sig["headings"], ["C#", "API Reference"])
        t0 = time.perf_counter()
        dj.diataxis_signals("- [" + "](a" * 5000 + "\n# " + "#" * 5000 + "!\n")
        self.assertLess((time.perf_counter() - t0) * 1000.0, 200.0)

        # CLAUDE-R1-07: dynamic self-tracking _PARSER_SIG detects in-memory exec() patch with unchanged __file__
        src_path = SKILL_DIR / "diataxis_jevify.py"
        src_text = src_path.read_text(encoding="utf-8")
        patched_src = src_text.replace("tutorial|getting started|walkthrough", "tutorial|getting started|walkthrough|guide", 1)
        mod = types.ModuleType("_dj_patched_sig_test")
        mod.__file__ = str(src_path)
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(patched_src, str(src_path), "exec"), mod.__dict__)
        self.assertNotEqual(mod._PARSER_SIG, dj._PARSER_SIG)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # CLAUDE-R1-01, GPT-R1-05, GPT-R1-12: same-size preserved-mtime invalidation & copy-on-read no aliasing
            doc = root / "a.md"
            doc.write_bytes(b"# How to AAAA\n\n1. Run it.\n")
            st0 = doc.stat()
            c = dj.DocCache(root / "cache.json")
            u1 = dj.doc_units(root, cache=c, include_text=True)
            u1["a.md"]["signals"]["empty"] = True
            u1["a.md"]["signals"]["headings"].append("POISON")
            c.save()
            u2 = dj.doc_units(root, cache=dj.DocCache(root / "cache.json"), include_text=False)
            self.assertFalse(u2["a.md"]["signals"]["empty"])
            self.assertNotIn("POISON", u2["a.md"]["signals"]["headings"])
            doc.write_bytes(b"# Why is BBBB\n\n1. Run it.\n")
            os.utime(doc, ns=(st0.st_atime_ns, st0.st_mtime_ns))
            u3 = dj.doc_units(root, cache=c, include_text=True)["a.md"]
            self.assertEqual(u3["sha256"], hashlib.sha256(b"# Why is BBBB\n\n1. Run it.\n").hexdigest())
            self.assertEqual(u3["signals"]["headings"], ["Why is BBBB"])

            # GPT-R1-16: concurrent DocCache.save() uses unique staging filenames
            copies = [dj.DocCache(root / "shared.json"), dj.DocCache(root / "shared.json")]
            for ci in copies:
                dj.doc_units(root, ["a.md"], cache=ci, include_text=False)
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                for fut in [pool.submit(ci.save) for ci in copies]:
                    fut.result(timeout=5)

            # CLAUDE-R1-12 & GPT-R1-03: canonical _split_lines in jv._cite with U+2028/CRLF
            ufile = root / "u2028.md"
            ufile.write_bytes("alpha\u2028beta\r\n# Reference\r\n".encode("utf-8"))
            units = dj.doc_units(root, ["u2028.md"], granularity="section")
            Q = dj.compass_rubric()
            with contextlib.redirect_stdout(io.StringIO()):
                states = jv.states(units, dj.render_doc_state)
                manifest = jv.extraction(units, states, root=root)
                rdir = str(root / "rev-u2028")
                jv.review_queue(rdir, manifest, {"one": {"unit": "u2028.md::L2-reference", "claim": "Ref"}},
                                Q=Q, policy=dj.default_policy(Q), root=str(root))
                item, = jv.review_items(rdir, Q=Q, root=str(root))
            self.assertEqual(item["excerpt"]["quote"], "# Reference")

            # GPT-R1-15: unresolved verdict exports and reads back without crashing
            with contextlib.redirect_stdout(io.StringIO()):
                b = jv.review_questions(rdir, Q=Q, root=str(root))["bindings"]["one"]
                jv.adjudicate(rdir, [{"item": "one", "verdict": "unresolved", "fingerprint": b["fingerprint"], "view": b["view"]}],
                              Q=Q, reviewer={"kind": "human", "id": "pbt"}, root=str(root))
            u_out = root / "unresolved-ledger.json"
            dj.export_adjudications(rdir, u_out, Q=Q, root=root)
            u_st = dj.adjudications_status(u_out, Q=Q, root=root)
            self.assertFalse(u_st["settled"])
            self.assertEqual(u_st["undecided"], ["one"])

            # NEON-R1-07 & NEON-R1-08: empty-file 1..1 span accepted; colon/drive-relative rejected
            (root / "empty.md").write_text("", encoding="utf-8")
            e_lp = root / "empty-ledger.json"
            qh = jv.qhash(Q)
            e_lp.write_text(json.dumps({
                "schema": "diataxis-adjudications/1", "grants_authority": False,
                "review": {"qhash": qh, "root": str(root), "settled": True},
                "entries": [{"item": "e1", "qhash": qh, "decision": "confirmed",
                             "cited": [{"file": "empty.md", "file_sha256": hashlib.sha256(b"").hexdigest(), "start": 1, "end": 1}]}],
            }), encoding="utf-8")
            self.assertTrue(dj.adjudications_status(e_lp, Q=Q, root=root)["settled"])
            for bad_rel in ("C:README.md", "foo:bar.md"):
                with self.assertRaises(ValueError):
                    dj._safe_cited_path(root.resolve(), bad_rel)

            # GPT-R1-04: failed acquire() cleans up lock and FD
            b1, b2 = jv_mod._JvBundle(root / "lk"), jv_mod._JvBundle(root / "lk")
            with patch.object(os, "fsync", side_effect=OSError(errno.EIO, "fsync fail")):
                with self.assertRaises(OSError):
                    b1.acquire()
            b2.acquire()
            b2.release()

            # GPT-R1-07 & CLAUDE-R1-11: evidence._publish fails closed on ENOTSUP & read-only on Windows
            ev_root = root / "ev"
            ev_root.mkdir()
            with patch.object(ev, "_HAS_DIR_FD", False), patch.object(os, "link", side_effect=OSError(errno.ENOTSUP, "no link")):
                with self.assertRaises(OSError):
                    ev._publish(ev_root, "x.json", b"{}")
            self.assertFalse((ev_root / "x.json").exists())
            ev._publish(ev_root, "ro.json", b"{}")
            if sys.platform == "win32":
                self.assertEqual(os.stat(ev_root / "ro.json").st_mode & stat.S_IWRITE, 0)

    def test_r3_regressions_and_mutant_killers(self) -> None:
        import contextlib, io, subprocess, time, types
        from unittest.mock import patch

        # CL-R2-08: ONE canonical BOM-stripping splitter shared by jevify and diataxis_jevify
        self.assertIs(dj._split_lines, jv_mod._jv_split_lines)
        self.assertEqual(dj._split_lines("\ufeff# Title\r\nalpha\u2028beta\r\n"), ["# Title", "alpha\u2028beta"])

        # GPT-R2-07 & mutant-3: quadrant label edit AND regex flag drop both invalidate _PARSER_SIG
        src_path = SKILL_DIR / "diataxis_jevify.py"
        src_text = src_path.read_text(encoding="utf-8")
        for old, new in (
            ('_QUADRANT_HEADING_PATTERNS = (("tutorial", re.compile', '_QUADRANT_HEADING_PATTERNS = (("how_to", re.compile'),
            ("_TUTORIAL_CUE_RE = re.compile(r\"\\b(in this tutorial|we will|we'll|you'll notice|you will see|let's build|let's create|step\\s+1)\\b\", re.I)",
             "_TUTORIAL_CUE_RE = re.compile(r\"\\b(in this tutorial|we will|we'll|you'll notice|you will see|let's build|let's create|step\\s+1)\\b\")"),
        ):
            self.assertEqual(src_text.count(old), 1)
            mod = types.ModuleType("_dj_r3_sig")
            mod.__file__ = str(src_path)
            with contextlib.redirect_stdout(io.StringIO()):
                exec(compile(src_text.replace(old, new, 1), str(src_path), "exec"), mod.__dict__)
            self.assertNotEqual(mod._PARSER_SIG, dj._PARSER_SIG)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # GPT-R2-02: jv._cite reads once (atomic editor save never mixes old sha with new quote)
            tfile = root / "race.md"
            initial, edited = b"# Before\n", b"# After!\n"
            tfile.write_bytes(initial)
            units = dj.doc_units(root, ["race.md"])
            Q = dj.compass_rubric()
            with contextlib.redirect_stdout(io.StringIO()):
                manifest = jv.extraction(units, jv.states(units, dj.render_doc_state), root=root)
            real_cite, real_read, replaced = jv._cite, Path.read_bytes, []
            def read_then_save(p):
                raw = real_read(p)
                if p == tfile and not replaced:
                    tmp_p = root / "race.editor-tmp"
                    tmp_p.write_bytes(edited)
                    tmp_p.replace(tfile)
                    replaced.append(True)
                return raw
            def cite_interleaved(*a, **k):
                with patch.object(Path, "read_bytes", read_then_save):
                    return real_cite(*a, **k)
            rdir = str(root / "rev-race")
            with contextlib.redirect_stdout(io.StringIO()), patch.object(jv, "_cite", side_effect=cite_interleaved):
                jv.review_queue(rdir, manifest, {"one": {"unit": "race.md", "claim": "Before"}},
                                Q=Q, policy=dj.default_policy(Q), root=str(root))
                item, = jv.review_items(rdir, Q=Q)
            self.assertTrue(replaced)
            self.assertEqual(item["excerpt"]["file_sha256"], hashlib.sha256(initial).hexdigest())
            self.assertEqual(item["excerpt"]["quote"], "# Before")

            # CL-R2-08 end-to-end: BOM file section text_sha256 matches ledger quote text_sha256
            bom_root = root / "bom"
            bom_root.mkdir()
            (bom_root / "m.md").write_bytes("\ufeff# Title\nalpha\n## API Reference\n| K | V |\n".encode("utf-8"))
            b_units = dj.doc_units(bom_root, granularity="section")
            with contextlib.redirect_stdout(io.StringIO()):
                b_states = jv.states(b_units, dj.render_doc_state)
                b_man = jv.extraction(b_units, b_states, root=bom_root)
                mk = lambda v: {"type": "choice", "choice": v, "confidence": 0.9, "probabilities": {v: 0.9}}
                b_rows = jv.adopt({u: {"axis_content": mk("cognition"), "axis_context": mk("application"), "quadrant": mk("reference")} for u in b_units}, b_states, Q, extraction=b_man)
                b_inbox = bom_root / "inbox"
                dj.open_review_inbox(b_inbox, b_man, b_rows, Q=Q, policy=dj.default_policy(Q), question="quadrant", root=bom_root)
                asked = jv.review_questions(str(b_inbox), Q=Q, root=str(bom_root), limit=5)
                jv.adjudicate(str(b_inbox), [{"item": i, "fingerprint": b["fingerprint"], "view": b["view"], "verdict": "confirmed", "evidence": [b["citation"]], "note": "ok"} for i, b in asked["bindings"].items()], Q=Q, reviewer={"kind": "human", "id": "pbt"}, root=str(bom_root))
                b_out = bom_root / "ledger.json"
                dj.export_adjudications(b_inbox, b_out, Q=Q, root=bom_root)
            for entry in json.loads(b_out.read_text(encoding="utf-8"))["entries"]:
                u = b_units[entry["unit"]]
                for c in entry["cited"]:
                    self.assertEqual(c["text_sha256"], hashlib.sha256(u["text"].encode("utf-8")).hexdigest())

            # CL-R2-10: corrupt cache entries ("garbage" string & missing "sections") recover cleanly
            c_root = root / "corrupt"
            c_root.mkdir()
            (c_root / "a.md").write_text("# A\n\nbody\n", encoding="utf-8")
            (c_root / "b.md").write_text("# B\n", encoding="utf-8")
            cp = root / "corrupt-cache.json"
            cc = dj.DocCache(cp)
            dj.doc_units(c_root, cache=cc, include_text=False)
            cc.save()
            blob = json.loads(cp.read_text(encoding="utf-8"))
            blob["entries"]["a.md"] = "garbage"
            blob["entries"]["b.md"].pop("sections")
            cp.write_text(json.dumps(blob), encoding="utf-8")
            self.assertEqual(sorted(dj.doc_units(c_root, cache=dj.DocCache(cp), include_text=False)), ["a.md", "b.md"])
            self.assertEqual(len(dj.doc_units(c_root, cache=dj.DocCache(cp), include_text=False, granularity="section")), 2)

            # CL-R2-03 & mutants 1, 2, 5: 2s racy window, racy hit promotion, include_text sha, POSIX ctime_ns
            self.assertGreaterEqual(dj._RACY_NS, 2_000_000_000)
            r_root = root / "racy"
            r_root.mkdir()
            rdoc = r_root / "a.md"
            doc_a, doc_b = b"# How to AAAA\n\n1. Run it.\n", b"# Why is BBBB\n\n1. Run it.\n"
            rdoc.write_bytes(doc_a)
            half_s_ago = time.time_ns() - 500_000_000
            os.utime(rdoc, ns=(half_s_ago, half_s_ago))
            rcp = root / "racy-cache.json"
            rc1 = dj.DocCache(rcp)
            dj.doc_units(r_root, cache=rc1, include_text=False)
            rc1.save()
            # Mutant-5 killer: unchanged racy file re-hashes to a cache hit (not a forced miss)
            rc_hit = dj.DocCache(rcp)
            dj.doc_units(r_root, cache=rc_hit, include_text=False)
            self.assertEqual((rc_hit.hits, rc_hit.misses), (1, 0))
            # Mutant-1 killer: same-size same-mtime edit inside 2s window caught on include_text=False
            rdoc.write_bytes(doc_b)
            os.utime(rdoc, ns=(half_s_ago, half_s_ago))
            u_racy = dj.doc_units(r_root, cache=dj.DocCache(rcp), include_text=False)["a.md"]
            self.assertEqual(u_racy["signals"]["headings"], ["Why is BBBB"])
            # Mutant-2 killer: include_text=True checks SHA even on old non-racy file with matching stat
            old_ns = time.time_ns() - 100_000_000_000
            rdoc.write_bytes(doc_a)
            os.utime(rdoc, ns=(old_ns, old_ns))
            rc_txt = dj.DocCache(None)
            dj.doc_units(r_root, cache=rc_txt, include_text=True)
            rc_txt.entries["a.md"]["ts_ns"] = time.time_ns() - 50_000_000_000
            rdoc.write_bytes(doc_b)
            os.utime(rdoc, ns=(old_ns, old_ns))
            if os.name != "nt":
                rc_txt.entries["a.md"]["ctime_ns"] = rdoc.stat().st_ctime_ns
            u_txt = dj.doc_units(r_root, cache=rc_txt, include_text=True)["a.md"]
            self.assertEqual(u_txt["signals"]["headings"], ["Why is BBBB"])
            # POSIX ctime_ns guard catches cp -p / preserved-mtime edit even outside 2s window
            if os.name != "nt":
                rdoc.write_bytes(doc_a)
                os.utime(rdoc, ns=(old_ns, old_ns))
                rc_p = dj.DocCache(None)
                dj.doc_units(r_root, cache=rc_p, include_text=False)
                rc_p.entries["a.md"]["ts_ns"] = time.time_ns() - 50_000_000_000
                rc_p.entries["a.md"]["ctime_ns"] -= 10_000_000_000
                rdoc.write_bytes(doc_b)
                os.utime(rdoc, ns=(old_ns, old_ns))
                u_pos = dj.doc_units(r_root, cache=rc_p, include_text=False)["a.md"]
                self.assertEqual(u_pos["signals"]["headings"], ["Why is BBBB"])

            # CL-R2-04: Windows _publish never unlinks an external victim on post-link escape
            ev_root, outside = root / "ev_r3", root / "outside_r3"
            (ev_root / "sub").mkdir(parents=True)
            outside.mkdir()
            victim = outside / "artifact.json"
            victim.write_bytes(b"precious")
            with patch.object(ev, "_HAS_DIR_FD", False), patch.object(ev, "_verify_fd_path", side_effect=[(ev_root / "sub" / ".pending-x", True), (victim, False)]):
                with self.assertRaises(ValueError):
                    ev._publish(ev_root, "sub/artifact.json", b'{"ok":1}')
            self.assertTrue(victim.exists())
            self.assertEqual(victim.read_bytes(), b"precious")

            # CLAUDE-R2-02 & mutant-4: walker-based globs skip external junctions & 2-loop junctions in <1s
            import threading
            g_root = root / "glob_loop"
            (g_root / "docs").mkdir(parents=True)
            (g_root / "a.md").write_text("# A\n", encoding="utf-8")
            (g_root / "docs" / "b.md").write_text("# B\n", encoding="utf-8")
            ext_dir = root / "ext_docs"
            ext_dir.mkdir()
            (ext_dir / "secret.md").write_text("# Secret\n", encoding="utf-8")
            jlinks = []
            def _mklink(lk: Path, tgt: Path) -> None:
                if sys.platform == "win32":
                    subprocess.run(["cmd", "/c", "mklink", "/J", str(lk), str(tgt)], check=True, capture_output=True)
                else:
                    os.symlink(tgt, lk)
                jlinks.append(lk)
            try:
                _mklink(g_root / "ext", ext_dir)
                self.assertEqual(dj.scan_docs(g_root), ["a.md", "docs/b.md"])
                self.assertEqual(dj.scan_docs(g_root, globs=["**/*.md"]), ["a.md", "docs/b.md"])
                _mklink(g_root / "loop1", g_root)
                _mklink(g_root / "docs" / "loop2", g_root)
                res: dict[str, object] = {}
                def _run_glob() -> None:
                    res["all"] = dj.scan_docs(g_root, globs=["**/*.md"])
                    res["sub"] = sorted(dj.doc_units(g_root, globs=["docs/*.md"], include_text=False))
                th = threading.Thread(target=_run_glob, daemon=True)
                th.start()
                th.join(3.0)
                self.assertFalse(th.is_alive(), "scan_docs(globs=...) hung on junction/symlink loops")
                self.assertEqual(res.get("all"), ["a.md", "docs/b.md"])
                self.assertEqual(res.get("sub"), ["docs/b.md"])
            finally:
                for lk in jlinks:
                    if sys.platform == "win32":
                        subprocess.run(["cmd", "/c", "rmdir", str(lk)], capture_output=True)
                    elif lk.is_symlink():
                        lk.unlink()

    def test_r4_differential_glob_oracle(self) -> None:
        rng = random.Random(20261202)
        names = ["a.md", "b.md", "c.md", "A.MD", "D.MD", "e.txt", ".x.md", "].md", "x1.md", "x2.MD", "foo+bar.md"]
        dirs = ["", "docs", "Docs", "docs/sub", "docs/Sub/Deep", ".hid"]
        pats = [
            "*.md", "*.MD", "?.md", "[ab].md", "[!a].md", "[a-c].md", "[]].md", "x?.md",
            "docs/*.md", "docs/[ab].md", "docs/[!a].md", "docs/[a-c].md", "docs/[]].md", "docs/[]a].md",
            "docs/**/*.md", "**/*.md", "**/*.MD", "**/[a-c].md", "**/[!a].md", "**/?.md", "**/[]].md",
            "docs/**/sub/*.md", "Docs/*.md", "docs/a.md", "docs/d.md", "docs/D.MD",
            "./docs/*.md", "docs/./*.md", "*a*.md", "foo+bar.md", "docs/foo+bar.md", ".*.md", "**/.x.md",
        ]
        for trial in range(15):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                for d in rng.sample(dirs, k=rng.randint(2, len(dirs))):
                    if d:
                        (root / d).mkdir(parents=True, exist_ok=True)
                    for n in rng.sample(names, k=rng.randint(1, 6)):
                        p = (root / d / n) if d else (root / n)
                        if not p.exists():
                            p.write_bytes(b"# Doc\n")
                for pat in pats:
                    expected = sorted(p.relative_to(root).as_posix() for p in root.glob(pat) if p.is_file())
                    got_scan = dj.scan_docs(root, globs=[pat])
                    got_units = sorted(dj.doc_units(root, globs=[pat], include_text=False))
                    self.assertEqual(got_scan, got_units, f"trial={trial} pat={pat!r}")
                    if got_scan != expected:
                        if os.name == "nt":
                            self.assertEqual(
                                sorted(os.path.normcase(x) for x in got_scan),
                                sorted(os.path.normcase(x) for x in expected),
                                f"trial={trial} pat={pat!r}: want={expected} got={got_scan}",
                            )
                        else:
                            self.fail(f"trial={trial} pat={pat!r}: want={expected} got={got_scan}")
                # In-segment ** acts like *, trailing ** matches all files below, multi-glob deduplicates
                self.assertEqual(dj.scan_docs(root, globs=["docs/**.md"]), dj.scan_docs(root, globs=["docs/*.md"]))
                all_files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
                self.assertEqual(dj.scan_docs(root, globs=["**"]), all_files)
                if (root / "docs").is_dir():
                    under_docs = [f for f in all_files if f.split("/")[0].lower() == "docs" and "/" in f] if os.name == "nt" else [f for f in all_files if f.startswith("docs/")]
                    self.assertEqual(dj.scan_docs(root, globs=["docs/**"]), under_docs)
                self.assertEqual(dj.scan_docs(root, globs=["docs/*.md", "docs/[ab].md"]), dj.scan_docs(root, globs=["docs/*.md"]))

        # Trailing ** on a file path must not match the file itself
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "plain").write_bytes(b"# File\n")
            self.assertEqual(dj.scan_docs(root, globs=["plain/**"]), [])

    def test_r4_mutant_killers_and_evidence_hardening(self) -> None:
        import contextlib, io, stat, subprocess, threading, time, types
        from unittest.mock import patch

        # CL-R3-07: editing _ZERO_COUNTS invalidates _PARSER_SIG
        src_path = SKILL_DIR / "diataxis_jevify.py"
        src_text = src_path.read_text(encoding="utf-8")
        zc_old = "_ZERO_COUNTS = {k: 0 for k in _COUNT_KEYS}"
        self.assertEqual(src_text.count(zc_old), 1)
        mod = types.ModuleType("_dj_r4_zc")
        mod.__file__ = str(src_path)
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(src_text.replace(zc_old, "_ZERO_COUNTS = {k: int(k == 'code_blocks') for k in _COUNT_KEYS}", 1), str(src_path), "exec"), mod.__dict__)
        self.assertNotEqual(mod._PARSER_SIG, dj._PARSER_SIG)

        # F11: changing _split_lines code invalidates _compute_parser_sig
        def _alt_split(text: str) -> list[str]:
            return text.splitlines()
        with patch.object(dj, "_split_lines", _alt_split):
            self.assertNotEqual(dj._compute_parser_sig(), dj._PARSER_SIG)

        # F03: POSIX ctime inside racy window must miss even when mtime is old and ctime matches
        now_ns = time.time_ns()
        old_ns = now_ns - 100_000_000_000
        racy_c_ns = now_ns - 500_000_000
        rc = dj.DocCache(None)
        rc.entries["a.md"] = {"mtime_ns": old_ns, "size": 10, "ctime_ns": racy_c_ns, "ts_ns": now_ns, "sha256": "0" * 64, "line_count": 1, "signals": {}, "sections": []}
        with patch.object(dj, "_IS_POSIX", True):
            self.assertIsNone(rc.get("a.md", old_ns, 10, ctime_ns=racy_c_ns))

        # F12: export_adjudications is atomic — failed write keeps old bytes, concurrent reader never sees partial bytes
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "docs").mkdir()
            (root / "docs" / "a.md").write_text("# Configuration Options\n\n| K | V |\n| --- | --- |\n| x | 1 |\n", encoding="utf-8")
            units = dj.doc_units(root, granularity="document")
            Q = dj.compass_rubric()
            pol = dj.default_policy(Q)
            mk = lambda v: {"type": "choice", "choice": v, "confidence": 0.9, "probabilities": {v: 0.9}}
            with contextlib.redirect_stdout(io.StringIO()):
                states = jv.states(units, dj.render_doc_state)
                manifest = jv.extraction(units, states, root=root)
                rows = jv.adopt({"docs/a.md": {"axis_content": mk("cognition"), "axis_context": mk("application"), "quadrant": mk("reference")}}, states, Q, extraction=manifest)
                rev_a, rev_b = root / "rev_a", root / "rev_b"
                for rdir, verdict in ((rev_a, "confirmed"), (rev_b, "overturned")):
                    dj.open_review_inbox(rdir, manifest, rows, Q=Q, policy=pol, question="quadrant", root=root)
                    asked = jv.review_questions(str(rdir), Q=Q, root=str(root), limit=5)
                    decs = [{"item": iid, "fingerprint": b["fingerprint"], "view": b["view"], "verdict": verdict, "evidence": [b["citation"]], "note": verdict} for iid, b in asked["bindings"].items()]
                    jv.adjudicate(str(rdir), decs, Q=Q, reviewer={"kind": "human", "id": "r4"}, root=str(root))
            out_path = root / "ledger.json"
            dj.export_adjudications(rev_a, out_path, Q=Q, root=root)
            old_bytes = out_path.read_bytes()
            real_write_text = Path.write_text
            def _partial_fail(self_p: Path, data: str, *a: object, **k: object) -> int:
                real_write_text(self_p, data[:20], *a, **k)
                raise OSError("simulated disk full mid-write")
            with patch.object(Path, "write_text", _partial_fail):
                with self.assertRaises(OSError):
                    dj.export_adjudications(rev_b, out_path, Q=Q, root=root)
            self.assertEqual(out_path.read_bytes(), old_bytes)
            self.assertEqual([p.name for p in root.glob("*.tmp")], [])

            dj.export_adjudications(rev_b, out_path, Q=Q, root=root)
            new_bytes = out_path.read_bytes()
            self.assertNotEqual(old_bytes, new_bytes)
            valid_blobs = {old_bytes, new_bytes}
            stop_ev, bad_reads, read_count = threading.Event(), [], [0]
            def _reader() -> None:
                while not stop_ev.is_set():
                    try:
                        blob = out_path.read_bytes()
                        read_count[0] += 1
                        if blob not in valid_blobs:
                            bad_reads.append(blob[:80])
                    except OSError:
                        pass
            succeeded = 0
            th = threading.Thread(target=_reader, daemon=True)
            th.start()
            try:
                for i in range(16):
                    try:
                        dj.export_adjudications(rev_a if i % 2 == 0 else rev_b, out_path, Q=Q, root=root)
                        succeeded += 1
                    except PermissionError:
                        if sys.platform != "win32":
                            raise
                        time.sleep(0.002)
            finally:
                stop_ev.set()
                th.join(5.0)
            self.assertEqual(bad_reads, [], f"concurrent reader saw partial/corrupt export: {bad_reads[:3]}")
            self.assertGreater(read_count[0], 0)
            self.assertGreater(succeeded, 0)

            # CL-R3-05: Windows _publish sets read-only via verified handle, never path-chmodding a swapped victim
            if sys.platform == "win32":
                ev_root, outside = root / "ev_r4", root / "outside_r4"
                (ev_root / "sub").mkdir(parents=True)
                outside.mkdir()
                victim = outside / "artifact.json"
                victim.write_bytes(b"precious, not ours")
                real_set_ro, swapped, chmod_calls = ev._set_readonly_fd, [], []
                def _swap_before_ro(fd: int) -> None:
                    if not swapped:
                        os.rename(ev_root / "sub", ev_root / "sub-old")
                        subprocess.run(["cmd", "/c", "mklink", "/J", str(ev_root / "sub"), str(outside)], check=True, capture_output=True)
                        swapped.append(1)
                    return real_set_ro(fd)
                def _fail_chmod(*a: object, **k: object) -> None:
                    chmod_calls.append(a)
                    raise AssertionError(f"unexpected os.chmod call during _publish: {a}")
                try:
                    with patch.object(ev, "_set_readonly_fd", side_effect=_swap_before_ro), patch.object(os, "chmod", side_effect=_fail_chmod):
                        ev._publish(ev_root, "sub/artifact.json", b'{"ours":1}')
                    self.assertTrue(swapped)
                    self.assertEqual(chmod_calls, [])
                    self.assertNotEqual(os.stat(victim).st_mode & stat.S_IWRITE, 0)
                    self.assertEqual(victim.read_bytes(), b"precious, not ours")
                    published = ev_root / "sub-old" / "artifact.json"
                    self.assertEqual(os.stat(published).st_mode & stat.S_IWRITE, 0)
                    self.assertEqual(published.read_bytes(), b'{"ours":1}')
                finally:
                    subprocess.run(["cmd", "/c", "rmdir", str(ev_root / "sub")], capture_output=True)
                    for p in (ev_root, outside):
                        for child in p.rglob("*"):
                            with contextlib.suppress(OSError):
                                os.chmod(child, stat.S_IWRITE | stat.S_IREAD)

    @unittest.skipIf(os.name == "nt", "POSIX st_ctime_ns racy window requires POSIX stat")
    def test_r4_posix_ctime_racy_window(self) -> None:
        import time
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            doc = root / "a.md"
            doc_a, doc_b = b"# How to AAAA\n\n1. Run it.\n", b"# Why is BBBB\n\n1. Run it.\n"
            old_ns = time.time_ns() - 100_000_000_000
            doc.write_bytes(doc_a)
            os.utime(doc, ns=(old_ns, old_ns))
            cache = dj.DocCache(None)
            dj.doc_units(root, cache=cache, include_text=False)
            doc.write_bytes(doc_b)
            os.utime(doc, ns=(old_ns, old_ns))
            c_ns = doc.stat().st_ctime_ns
            cache.entries["a.md"]["ctime_ns"] = c_ns
            cache.entries["a.md"]["ts_ns"] = c_ns + 500_000_000
            u = dj.doc_units(root, cache=cache, include_text=False)["a.md"]
            self.assertEqual(u["signals"]["headings"], ["Why is BBBB"])

    def test_r4_atomic_write_replace_retry(self) -> None:
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "state.json"
            target.write_text('{"v": 0}\n', encoding="utf-8")
            real_replace = os.replace

            calls = [0]
            def _flaky_replace(src: object, dst: object) -> None:
                calls[0] += 1
                if calls[0] <= 2:
                    raise PermissionError("transient Windows sharing lock")
                real_replace(src, dst)

            with patch.object(os, "replace", side_effect=_flaky_replace):
                dj._atomic_write(target, '{"v": 1}\n')
            self.assertEqual(calls[0], 3)
            self.assertEqual(target.read_text(encoding="utf-8"), '{"v": 1}\n')
            self.assertEqual(list(root.glob("*.tmp")), [])

            fail_calls = [0]
            def _always_fail(src: object, dst: object) -> None:
                fail_calls[0] += 1
                raise PermissionError("persistent lock")

            with patch.object(os, "replace", side_effect=_always_fail):
                with self.assertRaises(PermissionError):
                    dj._atomic_write(target, '{"v": 2}\n')
            self.assertEqual(fail_calls[0], 4)
            self.assertEqual(target.read_text(encoding="utf-8"), '{"v": 1}\n')
            self.assertEqual(list(root.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
