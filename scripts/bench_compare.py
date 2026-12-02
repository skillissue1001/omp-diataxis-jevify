#!/usr/bin/env python3
"""Reproducible 7-round interleaved benchmark for omp-diataxis-jevify (zero external deps).

Measures cold & warm `doc_units` (document & section granularity) on the 28-document
`evals/fixture.py` corpus, and verifies immediate 1-byte mutation cache invalidation.
"""

from __future__ import annotations

import argparse
import json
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
        cdir = Path(td) / "cache"
        cdir.mkdir()

        c_doc = dj.DocCache(cdir / "doc.json")
        dj.doc_units(froot, granularity="document", cache=c_doc, include_text=False)
        c_doc.save()

        c_sec = dj.DocCache(cdir / "sec.json")
        dj.doc_units(froot, granularity="section", cache=c_sec, include_text=False)
        c_sec.save()

        results = _interleaved({
            "cold_doc_text": lambda: len(dj.doc_units(froot, granularity="document", include_text=True)),
            "cold_sec_text": lambda: len(dj.doc_units(froot, granularity="section", include_text=True)),
            "warm_doc_mem": lambda: len(dj.doc_units(froot, granularity="document", cache=c_doc, include_text=False)),
            "warm_sec_mem": lambda: len(dj.doc_units(froot, granularity="section", cache=c_sec, include_text=False)),
            "warm_doc_disk": lambda: len(dj.doc_units(froot, granularity="document", cache=dj.DocCache(cdir / "doc.json"), include_text=False)),
        }, rounds=rounds)

        target = froot / "docs" / "reference" / "cli-flags.md"
        before_u = dj.doc_units(froot, granularity="document", cache=c_doc, include_text=False)["docs/reference/cli-flags.md"]
        misses_before = c_doc.misses
        target.write_text(target.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        after_u = dj.doc_units(froot, granularity="document", cache=c_doc, include_text=False)["docs/reference/cli-flags.md"]
        mutation_check = {
            "sha_changed": before_u["sha256"] != after_u["sha256"],
            "cache_miss_recorded": c_doc.misses == misses_before + 1,
        }
        assert mutation_check["sha_changed"] and mutation_check["cache_miss_recorded"]

    return {
        "rounds": rounds,
        "corpus": "evals/fixture.py (28 docs)",
        "workloads": results,
        "speedup_warm_doc_vs_cold_doc": round(results["cold_doc_text"]["median_ms"] / max(0.001, results["warm_doc_mem"]["median_ms"]), 1),
        "speedup_warm_sec_vs_cold_sec": round(results["cold_sec_text"]["median_ms"] / max(0.001, results["warm_sec_mem"]["median_ms"]), 1),
        "work_verification_1byte_mutation": mutation_check,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rounds", type=int, default=7)
    a = ap.parse_args()
    print(json.dumps(run_benchmark(rounds=a.rounds), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
