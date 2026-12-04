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
            real_open = Path.open
            class _PartialFailStream:
                def __init__(self, stream: object) -> None: self._s = stream
                def __enter__(self) -> "_PartialFailStream": self._s.__enter__(); return self
                def __exit__(self, *a: object) -> object: return self._s.__exit__(*a)
                def write(self, data: str) -> int:
                    self._s.write(data[:20]); self._s.flush()
                    raise OSError("simulated disk full mid-write")
            def _partial_open(self_p: Path, mode: str = "r", *a: object, **k: object) -> object:
                st = real_open(self_p, mode, *a, **k)
                return _PartialFailStream(st) if (self_p.parent == out_path.parent and "w" in mode) else st
            with patch.object(Path, "open", _partial_open):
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

    def test_r5_write_crash_consistency_matrix(self) -> None:
        import contextlib, errno, stat
        from unittest.mock import patch
        import evidence as ev
        faults = (
            ("PermissionError", lambda: PermissionError(errno.EACCES, "denied")),
            ("EIO", lambda: OSError(errno.EIO, "i/o error")),
            ("ENOSPC", lambda: OSError(errno.ENOSPC, "no space")),
        )
        old_bytes, new_bytes = b'{"version":1,"old":true}\n', b'{"version":2,"new":"complete-payload"}\n'
        violations: list[str] = []
        matrix_cases = 0

        def _cleanup_ro(root: Path) -> None:
            for p in root.rglob("*"):
                with contextlib.suppress(OSError):
                    os.chmod(p, stat.S_IWRITE | stat.S_IREAD)

        # --- Part A: _atomic_write ordinal fault matrix (existing old bytes & absent destination, incl. failure-branch cleanup ordinals) ---
        def _run_atomic_traced(
            has_old: bool,
            fault_at: int | None,
            fault_fn: object,
            persistent_replace: bool = False,
            unlink_fault_at: int | None = None,
            unlink_fault_fn: object = None,
            unlink_fault_count: int = 0,
            fast_sleep: bool = True,
        ) -> tuple[list[str], str, Exception | None, bytes | None, list[str], list[bool], list[str]]:
            calls: list[str] = []
            unlink_existed: list[bool] = []
            unlink_faults_left = [unlink_fault_count]
            real_open, real_replace, real_unlink = Path.open, os.replace, Path.unlink
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                target = root / "state.json"
                if has_old:
                    target.write_bytes(old_bytes)

                def _step(kind: str, on_fault: object = None) -> None:
                    idx = len(calls)
                    calls.append(kind)
                    if fault_at is not None and (idx == fault_at or (persistent_replace and kind == "os.replace" and idx >= fault_at)):
                        if on_fault is not None:
                            on_fault()
                        raise fault_fn()
                    if kind == "temp.unlink" and unlink_fault_at is not None and idx >= unlink_fault_at and unlink_faults_left[0] > 0:
                        unlink_faults_left[0] -= 1
                        raise unlink_fault_fn()

                class _StreamProxy:
                    def __init__(self, inner: object) -> None:
                        self._s = inner
                        self._closed = False
                    def __enter__(self) -> "_StreamProxy":
                        self._s.__enter__()
                        return self
                    def __exit__(self, et: object, ev_: object, tb: object) -> object:
                        res = self._s.__exit__(et, ev_, tb)
                        if not self._closed:
                            self._closed = True
                            if et is None:
                                _step("stream.close")
                        return res
                    def write(self, data: str) -> int:
                        def _partial() -> None:
                            self._s.write(data[:5])
                            self._s.flush()
                        _step("stream.write", on_fault=_partial)
                        return self._s.write(data)
                    def flush(self) -> None:
                        _step("stream.flush")
                        return self._s.flush()

                def _w_open(self_p: Path, mode: str = "r", *a: object, **k: object) -> object:
                    if self_p.parent == root and self_p != target and "w" in mode:
                        _step("temp.open")
                        return _StreamProxy(real_open(self_p, mode, *a, **k))
                    return real_open(self_p, mode, *a, **k)

                def _w_replace(src: object, dst: object) -> None:
                    _step("os.replace")
                    return real_replace(src, dst)

                def _w_unlink(self_p: Path, *a: object, **k: object) -> None:
                    if self_p.parent == root and self_p != target:
                        unlink_existed.append(self_p.exists())
                        _step("temp.unlink")
                    return real_unlink(self_p, *a, **k)

                outcome = "ok"
                raised: Exception | None = None
                with contextlib.ExitStack() as stk:
                    stk.enter_context(patch.object(Path, "open", _w_open))
                    stk.enter_context(patch.object(os, "replace", _w_replace))
                    stk.enter_context(patch.object(Path, "unlink", _w_unlink))
                    if fast_sleep:
                        stk.enter_context(patch.object(dj.time, "sleep", lambda _s: None))
                    try:
                        dj._atomic_write(target, new_bytes.decode("utf-8"))
                    except Exception as exc:
                        outcome = f"exc:{type(exc).__name__}"
                        raised = exc
                after = target.read_bytes() if target.exists() else None
                leftovers = [p.name for p in root.iterdir() if p != target]
                scanned = dj.scan_docs(root)
                return calls, outcome, raised, after, leftovers, unlink_existed, scanned

        for has_old in (True, False):
            ctrl_calls, ctrl_out, _, ctrl_after, ctrl_left, _, _ = _run_atomic_traced(has_old, None, None)
            self.assertEqual(ctrl_out, "ok")
            self.assertEqual(ctrl_after, new_bytes)
            self.assertEqual(ctrl_left, [])
            self.assertGreaterEqual(len(ctrl_calls), 5)
            expected_old = old_bytes if has_old else None
            for k, kind in enumerate(ctrl_calls):
                for fname, ffn in faults:
                    matrix_cases += 1
                    _, out, _, after, left, _, _ = _run_atomic_traced(has_old, k, ffn)
                    ok = ((out == "ok" and after == new_bytes) or (out.startswith("exc:") and after == expected_old)) and left == []
                    if not ok:
                        violations.append(f"atomic has_old={has_old} k={k}({kind}) {fname}: out={out} after={after!r} left={left}")
            # Persistent PermissionError on os.replace (all 4 retries fail)
            rep_idx = ctrl_calls.index("os.replace")
            matrix_cases += 1
            _, out, _, after, left, _, _ = _run_atomic_traced(has_old, rep_idx, faults[0][1], persistent_replace=True)
            if not (out == "exc:PermissionError" and after == expected_old and left == []):
                violations.append(f"atomic persistent_replace has_old={has_old}: out={out} after={after!r} left={left}")

            # Failure branches where the temp REALLY EXISTS at cleanup unlink: record ordinals and inject cleanup faults
            fail_triggers = (
                ("write_enospc", ctrl_calls.index("stream.write"), faults[2][1], False),
                ("flush_eio", ctrl_calls.index("stream.flush"), faults[1][1], False),
                ("close_eio", ctrl_calls.index("stream.close"), faults[1][1], False),
                ("replace_4x_perm", rep_idx, faults[0][1], True),
            )
            for trig_name, trig_idx, trig_fn, trig_persist in fail_triggers:
                orig_err = trig_fn()
                f_calls, f_out, f_exc, f_after, f_left, f_uex, _ = _run_atomic_traced(
                    has_old, trig_idx, lambda e=orig_err: e, persistent_replace=trig_persist
                )
                self.assertIs(f_exc, orig_err, f"{trig_name} control did not preserve original exception")
                self.assertEqual(f_after, expected_old)
                self.assertEqual(f_left, [])
                self.assertTrue(f_uex and f_uex[0], f"{trig_name} cleanup unlink never saw an existing temp: {f_uex}")
                unlink_ordinals = [i for i, c in enumerate(f_calls) if c == "temp.unlink"]
                self.assertTrue(unlink_ordinals, f"no cleanup unlink ordinal recorded for {trig_name}")
                for u_ord in unlink_ordinals:
                    # Transient PermissionError (1, 2, 3 denials): retry recovers temp, original exception raised
                    for denials in (1, 2, 3):
                        matrix_cases += 1
                        err_i = trig_fn()
                        _, out, exc, after, left, uex, _ = _run_atomic_traced(
                            has_old, trig_idx, lambda e=err_i: e, persistent_replace=trig_persist,
                            unlink_fault_at=u_ord, unlink_fault_fn=faults[0][1], unlink_fault_count=denials,
                        )
                        if not (exc is err_i and after == expected_old and left == [] and len(uex) == denials + 1 and all(uex)):
                            violations.append(
                                f"cleanup-recover has_old={has_old} {trig_name} u_ord={u_ord} denials={denials}: out={out} same_exc={exc is err_i} after={after!r} left={left} uex={uex}"
                            )
                    # Exhausted 4 PermissionError denials: original error preserved, leftover is hidden .tmp unselected by scan_docs
                    matrix_cases += 1
                    err_4 = trig_fn()
                    _, out, exc, after, left, uex, scanned = _run_atomic_traced(
                        has_old, trig_idx, lambda e=err_4: e, persistent_replace=trig_persist,
                        unlink_fault_at=u_ord, unlink_fault_fn=faults[0][1], unlink_fault_count=4,
                    )
                    hidden_tmp = len(left) == 1 and left[0].startswith(".") and left[0].endswith(".tmp") and scanned == []
                    if not (exc is err_4 and after == expected_old and hidden_tmp and len(uex) == 4):
                        violations.append(
                            f"cleanup-4x-denied has_old={has_old} {trig_name} u_ord={u_ord}: out={out} same_exc={exc is err_4} after={after!r} left={left} uex={uex} scanned={scanned}"
                        )
                    # Non-PermissionError OSError (EIO, ENOSPC) on cleanup unlink: original error never masked
                    for u_fname, u_ffn in faults[1:]:
                        matrix_cases += 1
                        err_o = trig_fn()
                        _, out, exc, after, left, uex, scanned = _run_atomic_traced(
                            has_old, trig_idx, lambda e=err_o: e, persistent_replace=trig_persist,
                            unlink_fault_at=u_ord, unlink_fault_fn=u_ffn, unlink_fault_count=1,
                        )
                        hidden_tmp = len(left) == 1 and left[0].startswith(".") and left[0].endswith(".tmp") and scanned == []
                        if not (exc is err_o and after == expected_old and hidden_tmp):
                            violations.append(
                                f"cleanup-oserr has_old={has_old} {trig_name} u_ord={u_ord} {u_fname}: out={out} same_exc={exc is err_o} after={after!r} left={left} scanned={scanned}"
                            )

        # --- Part A2: GPT-R5-04 fixed sequences (real DocCache.save + real sleep) ---
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dest = root / "cache.json"
            old_cache = b'{"prior":"complete"}\n'
            dest.write_bytes(old_cache)
            real_open, real_unlink, real_replace = Path.open, Path.unlink, os.replace
            # Sequence 1: partial 5-byte write + flush + ENOSPC, then 1 transient PermissionError on unlink
            matrix_cases += 1
            trace1: list[bytes | None] = []
            write_err = OSError(errno.ENOSPC, "disk full after a partial temp write")
            class _PartialStream:
                def __init__(self, inner: object) -> None: self._i = inner
                def __enter__(self) -> "_PartialStream": self._i.__enter__(); return self
                def __exit__(self, *a: object) -> object: return self._i.__exit__(*a)
                def write(self, text: str) -> int:
                    self._i.write(text[:5]); self._i.flush(); raise write_err
            def _open_partial(p: Path, mode: str = "r", *a: object, **k: object) -> object:
                s = real_open(p, mode, *a, **k)
                return _PartialStream(s) if p.suffix == ".tmp" and "w" in mode else s
            def _unlink_once(p: Path, *a: object, **k: object) -> None:
                if p.suffix == ".tmp":
                    trace1.append(p.read_bytes() if p.exists() else None)
                    if len(trace1) == 1:
                        raise PermissionError(errno.EACCES, "transient temp delete failure")
                return real_unlink(p, *a, **k)
            with patch.object(Path, "open", _open_partial), patch.object(Path, "unlink", _unlink_once), patch.object(os, "replace") as rep_mock:
                try:
                    dj.DocCache(dest).save()
                except OSError as err:
                    self.assertIs(err, write_err)
                else:
                    self.fail("partial write did not raise")
                self.assertEqual(rep_mock.call_count, 0)
            self.assertEqual(trace1[0], b'{"ver')
            self.assertEqual(dest.read_bytes(), old_cache)
            self.assertEqual(list(root.iterdir()), [dest])
            # Sequence 2: 4 denied os.replace attempts followed by 1 transient PermissionError on unlink
            matrix_cases += 1
            trace2: list[bytes | None] = []
            rep_err = PermissionError(errno.EACCES, "persistent replace denial")
            rep_calls = [0]
            def _rep_4x(src: object, dst: object) -> None:
                rep_calls[0] += 1; raise rep_err
            def _unlink_once2(p: Path, *a: object, **k: object) -> None:
                if p.suffix == ".tmp":
                    trace2.append(p.read_bytes() if p.exists() else None)
                    if len(trace2) == 1:
                        raise PermissionError(errno.EACCES, "transient temp delete failure")
                return real_unlink(p, *a, **k)
            with patch.object(os, "replace", _rep_4x), patch.object(Path, "unlink", _unlink_once2):
                try:
                    dj.DocCache(dest).save()
                except PermissionError as err:
                    self.assertIs(err, rep_err)
                else:
                    self.fail("4x denied replace did not raise")
            self.assertEqual(rep_calls[0], 4)
            self.assertTrue(trace2 and trace2[0] and trace2[0].startswith(b'{"version":'))
            self.assertEqual(dest.read_bytes(), old_cache)
            self.assertEqual(list(root.iterdir()), [dest])
        # --- Part B: evidence._publish ordinal fault matrix (existing old bytes conflict, identical, & absent) ---
        def _run_publish_traced(mode: str, fault_at: int | None, fault_fn: object) -> tuple[list[str], str, bytes | None, list[str]]:
            calls: list[str] = []
            real_open_temp = ev._open_temp_excl
            real_os_open, real_fdopen, real_fsync = os.open, os.fdopen, os.fsync
            real_link, real_unlink = os.link, os.unlink
            real_set_ro = ev._set_readonly_fd
            real_fchmod = getattr(os, "fchmod", None)
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                (root / "sub").mkdir()
                target = root / "sub" / "artifact.json"
                if mode == "old_diff":
                    target.write_bytes(old_bytes)
                elif mode == "old_same":
                    target.write_bytes(new_bytes)

                def _step(kind: str, on_fault: object = None) -> None:
                    idx = len(calls)
                    calls.append(kind)
                    if fault_at is not None and idx == fault_at:
                        if on_fault is not None:
                            on_fault()
                        raise fault_fn()

                class _FdProxy:
                    def __init__(self, inner: object) -> None:
                        self._s = inner
                        self._closed = False
                    def fileno(self) -> int:
                        return self._s.fileno()
                    def __enter__(self) -> "_FdProxy":
                        self._s.__enter__()
                        return self
                    def __exit__(self, et: object, ev_: object, tb: object) -> object:
                        res = self._s.__exit__(et, ev_, tb)
                        if not self._closed:
                            self._closed = True
                            if et is None:
                                _step("stream.close")
                        return res
                    def write(self, data: bytes) -> int:
                        def _partial() -> None:
                            self._s.write(data[:5])
                            self._s.flush()
                        _step("stream.write", on_fault=_partial)
                        return self._s.write(data)
                    def flush(self) -> None:
                        _step("stream.flush")
                        return self._s.flush()

                def _w_open_temp(p: object) -> int:
                    _step("temp.open")
                    return real_open_temp(p)

                def _w_os_open(p: object, flags: int, *a: object, **k: object) -> int:
                    name = os.fspath(p)
                    if isinstance(name, str) and ".pending-" in name:
                        _step("temp.open")
                    return real_os_open(p, flags, *a, **k)

                def _w_fdopen(fd: int, m: str = "r", *a: object, **k: object) -> object:
                    st = real_fdopen(fd, m, *a, **k)
                    return _FdProxy(st) if "w" in m else st

                def _w_fsync(fd: int) -> None:
                    _step("os.fsync")
                    return real_fsync(fd)

                def _w_link(*a: object, **k: object) -> None:
                    _step("os.link")
                    return real_link(*a, **k)

                def _w_unlink(p: object, *a: object, **k: object) -> None:
                    if ".pending-" in str(p):
                        _step("temp.unlink")
                    return real_unlink(p, *a, **k)

                def _w_set_ro(fd: int) -> None:
                    _step("set_readonly_fd")
                    return real_set_ro(fd)

                def _w_fchmod(fd: int, m: int) -> None:
                    _step("os.fchmod")
                    return real_fchmod(fd, m)

                patches = [
                    patch.object(ev, "_open_temp_excl", _w_open_temp),
                    patch.object(os, "open", _w_os_open),
                    patch.object(os, "fdopen", _w_fdopen),
                    patch.object(os, "fsync", _w_fsync),
                    patch.object(os, "link", _w_link),
                    patch.object(os, "unlink", _w_unlink),
                    patch.object(ev, "_set_readonly_fd", _w_set_ro),
                ]
                if real_fchmod is not None:
                    patches.append(patch.object(os, "fchmod", _w_fchmod))
                outcome = "ok"
                try:
                    with contextlib.ExitStack() as stk:
                        for pt in patches:
                            stk.enter_context(pt)
                        try:
                            ev._publish(root, "sub/artifact.json", new_bytes)
                        except Exception as exc:
                            outcome = f"exc:{type(exc).__name__}"
                    after = target.read_bytes() if target.exists() else None
                    leftovers = [p.name for p in (root / "sub").iterdir() if p != target]
                    return calls, outcome, after, leftovers
                finally:
                    _cleanup_ro(root)

        for mode in ("old_diff", "old_same", "absent"):
            ctrl_calls, ctrl_out, ctrl_after, ctrl_left = _run_publish_traced(mode, None, None)
            self.assertEqual(ctrl_left, [], f"publish control {mode} left temps: {ctrl_left}")
            link_idx = ctrl_calls.index("os.link")
            # Only inject up through os.link for rollback-to-old/absent; post-link steps already committed complete new_bytes
            for k, kind in enumerate(ctrl_calls):
                if kind == "temp.unlink" and k == len(ctrl_calls) - 1:
                    continue  # injecting fault into the final OS unlink itself prevents OS from removing the temp
                for fname, ffn in faults:
                    matrix_cases += 1
                    _, out, after, left = _run_publish_traced(mode, k, ffn)
                    if mode == "old_diff":
                        ok = out.startswith("exc:") and after == old_bytes and left == []
                    elif mode == "old_same":
                        ok = ((out == "ok" and after == new_bytes) or (out.startswith("exc:") and after == new_bytes)) and left == []
                    else:
                        if k <= link_idx:
                            ok = out.startswith("exc:") and after is None and left == []
                        else:
                            # Post-link immutable artifact holds complete new_bytes (never partial), and temp is cleaned up
                            ok = out.startswith("exc:") and after == new_bytes and left == []
                    if not ok:
                        violations.append(f"publish mode={mode} k={k}({kind}) {fname}: out={out} after={after!r} left={left}")

        self.assertGreaterEqual(matrix_cases, 70)
        self.assertEqual(violations, [], "\n".join(violations[:10]))

    def test_r5_read_fault_matrix_and_upstream_model(self) -> None:
        import contextlib, errno, hashlib, io, shutil, subprocess, types
        from unittest.mock import patch

        # --- Part A: Upstream v0.3.2 (bcfcada5) parity on root cases and explicit-path case ---
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            root = base / "repo"
            (root / "docs").mkdir(parents=True)
            (root / "docs" / "a.md").write_bytes(b"# Title\n\nBody.\n")
            missing_root = base / "does-not-exist"
            file_root = base / "single.md"
            file_root.write_bytes(b"# File\n")

            self.assertEqual(dj.scan_docs(missing_root), [])
            self.assertEqual(dj.doc_units(missing_root), {})
            self.assertEqual(dj.scan_docs(file_root), [])
            self.assertEqual(dj.doc_units(file_root), {})
            with self.assertRaises(FileNotFoundError):
                dj.doc_units(root, paths=["gone.md"])

            # Compare directly against upstream v0.3.2 git blob when git is present
            git_exe = shutil.which("git")
            git_show = subprocess.run(
                [git_exe, "-C", str(REPO_ROOT), "show", "bcfcada5:skills/omp-diataxis-jevify/diataxis_jevify.py"],
                capture_output=True, text=True, encoding="utf-8",
            ) if git_exe else None
            if git_show is not None and git_show.returncode == 0 and git_show.stdout.strip():
                up = types.ModuleType("_dj_upstream_v032")
                up.__file__ = str(SKILL_DIR / "diataxis_jevify.py")
                with contextlib.redirect_stdout(io.StringIO()):
                    exec(compile(git_show.stdout, "<bcfcada5>", "exec"), up.__dict__)
                self.assertEqual(dj.scan_docs(missing_root), up.scan_docs(missing_root))
                self.assertEqual(dj.doc_units(missing_root), up.doc_units(missing_root))
                self.assertEqual(dj.scan_docs(file_root), up.scan_docs(file_root))
                self.assertEqual(dj.doc_units(file_root), up.doc_units(file_root))
                up_exc: type[BaseException] | None = None
                try:
                    up.doc_units(root, paths=["gone.md"])
                except Exception as exc:
                    up_exc = type(exc)
                self.assertIs(up_exc, FileNotFoundError)
                self.assertEqual(
                    {k: v["sha256"] for k, v in dj.doc_units(root, paths=["docs/a.md"]).items()},
                    {k: v["sha256"] for k, v in up.doc_units(root, paths=["docs/a.md"]).items()},
                )

        # --- Part B: Mechanically enumerated read-side OS call ordinal matrix (with real open winerror=None -> lstat classification) ---
        def _mk_fnf(winerr: int | None, msg: str) -> OSError:
            err = FileNotFoundError(errno.ENOENT, msg)
            if winerr is not None:
                try:
                    err.winerror = winerr  # type: ignore[attr-defined]
                except AttributeError:
                    err = FileNotFoundError(errno.ENOENT, msg, None, winerr)
            return err

        # Each spec: (name, is_absent, stat_or_direct_fn, lstat_after_open_fn_or_None_if_succeeds)
        fault_specs = (
            ("absent_enoent", True, lambda: _mk_fnf(2 if os.name == "nt" else None, "vanished"), lambda: _mk_fnf(2 if os.name == "nt" else None, "vanished")),
            ("absent_win3", True, lambda: _mk_fnf(3, "path not found"), lambda: _mk_fnf(3, "path not found")),
            ("absent_notdir", True, lambda: NotADirectoryError(errno.ENOTDIR, "not a dir"), None),
            ("fault_eio", False, lambda: OSError(errno.EIO, "i/o error"), None),
            ("fault_eacces", False, lambda: PermissionError(errno.EACCES, "denied"), None),
            ("fault_win53", False, lambda: _mk_fnf(53, "bad netpath"), lambda: _mk_fnf(53, "bad netpath")),
            ("fault_win67", False, lambda: _mk_fnf(67, "bad netname"), lambda: _mk_fnf(67, "bad netname")),
        )

        def _build_fixture(root: Path) -> None:
            (root / "docs" / "sub").mkdir(parents=True)
            (root / "top.md").write_bytes(b"# Top\n")
            (root / "notes.txt").write_bytes(b"plain\n")
            (root / "docs" / "a.md").write_bytes(b"# A\n")
            (root / "docs" / "sub" / "b.md").write_bytes(b"# B\n")

        def _run_mode(root: Path, mode: str) -> object:
            if mode == "scan":
                return dj.scan_docs(root)
            if mode == "units_text":
                return sorted(dj.doc_units(root, include_text=True))
            if mode == "units_notext":
                return sorted(dj.doc_units(root, include_text=False))
            if mode == "units_racy":
                cache = dj.DocCache(None)
                dj.doc_units(root, cache=cache, include_text=False)
                return sorted(dj.doc_units(root, cache=cache, include_text=False))
            if mode == "explicit_paths":
                return sorted(dj.doc_units(root, paths=["docs/a.md"], include_text=True))
            raise AssertionError(mode)

        def _run_traced(
            root: Path,
            mode: str,
            fault_at: int | None,
            fault_fn: object,
            *,
            open_lstat_fn: object = None,
            open_uses_real_fnf: bool = False,
        ) -> tuple[list[tuple[str, str, bool, bool]], tuple[str, object]]:
            root_abs = os.path.normcase(os.path.abspath(root))
            warm_cache = None
            if mode == "units_racy":
                warm_cache = dj.DocCache(None)
                dj.doc_units(root, cache=warm_cache, include_text=False)
                for ent in warm_cache.entries.values():
                    ent["ts_ns"] = max(ent["mtime_ns"], ent.get("ctime_ns", 0))
            calls: list[tuple[str, str, bool, bool]] = []
            pending_lstat: dict[str, object] = {}
            real_stat, real_lstat, real_scandir, real_read_bytes = os.stat, os.lstat, os.scandir, Path.read_bytes

            def _norm(p: object) -> str:
                return os.path.normcase(os.path.abspath(os.fspath(p)))

            def _step(kind: str, p: object, is_dir: bool) -> None:
                np = _norm(p)
                is_root = np == root_abs
                idx = len(calls)
                calls.append((kind, os.path.abspath(os.fspath(p)), is_root, is_dir))
                if fault_at is not None and idx == fault_at:
                    if kind == "read_bytes" and open_uses_real_fnf:
                        if open_lstat_fn is not None:
                            pending_lstat[np] = open_lstat_fn
                        raise _mk_fnf(None, "open failed (winerror=None)")
                    raise fault_fn()

            class _EntryProxy:
                def __init__(self, inner: os.DirEntry[str]) -> None:
                    self._e = inner
                    self.name = inner.name
                    self.path = inner.path
                def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
                    is_d = self._e.is_dir(follow_symlinks=False)
                    _step("dirent.stat", self._e.path, is_d)
                    return self._e.stat(follow_symlinks=follow_symlinks)
                def is_dir(self, *, follow_symlinks: bool = True) -> bool:
                    return self._e.is_dir(follow_symlinks=follow_symlinks)
                def is_junction(self) -> bool:
                    return self._e.is_junction() if hasattr(self._e, "is_junction") else False

            class _ScandirProxy:
                def __init__(self, dpath: object) -> None:
                    self._dpath = dpath
                    _step("scandir.open", dpath, True)
                    self._it = real_scandir(dpath)
                    self._iter_obj = None
                def __enter__(self) -> "_ScandirProxy":
                    self._iter_obj = self._it.__enter__()
                    return self
                def __exit__(self, *a: object) -> object:
                    return self._it.__exit__(*a)
                def __iter__(self) -> "_ScandirProxy":
                    return self
                def __next__(self) -> _EntryProxy:
                    entry = next(self._iter_obj)
                    _step("scandir.next", self._dpath, True)
                    return _EntryProxy(entry)

            def _w_stat(p: object, *a: object, **k: object) -> os.stat_result:
                import stat as _st
                res = real_stat(p, *a, **k)
                _step("os.stat", p, _st.S_ISDIR(res.st_mode))
                return res

            def _w_lstat(p: object, *a: object, **k: object) -> os.stat_result:
                import stat as _st
                np = _norm(p)
                if np in pending_lstat:
                    fn = pending_lstat.pop(np)
                    raise fn()  # type: ignore[operator]
                res = real_lstat(p, *a, **k)
                _step("os.lstat", p, _st.S_ISDIR(res.st_mode))
                return res

            def _w_read_bytes(self_p: Path) -> bytes:
                _step("read_bytes", self_p, False)
                return real_read_bytes(self_p)

            with patch.object(os, "stat", _w_stat), patch.object(os, "lstat", _w_lstat), patch.object(os, "scandir", _ScandirProxy), patch.object(Path, "read_bytes", _w_read_bytes):
                try:
                    if mode == "scan":
                        val: object = dj.scan_docs(root)
                    elif mode == "units_text":
                        val = sorted(dj.doc_units(root, include_text=True))
                    elif mode == "units_notext":
                        val = sorted(dj.doc_units(root, include_text=False))
                    elif mode == "units_racy":
                        val = sorted(dj.doc_units(root, cache=warm_cache, include_text=False))
                    else:
                        val = sorted(dj.doc_units(root, paths=["docs/a.md"], include_text=True))
                    return calls, ("ok", val)
                except OSError as exc:
                    return calls, ("exc", type(exc).__name__, getattr(exc, "winerror", None))

        def _real_delete_oracle(mode: str, rel_to_delete: str) -> object:
            with tempfile.TemporaryDirectory() as td2:
                r2 = Path(td2)
                _build_fixture(r2)
                victim = r2 / rel_to_delete
                if victim.is_dir():
                    shutil.rmtree(victim)
                elif victim.exists():
                    victim.unlink()
                return _run_mode(r2, mode)

        disagreements: list[str] = []
        read_matrix = 0
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _build_fixture(root)
            for mode in ("scan", "units_text", "units_notext", "units_racy", "explicit_paths"):
                ctrl_calls, ctrl_res = _run_traced(root, mode, None, None)
                self.assertEqual(ctrl_res[0], "ok", f"control failed for {mode}: {ctrl_res}")
                self.assertGreater(len(ctrl_calls), 0)
                for k, (kind, fpath, is_root, is_dir) in enumerate(ctrl_calls):
                    try:
                        rel = Path(fpath).relative_to(root).as_posix() if not is_root else ""
                    except ValueError:
                        rel = fpath
                    for fname, is_absent, ffn, lstat_fn in fault_specs:
                        read_matrix += 1
                        use_real_fnf = kind == "read_bytes" and lstat_fn is not None
                        _, got = _run_traced(root, mode, k, ffn, open_lstat_fn=lstat_fn, open_uses_real_fnf=use_real_fnf)
                        if mode == "explicit_paths":
                            want: tuple[str, object] = ("exc", None)
                        elif is_root:
                            want = ("ok", [])
                        elif kind in ("scandir.open", "scandir.next"):
                            want = ("ok", _real_delete_oracle(mode, rel))
                        elif kind == "dirent.stat":
                            want = ("ok", _real_delete_oracle(mode, rel)) if (is_absent or is_dir) else ("exc", None)
                        elif kind == "read_bytes":
                            want = ("ok", _real_delete_oracle(mode, rel)) if is_absent else ("exc", None)
                        else:
                            want = ("exc", None)
                        if want[0] == "exc":
                            if got[0] != "exc":
                                disagreements.append(f"{mode} k={k}({kind} {rel or '<root>'} dir={is_dir}) {fname}: want exc, got {got}")
                            elif use_real_fnf and fname in ("fault_win53", "fault_win67"):
                                want_we = 53 if fname == "fault_win53" else 67
                                if got[2] != want_we:
                                    disagreements.append(f"{mode} k={k}({kind} {rel}) {fname}: want winerror={want_we}, got {got}")
                        elif got != want:
                            disagreements.append(f"{mode} k={k}({kind} {rel or '<root>'} dir={is_dir}) {fname}: want {want}, got {got}")
                    if kind == "read_bytes":
                        # Open raises FileNotFoundError(winerror=None) while os.lstat succeeds -> must raise original FileNotFoundError
                        read_matrix += 1
                        _, got_ok = _run_traced(root, mode, k, None, open_lstat_fn=None, open_uses_real_fnf=True)
                        if got_ok[0] != "exc" or got_ok[1] != "FileNotFoundError":
                            disagreements.append(f"{mode} k={k}({kind} {rel}) fault_open_lstat_ok: want FileNotFoundError, got {got_ok}")

            # Real OS winerror=3 cell on Windows (unmocked missing parent dir) + _read_bytes classification
            missing_under_missing_dir = root / "no_such_parent_dir" / "a.md"
            read_matrix += 1
            try:
                os.lstat(missing_under_missing_dir)
                self.fail("expected FileNotFoundError for missing parent dir")
            except FileNotFoundError as real_err:
                if os.name == "nt":
                    self.assertEqual(getattr(real_err, "winerror", None), 3)
                self.assertTrue(dj._is_absent(real_err))
            with self.assertRaises(dj._AbsentRead):
                dj._read_bytes(missing_under_missing_dir)

            # Citation read site (:485 / _validate_citation): open FileNotFoundError(winerror=None) classified by os.lstat
            cite_target = root / "docs" / "a.md"
            root_resolved = root.resolve()
            cite_norm = os.path.normcase(str(cite_target.resolve()))
            cite_raw = cite_target.read_bytes()
            cite_sha = hashlib.sha256(cite_raw).hexdigest()
            citation = {"file": "docs/a.md", "start": 1, "end": 1, "file_sha256": cite_sha}
            real_rb, real_ls = Path.read_bytes, os.lstat
            for cname, lstat_err_fn, expect_absent in (
                ("cite_absent_win2", lambda: _mk_fnf(2 if os.name == "nt" else None, "gone"), True),
                ("cite_absent_win3", lambda: _mk_fnf(3, "path not found"), True),
                ("cite_fault_win67", lambda: _mk_fnf(67, "bad netname"), False),
                ("cite_fault_lstat_ok", None, False),
            ):
                read_matrix += 1
                # Trigger open fault only inside _validate_citation after _safe_cited_path's lstat
                called_rb = [False]
                def _c_rb2(p: Path) -> bytes:
                    if os.path.normcase(os.path.abspath(str(p))) == cite_norm:
                        called_rb[0] = True
                        raise _mk_fnf(None, "open failed")
                    return real_rb(p)
                def _c_ls2(p: object, _lfn: object = lstat_err_fn) -> os.stat_result:
                    if called_rb[0] and os.path.normcase(os.path.abspath(os.fspath(p))) == cite_norm and _lfn is not None:
                        raise _lfn()  # type: ignore[operator]
                    return real_ls(p)
                with patch.object(Path, "read_bytes", _c_rb2), patch.object(os, "lstat", _c_ls2):
                    if expect_absent:
                        res_c = dj._validate_citation(root.resolve(), citation)
                        if res_c is not None:
                            disagreements.append(f"{cname}: want None, got {res_c!r}")
                    else:
                        try:
                            res_c = dj._validate_citation(root.resolve(), citation)
                            disagreements.append(f"{cname}: want exc, got {res_c!r}")
                        except FileNotFoundError as exc_c:
                            if cname == "cite_fault_win67" and getattr(exc_c, "winerror", None) != 67:
                                disagreements.append(f"{cname}: want winerror=67, got {exc_c!r}")

        self.assertGreaterEqual(read_matrix, 280)
        self.assertEqual(disagreements, [], "\n".join(disagreements[:10]))
    def test_r5_differential_glob_oracle_313_314(self) -> None:
        import hashlib, json, subprocess
        rng = random.Random(20261205)
        skip = set(dj.DEFAULT_SKIP_DIRS)
        # Every glob syntax class: trailing seps, native seps (POSIX \), plain/** vs file plain,
        # every ** placement, empty/dot segments, absolute/anchored, .., unclosed [, []], [!], ranges, case, skip dirs
        fixed_pats = [
            "", ".", "./", "./.", "././", ".//", "/", "/docs/*.md", "//a/b", "///",
            "docs/", "docs/a.md/", "docs/*.md/", "docs/[ab].md/", "docs/**/", "**/", "docs//", "docs/./", "./docs/",
            "docs/a.md/.", "docs/.", "docs/./a.md", "./docs/a.md", "docs//a.md", "docs//**", "docs//**/a.md", "**//a.md",
            "**", "**/**", "docs/**", "docs/**/**", "plain/**", "plain/**/**", "**/a.md", "docs/**/a.md", "**/sub/**/e.md",
            "docs/a**a.md", "docs/**.md", "docs/a**.md", "docs/***.md", "docs/a**b**c.md",
            "docs/[ab].md", "docs/[!a].md", "docs/[a-c].md", "docs/[c-a].md", "docs/[]].md", "docs/[!]].md", "docs/[]a].md",
            "docs/[a-].md", "docs/[-a].md", "docs/[!-a].md", "docs/[[]a].md", "docs/[[].md", "docs/[*].md", "docs/[?].md",
            "docs/[a", "docs/[!a", "docs/[a-z", "docs/[", "docs/[]", "docs/[!]",
            "docs/A.MD", "docs/[A-C].md", "docs/[a-c].MD", "Docs/*.md", "docs/É.md", "docs/é.md",
            "*.md", ".*.md", "**/*.md", "**/.x.md", "docs/foo+bar.md", "plain", "docs/b.md", "docs/b.md/**",
            "docs/sub/**", "**/docs/**", "docs/node_modules/*.md", "**/node_modules/**",
        ]
        if os.name == "nt":
            fixed_pats += ["\\", "\\docs\\*.md", "C:a.md", "C:/a.md", "C:\\a.md", ".\\", "docs\\", "docs\\a.md\\", "docs\\a.md", "docs\\*.md", "docs\\**\\*.md"]
        else:
            fixed_pats += ["\\", "docs\\", r"docs/a\b.md", "docs/a/b.md", r"docs/a\\", r"docs/[\].md", "C:a.md"]

        seg_pool = ["*", "?", "*.md", "*.MD", "[ab].md", "[!a].md", "[a-c].md", "[]].md", "a**a.md", "**.md", "docs", "Docs", "sub", "Sub", "b.md", "**", ".", "plain"]
        def _gen_pats(k: int) -> list[str]:
            out: list[str] = []
            for _ in range(k):
                parts = [rng.choice(seg_pool) for _ in range(rng.randint(1, 3))]
                pat = "/".join(parts)
                if rng.random() < 0.15:
                    pat = "./" + pat
                if rng.random() < 0.15:
                    pat = pat + "/"
                if os.name == "nt" and rng.random() < 0.2:
                    pat = pat.replace("/", "\\")
                out.append(pat)
            return out

        # Physical-name corpus (literal, bracket, and **/ segments): ASCII control, Unicode case-fold pairs, trailing dot/space, colon names
        phys_chars = ["\x01", "\x1f", "\t", "\n", "\r", "\u212a", "\u017f", "\u212b", "\U00010400", "\U00010428", "\u0130", "\u0131", "\u1e9e", "\u00b5", "\u03c2"]
        phys_files = ["k.md", "s.md", "\u00e5.md", "\U00010400.md", "i.md", "\u0131.md", "\u00df.md", "\u03bc.md", "\u03c3.md", "a.md.", "a.md ", "a.md:s", "a.md::$DATA"]
        phys_pats = ["K.md", "[K].md", "**/K.md", "I.md", "[I].md", "**/I.md", "a.md.", "a.md ", "a.md. .", "a.md:s", "a.md::$DATA", "docs/a.md.", "docs/a.md ", "docs/a.md:s", "docs/[a].md.", "docs/[a].md ", "**/a.md.", "**/a.md ", "**/a.md:s"]
        for ch in phys_chars:
            phys_pats += [f"{ch}.md", f"[{ch}].md", f"**/{ch}.md", f"docs/{ch}.md", f"docs/[{ch}].md"]
        fixed_pats = fixed_pats + phys_pats

        oracle_code = (
            "import hashlib, json, os, sys\n"
            "from pathlib import Path\n"
            "spec = json.loads(sys.stdin.read())\n"
            "skip = set(spec['skip'])\n"
            "cs = os.name != 'nt'\n"
            "out = []\n"
            "for item in spec['cases']:\n"
            "    r = Path(item['root'])\n"
            "    row = {}\n"
            "    for pat in item['pats']:\n"
            "        try:\n"
            "            files = {}\n"
            "            for q in r.glob(pat, case_sensitive=cs):\n"
            "                if not q.is_file(): continue\n"
            "                rel = q.relative_to(r).as_posix()\n"
            "                if any(s in skip for s in rel.split('/')[:-1]): continue\n"
            "                files[rel] = hashlib.sha256(q.read_bytes()).hexdigest()\n"
            "            row[pat] = {'files': dict(sorted(files.items()))}\n"
            "        except Exception as e:\n"
            "            row[pat] = {'exc': type(e).__name__}\n"
            "    out.append(row)\n"
            "print(json.dumps(out))\n"
        )

        def _norm_map(m: dict[str, str]) -> dict[str, str]:
            return {os.path.normcase(k): v for k, v in m.items()} if os.name == "nt" else m

        # Single per-version in-process Path.glob contract table:
        # Each entry maps (syntax_class, first_matching_py_version, predicate, recorded_313_contract_fn).
        # - trailing_sep: Python 3.11 changed Path.glob to return only directories on trailing sep/altsep
        #   (https://docs.python.org/3.11/library/pathlib.html#pathlib.Path.glob).
        # - explicit_case_sensitive: Python 3.12 added case_sensitive= (POSIX default is already True on 3.10/3.11).
        # - empty_or_dot, in_segment_globstar, trailing_globstar: Python 3.13 standardized ValueError on empty/dot,
        #   in-segment '**' as '*', and file-matching semantics for trailing '**'.
        from pathlib import PurePath
        import re as _re
        native_seps = ("/", "\\") if os.name == "nt" else ("/",)
        CASE_SENSITIVE_MIN_VERSION = (3, 12)

        def _norm_glob_segs(pat: str) -> list[str]:
            raw = pat.replace("\\", "/") if os.name == "nt" else pat
            return [s for s in raw.split("/") if s and s != "."]

        def _run_inproc_glob(r: Path, pat: str) -> dict[str, object]:
            try:
                files = {}
                if sys.version_info >= CASE_SENSITIVE_MIN_VERSION:
                    it_g = r.glob(pat, case_sensitive=(os.name != "nt"))
                else:
                    it_g = r.glob(pat)
                for q in it_g:
                    if not q.is_file():
                        continue
                    rel = q.relative_to(r).as_posix()
                    if any(s in skip for s in rel.split("/")[:-1]):
                        continue
                    files[rel] = hashlib.sha256(q.read_bytes()).hexdigest()
                return {"files": dict(sorted(files.items()))}
            except Exception as exc:
                return {"exc": type(exc).__name__}

        def _recorded_pre313_glob(r: Path, pat: str) -> dict[str, object]:
            if pat.endswith(native_seps):
                return {"files": {}}
            segs: list[str] = []
            for seg in _norm_glob_segs(pat):
                if seg == "**":
                    if not segs or segs[-1] != "**":
                        segs.append("**")
                else:
                    segs.append(_re.sub(r"\*{2,}", "*", seg))
            if not segs or segs[-1] != "**":
                return _run_inproc_glob(r, "/".join(segs))
            prefix_segs = segs[:-1]
            if not prefix_segs:
                dirs = [r]
            else:
                pref = "/".join(prefix_segs)
                it_d = r.glob(pref, case_sensitive=(os.name != "nt")) if sys.version_info >= CASE_SENSITIVE_MIN_VERSION else r.glob(pref)
                dirs = [d for d in it_d if d.is_dir()]
            files: dict[str, str] = {}
            for d in dirs:
                for dp, dnames, fnames_d in os.walk(d):
                    dnames[:] = [dn for dn in dnames if dn not in skip]
                    for fn in fnames_d:
                        fp = Path(dp) / fn
                        rel = fp.relative_to(r).as_posix()
                        if any(s in skip for s in rel.split("/")[:-1]):
                            continue
                        files[rel] = hashlib.sha256(fp.read_bytes()).hexdigest()
            return {"files": dict(sorted(files.items()))}

        inproc_version_table = (
            (
                "empty_or_dot",
                (3, 13),
                lambda pat: (not PurePath(pat).anchor and not PurePath(pat).parts),
                lambda _r, _pat: {"exc": "ValueError"},
            ),
            (
                "trailing_sep",
                (3, 11),
                lambda pat: (not PurePath(pat).anchor and bool(PurePath(pat).parts) and pat.endswith(native_seps)),
                lambda _r, _pat: {"files": {}},
            ),
            (
                "in_segment_globstar",
                (3, 13),
                lambda pat: (
                    not PurePath(pat).anchor
                    and bool(PurePath(pat).parts)
                    and any("**" in s and s != "**" for s in _norm_glob_segs(pat))
                ),
                _recorded_pre313_glob,
            ),
            (
                "trailing_globstar",
                (3, 13),
                lambda pat: (
                    not PurePath(pat).anchor
                    and bool(PurePath(pat).parts)
                    and not pat.endswith(native_seps)
                    and bool(_norm_glob_segs(pat))
                    and _norm_glob_segs(pat)[-1] == "**"
                ),
                _recorded_pre313_glob,
            ),
            (
                "explicit_case_sensitive",
                CASE_SENSITIVE_MIN_VERSION,
                lambda _pat: False,
                _run_inproc_glob,
            ),
        )

        def _inproc_contract_oracle(r: Path, pat: str) -> dict[str, object]:
            for _cls, min_ver, pred, recorded_fn in inproc_version_table:
                if sys.version_info < min_ver and pred(pat):
                    return recorded_fn(r, pat)
            return _run_inproc_glob(r, pat)
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "outside.md").write_bytes(b"# Outside secret\n")
            cases_spec: list[dict[str, object]] = []
            roots: list[Path] = []
            for trial in range(4):
                r = base / f"t{trial}"
                roots.append(r)
                (r / "docs" / "sub" / "deep").mkdir(parents=True)
                (r / "docs" / "b.md").mkdir()
                (r / "docs" / "node_modules").mkdir()
                (r / ".hid").mkdir()
                (r / "plain").write_bytes(f"# plain {trial}\n".encode())
                (r / "a.md").write_bytes(f"# root a {trial}\n".encode())
                (r / ".x.md").write_bytes(f"# dot {trial}\n".encode())
                (r / ".hid" / "h.md").write_bytes(f"# hid {trial}\n".encode())
                (r / "docs" / "b.md" / "inb.md").write_bytes(f"# inb {trial}\n".encode())
                (r / "docs" / "node_modules" / "skip.md").write_bytes(b"# skip\n")
                (r / "docs" / "sub" / "e.md").write_bytes(f"# sub e {trial}\n".encode())
                (r / "docs" / "sub" / "deep" / "a.md").write_bytes(f"# deep a {trial}\n".encode())
                fnames = ["a.md", "c.md", "A.MD", "aXa.md", "aXbYc.md", "].md", "[a", "[!a", "[a-z", "[", "[]", "[!]", "[.md", "-.md", "É.md", "foo+bar.md", ".x.md"]
                for idx, n in enumerate(fnames if trial == 0 else rng.sample(fnames, k=10)):
                    p = r / "docs" / n
                    if not p.exists():
                        try:
                            p.write_bytes(f"# {n} {trial} {idx}\n".encode())
                        except OSError:
                            pass
                # Populate physical-name corpus files at root and docs/ (skipping names the host OS forbids)
                for parent_d in (r, r / "docs"):
                    for idx, n in enumerate(phys_files + [f"{c}.md" for c in phys_chars]):
                        p = parent_d / n
                        if not p.exists():
                            try:
                                p.write_bytes(f"# phys {n!r} {trial} {idx}\n".encode())
                            except OSError:
                                pass
                if os.name != "nt":
                    (r / "docs" / "a").mkdir(exist_ok=True)
                    (r / "docs" / "a" / "b.md").write_bytes(f"# nested alias {trial}\n".encode())
                    (r / "docs" / r"a\b.md").write_bytes(f"# literal backslash {trial}\n".encode())
                    (r / "docs" / "a\\").write_bytes(f"# trail bs {trial}\n".encode())
                    (r / "docs" / r"\.md").write_bytes(f"# bs md {trial}\n".encode())
                    (r / "\\").write_bytes(b"# root bs\n")
                    (r / "docs\\").write_bytes(b"# root docs bs\n")
                    (r / "C:a.md").write_bytes(b"# posix colon\n")
                pats = list(dict.fromkeys(fixed_pats + _gen_pats(35)))
                cases_spec.append({"root": str(r), "pats": pats})

            # Deliberate deviation from Path.glob: any pattern containing a '..' segment raises ValueError
            for pat in ("..", "../", "docs/..", "docs/../a.md", "docs/sub/../a.md", "**/..", "docs/**/../a.md", "../outside.md", "docs/../../outside.md", "**/../outside.md", "docs/../", "docs/a.md/.."):
                with self.assertRaises(ValueError, msg=f"expected ValueError for '..' pattern {pat!r}"):
                    dj.scan_docs(roots[0], globs=[pat])
                with self.assertRaises(ValueError, msg=f"expected ValueError for '..' pattern {pat!r}"):
                    dj.doc_units(roots[0], globs=[pat], include_text=False)
            # Non-'..' dot-containing segments remain valid patterns (must not raise ValueError)
            for pat in ("docs/.../a.md", "docs/..md"):
                self.assertEqual(dj.scan_docs(roots[0], globs=[pat]), [])
            # Evaluate fork once for all (trial, pat)
            got_all: list[dict[str, dict[str, object]]] = []
            total_cases = 0
            for item in cases_spec:
                r = Path(str(item["root"]))
                row: dict[str, dict[str, object]] = {}
                for pat in item["pats"]:  # type: ignore[union-attr]
                    total_cases += 1
                    try:
                        sc = dj.scan_docs(r, globs=[pat])
                        du = dj.doc_units(r, globs=[pat], include_text=True)
                        self.assertEqual(sc, sorted(du), f"scan!=units for {pat!r}")
                        row[pat] = {"files": {k: u["sha256"] for k, u in sorted(du.items())}}
                    except Exception as exc:
                        row[pat] = {"exc": type(exc).__name__}
                got_all.append(row)

            # Oracle 1: real Python 3.13+ and 3.14+ subprocesses when present (no hardcoded personal paths)
            import shutil
            home = Path.home()
            candidates: list[tuple[str, Path]] = []
            for idx_e, raw_e in enumerate(filter(None, os.environ.get("DIATAXIS_GLOB_ORACLES", "").split(os.pathsep))):
                candidates.append((f"env{idx_e}", Path(raw_e)))
            if os.name == "nt":
                candidates.extend([
                    ("py313", home / "AppData/Roaming/uv/python/cpython-3.13-windows-x86_64-none/python.exe"),
                    ("py314", home / "AppData/Local/Programs/Python/Python314/python.exe"),
                ])
            for ver in ("3.13", "3.14"):
                found_py = shutil.which(f"python{ver}")
                if found_py:
                    candidates.append((f"which{ver}", Path(found_py)))
            seen_exes: set[str] = set()
            ext_oracles: list[tuple[str, Path]] = []
            for label, exe in candidates:
                if exe.is_file():
                    key_e = os.path.normcase(str(exe.resolve()))
                    if key_e not in seen_exes:
                        seen_exes.add(key_e)
                        ext_oracles.append((label, exe))
            payload = json.dumps({"skip": sorted(skip), "cases": cases_spec})
            mismatches: list[str] = []
            ext_checked = 0
            for label, exe in ext_oracles:
                ext_checked += 1
                proc = subprocess.run([str(exe), "-B", "-c", oracle_code], input=payload, capture_output=True, text=True, encoding="utf-8", check=True)
                want_all = json.loads(proc.stdout)
                for t_idx, (got_row, want_row) in enumerate(zip(got_all, want_all)):
                    for pat, got_v in got_row.items():
                        want_v = want_row[pat]
                        if "exc" in want_v or "exc" in got_v:
                            if got_v != want_v:
                                mismatches.append(f"{label} t={t_idx} {pat!r}: got={got_v} want={want_v}")
                        elif _norm_map(got_v["files"]) != _norm_map(want_v["files"]):  # type: ignore[arg-type]
                            mismatches.append(f"{label} t={t_idx} {pat!r}: got={got_v['files']} want={want_v['files']}")

            # Oracle 2: in-process Path.glob governed by inproc_version_table (every row checked; 0 rows skipped)
            inproc_checked = 0
            for t_idx, item in enumerate(cases_spec):
                r = Path(str(item["root"]))
                for pat in item["pats"]:  # type: ignore[union-attr]
                    inproc_checked += 1
                    got_v = got_all[t_idx][pat]
                    want_v = _inproc_contract_oracle(r, pat)
                    if "exc" in want_v or "exc" in got_v:
                        if got_v != want_v:
                            mismatches.append(f"inproc t={t_idx} {pat!r}: got={got_v} want={want_v}")
                    elif _norm_map(got_v["files"]) != _norm_map(want_v["files"]):  # type: ignore[arg-type]
                        mismatches.append(f"inproc t={t_idx} {pat!r}: got={got_v['files']} want={want_v['files']}")
                # Explicit recorded 3.13 contract invariants across all interpreter versions
                self.assertEqual(got_all[t_idx]["plain/**"], {"files": {}})
                self.assertEqual(got_all[t_idx]["docs/a**a.md"], got_all[t_idx]["docs/a*a.md"] if "docs/a*a.md" in got_all[t_idx] else {"files": {k: u["sha256"] for k, u in sorted(dj.doc_units(r, globs=["docs/a*a.md"]).items())}})
                for bad_empty in ("", ".", "./", "./.", "././", ".//"):
                    self.assertEqual(got_all[t_idx][bad_empty], {"exc": "ValueError"}, f"empty/dot {bad_empty!r}")
                for dir_only in ("docs/", "docs/a.md/", "docs/*.md/", "docs/[ab].md/", "docs/**/", "**/"):
                    self.assertEqual(got_all[t_idx][dir_only], {"files": {}}, f"dir-only {dir_only!r}")

            if ext_oracles:
                self.assertEqual(ext_checked, len(ext_oracles))
            self.assertEqual(inproc_checked, total_cases)
            self.assertGreaterEqual(total_cases, 400)
            self.assertEqual(mismatches, [], "\n".join(mismatches[:10]))


if __name__ == "__main__":
    unittest.main()
