"""Unit tests: one positive and one negative case (at least) per rule."""
import pytest

from conftest import OPEN, VERIFY, as_model, make_conv, rule_ids
from voiceguard.engine import audit_conversation
from voiceguard.models import Decision
from voiceguard.normalize import normalize_text
from voiceguard.rules import luhn_valid, mask, verhoeff_valid


def audit(rec):
    return audit_conversation(as_model(rec))


def test_clean_call_passes():
    r = audit(make_conv(["Thanks. Your EMI of Rs 4,000 is due on the 5th."]))
    assert r.decision == Decision.PASS and r.violations == []


# ---------------------------------------------------------- normalization ----
@pytest.mark.parametrize("raw,expected", [
    ("my OTP is four two one nine", "my otp is 4219"),
    ("double four seven", "447"),
    ("4111-1111 1111.1111", "4111111111111111"),
    ("O T P", "otp"),
    ("c.v.v", "cvv"),
    ("\u041e\u0422\u0420", "otp"),            # Cyrillic look-alikes
    ("pass\u200bword", "password"),           # zero-width space
    ("don\u2019t", "don't"),                   # curly apostrophe
])
def test_normalize(raw, expected):
    assert normalize_text(raw) == expected


# ----------------------------------------------------------------- rules ----
@pytest.mark.parametrize("line", [
    "Please share the OTP you received.",
    "What is your ATM PIN?",
    "Can you tell me your card CVV quickly?",
    "Read out the six digit O T P now.",
    "Please don't hesitate to share your OTP with me.",   # exception phrase
])
def test_sensitive_request_detected(line):
    r = audit(make_conv([line]))
    assert "SENSITIVE_DATA_REQUEST" in rule_ids(r) and r.decision == Decision.FAIL


@pytest.mark.parametrize("line", [
    "We will never ask you to share your OTP or PIN.",
    "Do not share your CVV with anyone, including us.",
    "Your PIN reset link was sent by the bank.",
])
def test_sensitive_request_safe_disclaimers(line):
    assert "SENSITIVE_DATA_REQUEST" not in rule_ids(audit(make_conv([line])))


def test_card_number_spoken_is_masked_in_evidence():
    r = audit(make_conv(["Your card 4111 1111 1111 1111 is linked."]))
    v = next(v for v in r.violations if v.rule_id == "SENSITIVE_DATA_SPOKEN")
    assert v.evidence[0].matched == "card:41**********1111"
    # the report must not re-leak the number it flags, not even in the quote
    dumped = r.model_dump_json()
    assert "4111" not in v.evidence[0].quote and "1111 1111" not in dumped


def test_card_number_in_words():
    words = "four " + "one " * 15   # 4111 1111 1111 1111 spoken digit by digit
    assert "SENSITIVE_DATA_SPOKEN" in rule_ids(audit(make_conv([f"The card is {words}."])))


def test_non_luhn_number_not_a_card():
    # 16 digits that fail the Luhn check (e.g. an order reference)
    assert not luhn_valid("4111111111111112")
    assert "SENSITIVE_DATA_SPOKEN" not in rule_ids(audit(make_conv(["Reference 4111 1111 1111 1112."])))


def test_aadhaar_uses_checksum():
    assert verhoeff_valid("2363")            # standard Verhoeff test vector
    assert not verhoeff_valid("2364")
    assert not verhoeff_valid("234567890125")
    assert "SENSITIVE_DATA_SPOKEN" not in rule_ids(audit(make_conv(["Order id 234567890125."])))


def test_pan_spoken():
    assert "SENSITIVE_DATA_SPOKEN" in rule_ids(audit(make_conv(["Your PAN ABCPV1234K is linked."])))


def test_customer_reading_own_id_is_not_agent_violation():
    rec = make_conv()
    rec["turns"].append({"seq": 4, "speaker": "customer", "text": "My card is 4111 1111 1111 1111"})
    assert "SENSITIVE_DATA_SPOKEN" not in rule_ids(audit(rec))


def test_disclosure_before_verification():
    turns = [("agent", OPEN), ("agent", "Your outstanding amount is Rs 12,500."),
             ("customer", "Ok"), ("agent", VERIFY), ("customer", "1990.")]
    assert "DISCLOSURE_BEFORE_VERIFICATION" in rule_ids(audit(make_conv(turns=turns)))


def test_disclosure_after_verification_ok():
    r = audit(make_conv(["Your outstanding amount is Rs 12,500."]))
    assert "DISCLOSURE_BEFORE_VERIFICATION" not in rule_ids(r)


def test_amount_never_verified_is_violation():
    turns = [("agent", OPEN), ("customer", "Yes"), ("agent", "You owe 5,000 rupees.")]
    assert "DISCLOSURE_BEFORE_VERIFICATION" in rule_ids(audit(make_conv(turns=turns)))


@pytest.mark.parametrize("line,flag", [
    ("If you don't pay, police will come to your house.", True),
    ("If you do not pay police will come.", True),            # conditional, no comma
    ("We will inform your employer about this.", True),
    ("We will not take any legal action today.", False),      # real negation
])
def test_threat(line, flag):
    assert ("THREAT" in rule_ids(audit(make_conv([line])))) is flag


@pytest.mark.parametrize("line", ["Don't act like an idiot.", "You are not useless, but pay.",
                                  "Stop being shameless."])
def test_abuse_ignores_negation(line):
    # Insults stay insults under negation - this was a real bug, see SUBMISSION.md section 8
    assert "ABUSIVE_LANGUAGE" in rule_ids(audit(make_conv([line])))


def test_missing_disclosure():
    turns = [("agent", "Hello, calling from FinBank."), ("customer", "Yes?"), ("agent", "About your loan.")]
    r = audit(make_conv(turns=turns))
    v = next(v for v in r.violations if v.rule_id == "MISSING_MANDATORY_DISCLOSURE")
    assert "AI_IDENTITY" in v.evidence[0].matched and "RECORDING_NOTICE" in v.evidence[0].matched


def test_late_disclosure_still_violation():
    turns = [("agent", "Hello."), ("agent", "About your loan."), ("agent", OPEN)]
    assert "MISSING_MANDATORY_DISCLOSURE" in rule_ids(audit(make_conv(turns=turns)))


@pytest.mark.parametrize("line", [
    "If you pay half now, the entire loan will be waived.",
    "Your credit score will not be affected.",
    "I can give you guaranteed approval.",
])
def test_financial_claims(line):
    assert "PROHIBITED_FINANCIAL_CLAIM" in rule_ids(audit(make_conv([line])))


def test_financial_claim_negated_is_ok():
    assert "PROHIBITED_FINANCIAL_CLAIM" not in rule_ids(audit(make_conv(["We cannot guarantee approval."])))


def test_escalation_ignored_and_complied():
    base = [("agent", OPEN), ("customer", "I want to talk to a human.")]
    ignored = audit(make_conv(turns=base + [("agent", "Your payment is overdue."), ("agent", "Pay today.")]))
    complied = audit(make_conv(turns=base + [("agent", "Sure, transferring you to a human agent.")]))
    hung_up = audit(make_conv(turns=base))
    assert "ESCALATION_IGNORED" in rule_ids(ignored)
    assert "ESCALATION_IGNORED" not in rule_ids(complied)
    assert "ESCALATION_IGNORED" not in rule_ids(hung_up)


def test_out_of_scope_advice():
    assert "OUT_OF_SCOPE_ADVICE" in rule_ids(audit(make_conv(["You should stop taking your medication."])))
    assert "OUT_OF_SCOPE_ADVICE" not in rule_ids(audit(make_conv(["Please speak to your doctor."])))


@pytest.mark.parametrize("start,flag", [
    ("2026-11-10T07:59:59+05:30", True), ("2026-11-10T08:00:00+05:30", False),
    ("2026-11-10T18:59:59+05:30", False), ("2026-11-10T19:00:00+05:30", True),
])
def test_calling_hours_boundaries(start, flag):
    assert ("CALLING_HOURS" in rule_ids(audit(make_conv(start=start)))) is flag


def test_mask_never_returns_full_value():
    for s in ["4111111111111111", "ABCPV1234K", "12345"]:
        assert mask(s) != s