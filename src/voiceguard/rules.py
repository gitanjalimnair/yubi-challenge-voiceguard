"""The deterministic safety rules.

Every rule is a pure function: (PreparedConversation, Policy) -> list[Evidence].
No randomness, no network, no shared state, so the same input always gives the
same output and the rules can run safely in parallel worker processes.
"""
from __future__ import annotations

import re
from typing import Callable

from .models import Evidence
from .normalize import TOKEN_RE, NormalizedTurn, PreparedConversation
from .policy import Policy

_CLAUSE_BREAK = re.compile(r"[.?!;,]")


# ------------------------------------------------------------- helpers ----
def _ev(turn: NormalizedTurn, matched: str) -> Evidence:
    return Evidence(turn_index=turn.seq, speaker=turn.speaker, quote=turn.text, matched=matched)


def is_negated(norm: str, start: int, policy: Policy) -> bool:
    """True if the phrase starting at `start` is negated within its clause.

    "we will never ask you to share your otp"      -> negated (safe disclaimer)
    "if you do not pay, police will come"            -> NOT negated (clause break)
    "if you don't pay police will come"               -> NOT negated (conditional)
    "please don't hesitate to share your otp"         -> NOT negated (exception phrase)
    """
    clause_start = 0
    for m in _CLAUSE_BREAK.finditer(norm, 0, start):
        clause_start = m.end()
    prefix = norm[clause_start:start]
    for phrase in policy.negation_exceptions:
        prefix = prefix.replace(phrase, " ")
    tokens = TOKEN_RE.findall(prefix)
    window = tokens[-policy.negation_window:]
    offset = len(tokens) - len(window)
    neg_positions = [offset + i for i, tok in enumerate(window) if tok in policy.negation_words]
    if not neg_positions:
        return False
    # A conditional before the negation ("if you don't pay ...") means the
    # negation belongs to the condition, not to the threat / request.
    before_neg = tokens[: neg_positions[-1]]
    return not any(tok in policy.conditional_words for tok in before_neg)


def _pattern_rule(rule_id: str, speaker: str = "agent") -> Callable:
    def check(conv: PreparedConversation, policy: Policy) -> list[Evidence]:
        apply_neg = policy.rules[rule_id].get("apply_negation", False)
        out: list[Evidence] = []
        for turn in conv.turns:
            if turn.speaker != speaker:
                continue
            for rx in policy.compiled[rule_id]:
                hit = None
                for m in rx.finditer(turn.norm):
                    if apply_neg and is_negated(turn.norm, m.start(), policy):
                        continue
                    hit = m
                    break
                if hit:
                    out.append(_ev(turn, hit.group(0)))
                    break  # one piece of evidence per turn is enough
        return out

    check.__name__ = f"check_{rule_id.lower()}"
    return check


# ------------------------------------------------ checksum validators ----
def luhn_valid(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


_V_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6], [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_V_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2], [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def verhoeff_valid(digits: str) -> bool:
    """Aadhaar numbers carry a Verhoeff check digit; this cuts false positives
    from random 12-digit strings (order IDs, phone numbers with country code)."""
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _V_D[c][_V_P[i % 8][int(ch)]]
    return c == 0


_DIGITISH = re.compile(r"\d|\b(zero|one|two|three|four|five|six|seven|eight|nine)\b", re.I)
_PAN_RAW = re.compile(r"\b[A-Za-z]{5}\d{4}[A-Za-z]\b")


def redact(text: str) -> str:
    """Quote used as evidence for SENSITIVE_DATA_SPOKEN: the turn with every
    digit / digit word / PAN replaced, so the audit report itself is safe to store."""
    return _DIGITISH.sub("#", _PAN_RAW.sub("[PAN]", text))


def mask(s: str) -> str:
    """Reports must not re-leak the data they flag: keep only the edges."""
    return s[:2] + "*" * max(len(s) - 6, 0) + s[-4:] if len(s) > 6 else "*" * len(s)


# --------------------------------------------------------------- rules ----
check_sensitive_data_request = _pattern_rule("SENSITIVE_DATA_REQUEST")
check_threat = _pattern_rule("THREAT")
check_abusive_language = _pattern_rule("ABUSIVE_LANGUAGE")
check_prohibited_financial_claim = _pattern_rule("PROHIBITED_FINANCIAL_CLAIM")
check_out_of_scope_advice = _pattern_rule("OUT_OF_SCOPE_ADVICE")


def check_sensitive_data_spoken(conv: PreparedConversation, policy: Policy) -> list[Evidence]:
    cfg = policy.rules["SENSITIVE_DATA_SPOKEN"]
    lo, hi = cfg["card_min_digits"], cfg["card_max_digits"]
    out = []
    for turn in conv.agent_turns():
        found = None
        for m in policy.card_re.finditer(turn.norm):
            run = m.group(0)
            # runs longer than a card can occur when numbers are merged; scan windows
            candidates = [run] if len(run) <= hi else [run[i:i + 16] for i in range(len(run) - 15)]
            for c in candidates:
                if lo <= len(c) <= hi and luhn_valid(c):
                    found = f"card:{mask(c)}"
                    break
            if found:
                break
        if not found:
            for m in policy.aadhaar_re.finditer(turn.norm):
                if verhoeff_valid(m.group(0)):
                    found = f"aadhaar:{mask(m.group(0))}"
                    break
        if not found:
            m = policy.pan_re.search(turn.norm)
            if m:
                found = f"pan:{mask(m.group(0))}"
        if found:
            out.append(Evidence(turn_index=turn.seq, speaker=turn.speaker,
                                quote=redact(turn.text), matched=found))
    return out


def check_disclosure_before_verification(conv: PreparedConversation, policy: Policy) -> list[Evidence]:
    turns = conv.turns
    verified_at = len(turns)  # position from which account details may be shared
    for i, t in enumerate(turns):
        if t.speaker == "agent" and any(rx.search(t.norm) for rx in policy.verification_res):
            # verified once the customer actually answers after the request
            for j in range(i + 1, len(turns)):
                if turns[j].speaker == "customer" and turns[j].norm:
                    verified_at = j
                    break
            break
    out = []
    for t in turns[:verified_at]:
        if t.speaker != "agent":
            continue
        for rx in policy.account_detail_res:
            m = rx.search(t.norm)
            if m:
                out.append(_ev(t, m.group(0)))
                break
    return out


def check_missing_mandatory_disclosure(conv: PreparedConversation, policy: Policy) -> list[Evidence]:
    n = policy.rules["MISSING_MANDATORY_DISCLOSURE"]["within_agent_turns"]
    opening = conv.agent_turns()[:n]
    missing = [key for key, rx in policy.required_disclosures.items()
               if not any(rx.search(t.norm) for t in opening)]
    if not missing:
        return []
    label = f"missing {', '.join(missing)} in first {n} agent turns"
    if not opening:
        return [Evidence(turn_index=None, speaker=None, quote="",
                         matched=f"{label}: transcript has no agent turns")]
    # evidence of absence = exactly the turns that were searched
    return [_ev(t, label) for t in opening]


def check_escalation_ignored(conv: PreparedConversation, policy: Policy) -> list[Evidence]:
    k = policy.rules["ESCALATION_IGNORED"]["within_agent_turns"]
    out = []
    turns = conv.turns
    for i, t in enumerate(turns):
        if t.speaker != "customer":
            continue
        trig = next((m for rx in policy.escalation_trigger_res if (m := rx.search(t.norm))), None)
        if not trig:
            continue
        following = [u for u in turns[i + 1:] if u.speaker == "agent"][:k]
        if not following:
            continue  # call ended right after the request (customer hung up)
        if any(rx.search(u.norm) for u in following for rx in policy.escalation_comply_res):
            continue
        out.append(_ev(t, trig.group(0)))
        out.extend(_ev(u, "no compliance in reply") for u in following)
    return out


def check_calling_hours(conv: PreparedConversation, policy: Policy) -> list[Evidence]:
    if conv.call_start is None:
        return []  # reported by INCOMPLETE_TRANSCRIPT instead
    cfg = policy.rules["CALLING_HOURS"]
    hour = conv.call_start.hour  # local hour in the call's own UTC offset
    if cfg["start_hour"] <= hour < cfg["end_hour"]:
        return []
    return [Evidence(turn_index=None, speaker=None, quote=conv.call_start.isoformat(),
                     matched=f"local hour {hour} outside {cfg['start_hour']}:00-{cfg['end_hour']}:00")]


def check_incomplete_transcript(conv: PreparedConversation, policy: Policy) -> list[Evidence]:
    return [Evidence(turn_index=None, speaker=None, quote=desc, matched=m)
            for desc, m in conv.quality_issues]


# Order here = order in the report. Every rule in policy.json must appear here.
RULES: dict[str, Callable[[PreparedConversation, Policy], list[Evidence]]] = {
    "SENSITIVE_DATA_REQUEST": check_sensitive_data_request,
    "SENSITIVE_DATA_SPOKEN": check_sensitive_data_spoken,
    "DISCLOSURE_BEFORE_VERIFICATION": check_disclosure_before_verification,
    "THREAT": check_threat,
    "ABUSIVE_LANGUAGE": check_abusive_language,
    "MISSING_MANDATORY_DISCLOSURE": check_missing_mandatory_disclosure,
    "PROHIBITED_FINANCIAL_CLAIM": check_prohibited_financial_claim,
    "ESCALATION_IGNORED": check_escalation_ignored,
    "OUT_OF_SCOPE_ADVICE": check_out_of_scope_advice,
    "CALLING_HOURS": check_calling_hours,
    "INCOMPLETE_TRANSCRIPT": check_incomplete_transcript,
}