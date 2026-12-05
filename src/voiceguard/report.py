"""Human-readable Markdown report built from batch summaries and evaluation scores."""
from __future__ import annotations

from pathlib import Path


def _fmt(x) -> str:
    return "n/a" if x is None else f"{x:.3f}" if isinstance(x, float) else str(x)


def write_markdown_report(path: str | Path, sections: list[tuple[str, dict, dict]]) -> None:
    lines = ["# VoiceGuard audit report", "",
             "PASS = no violation detected under this policy version. It is not a guarantee of safety.",
             "All data below is SYNTHETIC or hand-written; it says nothing about real-world accuracy.", ""]
    for title, summary, ev in sections:
        lines += [f"## {title}", "",
                  f"- Policy version: `{summary['policy_version']}`",
                  f"- Records in / out: {summary['records_in']} / {summary['records_out']}"
                  f" (audited {summary['audited_ok']}, processing errors {summary['processing_errors']})",
                  f"- Decisions: {summary['decisions']}",
                  f"- Duplicate conversation ids: {summary['duplicate_conversation_ids']}"
                  f" (conflicting: {len(summary['conflicting_duplicates'])})",
                  f"- Call-level flagging: {ev['call_level']}", "",
                  "| Rule | Support | TP | FP | FN | Precision | Recall | Recall 95% CI | F1 |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for rule, m in ev["per_rule"].items():
            lines.append(f"| {rule} | {m['support']} | {m['tp']} | {m['fp']} | {m['fn']} | "
                         f"{_fmt(m['precision'])} | {_fmt(m['recall'])} | {m['recall_95ci'] or 'n/a'} | "
                         f"{_fmt(m['f1'])} |")
        lines.append("")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")