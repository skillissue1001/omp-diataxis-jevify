#!/usr/bin/env python3
"""Reproducible 7-round interleaved benchmark for omp-diataxis-jevify (zero external deps).

Measures cold & warm `doc_units` (document & section granularity) on the 28-document
`evals/fixture.py` corpus, and verifies immediate 1-byte mutation cache invalidation.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "omp-diataxis-jevify"
for p in (str(REPO_ROOT), str(SKILL_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import diataxis_jevify as dj  # noqa: E402
from evals import fixture  # noqa: E402


def _interleaved(fns: dict[str, Callable[[], int]], rounds: int = 7) -> dict[str, dict[str, Any]]:
    times: dict[str, list[float]] = {k: [] for k in fns}
    counts: dict[str, set[int]] = {k: set() for k in fns}
    keys = list(fns)
    for r in range(rounds):
        order = keys if r % 2 == 0 else list(reversed(keys))
        for k in order:
            t0 = time.perf_counter()
            n = fns[k]()
            times[k].append((time.perf_counter() - t0) * 1000.0)
            counts[k].add(n)
    return {
        k: {
            "median_ms": round(statistics.median(times[k]), 3),
            "min_ms": round(min(times[k]), 3),
            "max_ms": round(max(times[k]), 3),
            "runs": rounds,
            "unit_counts": sorted(counts[k]),
        }
        for k in keys
    }


def run_benchmark(rounds: int = 7) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as td:
        froot = Path(td) / "fixture"
        fixture.build(froot)
        old_ns = time.time_ns() - 1_000_000_000
        for p in froot.rglob("*.md"):
            os.utime(p, ns=(old_ns, old_ns))
        cdir = Path(td) / "cache"
        cdir.mkdir()

        c_doc = dj.DocCache(cdir / "doc.json")
        dj.doc_units(froot, granularity="document", cache=c_doc, include_text=False)
        c_doc.save()

        c_sec = dj.DocCache(cdir / "sec.json")
        dj.doc_units(froot, granularity="section", cache=c_sec, include_text=False)
        c_sec.save()

        results = _interleaved({
            "cold_doc_notext": lambda: len(dj.doc_units(froot, granularity="document", include_text=False)),
            "warm_doc_notext_mem": lambda: len(dj.doc_units(froot, granularity="document", cache=c_doc, include_text=False)),
            "warm_doc_notext_disk": lambda: len(dj.doc_units(froot, granularity="document", cache=dj.DocCache(cdir / "doc.json"), include_text=False)),
            "cold_sec_notext": lambda: len(dj.doc_units(froot, granularity="section", include_text=False)),
            "warm_sec_notext_mem": lambda: len(dj.doc_units(froot, granularity="section", cache=c_sec, include_text=False)),
            "cold_doc_text": lambda: len(dj.doc_units(froot, granularity="document", include_text=True)),
            "warm_doc_text_mem": lambda: len(dj.doc_units(froot, granularity="document", cache=c_doc, include_text=True)),
            "cold_sec_text": lambda: len(dj.doc_units(froot, granularity="section", include_text=True)),
            "warm_sec_text_mem": lambda: len(dj.doc_units(froot, granularity="section", cache=c_sec, include_text=True)),
        }, rounds=rounds)

        target = froot / "docs" / "reference" / "cli-flags.md"
        raw_before = target.read_bytes()
        st_before = target.stat()
        before_u = dj.doc_units(froot, granularity="document", cache=c_doc, include_text=True)["docs/reference/cli-flags.md"]
        misses_before = c_doc.misses
        flipped = raw_before[:-2] + (b"X\n" if raw_before[-2:] != b"X\n" else b"Y\n")
        assert len(flipped) == len(raw_before)
        target.write_bytes(flipped)
        os.utime(target, ns=(st_before.st_atime_ns, st_before.st_mtime_ns))
        after_u = dj.doc_units(froot, granularity="document", cache=c_doc, include_text=True)["docs/reference/cli-flags.md"]
        mutation_check = {
            "same_size": len(flipped) == len(raw_before),
            "sha_changed": before_u["sha256"] != after_u["sha256"],
            "sha_matches_live": after_u["sha256"] == dj.hashlib.sha256(flipped).hexdigest(),
            "cache_miss_recorded": c_doc.misses == misses_before + 1,
        }
        assert all(mutation_check.values()), mutation_check

    return {
        "rounds": rounds,
        "corpus": "evals/fixture.py (28 docs)",
        "workloads": results,
        "speedup_doc_notext": round(results["cold_doc_notext"]["median_ms"] / max(0.001, results["warm_doc_notext_mem"]["median_ms"]), 1),
        "speedup_sec_notext": round(results["cold_sec_notext"]["median_ms"] / max(0.001, results["warm_sec_notext_mem"]["median_ms"]), 1),
        "speedup_doc_text": round(results["cold_doc_text"]["median_ms"] / max(0.001, results["warm_doc_text_mem"]["median_ms"]), 1),
        "speedup_sec_text": round(results["cold_sec_text"]["median_ms"] / max(0.001, results["warm_sec_text_mem"]["median_ms"]), 1),
        "work_verification_same_size_1byte_mutation": mutation_check,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rounds", type=int, default=7)
    a = ap.parse_args()
    print(json.dumps(run_benchmark(rounds=a.rounds), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
