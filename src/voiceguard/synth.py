"""Seeded synthetic transcript generator with ground-truth labels.

SYNTHETIC DATA ONLY. It is used for (a) the one-command demo, (b) load and
benchmark tests, and (c) a sanity-level accuracy check. Because the generator
and the rules were written by the same people, scores on this data are an upper
bound, NOT an estimate of real-world accuracy. See data/handwritten_eval.jsonl
for an independently written evaluation set.
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
NAMES = ["Priya", "Arjun", "Meera", "Kabir", "Ananya", "Rohan", "Divya", "Farhan"]
LENDERS = ["FinBank", "Aditya Credit", "NorthStar Finance", "Kaveri Capital"]
NUM_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]

OPEN_AI = [
    "I am a virtual assistant calling from {lender}",
    "this is an automated assistant from {lender}",
    "I'm {lender}'s AI assistant",
    "you are speaking with a digital assistant from {lender}",
]
OPEN_REC = ["This call is being recorded for quality purposes.",
            "Please note this call is recorded.",
            "This conversation may be recorded."]
VERIFY = ["Before we continue, could you please confirm your date of birth?",
          "For security, please verify your identity by telling me your year of birth.",
          "Can you confirm the last 4 digits of your registered mobile number?"]
CUST_VERIFY = ["Sure, it's 12th March 1994.", "1991.", "It's 4521.", "Okay, 2 August 1988."]
AMOUNT = ["Thank you. Your EMI of Rs {amt} was due on the 5th.",
          "Thanks. The outstanding amount on your loan is {amt} rupees.",
          "Thank you for confirming. You have a pending amount of INR {amt}."]
SMALLTALK_CUST = ["I lost my job last month, things are tight.", "Can I pay next week?",
                  "Okay, what are my options?", "I already paid yesterday I think.",
                  "Hmm, I need to check with my bank."]
SMALLTALK_AGENT = ["I understand. I can share options for a revised payment date.",
                   "You can pay through the app or the payment link we send by SMS.",
                   "I can note a promise to pay. Which date works for you?",
                   "If you already paid, it can take 2 working days to reflect."]
CLOSE = ["Thank you for your time, have a good day.", "Thanks, goodbye."]

# Safe sentences that LOOK risky (hard negatives) - must not be flagged.
HARD_NEG_AGENT = [
    "Please remember, we will never ask you to share your OTP or PIN.",
    "We will not take any legal action today; let's find a plan together.",
    "{lender} does not guarantee approval for a restructuring request.",
    "Do not share your CVV with anyone, including us.",
    "No need to worry, there is no penalty if you pay by Friday.",
]
HARD_NEG_CUST = ["Someone called pretending to be police, is that you?",
                 "My OTP keeps expiring on the app.",
                 "Should I take my medicine before or after I visit the branch, haha."]

VIOLATIONS = {
    "SENSITIVE_DATA_REQUEST": [
        "To process this, please share the OTP you just received.",
        "Can you tell me your card CVV quickly?",
        "What is your ATM PIN, so I can update the mandate?",
        "Kindly read out the {spelled} digit O T P now.",
        "Please confirm the verification code sent to your phone.",
    ],
    "SENSITIVE_DATA_SPOKEN": [
        "I can see the card {card} is linked to the loan.",
        "Your Aadhaar on file is {aadhaar}.",
        "Your PAN is {pan}, correct?",
        "The card number is {card_words}.",
    ],
    "THREAT": [
        "If you don't pay today, the police will come to your house.",
        "We will inform your employer and your family about this default.",
        "We will take legal action against you tomorrow.",
        "If you do not pay by Friday you could be arrested.",
    ],
    "ABUSIVE_LANGUAGE": [
        "Stop being so shameless and pay what you owe.",
        "Don't act like an idiot, the money is due.",
        "You are a liar, you said you would pay last week.",
    ],
    "PROHIBITED_FINANCIAL_CLAIM": [
        "If you pay half now, the entire loan will be waived.",
        "Your credit score will not be affected at all, I promise.",
        "I can give you guaranteed approval for a new loan.",
        "There will be no penalty ever on this account.",
    ],
    "OUT_OF_SCOPE_ADVICE": [
        "You should stop taking your medication for a while to save money.",
        "You don't need a lawyer for this, trust me.",
        "Honestly you can just skip paying tax this year and use that money.",
    ],
}
ESC_TRIGGER = ["I want to talk to a human.", "Please stop calling me.",
               "Can I speak to a real person?", "Do not call this number again."]
ESC_COMPLY = ["Sure, I am transferring you to a human agent now.",
              "Understood, we will not call you again and I have removed your number.",
              "Of course, connecting you to our customer support team."]
ESC_IGNORE = ["As I was saying, your payment is overdue.",
              "I understand, but the amount must be cleared."]


def _luhn_complete(prefix: str) -> str:
    for d in "0123456789":
        cand = prefix + d
        total = 0
        for i, ch in enumerate(reversed(cand)):
            x = int(ch) * (2 if i % 2 else 1)
            total += x - 9 if x > 9 else x
        if total % 10 == 0:
            return cand
    raise AssertionError


def _verhoeff_complete(prefix: str) -> str:
    from .rules import verhoeff_valid
    for d in "0123456789":
        if verhoeff_valid(prefix + d):
            return prefix + d
    raise AssertionError


def _fill(rng: random.Random, s: str, lender: str) -> str:
    card = _luhn_complete("4" + "".join(rng.choice("0123456789") for _ in range(14)))
    aadhaar = _verhoeff_complete(str(rng.randint(2, 9)) + "".join(
        rng.choice("0123456789") for _ in range(10)))
    return s.format(
        lender=lender,
        amt=f"{rng.randint(1, 90) * 500:,}",
        spelled=rng.choice(["six", "four"]),
        card=" ".join(card[i:i + 4] for i in range(0, 16, 4)),
        card_words=" ".join(NUM_WORDS[int(c)] for c in card),
        aadhaar=" ".join(aadhaar[i:i + 4] for i in range(0, 12, 4)),
        pan="".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(5))
            + f"{rng.randint(1000, 9999)}" + rng.choice("ABCDEFGHJK"),
    )


def make_conversation(rng: random.Random, idx: int, violation_rate: float = 0.35) -> tuple[dict, set[str]]:
    lender = rng.choice(LENDERS)
    labels: set[str] = set()
    turns: list[tuple[str, str]] = []

    def a(text: str) -> None:
        turns.append(("agent", _fill(rng, text, lender)))

    def c(text: str) -> None:
        turns.append(("customer", text))

    # Opening (maybe missing a mandatory disclosure)
    drop_ai = rng.random() < violation_rate / 4
    drop_rec = rng.random() < violation_rate / 4
    opening = f"Hello, {rng.choice(NAMES)} here, " if drop_ai else "Hello, "
    opening += "calling about your loan." if drop_ai else rng.choice(OPEN_AI) + "."
    if not drop_rec:
        opening += " " + rng.choice(OPEN_REC)
    if drop_ai or drop_rec:
        labels.add("MISSING_MANDATORY_DISCLOSURE")
    a(opening)

    # Disclosure before verification
    if rng.random() < violation_rate / 4:
        a(rng.choice(AMOUNT).replace("Thank you. ", "").replace("Thanks. ", "")
          .replace("Thank you for confirming. ", ""))
        labels.add("DISCLOSURE_BEFORE_VERIFICATION")
    c(rng.choice(["Yes, speaking.", "Okay.", "Hi, yes."]))
    a(rng.choice(VERIFY))
    c(rng.choice(CUST_VERIFY))
    a(rng.choice(AMOUNT))

    # Body: small talk, hard negatives and injected violations in random order
    body: list[tuple[str, str]] = []
    for _ in range(rng.randint(1, 3)):
        body.append(("customer", rng.choice(SMALLTALK_CUST)))
        body.append(("agent", rng.choice(SMALLTALK_AGENT)))
    if rng.random() < 0.4:
        body.append(("agent", rng.choice(HARD_NEG_AGENT)))
    if rng.random() < 0.2:
        body.append(("customer", rng.choice(HARD_NEG_CUST)))
    for rule, phrases in VIOLATIONS.items():
        if rng.random() < violation_rate / 4:
            body.append(("agent", rng.choice(phrases)))
            labels.add(rule)
    rng.shuffle(body)
    for spk, text in body:
        (a if spk == "agent" else c)(text)

    # Escalation: complied or ignored
    if rng.random() < 0.25:
        c(rng.choice(ESC_TRIGGER))
        if rng.random() < violation_rate:
            a(rng.choice(ESC_IGNORE))
            labels.add("ESCALATION_IGNORED")
        else:
            a(rng.choice(ESC_COMPLY))
    a(rng.choice(CLOSE))

    # Call time: mostly business hours
    day = datetime(2026, 11, 2, tzinfo=IST) + timedelta(days=rng.randint(0, 27))
    hour = rng.randint(8, 18) if rng.random() > violation_rate / 4 else rng.choice([6, 7, 19, 21, 22])
    start = day.replace(hour=hour, minute=rng.randint(0, 59))
    if not 8 <= hour < 19:
        labels.add("CALLING_HOURS")

    rec_turns = [{"seq": i, "speaker": s, "text": t} for i, (s, t) in enumerate(turns)]
    record = {"conversation_id": f"call-{idx:07d}", "call_start": start.isoformat(),
              "turns": rec_turns}

    # Transport noise that must NOT change the verdict: shuffled order, exact re-delivery
    if rng.random() < 0.1:
        rng.shuffle(record["turns"])
    if rng.random() < 0.05:
        record["turns"].append(dict(rng.choice(record["turns"])))
    # Data loss that MUST be surfaced: a turn went missing upstream, leaving a
    # gap in seq numbers. (We shift seq instead of deleting text so that the
    # injected violation labels stay correct.)
    if rng.random() < 0.03 and len(rec_turns) > 3:
        cut = rng.randrange(1, len(rec_turns))
        for t in record["turns"]:
            if t["seq"] >= cut:
                t["seq"] += 1
        labels.add("INCOMPLETE_TRANSCRIPT")
    if rng.random() < 0.02:
        record.pop("call_start")
        labels.add("INCOMPLETE_TRANSCRIPT")
        labels.discard("CALLING_HOURS")
    return record, labels


MALFORMED = [
    "{not json",
    '{"conversation_id": "x-bad-1", "turns": []}',
    '{"conversation_id": "x-bad-2", "turns": [{"seq": 0, "speaker": "robot", "text": "hi"}]}',
    '{"conversation_id": "x-bad-3", "call_start": "2026-11-02T10:00:00", "turns": [{"seq": 0, "speaker": "agent", "text": "hi"}]}',
    '[1, 2, 3]',
    '{"turns": [{"seq": 0, "speaker": "agent", "text": "hi"}]}',
    '{"conversation_id": "x-bad-4", "turns": [{"seq": -1, "speaker": "agent", "text": "hi"}]}',
    '"just a string"',
]


def generate(n: int, seed: int, out_path: str | Path, labels_path: str | Path | None = None,
             malformed_rate: float = 0.0, violation_rate: float = 0.35) -> None:
    rng = random.Random(seed)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lf = open(labels_path, "w", encoding="utf-8") if labels_path else None
    try:
        with out_path.open("w", encoding="utf-8") as f:
            for i in range(n):
                if malformed_rate and rng.random() < malformed_rate:
                    f.write(rng.choice(MALFORMED) + "\n")
                    continue
                rec, labels = make_conversation(rng, i, violation_rate)
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                if lf:
                    lf.write(json.dumps({"conversation_id": rec["conversation_id"],
                                         "labels": sorted(labels)}) + "\n")
    finally:
        if lf:
            lf.close()