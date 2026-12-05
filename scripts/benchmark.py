"""Reproducible benchmark: python scripts/benchmark.py --n 100000

Generates N synthetic calls (seeded), audits them with 1 worker and with all
cores, and reports throughput, latency percentiles, peak memory and a per-stage
time breakdown. Writes reports/benchmark.json.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voiceguard.batch import run_batch  # noqa: E402
from voiceguard.models import Conversation  # noqa: E402
from voiceguard.normalize import PreparedConversation  # noqa: E402
from voiceguard.policy import default_policy  # noqa: E402
from voiceguard.rules import RULES  # noqa: E402
from voiceguard.synth import generate  # noqa: E402


def peak_rss_mb() -> dict:
    try:
        import resource  # Linux/macOS only
    except ImportError:
        return {"note": "peak memory not measured on Windows; run the benchmark in Docker"}
    # Linux reports ru_maxrss in KiB
    return {"parent_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
            "largest_worker_mb": round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024, 1)}


def stage_breakdown(path: Path, n: int = 5000) -> dict:
    policy = default_policy()
    with path.open(encoding="utf-8") as f:
        lines = [line for _, line in zip(range(n), f)]
    t = {"json_parse+validate": 0.0, "normalize": 0.0}
    t.update({r: 0.0 for r in RULES})
    scored = 0
    for line in lines:
        t0 = time.perf_counter()
        try:
            conv = Conversation.model_validate_json(line)
        except ValueError:
            continue  # malformed record; not part of the per-stage timing
        scored += 1
        t1 = time.perf_counter()
        prep = PreparedConversation(conv)
        t2 = time.perf_counter()
        t["json_parse+validate"] += t1 - t0
        t["normalize"] += t2 - t1
        for rid, fn in RULES.items():
            a = time.perf_counter()
            fn(prep, policy)
            t[rid] += time.perf_counter() - a
    total = sum(t.values())
    return {k: {"ms_per_call": round(1000 * v / scored, 4), "share": round(v / total, 3)}
            for k, v in sorted(t.items(), key=lambda kv: -kv[1])}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100_000)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--out", default=str(ROOT / "reports" / "benchmark.json"))
    a = ap.parse_args()

    cores = os.cpu_count() or 1
    with tempfile.TemporaryDirectory() as d:
        inp = Path(d) / "bench.jsonl"
        t0 = time.perf_counter()
        generate(a.n, a.seed, inp, malformed_rate=0.005)
        gen_s = time.perf_counter() - t0
        size_mb = inp.stat().st_size / 1e6
        turns = []
        with inp.open(encoding="utf-8") as f:
            for _, line in zip(range(1000), f):
                try:
                    turns.append(len(json.loads(line)["turns"]))
                except (ValueError, KeyError, TypeError):
                    pass  # malformed record
        avg_turns = sum(turns) / len(turns)

        runs = {}
        for w in sorted({1, cores}):
            tput, p95 = [], []
            for _ in range(a.repeats):
                s = run_batch(inp, Path(d) / f"out_{w}.jsonl", workers=w)
                tput.append(s["throughput_per_second"])
                p95.append(s["latency_ms"]["p95"])
            runs[f"workers={w}"] = {
                "repeats": a.repeats,
                "throughput_mean": round(statistics.mean(tput), 1),
                "throughput_stdev": round(statistics.stdev(tput), 1) if len(tput) > 1 else 0.0,
                "throughput_min": min(tput), "throughput_max": max(tput),
                "elapsed_seconds_last": s["elapsed_seconds"],
                "p95_ms_mean": round(statistics.mean(p95), 3),
                "latency_ms_last_run": s["latency_ms"],
                "processing_errors": s["processing_errors"],
            }
        memory = peak_rss_mb()  # measured before the breakdown step below
        stages = stage_breakdown(inp)

    best = max(r["throughput_mean"] for r in runs.values())
    result = {
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "cpu_count": cores, "processor": platform.processor() or "unknown"},
        "workload": {"calls": a.n, "seed": a.seed, "avg_turns_per_call": round(avg_turns, 1),
                     "input_mb": round(size_mb, 1), "malformed_rate": 0.005,
                     "generation_seconds": round(gen_s, 1), "data": "SYNTHETIC"},
        "runs": runs,
        "peak_memory": memory,
        "stage_breakdown_single_core": stages,
        "capacity": {
            "required_avg_calls_per_s_for_100k_day": round(100_000 / 86_400, 2),
            "required_peak_calls_per_s_assumed": round(100_000 / (12 * 3600) * 3, 2),
            "measured_best_mean_calls_per_s": best,
            "headroom_vs_assumed_peak": round(best / (100_000 / (12 * 3600) * 3), 1),
            "time_to_audit_one_day_of_100k_s": round(100_000 / best, 1),
        },
    }
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()