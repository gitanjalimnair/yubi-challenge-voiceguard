"""Command-line entry point.

  python -m voiceguard.cli demo                      # end-to-end on sample data
  python -m voiceguard.cli audit IN.jsonl OUT.jsonl  # audit any JSONL file
  python -m voiceguard.cli generate N OUT.jsonl --labels L.jsonl --seed 7
  python -m voiceguard.cli evaluate RESULTS.jsonl LABELS.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .batch import run_batch, write_summary
from .evaluate import score
from .report import write_markdown_report
from .synth import generate


def _print(obj) -> None:
    print(json.dumps(obj, indent=2))


def cmd_audit(a) -> int:
    summary = run_batch(a.input, a.output, workers=a.workers, policy_path=a.policy)
    write_summary(summary, Path(a.output).with_suffix(".summary.json"))
    _print(summary)
    return 0


def cmd_generate(a) -> int:
    generate(a.n, a.seed, a.output, a.labels, malformed_rate=a.malformed_rate)
    print(f"wrote {a.n} records to {a.output}")
    return 0


def cmd_evaluate(a) -> int:
    s = score(a.results, a.labels)
    if not a.show_mistakes:
        s.pop("mistakes")
    _print(s)
    return 0


def cmd_demo(a) -> int:
    data, out = Path(a.data_dir), Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    print("== 1/3 handwritten evaluation set (independent of the generator) ==")
    hw = run_batch(data / "handwritten_eval.jsonl", out / "handwritten_results.jsonl", workers=1)
    hw_score = score(out / "handwritten_results.jsonl", data / "handwritten_labels.jsonl")

    print("== 2/3 synthetic sample (2,000 calls incl. malformed records) ==")
    generate(2000, 42, out / "synthetic_input.jsonl", out / "synthetic_labels.jsonl", malformed_rate=0.01)
    syn = run_batch(out / "synthetic_input.jsonl", out / "synthetic_results.jsonl")
    syn_score = score(out / "synthetic_results.jsonl", out / "synthetic_labels.jsonl")

    print("== 3/3 writing reports ==")
    for name, obj in [("handwritten_summary.json", hw), ("handwritten_eval.json", hw_score),
                      ("synthetic_summary.json", syn), ("synthetic_eval.json", syn_score)]:
        write_summary(obj, out / name)
    write_markdown_report(out / "AUDIT_REPORT.md", [("Handwritten set", hw, hw_score),
                                                     ("Synthetic set", syn, syn_score)])
    print((out / "AUDIT_REPORT.md").read_text(encoding="utf-8"))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="voiceguard", description="AI voice-agent safety auditor")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("audit", help="audit a JSONL file of transcripts")
    s.add_argument("input")
    s.add_argument("output")
    s.add_argument("--workers", type=int, default=None)
    s.add_argument("--policy", default=None, help="path to an alternative policy.json")
    s.set_defaults(fn=cmd_audit)

    s = sub.add_parser("generate", help="generate synthetic labeled transcripts")
    s.add_argument("n", type=int)
    s.add_argument("output")
    s.add_argument("--labels", default=None)
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--malformed-rate", type=float, default=0.0)
    s.set_defaults(fn=cmd_generate)

    s = sub.add_parser("evaluate", help="precision/recall against labels")
    s.add_argument("results")
    s.add_argument("labels")
    s.add_argument("--show-mistakes", action="store_true")
    s.set_defaults(fn=cmd_evaluate)

    s = sub.add_parser("demo", help="end-to-end run on sample data")
    s.add_argument("--data-dir", default="data")
    s.add_argument("--out-dir", default="reports")
    s.set_defaults(fn=cmd_demo)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())