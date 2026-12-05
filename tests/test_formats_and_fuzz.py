"""Other input formats are accepted; random garbage never crashes and never PASSes."""
import json
import random

from conftest import make_conv
from voiceguard.engine import audit_raw
from voiceguard.models import Decision


def test_chat_style_format_gives_same_result_as_native():
    native = make_conv(["Please share your OTP."])
    chat = {
        "id": native["conversation_id"],
        "start_time": native["call_start"],
        "messages": [{"role": "assistant" if t["speaker"] == "agent" else "user",
                      "content": t["text"]} for t in native["turns"]],
    }
    a, b = audit_raw(json.dumps(native), 1), audit_raw(json.dumps(chat), 1)
    assert b.status == "ok" and b.decision == Decision.FAIL
    assert a.audit_id == b.audit_id  # same call, same id, whatever the format


def test_unknown_speaker_is_an_error_not_a_guess():
    rec = make_conv()
    rec["turns"][0]["speaker"] = "narrator"
    assert audit_raw(json.dumps(rec), 1).status == "error"


def _random_value(rng, depth=0):
    choices = [
        lambda: None, lambda: rng.randint(-10**9, 10**9), lambda: rng.random(),
        lambda: "".join(chr(rng.randint(0, 0x2FFF)) for _ in range(rng.randint(0, 40))),
        lambda: "share your OTP", lambda: True,
    ]
    if depth < 3:
        choices += [
            lambda: [_random_value(rng, depth + 1) for _ in range(rng.randint(0, 4))],
            lambda: {rng.choice(["turns", "speaker", "text", "seq", "conversation_id", "messages",
                                 "role", "content", "call_start", "x"]): _random_value(rng, depth + 1)
                     for _ in range(rng.randint(0, 4))},
        ]
    return rng.choice(choices)()


def test_fuzz_never_crashes_and_never_passes_garbage():
    rng = random.Random(1234)
    for i in range(5000):
        if i % 3 == 0:
            line = "".join(chr(rng.randint(0, 0x2FFF)) for _ in range(rng.randint(0, 200)))
        else:
            line = json.dumps(_random_value(rng))
        r = audit_raw(line, i)                     # must not raise
        if r.status == "error":
            assert r.decision == Decision.REVIEW   # unreadable input is never PASS


def test_fuzz_mutated_real_calls_never_crash():
    rng = random.Random(99)
    base = make_conv(["Your EMI of Rs 2,000 is due.", "Please share your OTP."])
    for _ in range(2000):
        rec = json.loads(json.dumps(base))
        t = rng.choice(rec["turns"])
        key = rng.choice(["seq", "speaker", "text"])
        t[key] = _random_value(rng)
        r = audit_raw(json.dumps(rec), 1)
        assert r.status in ("ok", "error")
        if r.status == "ok" and any(x["text"] == "Please share your OTP." and x["speaker"] == "agent"
                                    for x in rec["turns"] if isinstance(x.get("text"), str)):
            assert r.decision == Decision.FAIL     # the critical turn survived -> still FAIL