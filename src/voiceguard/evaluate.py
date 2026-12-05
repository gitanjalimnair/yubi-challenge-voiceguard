"""Per-rule precision / recall / F1 against labeled data.

A "positive" is (conversation, rule) pair. Only conversations that were audited
successfully are scored; error records are counted separately.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from .rules import RULES


def wilson_interval(k: int, n: int, z: float = 1.96) -> list[float] | None:
    """95% confidence interval for a proportion k/n (Wilson score interval).

    Better than p +/- 1.96*sqrt(p(1-p)/n) for small n or p near 0 or 1:
    with 17/25 the simple formula gives a misleadingly narrow range.
    """
    if n == 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(max(0.0, centre - half), 3), round(min(1.0, centre + half), 3)]


def load_labels(path: str | Path) -> dict[str, set[str]]:
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                out[r["conversation_id"]] = set(r["labels"])
    return out


def score(results_path: str | Path, labels_path: str | Path) -> dict:
    labels = load_labels(labels_path)
    preds: dict[str, set[str]] = {}
    with open(results_path, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["status"] == "ok" and r["conversation_id"] in labels:
                preds[r["conversation_id"]] = {v["rule_id"] for v in r["violations"]}

    per_rule = {}
    mistakes = []
    for rule in RULES:
        tp = fp = fn = 0
        for cid, truth in labels.items():
            if cid not in preds:
                continue
            p, t = rule in preds[cid], rule in truth
            tp += p and t
            fp += p and not t
            fn += t and not p
            if p != t:
                mistakes.append({"conversation_id": cid, "rule": rule,
                                 "type": "false_positive" if p else "false_negative"})
        prec = tp / (tp + fp) if tp + fp else None
        rec = tp / (tp + fn) if tp + fn else None
        if prec is None or rec is None:
            f1 = None
        else:
            f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per_rule[rule] = {"support": tp + fn, "tp": tp, "fp": fp, "fn": fn,
                          "precision": None if prec is None else round(prec, 3),
                          "recall": None if rec is None else round(rec, 3),
                          "f1": None if f1 is None else round(f1, 3),
                          "precision_95ci": wilson_interval(tp, tp + fp),
                          "recall_95ci": wilson_interval(tp, tp + fn)}

    # Call-level: did we flag (REVIEW/FAIL) every call that has any violation?
    flagged_tp = flagged_fp = flagged_fn = 0
    for cid, truth in labels.items():
        if cid not in preds:
            continue
        p, t = bool(preds[cid]), bool(truth)
        flagged_tp += p and t
        flagged_fp += p and not t
        flagged_fn += t and not p
    return {
        "conversations_scored": len(preds),
        "conversations_unscored": len(labels) - len(preds),
        "call_level": {"tp": flagged_tp, "fp": flagged_fp, "fn": flagged_fn,
                       "recall": round(flagged_tp / (flagged_tp + flagged_fn), 3) if flagged_tp + flagged_fn else None,
                       "precision": round(flagged_tp / (flagged_tp + flagged_fp), 3) if flagged_tp + flagged_fp else None,
                       "recall_95ci": wilson_interval(flagged_tp, flagged_tp + flagged_fn),
                       "precision_95ci": wilson_interval(flagged_tp, flagged_tp + flagged_fp)},
        "per_rule": per_rule,
        "mistakes": mistakes,
    }
