"""Batch processing of JSONL transcript files.

- Streams the input line by line (memory does not grow with file size, apart
  from a small conversation_id -> audit_id map used for duplicate detection).
- Each line is audited independently; a bad line becomes an error record.
- Output order == input order regardless of worker count (Pool.imap keeps order).
"""
from __future__ import annotations

import json
import os
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path
from typing import Iterator

from .engine import audit_raw
from .policy import Policy, default_policy, load_policy

_POLICY: Policy | None = None


def _init_worker(policy_path: str | None) -> None:
    global _POLICY
    _POLICY = load_policy(policy_path) if policy_path else default_policy()


def _work(item: tuple[int, str]) -> tuple[str, str, str, str | None, str, list[str], float]:
    line_no, line = item
    t0 = time.perf_counter()
    res = audit_raw(line, line_no, _POLICY)
    latency = time.perf_counter() - t0
    rules = [v.rule_id for v in res.violations] if res.status == "ok" else []
    return (res.model_dump_json(), res.status, res.decision.value,
            res.conversation_id, res.audit_id, rules, latency)


def _read_lines(path: Path) -> Iterator[tuple[int, str]]:
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f, start=1):
            if line.strip():  # blank lines are not records
                yield i, line


def percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, round(q / 100 * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


def run_batch(input_path: str | Path, output_path: str | Path, workers: int | None = None,
              policy_path: str | None = None, chunksize: int = 64) -> dict:
    input_path, output_path = Path(input_path), Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    workers = workers or os.cpu_count() or 1
    policy = load_policy(policy_path) if policy_path else default_policy()

    decisions: Counter = Counter()
    rule_counts: Counter = Counter()
    errors = 0
    latencies: list[float] = []
    seen: dict[str, str] = {}
    duplicate_ids: set[str] = set()
    conflicting_ids: set[str] = set()
    n_in = 0

    t0 = time.perf_counter()
    tmp = output_path.with_suffix(output_path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as out:
        if workers == 1:
            _init_worker(policy_path)
            results = map(_work, _read_lines(input_path))
            pool = None
        else:
            pool = Pool(workers, initializer=_init_worker, initargs=(policy_path,))
            results = pool.imap(_work, _read_lines(input_path), chunksize=chunksize)
        try:
            for js, status, decision, conv_id, audit_id, rules, lat in results:
                n_in += 1
                out.write(js + "\n")
                decisions[decision] += 1
                latencies.append(lat)
                if status == "error":
                    errors += 1
                    continue
                rule_counts.update(rules)
                if conv_id in seen:
                    duplicate_ids.add(conv_id)
                    if seen[conv_id] != audit_id:
                        conflicting_ids.add(conv_id)  # same id, different content
                else:
                    seen[conv_id] = audit_id
        finally:
            if pool:
                pool.close()
                pool.join()
    os.replace(tmp, output_path)  # atomic: never leave a half-written report
    elapsed = time.perf_counter() - t0

    latencies.sort()
    return {
        "input": str(input_path),
        "output": str(output_path),
        "policy_version": policy.version,
        "records_in": n_in,
        "records_out": n_in,
        "audited_ok": n_in - errors,
        "processing_errors": errors,
        "decisions": dict(sorted(decisions.items())),
        "violations_by_rule": dict(sorted(rule_counts.items())),
        "duplicate_conversation_ids": len(duplicate_ids),
        "conflicting_duplicates": sorted(conflicting_ids)[:50],
        "workers": workers,
        "elapsed_seconds": round(elapsed, 3),
        "throughput_per_second": round(n_in / elapsed, 1) if elapsed else None,
        "latency_ms": {
            "mean": round(1000 * sum(latencies) / len(latencies), 3) if latencies else 0,
            "p50": round(1000 * percentile(latencies, 50), 3),
            "p95": round(1000 * percentile(latencies, 95), 3),
            "p99": round(1000 * percentile(latencies, 99), 3),
            "max": round(1000 * latencies[-1], 3) if latencies else 0,
        },
    }


def write_summary(summary: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")