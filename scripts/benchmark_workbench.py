"""Reproducible baseline-vs-optimized benchmark command for Inorah Workbench.

Run:
    .venv/bin/python scripts/benchmark_workbench.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.workbench.profiler import run_controlled_benchmark


def main() -> int:
    baseline = run_controlled_benchmark(
        mode="baseline", iterations=20, concurrency=4, warmup=3, seed=42
    )
    optimized = run_controlled_benchmark(
        mode="optimized", iterations=20, concurrency=4, warmup=3, seed=42
    )

    bm = baseline["metrics"]
    om = optimized["metrics"]
    p95_reduction_pct = round(((bm["p95_latency_ms"] - om["p95_latency_ms"]) / bm["p95_latency_ms"]) * 100.0, 2)
    p50_reduction_pct = round(((bm["p50_latency_ms"] - om["p50_latency_ms"]) / bm["p50_latency_ms"]) * 100.0, 2)
    tok_reduction_pct = round(((bm["tokens_per_run"] - om["tokens_per_run"]) / bm["tokens_per_run"]) * 100.0, 2)
    mem_reduction_pct = round(
        ((bm["peak_host_memory_kb"] - om["peak_host_memory_kb"]) / max(0.01, bm["peak_host_memory_kb"])) * 100.0, 2
    )

    summary = {
        "hardware": baseline["hardware"],
        "conditions": {
            "workload": baseline["workload"]["name"],
            "seed": 42,
            "iterations": 20,
            "warmup": 3,
            "concurrency": 4,
            "target_id": "target-offline-fixture",
        },
        "baseline": bm,
        "optimized": om,
        "deltas": {
            "p95_latency_reduction_pct": p95_reduction_pct,
            "p50_latency_reduction_pct": p50_reduction_pct,
            "tokens_per_run_reduction_pct": tok_reduction_pct,
            "peak_memory_reduction_pct": mem_reduction_pct,
            "meets_20pct_target": p95_reduction_pct >= 20.0,
        },
    }
    print(json.dumps(summary, indent=2))
    return 0 if p95_reduction_pct >= 20.0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
