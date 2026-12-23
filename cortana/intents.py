"""Instant answers for the most common commands, without waiting for the model.

On a laptop CPU the model writes about 5 words a second, so "open Spotify"
through the model takes several seconds. Commands that match one of these
strict patterns run immediately instead -- through the same safety gate and
audit log as everything else. Anything that doesn't match exactly goes to
the model, so a miss here costs nothing.
"""
from __future__ import annotations

import re

from .tools import apps
from .tools.catalog import _DOMAIN
from .tools.productivity import safe_eval
from .registry import ToolError

_POLITE = re.compile(r"^(?:(?:hey|ok|okay|please|can you|could you|would you|will you)\s+)+|"
                     r"[\s,]*(?:please|thanks|thank you|for me|now)?[\s.!?]*$", re.I)


def _clean(text: str) -> str:
    t = text.strip().lower()
    for _ in range(2):
        t = _POLITE.sub("", t).strip()
    return t


R = re.compile
PATTERNS: list[tuple[re.Pattern, object]] = [
    (R(r"^(?:what(?:'s| is) the time|what time is it|tell me the time|time)$"), ("get_datetime", {})),
    (R(r"^(?:what(?:'s| is) (?:the |today's )?date(?: today)?|what day is (?:it|today))$"), ("get_datetime", {})),
    (R(r"^(?:(?:turn|crank) (?:the )?(?:volume|it|sound) up|volume up|louder|increase (?:the )?volume)$"),
     ("media", {"action": "volume_up"})),
    (R(r"^(?:(?:turn )?(?:the )?(?:volume|it|sound) down|volume down|quieter|softer|decrease (?:the )?volume)$"),
     ("media", {"action": "volume_down"})),
    (R(r"^(?:set (?:the )?)?volume (?:to |at )?(\d{1,3})(?: ?%| percent)?$"),
     lambda m: ("media", {"action": "set_volume", "level": int(m[1])})),
    (R(r"^(?:mute|mute (?:the )?(?:sound|volume|audio))$"), ("media", {"action": "mute"})),
    (R(r"^(?:unmute|unmute (?:the )?(?:sound|volume|audio))$"), ("media", {"action": "unmute"})),
    (R(r"^(?:pause|play|resume|stop the music|pause (?:the )?(?:music|song|video)|play (?:the )?music|resume (?:the )?music)$"),
     ("media", {"action": "play_pause"})),
    (R(r"^(?:next|skip|next (?:song|track)|skip (?:this )?(?:song|track)?)$"), ("media", {"action": "next"})),
    (R(r"^(?:previous|previous (?:song|track)|last (?:song|track)|go back a (?:song|track))$"),
     ("media", {"action": "previous"})),
    (R(r"^(?:take a |grab a )?screenshot$"), ("computer", {"action": "screenshot"})),
    (R(r"^lock (?:the |my )?(?:computer|pc|laptop|screen|machine)$"), ("computer", {"action": "lock"})),
    (R(r"^(?:set |start )?(?:a )?timer (?:for )?(\d+(?:\.\d+)?) ?(seconds?|secs?|minutes?|mins?|hours?)$"),
     lambda m: ("reminders", {"action": "timer", "minutes": _minutes(m[1], m[2])})),
    (R(r"^(?:set |start )?(?:a |an )?(\d+(?:\.\d+)?) ?(seconds?|minutes?|hours?)[ -]timer$"),
     lambda m: ("reminders", {"action": "timer", "minutes": _minutes(m[1], m[2])})),
]
_OPEN = R(r"^(?:open|launch|start|run|fire up|bring up)\s+(?:up\s+)?(?:the\s+|my\s+)?(.+?)(?:\s+app(?:lication)?)?$")
_MATH = R(r"^(?:what(?:'s| is)|calculate|compute)\s+([\d\s.+\-*/x×÷^()%]+|[\d.]+\s*(?:plus|minus|times|divided by|multiplied by)\s*[\d.]+|\d+(?:\.\d+)?\s*%\s*of\s*\d+(?:\.\d+)?)$")
_NOT_APPS = R(r"\b(timer|reminder|note|folder|file|document|my|the|a|an|music|song|video)\b")


def _minutes(n: str, unit: str) -> float:
    v = float(n)
    return v / 60 if unit.startswith("s") else v * 60 if unit.startswith("h") else v


def match(text: str) -> tuple[str, dict] | None:
    """(tool name, arguments) for a command that is safe to run without the model."""
    t = _clean(text)
    if not t or len(t) > 80:
        return None
    for pat, action in PATTERNS:
        m = pat.match(t)
        if m:
            return action(m) if callable(action) else (action[0], dict(action[1]))
    m = _MATH.match(t)
    if m:
        try:
            safe_eval(m[1])
            return "calculate", {"expression": m[1].strip()}
        except ToolError:
            return None
    m = _OPEN.match(t)
    if m:
        target = m[1].strip()
        if _DOMAIN.match(target):
            return "browse", {"target": target}
        if not _NOT_APPS.search(target) and apps.resolve_app(target):
            return "open_app", {"name": target}
    return None
