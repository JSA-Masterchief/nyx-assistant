"""Spotting her name in a transcript.

Whisper hears a name in many spellings: Nyx comes back as Nix, Nicks or
Knicks; a longer name like Cortana as Kortana, Cortina, Quartana... Short
names match by sound, long ones by spelling distance. Either way the name
only counts near the start of what was said: "I was reading about Nyx"
doesn't wake her, "Hey Nyx, what's the time" does.
"""
from __future__ import annotations

import difflib
import re

WORD = re.compile(r"[a-z']+")
LEADS = {"hey", "hi", "ok", "okay", "yo", "hello", "oh", "so", "and", "um", "uh"}


def _sound(w: str) -> str:
    """A rough spelling of how a word sounds: nyx, nix, nicks, knicks -> niks."""
    w = w.replace("'", "")
    if w.startswith("kn"):
        w = w[1:]
    return w.replace("ck", "k").replace("x", "ks").replace("y", "i").replace("c", "k")


def _close(w: str, target: str) -> bool:
    if len(target) < 5:                     # short names: too little to compare spellings, compare sounds
        return _sound(w) == _sound(target)
    return len(w) >= 5 and difflib.SequenceMatcher(None, w, target).ratio() >= 0.72


def find_wake(text: str, target: str = "nyx") -> tuple[bool, str]:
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
