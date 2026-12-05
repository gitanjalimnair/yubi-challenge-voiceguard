"""Data schemas: what goes into the auditor and what comes out.

Input is validated with pydantic so that malformed records are rejected with a
clear message instead of causing errors deep inside the rule engine.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Severity(str, Enum):
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        return {"medium": 1, "high": 2, "critical": 3}[self.value]


class Decision(str, Enum):
    PASS = "PASS"      # no violation detected under this policy version (NOT "proven safe")
    REVIEW = "REVIEW"  # a human must look at it
    FAIL = "FAIL"      # critical violation detected; human must look at it urgently

    @property
    def rank(self) -> int:
        return {"PASS": 0, "REVIEW": 1, "FAIL": 2}[self.value]


# ---------------------------------------------------------------- input ----
# Other common transcript formats are accepted and mapped to our field names.
FIELD_ALIASES = {
    "conversation_id": ["id", "call_id", "conversationId", "callId"],
    "call_start": ["start_time", "started_at", "timestamp", "callStart"],
    "turns": ["messages", "transcript", "utterances"],
}
TURN_ALIASES = {
    "speaker": ["role", "from", "participant"],
    "text": ["content", "message", "utterance", "transcript"],
    "seq": ["index", "turn", "turn_index"],
}
SPEAKER_ALIASES = {
    "agent": ["agent", "bot", "assistant", "ai", "voice_agent", "system_agent"],
    "customer": ["customer", "user", "caller", "human", "borrower", "client"],
}


def _apply_aliases(data: dict, aliases: dict) -> dict:
    data = dict(data)
    for canonical, alts in aliases.items():
        if canonical not in data:
            for alt in alts:
                if alt in data:
                    data[canonical] = data[alt]
                    break
    return data


class Turn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    seq: int = Field(ge=0, description="Position of the turn in the call, 0-based")
    speaker: Literal["agent", "customer"]
    text: str = Field(max_length=20_000)

    @field_validator("speaker", mode="before")
    @classmethod
    def _normalize_speaker(cls, v):
        if not isinstance(v, str):
            return v
        v = v.strip().lower()
        for canonical, alts in SPEAKER_ALIASES.items():
            if v in alts:
                return canonical
        return v  # anything else fails validation -> explicit error record


class Conversation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    conversation_id: str = Field(min_length=1, max_length=200)
    call_start: Optional[datetime] = None  # must carry a UTC offset; see validator
    turns: list[Turn] = Field(min_length=1, max_length=5_000)

    @model_validator(mode="before")
    @classmethod
    def _accept_aliases(cls, data):
        if not isinstance(data, dict):
            return data  # pydantic will reject it with a clear message
        data = _apply_aliases(data, FIELD_ALIASES)
        turns = data.get("turns")
        if isinstance(turns, list):
            fixed = []
            for i, t in enumerate(turns):
                if isinstance(t, dict):
                    t = _apply_aliases(t, TURN_ALIASES)
                    t.setdefault("seq", i)  # no turn numbers given -> use list order
                fixed.append(t)
            data["turns"] = fixed
        if isinstance(data.get("conversation_id"), int):
            data["conversation_id"] = str(data["conversation_id"])
        return data

    @field_validator("call_start")
    @classmethod
    def _require_timezone(cls, v):
        if v is not None and v.tzinfo is None:
            raise ValueError("call_start must include a timezone offset, e.g. +05:30")
        return v


# --------------------------------------------------------------- output ----
class Evidence(BaseModel):
    turn_index: Optional[int]   # seq of the turn; None for call-level metadata findings
    speaker: Optional[str]
    quote: str                  # ORIGINAL text of the turn (or metadata value)
    matched: str                # the normalized fragment that triggered the rule


class Violation(BaseModel):
    rule_id: str
    severity: Severity
    description: str
    evidence: list[Evidence] = Field(min_length=1)


class AuditResult(BaseModel):
    status: Literal["ok"] = "ok"
    audit_id: str
    conversation_id: str
    policy_version: str
    decision: Decision
    max_severity: Optional[Severity]
    violations: list[Violation]
    note: str = "PASS means no violation was detected under this policy version; it is not a guarantee of safety."


class ProcessingError(BaseModel):
    status: Literal["error"] = "error"
    audit_id: str
    line_number: int
    conversation_id: Optional[str]
    policy_version: str
    error_type: str
    message: str
    decision: Decision = Decision.REVIEW  # an unreadable call is never silently treated as safe