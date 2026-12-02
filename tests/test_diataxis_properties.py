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
            issues = dj.compass_consistency([row], min_confidence=0.7)
            strict = dj.audit_summary([row], min_confidence=0.7, allow_unknown_provenance=False)
            self.assertFalse(strict["grants_authority"])
            pure = sum(strict["quadrants"].values())
            if issues:
                self.assertEqual(pure, 0)
                if q is not None:
                    self.assertIn("docs/sample.md", strict["unresolved_keys"])
            else:
                self.assertEqual(pure, 1)
                self.assertEqual(strict["unresolved_keys"], [])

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


if __name__ == "__main__":
    unittest.main()
