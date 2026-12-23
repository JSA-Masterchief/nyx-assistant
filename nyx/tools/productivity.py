"""Timers, reminders, notes, a calculator, the clock, and long-term memory."""
from __future__ import annotations

import ast
import datetime as dt
import math
import operator
import re
import time

from ..registry import ToolError
from . import CTX


def _mem():
    if CTX.memory is None:
        raise ToolError("memory isn't available right now")
    return CTX.memory


def _when(ts: float) -> str:
    d = dt.datetime.fromtimestamp(ts)
    day = "today" if d.date() == dt.date.today() else "tomorrow" if d.date() == dt.date.today() + dt.timedelta(1) else d.strftime("%a %d %b")
    return f"{d.strftime('%I:%M %p').lstrip('0')} {day}"


# ------------------------------------------------------------ time

def get_datetime() -> str:
    n = dt.datetime.now()
    return n.strftime("It's %A, %d %B %Y, ") + n.strftime("%I:%M %p").lstrip("0") + "."


_TIME = re.compile(r"^(?:(?P<tomorrow>tomorrow)\s+)?(?:at\s+)?(?:(?P<noon>noon|midday|midnight)|"
                   r"(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?P<ap>a\.?m\.?|p\.?m\.?)?)$")


def parse_at(text: str, now: dt.datetime | None = None) -> dt.datetime:
    """'17:30', '5pm', '5:30 p.m.', 'tomorrow 9am', 'noon' -> the next such moment."""
    now = now or dt.datetime.now()
    m = _TIME.match((text or "").strip().lower())
    if not m:
        raise ToolError(f"I didn't understand the time {text!r}; say something like 5:30 pm")
    if m["noon"]:
        h, mi, ap = (0 if m["noon"] == "midnight" else 12), 0, "x"
    else:
        h, mi, ap = int(m["h"]), int(m["m"] or 0), (m["ap"] or "").replace(".", "")
        if h > 23 or mi > 59 or (ap and not 1 <= h <= 12):
            raise ToolError(f"{text} isn't a valid time")
        if ap == "pm" and h != 12:
            h += 12
        elif ap == "am" and h == 12:
            h = 0
    t = now.replace(hour=h, minute=mi, second=0, microsecond=0)
    if m["tomorrow"]:
        return t + dt.timedelta(days=1)
    if t <= now and not ap and h < 12 and t + dt.timedelta(hours=12) > now:
        return t + dt.timedelta(hours=12)              # "at 5" said at 2pm means 5pm
    return t if t > now else t + dt.timedelta(days=1)


# ------------------------------------------------------------ timers and reminders

def set_timer(minutes: float, label: str = "") -> str:
    if not 0 < minutes <= 24 * 60:
        raise ToolError("timers can run from a few seconds up to a day")
    rid = _mem().add_reminder(f"{label or 'Your'} timer is done", time.time() + minutes * 60)
    span = f"{minutes:g} minute{'s' if minutes != 1 else ''}" if minutes >= 1 else f"{minutes * 60:.0f} seconds"
    return f"Timer {rid} set for {span}."


def set_reminder(text: str, in_minutes: float | None = None, at_time: str = "") -> str:
    if in_minutes:
        due = time.time() + in_minutes * 60
    elif at_time:
        due = parse_at(at_time).timestamp()
    else:
        raise ToolError("tell me when: in some minutes, or at a time")
    rid = _mem().add_reminder(text, due)
    return f"Reminder {rid} set for {_when(due)}: {text}."


def list_reminders() -> str:
    rs = _mem().pending_reminders()
    if not rs:
        return "No reminders or timers are set."
    return "\n".join(f"#{r.id} {_when(r.due)}: {r.text}" for r in rs)


def cancel_reminder(id: float) -> str:  # noqa: A002
    if _mem().cancel_reminder(int(id)):
        return f"Cancelled reminder {int(id)}."
    raise ToolError(f"there's no active reminder number {int(id)}")


# ------------------------------------------------------------ notes

def add_note(text: str) -> str:
    return f"Saved note {_mem().add_note(text)}."


def list_notes() -> str:
    ns = _mem().notes()
    if not ns:
        return "You have no notes."
    return "\n".join(f"#{i} ({dt.datetime.fromtimestamp(c):%d %b}): {t}" for i, t, c in ns)


# ------------------------------------------------------------ memory

def remember(fact: str) -> str:
    _mem().remember(fact)
    return f"I'll remember that: {fact}."


def recall(query: str) -> str:
    hits = _mem().recall(query)
    return "\n".join(f"- {t}" for _, t in hits) if hits else "I don't have anything remembered about that."


def _describe_forget(a: dict) -> str:
    hits = _mem().matching_facts(a.get("query", ""))
    if not hits:
        return f"Forget anything about {a.get('query')}? (nothing matches)"
    return "Forget " + "; ".join(t for _, t in hits[:4]) + ("..." if len(hits) > 4 else "") + "?"


def forget(query: str) -> str:
    hits = _mem().matching_facts(query)
    if not hits:
        raise ToolError(f"nothing remembered matches {query}")
    _mem().forget([i for i, _ in hits])
    return f"Forgot {len(hits)} thing{'s' if len(hits) != 1 else ''}."


# ------------------------------------------------------------ calculator

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log,
          "log10": math.log10, "log2": math.log2, "exp": math.exp, "abs": abs, "round": round,
          "floor": math.floor, "ceil": math.ceil, "factorial": math.factorial}
_CONST = {"pi": math.pi, "e": math.e, "tau": math.tau}


def safe_eval(expr: str) -> float:
    """Arithmetic only. No names, attributes, calls outside a fixed list, or huge powers."""
    s = expr.lower().replace("^", "**").replace("×", "*").replace("÷", "/").replace(",", "")
    s = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*of\s*", r"(\1/100)*", s)
    s = re.sub(r"(?<=[\d)])\s*x\s*(?=[\d(])", "*", s)
    s = re.sub(r"\b(plus)\b", "+", s); s = re.sub(r"\b(minus)\b", "-", s)          # noqa: E702
    s = re.sub(r"\b(times|multiplied by)\b", "*", s); s = re.sub(r"\b(divided by|over)\b", "/", s)  # noqa: E702
    if len(s) > 200:
        raise ToolError("that expression is too long")
    try:
        tree = ast.parse(s.strip(), mode="eval")
    except SyntaxError:
        raise ToolError(f"I can't calculate {expr!r}")

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.Name) and n.id in _CONST:
            return _CONST[n.id]
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > 1000 or abs(a) > 1e6):
                raise ToolError("that power is too large")
            return _OPS[type(n.op)](a, b)
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS
                and not n.keywords and len(n.args) <= 2):
            args = [ev(a) for a in n.args]
            if n.func.id == "factorial" and (args[0] > 500 or args[0] != int(args[0])):
                raise ToolError("factorial needs a whole number up to 500")
            return _FUNCS[n.func.id](*([int(args[0])] if n.func.id == "factorial" else args))
        raise ToolError(f"I can only do arithmetic, and {expr!r} has something else in it")

    try:
        return ev(tree)
    except ZeroDivisionError:
        raise ToolError("that divides by zero")
    except (OverflowError, ValueError) as e:
        raise ToolError(f"that can't be calculated ({e})")


def calculate(expression: str) -> str:
    v = safe_eval(expression)
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        v = int(v)
    return f"{expression} = {round(v, 10) if isinstance(v, float) else v}"
