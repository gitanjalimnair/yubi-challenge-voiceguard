"""Loads policy.json and pre-compiles every regex once (not once per call)."""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from .models import Decision, Severity

DEFAULT_POLICY_PATH = Path(__file__).with_name("policy.json")


class Policy:
    def __init__(self, raw: dict, source_bytes: bytes):
        self.raw = raw
        # The content hash is part of the version, so changing ANY pattern changes
        # every audit_id. Old and new results can never be confused.
        self.content_hash = hashlib.sha256(source_bytes).hexdigest()[:12]
        self.version = f"{raw['version']}+{self.content_hash}"
        self.rules = raw["rules"]
        self.severity_to_decision = {
            Severity(k): Decision(v) for k, v in raw["severity_to_decision"].items()
        }
        self._check_monotone()

        self.negation_window = int(raw["negation_window_tokens"])
        self.negation_words = set(raw["negation_words"])
        self.negation_exceptions = list(raw["negation_exceptions"])
        self.conditional_words = set(raw["conditional_words"])

        self.compiled: dict[str, list[re.Pattern]] = {}
        for rule_id, cfg in self.rules.items():
            if "patterns" in cfg:
                self.compiled[rule_id] = [re.compile(p) for p in cfg["patterns"]]

        d = self.rules["DISCLOSURE_BEFORE_VERIFICATION"]
        self.verification_res = [re.compile(p) for p in d["verification_request_patterns"]]
        self.account_detail_res = [re.compile(p) for p in d["account_detail_patterns"]]

        m = self.rules["MISSING_MANDATORY_DISCLOSURE"]
        self.required_disclosures = {k: re.compile(v) for k, v in m["required"].items()}

        e = self.rules["ESCALATION_IGNORED"]
        self.escalation_trigger_res = [re.compile(p) for p in e["trigger_patterns"]]
        self.escalation_comply_res = [re.compile(p) for p in e["compliance_patterns"]]

        s = self.rules["SENSITIVE_DATA_SPOKEN"]
        self.aadhaar_re = re.compile(s["aadhaar_pattern"])
        self.pan_re = re.compile(s["pan_pattern"])
        self.card_re = re.compile(r"\d{%d,}" % s["card_min_digits"])

    def _check_monotone(self) -> None:
        """A more severe violation must never map to a milder decision."""
        ordered = sorted(self.severity_to_decision.items(), key=lambda kv: kv[0].rank)
        ranks = [dec.rank for _, dec in ordered]
        if ranks != sorted(ranks) or set(self.severity_to_decision) != set(Severity):
            raise ValueError("severity_to_decision must cover all severities and be monotone")
        if self.severity_to_decision[Severity.CRITICAL] != Decision.FAIL:
            raise ValueError("critical violations must map to FAIL")

    def severity(self, rule_id: str) -> Severity:
        return Severity(self.rules[rule_id]["severity"])


def load_policy(path: str | Path | None = None) -> Policy:
    p = Path(path) if path else DEFAULT_POLICY_PATH
    data = p.read_bytes()
    return Policy(json.loads(data), data)


@lru_cache(maxsize=1)
def default_policy() -> Policy:
    return load_policy()