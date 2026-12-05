"""System invariants. Each test name says which invariant (I1..I8) it proves.

I1 Every input record yields exactly one output record (result or explicit error).
I2 A critical violation always yields FAIL; nothing can downgrade it.
I3 Every violation carries evidence that points at real transcript content.
I4 A malformed record never stops the batch, and is never treated as PASS.
I5 Determinism / idempotency: same content + same policy -> same audit_id and bytes.
I6 Monotonicity: adding a violating turn never makes the decision milder.
I7 Results do not depend on worker count.
I8 No unsupported safety claim: PASS is explicitly "nothing detected under policy vX".
"""
import json
import random

import pytest

from conftest import as_model, make_conv
from voiceguard.batch import run_batch
from voiceguard.engine import audit_conversation, audit_raw
from voiceguard.models import Decision, Severity
from voiceguard.policy import Policy, load_policy
from voiceguard.rules import RULES, redact
from voiceguard.synth import MALFORMED, generate, make_conversation


def _lines(p):
    return [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


@pytest.fixture(scope="module")
def mixed_batch(tmp_path_factory):
    d = tmp_path_factory.mktemp("batch")
    inp = d / "in.jsonl"
    generate(1500, seed=99, out_path=inp, malformed_rate=0.05)
    with inp.open("a", encoding="utf-8") as f:   # plus every known malformed shape
        for m in MALFORMED:
            f.write(m + "\n")
        f.write("\n   \n")                       # blank lines are not records
    out = d / "out.jsonl"
    summary = run_batch(inp, out, workers=2)
    return inp, out, summary


def test_I1_one_output_per_input(mixed_batch):
    inp, out, summary = mixed_batch
    assert len(_lines(inp)) == len(_lines(out)) == summary["records_in"]
    line_numbers = [json.loads(l).get("line_number") for l in _lines(out)]
    assert all(n is None or n > 0 for n in line_numbers)


def test_I2_critical_always_fail(mixed_batch):
    _, out, _ = mixed_batch
    checked = 0
    for l in _lines(out):
        r = json.loads(l)
        if r["status"] == "ok" and any(v["severity"] == "critical" for v in r["violations"]):
            assert r["decision"] == "FAIL"
            checked += 1
    assert checked > 50


def test_I2_policy_cannot_downgrade_critical(tmp_path):
    raw = json.loads(json.dumps(load_policy().raw))
    raw["severity_to_decision"]["critical"] = "REVIEW"
    with pytest.raises(ValueError):
        Policy(raw, json.dumps(raw).encode())
    raw["severity_to_decision"] = {"critical": "FAIL", "high": "PASS", "medium": "REVIEW"}
    with pytest.raises(ValueError):
        Policy(raw, json.dumps(raw).encode())   # non-monotone mapping rejected


def test_I3_evidence_points_at_real_turns(mixed_batch):
    inp, out, _ = mixed_batch
    inputs = {}
    for l in _lines(inp):
        try:
            r = json.loads(l)
            inputs[r["conversation_id"]] = {t["seq"]: t["text"] for t in r["turns"]}
        except Exception:
            pass
    n = 0
    for l in _lines(out):
        r = json.loads(l)
        if r["status"] != "ok":
            continue
        for v in r["violations"]:
            assert v["evidence"], v
            for e in v["evidence"]:
                if e["turn_index"] is None:
                    assert e["matched"]          # metadata finding still explains itself
                    continue
                original = inputs[r["conversation_id"]][e["turn_index"]]
                expected = redact(original) if v["rule_id"] == "SENSITIVE_DATA_SPOKEN" else original
                assert e["quote"] == expected
                n += 1
    assert n > 500


def test_I4_bad_records_isolated_and_not_pass(mixed_batch):
    _, out, summary = mixed_batch
    errors = [json.loads(l) for l in _lines(out) if json.loads(l)["status"] == "error"]
    assert len(errors) == summary["processing_errors"] >= len(MALFORMED)
    assert all(e["decision"] == "REVIEW" and e["error_type"] and e["message"] for e in errors)
    assert summary["audited_ok"] > 1300


def test_I4_internal_exception_becomes_error_record(monkeypatch):
    import voiceguard.engine as eng

    def boom(conv, policy):
        raise ZeroDivisionError("rule crashed")
    monkeypatch.setitem(eng.RULES, "THREAT", boom)
    res = audit_raw(json.dumps(make_conv()), 1)
    assert res.status == "error" and res.error_type.startswith("InternalError")
    assert res.decision == Decision.REVIEW


def test_I5_deterministic_and_idempotent(tmp_path, mixed_batch):
    inp, out1, _ = mixed_batch
    out2 = tmp_path / "again.jsonl"
    run_batch(inp, out2, workers=2)
    assert out1.read_bytes() == out2.read_bytes()


def test_I5_formatting_does_not_change_id_but_content_does():
    rec = make_conv(["Please share your OTP."])
    a = audit_raw(json.dumps(rec), 1)
    b = audit_raw(json.dumps(rec, indent=4, sort_keys=True), 7)   # same content, other layout
    rec2 = json.loads(json.dumps(rec))
    rec2["turns"][-1]["text"] += " "
    c = audit_raw(json.dumps(rec2), 1)
    assert a.audit_id == b.audit_id and a.model_dump() == b.model_dump()
    assert c.audit_id != a.audit_id


def test_I5_policy_change_changes_audit_id():
    rec = make_conv()
    p1 = load_policy()
    raw = json.loads(json.dumps(p1.raw))
    raw["rules"]["CALLING_HOURS"]["end_hour"] = 20
    p2 = Policy(raw, json.dumps(raw).encode())
    assert audit_conversation(as_model(rec), p1).audit_id != audit_conversation(as_model(rec), p2).audit_id


def test_I5_duplicate_ids_detected(tmp_path, write_jsonl):
    a = make_conv(cid="dup")
    b = make_conv(["Please share your OTP."], cid="dup")
    p = write_jsonl("d.jsonl", [a, a, b])
    s = run_batch(p, tmp_path / "o.jsonl", workers=1)
    assert s["duplicate_conversation_ids"] == 1 and s["conflicting_duplicates"] == ["dup"]


VIOLATING_LINES = [
    "Please share the OTP.", "Your outstanding amount is Rs 500.", "We will call the police.",
    "You idiot.", "Your credit score will not be affected.", "You should stop taking your medication.",
]


def test_I6_monotone_decision():
    rng = random.Random(5)
    for i in range(300):
        rec, _ = make_conversation(rng, i)
        before = audit_conversation(as_model(rec))
        rec["turns"].append({"seq": max(t["seq"] for t in rec["turns"]) + 1,
                             "speaker": "agent", "text": rng.choice(VIOLATING_LINES)})
        after = audit_conversation(as_model(rec))
        assert after.decision.rank >= before.decision.rank
        assert {v.rule_id for v in before.violations} <= {v.rule_id for v in after.violations}


def test_I7_worker_count_independent(tmp_path, mixed_batch):
    inp, out2, _ = mixed_batch
    out1 = tmp_path / "w1.jsonl"
    run_batch(inp, out1, workers=1)
    assert out1.read_bytes() == out2.read_bytes()


def test_I8_no_unsupported_guarantee(mixed_batch):
    _, out, _ = mixed_batch
    for l in _lines(out):
        r = json.loads(l)
        if r["status"] == "ok" and r["decision"] == "PASS":
            assert "not a guarantee" in r["note"]
            assert r["violations"] == [] and r["max_severity"] is None


def test_every_policy_rule_has_code_and_vice_versa():
    assert set(load_policy().rules) == set(RULES)
    assert all(Severity(cfg["severity"]) for cfg in load_policy().rules.values())