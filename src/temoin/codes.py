"""The one-time spoken code: how it is made and how a heard phrase is matched to it.

Decision hidden here: what counts as "the code was said". Astra transcribes; this module decides,
so a sampled transcript never decides a verdict on its own (the model proposes, code decides).
"""

from __future__ import annotations

import re
import secrets
import unicodedata

# Two short lists of words that sound unlike each other in a noisy room.
# 16 x 8 = 128 codes; the expiry window, not the code space, carries the security.
WORDS: tuple[str, ...] = (
    "amber",
    "cobalt",
    "copper",
    "coral",
    "crimson",
    "ivory",
    "jade",
    "olive",
    "onyx",
    "pearl",
    "ruby",
    "scarlet",
    "silver",
    "topaz",
    "violet",
    "walnut",
)
NUMBERS: tuple[str, ...] = ("two", "three", "four", "five", "six", "seven", "eight", "nine")
_DIGITS = {str(i): w for i, w in enumerate(("zero", "one", *NUMBERS), start=0)}


def new_code() -> str:
    """A fresh code such as "amber four", from the platform CSPRNG."""
    return f"{secrets.choice(WORDS)} {secrets.choice(NUMBERS)}"


def normalise(text: str) -> list[str]:
    """Lowercase words with accents and punctuation removed and digits spelled out."""
    folded = unicodedata.normalize("NFKD", text)
    folded = "".join(c for c in folded if not unicodedata.combining(c)).lower()
    tokens: list[str] = re.findall(r"[a-z]+|\d", folded)
    return [_DIGITS[t] if t in _DIGITS else t for t in tokens]


def is_valid(code: str) -> bool:
    words = normalise(code)
    return len(words) == 2 and words[0] in WORDS and words[1] in NUMBERS


def heard(code: str, transcript: str) -> bool:
    """True when the code's two words appear next to each other, in order, in the transcript."""
    want = normalise(code)
    got = normalise(transcript)
    return any(got[i : i + len(want)] == want for i in range(len(got) - len(want) + 1))
