"""The one-time spoken code: how it is made and how a heard phrase is matched to it.

Decision hidden here: what counts as "the code was said". Astra transcribes; this module decides, so a sampled
transcript never decides a verdict on its own (the model proposes, code decides). A transcript must hold exactly one
code, and it must be the task's: a list of codes recited in the hope that one matches is not the code.
"""

from __future__ import annotations

import re
import secrets
import unicodedata
from collections.abc import Collection
from typing import Final, Literal

# Two lists of words that sound unlike each other in a noisy room: 71 x 8 recognised, 64 x 8 = 512 handed out. No two open tasks share one
# (service.create_task redraws), and the task's window bounds how long a code is worth anything.
WORDS: Final[tuple[str, ...]] = (
    "amber", "anchor", "basil", "birch", "canyon", "cobalt", "copper", "coral",
    "crimson", "falcon", "harbor", "ivory", "jade", "juniper", "lantern", "maple",
    "meadow", "olive", "onyx", "orchid", "pearl", "pepper", "raven", "ruby",
    "saffron", "scarlet", "silver", "summit", "thistle", "topaz", "violet", "walnut",
    # added 2026-12-17 so one caller cannot hold every code: 64 issued words x 8 numbers = 512 codes
    "apple", "bamboo", "banjo", "button", "cactus", "candle", "castle", "cedar",
    "cherry", "comet", "dolphin", "dragon", "eagle", "garden", "glacier", "helmet",
    "igloo", "jungle", "kettle", "koala", "lemon", "lobster", "magnet", "muffin",
    "nectar", "orbit", "panda", "parrot", "pretzel", "rabbit", "rocket", "tiger",
    "trumpet", "tulip", "turtle", "volcano", "wagon", "wizard", "zebra",
)  # fmt: skip
NUMBERS: Final[tuple[str, ...]] = ("two", "three", "four", "five", "six", "seven", "eight", "nine")
# Recognised in a transcript (so an old clip's code is still caught as the wrong one), but never handed out: each was
# misheard in testing ("pearl" as "bell", "jade" as "J", "copper six" as "top proceedings", "ivory four" as "I worry
# for") or sounds like common words ("onyx", "thistle", "coral").
UNCLEAR: Final[frozenset[str]] = frozenset({"jade", "pearl", "copper", "ivory", "onyx", "thistle", "coral"})
ISSUED: Final[tuple[str, ...]] = tuple(w for w in WORDS if w not in UNCLEAR)  # 64 words x 8 numbers = 512 codes
_DIGITS: Final = {str(i): w for i, w in enumerate(("zero", "one", *NUMBERS))}

Match = Literal["heard", "wrong_code", "several_codes", "not_heard"]


def new_code(taken: Collection[str] = ()) -> str | None:
    """A fresh code such as "amber four", from the platform CSPRNG, unlike every code in `taken`; None if all are."""
    free = [f"{w} {n}" for w in ISSUED for n in NUMBERS if f"{w} {n}" not in taken]
    return secrets.choice(free) if free else None


def normalise(text: str) -> list[str]:
    """Lowercase words, accents and punctuation removed; a lone digit spelled out ("4" -> "four", "44" stays "44")."""
    folded = unicodedata.normalize("NFKD", text)
    folded = "".join(c for c in folded if not unicodedata.combining(c)).lower()
    tokens: list[str] = re.findall(r"[a-z]+|\d+", folded)
    return [_DIGITS.get(t, t) for t in tokens]


def pairs(transcript: str) -> list[str]:
    """Every code-shaped pair in a transcript, in order: a code word directly followed by a number word."""
    got = normalise(transcript)
    return [f"{a} {b}" for a, b in zip(got, got[1:], strict=False) if a in WORDS and b in NUMBERS]


def is_valid(code: str) -> bool:
    return pairs(code) == [" ".join(normalise(code))]


def match(code: str, transcript: str) -> tuple[Match, str | None]:
    """How the transcript relates to the task's code, and the other code heard when it is a different one."""
    want = " ".join(normalise(code))
    found = set(pairs(transcript))
    if found == {want}:
        return "heard", None
    if len(found) > 1:
        return "several_codes", None
    if len(found) == 1:
        return "wrong_code", found.pop()
    return "not_heard", None


def heard(code: str, transcript: str) -> bool:
    return match(code, transcript)[0] == "heard"
