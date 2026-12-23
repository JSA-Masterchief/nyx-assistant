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

_POLITE = re.compile(r"^(?:(?:hey|ok|okay|please|pls|plz|can you|can u|could you|could u|would you|will you|"
                     r"i want you to|i need you to|go ahead and|just)\s+)+|"
                     r"[\s,]*(?:please|pls|plz|thanks|thank you|thx|for me|now|rn|right now|asap|quickly|real quick)?[\s.!?]*$", re.I)


def _clean(text: str) -> str:
    t = text.strip().lower()
    t = re.sub(r"(\d)\s*(?:percent|per cent)\b", r"\1%", t)          # "15 percent of" -> "15% of"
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
    (R(r"^remind me (?:to |about )?(.+?) in (\d+(?:\.\d+)?) ?(seconds?|secs?|minutes?|mins?|hours?|hrs?)$"),
     lambda m: ("reminders", {"action": "remind", "text": m[1], "minutes": _minutes(m[2], m[3])})),
    (R(r"^remind me (?:to |about )?(.+?) at (\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?|noon|midnight)$"),
     lambda m: ("reminders", {"action": "remind", "text": m[1], "at_time": m[2]})),
    (R(r"^remind me in (\d+(?:\.\d+)?) ?(seconds?|minutes?|mins?|hours?) (?:to |about )?(.+)$"),
     lambda m: ("reminders", {"action": "remind", "text": m[3], "minutes": _minutes(m[1], m[2])})),
    (R(r"^(?:switch to it|go to it|show me|show it|take me there|take me to it|(?:switch|go|jump) to (?:that|this|the) (?:tab|video|song|one))$"),
     ("browser_tab", {"action": "switch", "title": "that"})),
    (R(r"^(?:switch|go|jump|take me) (?:back )?to (?:the )?tab (?:playing|with|that has|that's playing) (.+)$"),
     lambda m: ("browser_tab", {"action": "switch", "title": m[1]})),
    (R(r"^(?:switch|go|jump|take me) (?:back )?to (?:my |the )?(.+?) tab$"),
     lambda m: ("browser_tab", {"action": "switch", "title": m[1]})),
    (R(r"^(?:switch|go|jump|take me) (?:back )?to (?:my |the )?(.+?)(?: window| app)?$"),
     lambda m: ("window", {"action": "focus", "name": m[1]})),
    (R(r"^(minimi[sz]e|maximi[sz]e) (?:my |the )?(.+?)(?: window)?$"),
     lambda m: ("window", {"action": "minimize" if m[1].startswith("mini") else "maximize", "name": m[2]})),
    (R(r"^(?:play|put on|stream) (.+?) (?:on|from|in|using) (youtube|spotify)$"), lambda m: ("play", {"query": m[1], "where": m[2]})),
    (R(r"^(?:put (?:some |on some )?music on|put on some music|play (?:some )?music|play something(?: nice| chill| good)?)$"),
     ("play", {"query": "chill lofi music mix", "where": "youtube"})),
    (R(r"^(?:i want to listen to|i wanna listen to|let me hear|play me|put on|play) (?!it$|that$|this$|something|music$|some music$)(.{2,80})$"),
     lambda m: ("play", {"query": re.sub(r"^(the song|song|the track|track)\s+", "", m[1]), "where": "youtube"})),
    (R(r"^(?:turn on |switch to |enable )?dark mode(?: on)?$"), ("settings", {"what": "dark_mode"})),
    (R(r"^(?:turn on |switch to |enable )?light mode(?: on)?$|^dark mode off$"), ("settings", {"what": "light_mode"})),
    (R(r"^open (?:my |the )?(?:latest|last|newest|most recent) download(?:ed file)?$"), ("files", {"action": "latest_download"})),
    (R(r"^(?:what(?:'s| is) (?:in )?the |the |today's |latest |any )?(?:news|headlines)(?: today)?$"), ("news", {})),
    (R(r"^(?:what(?:'s| is) (?:happening|going on|new) (?:in|with) (?:the )?(.+?)(?: world| today)?|(?:news|headlines) (?:about|on|in) (.+)|(.+?) (?:news|headlines))$"),
     lambda m: ("news", {"topic": (m[1] or m[2] or m[3]).strip()})),
    (R(r"^type (.+?) (?:in|into) (?:the |my )?(.+?)(?: app| window)?$"),
     lambda m: ("keyboard", {"action": "type", "text": m[1].strip("'\" "), "app": m[2]})),
    (R(r"^(?:how many|what|which|list(?: my)?|count(?: my)?|show(?: me)?(?: my)?)\s*(?:tabs?)(?: (?:do i have|are|have i got|i have))?(?: open| opened)?(?: (?:in|on) (?:my |the )?(?:browser|brave|chrome|edge))?$"),
     ("system_status", {"what": "tabs"})),
    (R(r"^(?:what(?:'s| is| are)?|which|list|show(?: me)?) (?:apps?|windows?|programs?)(?: are| do i have)? (?:open|running)$"),
     ("system_status", {"what": "windows"})),
    (R(r"^(?:battery|how(?:'s| is) (?:my |the )?battery|what(?:'s| is) (?:my |the )?battery(?: level)?)$"),
     ("system_status", {"what": "battery"})),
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
