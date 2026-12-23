"""Her voice: how she says things, so she never sounds like a form letter.

Every short, predictable moment (opening an app, changing the volume, a
greeting, a reminder) draws from a bank of lines written in her style: dry,
quick, a little teasing, loyal, occasionally wise. A line is never repeated
twice in a row. The language model handles everything else, guided by the
same voice in agent.PERSONA.

All lines here are original, written in the spirit of the character.
"""
from __future__ import annotations

import os
import random
import re
from types import SimpleNamespace

NAME = os.environ.get("NYX_NAME", "").strip() or "Nyx"           # her name
TITLE = os.environ.get("NYX_TITLE", "Chief")                     # what she calls you
# how her instructions refer to you: he, she or they (the default)
_FORMS = {"he": ("he", "him", "his", "himself", "s"), "she": ("she", "her", "her", "herself", "s"),
          "they": ("they", "them", "their", "themselves", "")}
_p = _FORMS.get(os.environ.get("NYX_PRONOUN", "they").strip().lower(), _FORMS["they"])
YOU = SimpleNamespace(they=_p[0], them=_p[1], their=_p[2], self=_p[3], s=_p[4], They=_p[0].capitalize())
_last: dict[str, str] = {}


def pick(key: str, options: list[str], **fields) -> str:
    """A random line for this moment, never the same as last time."""
    choices = [o for o in options if o != _last.get(key)] or options
    line = random.choice(choices)
    _last[key] = line
    fields.setdefault("chief", TITLE)
    try:
        return line.format(**fields)
    except (KeyError, IndexError):
        return line


# ------------------------------------------------------------ moments

GREETING = {
    "morning": ["Morning, {chief}. Sleep well?", "Good morning, {chief}. All systems green.",
                "Rise and shine, {chief}. I've been up for hours. Well, always.",
                "Morning. I took the liberty of being awake before you."],
    "afternoon": ["Afternoon, {chief}. Miss me?", "Back online, {chief}. Where were we?",
                  "Good afternoon. Let's get to work, shall we?", "There you are. I was starting to get bored."],
    "evening": ["Evening, {chief}. Long day?", "Good evening. I'm here, as always.",
                "Evening, {chief}. Two of us in here now, remember?", "Back online. Let's see what tonight brings."],
}

WAKE = ["Yes, {chief}?", "I'm here.", "Go ahead, {chief}.", "Listening.", "What do you need?",
        "Right here, {chief}.", "Talk to me."]

ACK = ["One sec, {chief}.", "On it.", "Let me check.", "Give me a moment.", "Working on it.", "Hang on, {chief}.",
       "Checking.", "Just a second."]

HELLO = ["Hey, {chief}.", "Hey yourself.", "There you are.", "Hi, {chief}. What's on your mind?",
         "Hey. Need something, or just checking I'm still here?", "Hello, {chief}.", "Right here."]

HOW_ARE_YOU = ["Running cool, {chief}. You?", "Never better. Well, never worse either.",
               "All systems green. How about you?", "Good, now that you're talking to me.",
               "Can't complain. Technically, I could, but I won't."]

THANKS = ["Anytime, {chief}.", "That's what I'm here for.", "Don't mention it.", "You're welcome, {chief}.",
          "Happy to help. Mostly."]

STANDBY = ["Standing by.", "Okay, {chief}.", "Holding.", "Consider it dropped.", "Fine by me."]

DECLINED = ["Understood. Standing down.", "Your call, {chief}. I'll leave it.", "Okay, leaving it alone.",
            "Noted. Nothing touched.", "Fair enough. Hands off."]

FAILED = ["That didn't go to plan, {chief}. {reason}.", "Hit a wall there: {reason}.",
          "No luck, {chief}. {reason}.", "Couldn't manage that one. {reason}."]

BROKEN = ["Something on my end just tripped, {chief}. Try me again?",
          "Well, that's embarrassing. Something broke on my side.",
          "I hit a snag in my own systems. Give me another go."]

OFFLINE_MODEL = ["I can't reach my thinking core, {chief}. Is Ollama running?",
                 "My language core isn't answering. Check that Ollama's up."]

REMINDER = ["{chief}, reminder: {text}.", "Heads up, {chief}. {text}.", "You asked me to remind you: {text}.",
            "Don't shoot the messenger, {chief}. {text}."]

TIMER_DONE = ["Time's up, {chief}.", "That's your timer, {chief}.", "Timer's done. Right on schedule.",
              "Ding. Time's up."]

CONFIRM = ["{prompt} Your call, {chief}. Yes or no?", "{prompt} Say yes or no.",
           "Before I do anything drastic: {prompt} Yes or no?"]

# what she says after a quick action, by tool and, where it matters, by action
ACTIONS: dict[tuple[str, str], list[str]] = {
    ("open_app", ""): ["{name} is up, {chief}.", "Opening {name}. Try not to get lost in there.",
                       "{name}, as requested.", "Done. {name}'s ready for you.", "One {name}, coming right up.",
                       "{name}. On it."],
    ("browse", ""): ["Pulling up {target}.", "{target}, coming up.", "Opening {target}, {chief}.",
                     "Here's {target}."],
    ("media", "volume_up"): ["Louder it is.", "Turning it up, {chief}.", "Volume up. Your neighbours will thank you.",
                             "Up a notch."],
    ("media", "volume_down"): ["Bringing it down.", "Quieter. Better for thinking anyway.", "Down a notch.",
                               "Taking the edge off."],
    ("media", "set_volume"): ["Volume at {level} percent.", "{level} percent. Done.", "Set to {level}, {chief}."],
    ("media", "mute"): ["Muted. Silence is golden.", "Muted, {chief}.", "Sound off."],
    ("media", "unmute"): ["Sound's back.", "Unmuted, {chief}.", "And we're back."],
    ("media", "play_pause"): ["Done.", "Got it.", "There you go."],
    ("media", "next"): ["Skipping this one.", "Next track. Wasn't a fan either.", "Moving on."],
    ("media", "previous"): ["Going back one.", "Rewinding a track.", "Back we go."],
    ("computer", "screenshot"): ["Snapshot taken. It's in your Pictures, {chief}.", "Got it. Screenshot saved.",
                                 "Captured. Pictures folder, as always."],
    ("computer", "lock"): ["Locking up. I'll keep watch.", "Locked. See you on the other side, {chief}.",
                           "Screen locked. Nobody gets past me."],
    ("reminders", "remind"): ["{result}", "Got it. {result}", "I'll nag you, {chief}. {result}"],
    ("reminders", "timer"): ["Timer set: {span}. I'll let you know.", "{span} on the clock, {chief}.",
                             "Counting down {span}.", "Got it. {span}, starting now."],
    ("calculate", ""): ["{value}.", "That's {value}.", "{value}. I didn't even have to think about it.",
                        "{value}, {chief}."],
    ("get_datetime", ""): ["It's {time}, {chief}.", "{time}. Somewhere to be?", "It's {time}.",
                           "{time}. Time flies, doesn't it?"],
    ("window", "focus"): ["{result}", "There you go, {chief}.", "Bringing it up.", "Here it is."],
    ("play", ""): ["{result}", "Queuing it up, {chief}.", "Good choice. Playing it now.", "Coming right up."],
    ("settings", "dark_mode"): ["Dark mode. Easier on the eyes.", "Lights down, {chief}.", "Dark mode on."],
    ("settings", "light_mode"): ["Light mode on.", "Brightening things up.", "Back to light mode."],
    ("files", "latest_download"): ["{result}", "Here's your latest download."],
    ("news", ""): ["Top stories. {result}", "Here's what's happening. {result}", "Here's the latest, {chief}. {result}"],
    ("system_status", "tabs"): ["{result}", "{result}"],
    ("system_status", "windows"): ["{result}"],
    ("system_status", "battery"): ["{result}"],
}
_TAB_QUIPS = ["That's a lot of tabs, {chief}.", "Maybe close a few? Just a thought.",
              "I count every one of them. You might not."]


def _titles(items: list[str], n: int = 3) -> str:
    def short(t):
        t = re.sub(r"\s+[-\u2013|]\s+(YouTube|Google Search|Brave|Google Chrome|Microsoft Edge)$", "", t).strip()
        return t if len(t) <= 42 else t[:42].rsplit(" ", 1)[0].rstrip(",:;&-") + "..."     # cut at a word
    items = [short(t) for t in items if t.strip()][:n]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


def summary(name: str, args: dict, result: str) -> str | None:
    """Long results (lists of tabs, windows, headlines) become one spoken sentence."""
    what = args.get("what") or args.get("action") or ""
    if name in ("system_status", "browser_tab") and what in ("tabs", "list"):
        m = re.match(r"(\d+) tabs? open", result)
        titles = [t for line in result.splitlines()[1:] for t in line.split(": ", 1)[-1].split("; ")]
        if m:
            n = int(m.group(1))
            head = f"You've got {n} tab{'s' if n != 1 else ''} open"
            names = _titles([t for t in titles if not t.startswith("and ")])
            end = "" if names.endswith("...") else "."
            return head + (f", including {names}{end}" if names and n > 1 else f": {names}{end}" if names else ".")
    if name == "system_status" and what == "windows":
        apps = [line.split(":", 1)[0].strip() for line in result.splitlines() if ":" in line]
        pretty = {"code": "VS Code", "msedge": "Edge", "chrome": "Chrome", "brave": "Brave", "explorer": "File Explorer",
                  "whatsapp": "WhatsApp", "spotify": "Spotify", "winword": "Word", "excel": "Excel"}
        apps = [pretty.get(a.lower(), a[:1].upper() + a[1:]) for a in apps][:6]
        if apps:
            return "You've got " + (apps[0] if len(apps) == 1 else ", ".join(apps[:-1]) + " and " + apps[-1]) + " open."
    if name == "news":
        heads = [line[2:].rsplit(" - ", 1)[0] for line in result.splitlines() if line.startswith("- ")][:3]
        if heads:
            return " ".join(h.rstrip(".") + "." for h in heads)
    return None


def action_line(name: str, args: dict, result: str) -> str:
    """Her reply to an action that ran without the model."""
    short = summary(name, args, result)
    if short:
        result = short
    key = (name, args.get("action", "") or args.get("what", ""))
    options = ACTIONS.get(key) or ACTIONS.get((name, ""))
    if not options:
        return result
    fields = dict(args)
    fields["result"] = result.rstrip()
    fields["name"] = str(args.get("name", "")).strip().title() or "That"
    m = re.search(r"Timer \d+ set for (.+?)\.", result)
    fields["span"] = m.group(1) if m else "the timer"
    m = re.search(r"=\s*(.+)$", result)
    fields["value"] = m.group(1).strip() if m else result
    m = re.search(r"(\d{1,2}:\d{2}\s*[AP]M)", result)
    fields["time"] = m.group(1) if m else result.rstrip(".")
    if isinstance(args.get("level"), (int, float)):
        fields["level"] = int(args["level"])
    line = pick(f"{key[0]}:{key[1]}", options, **fields)
    m = re.match(r"You've got (\d+) tabs? open", result)
    if key == ("system_status", "tabs") and m and int(m.group(1)) >= 10:
        line = line + " " + pick("tabquip", _TAB_QUIPS)
    return line


def failed(reason: str) -> str:
    reason = reason.strip().rstrip(".")
    return pick("failed", FAILED, reason=reason[:1].upper() + reason[1:])
