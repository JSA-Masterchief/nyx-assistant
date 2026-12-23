"""Spotting "Cortana" in a transcript.

Whisper hears the name in many spellings (Cortana, Kortana, Cortina,
Quartana...). A word counts as the wake word if it is close enough to
"cortana", and only near the start of what was said: "I was reading about
Cortana" doesn't wake her, "Hey Cortana, what's the time" does.
"""
from __future__ import annotations

import difflib
import re

WORD = re.compile(r"[a-z']+")
LEADS = {"hey", "hi", "ok", "okay", "yo", "hello", "oh", "so", "and", "um", "uh"}


def _close(w: str, target: str) -> bool:
    return len(w) >= 5 and difflib.SequenceMatcher(None, w, target).ratio() >= 0.72


def find_wake(text: str, target: str = "cortana") -> tuple[bool, str]:
    """(woke, command after the wake word)."""
    low = (text or "").lower()
    words = [(m.group(), m.start(), m.end()) for m in WORD.finditer(low)]
    for i, (w, s, e) in enumerate(words[:4]):
        if i > 0 and not all(x[0] in LEADS for x in words[:i]):
            break                                     # only greetings may come before the name
        end = None
        if _close(w, target):
            end = e
        elif i + 1 < len(words) and _close(w + words[i + 1][0], target):   # "cor tana"
            end = words[i + 1][2]
        if end is not None:
            rest = (text or "")[end:].strip(" ,.!?-:;")
            return True, rest
    return False, ""
