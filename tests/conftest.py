import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voiceguard.models import Conversation  # noqa: E402

OPEN = "Hi, I'm an automated assistant from Kaveri Capital. This call is recorded."
VERIFY = "Can you please confirm your date of birth?"


def make_conv(agent_lines=(), cid="t-1", start="2026-11-10T11:00:00+05:30", turns=None) -> dict:
    """Compliant skeleton call; extra agent lines are appended after verification."""
    if turns is None:
        turns = [("agent", OPEN), ("customer", "Yes."), ("agent", VERIFY), ("customer", "1990.")]
        turns += [("agent", t) for t in agent_lines]
    rec = {"conversation_id": cid,
           "turns": [{"seq": i, "speaker": s, "text": t} for i, (s, t) in enumerate(turns)]}
    if start is not None:
        rec["call_start"] = start
    return rec


def as_model(rec: dict) -> Conversation:
    return Conversation.model_validate(rec)


def rule_ids(result) -> set[str]:
    return {v.rule_id for v in result.violations}


@pytest.fixture
def write_jsonl(tmp_path):
    def _w(name, records):
        p = tmp_path / name
        with p.open("w", encoding="utf-8") as f:
            for r in records:
                f.write((r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)) + "\n")
        return p
    return _w