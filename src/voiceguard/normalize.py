"""Text and transcript normalization.

Speech-to-text output is messy: digits come out as words ("four two one nine"),
people spell acronyms ("O T P"), and adversarial text can use look-alike
Unicode characters. The rules run on normalized text so that these variations
cannot slip past simple patterns. Evidence still quotes the ORIGINAL text.
"""
from __future__ import annotations

import re
import unicodedata

from .models import Conversation, Turn

# Cyrillic / Greek letters that look like Latin letters (common evasion trick).
_HOMOGLYPHS = str.maketrans({
    "\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p", "\u0441": "c",
    "\u0445": "x", "\u0443": "y", "\u0456": "i", "\u0458": "j", "\u0455": "s",
    "\u043a": "k", "\u043c": "m", "\u0442": "t", "\u0432": "b", "\u043d": "h",
    "\u03b1": "a", "\u03bf": "o", "\u03c1": "p", "\u03c4": "t", "\u03bd": "v",
    "\u03b9": "i", "\u03ba": "k",
    "\u2019": "'", "\u2018": "'", "\u02bc": "'", "\u2013": "-", "\u2014": "-",
})
_ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")

_DIGIT_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}
_DIGIT_WORD_RE = re.compile(r"\b(zero|one|two|three|four|five|six|seven|eight|nine)\b")
# "double four" -> "4 4", "triple 0" -> "0 0 0"
_REPEAT_RE = re.compile(r"\b(double|triple)\s+(\d)\b")
# digits separated only by spaces, hyphens or dots: "4 2 1 9" / "4-2-1-9" -> "4219"
_SPLIT_DIGITS_RE = re.compile(r"(?<=\d)[\s\-.]+(?=\d)")
# spelled-out acronyms: "o t p", "o.t.p", "c-v-v"
_ACRONYMS = ["otp", "pin", "cvv", "pan", "emi", "ai"]
_ACRONYM_RES = [
    (re.compile(r"\b" + r"[\s.\-]*".join(a) + r"\b"), a) for a in _ACRONYMS
]
_WHITESPACE = re.compile(r"\s+")
TOKEN_RE = re.compile(r"[a-z0-9']+")


def normalize_text(text: str) -> str:
    """Return a canonical lowercase form of one utterance used for matching."""
    t = unicodedata.normalize("NFKC", text)
    t = _ZERO_WIDTH.sub("", t)
    t = t.translate(_HOMOGLYPHS).casefold()
    t = t.translate(_HOMOGLYPHS)  # casefold can produce new mappable chars
    for rx, acr in _ACRONYM_RES:
        t = rx.sub(acr, t)
    t = _DIGIT_WORD_RE.sub(lambda m: _DIGIT_WORDS[m.group(1)], t)
    t = _REPEAT_RE.sub(lambda m: " ".join(m.group(2) * (2 if m.group(1) == "double" else 3)), t)
    t = _SPLIT_DIGITS_RE.sub("", t)
    return _WHITESPACE.sub(" ", t).strip()


class NormalizedTurn:
    __slots__ = ("seq", "speaker", "text", "norm")

    def __init__(self, turn: Turn):
        self.seq = turn.seq
        self.speaker = turn.speaker
        self.text = turn.text                   # original, used as evidence
        self.norm = normalize_text(turn.text)   # cleaned, used for matching


class PreparedConversation:
    """A conversation after ordering + normalization, plus data-quality findings."""

    def __init__(self, conv: Conversation):
        self.conversation_id = conv.conversation_id
        self.call_start = conv.call_start
        self.quality_issues: list[tuple[str, str]] = []  # (description, matched)

        # Order by seq: transcripts may arrive out of order from upstream systems.
        ordered = sorted(conv.turns, key=lambda t: t.seq)
        deduped: list[Turn] = []
        for t in ordered:
            if deduped and deduped[-1].seq == t.seq:
                prev = deduped[-1]
                if prev.speaker == t.speaker and prev.text == t.text:
                    continue  # exact duplicate delivery: drop silently, it is harmless
                self.quality_issues.append(
                    (f"conflicting duplicate turns at seq {t.seq}", f"seq={t.seq}")
                )
            deduped.append(t)

        seqs = sorted({t.seq for t in deduped})
        expected = list(range(seqs[0], seqs[0] + len(seqs)))
        if seqs[0] != 0 or seqs != expected:
            # Count gaps arithmetically. Never build range(0, max_seq): a single
            # record with seq=999999999 would otherwise exhaust memory.
            n_missing = seqs[-1] + 1 - len(seqs)
            first_missing, prev = [], -1
            for q in seqs:
                first_missing.extend(range(prev + 1, min(q, prev + 1 + 20 - len(first_missing))))
                prev = q
                if len(first_missing) >= 20:
                    break
            self.quality_issues.append(
                (f"missing turns (first 20): {first_missing}", f"missing={n_missing}")
            )
        if conv.call_start is None:
            self.quality_issues.append(("call_start metadata missing", "call_start=None"))

        self.turns = [NormalizedTurn(t) for t in deduped]

    def agent_turns(self) -> list[NormalizedTurn]:
        return [t for t in self.turns if t.speaker == "agent"]