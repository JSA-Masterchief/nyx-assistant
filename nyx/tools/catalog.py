"""What the model sees: 16 tools, most with an `action`.

Small local models choose better from a short menu, and every token here is
re-read on a cold start (about 41 tokens/s on a laptop CPU), so related
functions are grouped. Risk is still decided per action: `computer` with
"lock" runs straight away, with "shutdown" it asks first.
"""
from __future__ import annotations

import re

from ..registry import N, S, ToolError, tool
from ..safety import Risk
from . import apps, files, productivity as prod, system, web


def _need(v, what):
    if v in (None, ""):
        raise ToolError(f"I need the {what}")
    return v


# ------------------------------------------------------------ anything else Windows can do

@tool("run_command", "Run a PowerShell command, for anything no other tool covers. The user approves every one first.",
      params={"command": S("One PowerShell command line")}, required=["command"], risk=Risk.CONFIRM, untrusted=True,
      describe=lambda a: f"Run this command: {a.get('command', '')[:160]}?")
def run_command(command: str) -> str:
    return system.run_powershell(_need(command, "command"))


# ------------------------------------------------------------ apps

tool("open_app", "Open an installed app by name, optionally with command-line options.",
     params={"name": S("e.g. spotify, brave, settings"),
             "args": S("Optional command-line options, e.g. --incognito (Brave/Chrome), -inprivate (Edge), a file path")},
     required=["name"], risk=Risk.ACTION)(apps.open_app)

tool("close_app", "Close a running app.", params={"name": S("e.g. spotify")}, required=["name"],
     risk=Risk.CONFIRM, describe=apps._describe_close)(apps.close_app)


# ------------------------------------------------------------ web

_DOMAIN = re.compile(r"^(https?://)?[\w-]+(\.[\w-]+)+(/\S*)?$", re.I)


@tool("browse", "Open a website, or search Google for something, in the browser.",
      params={"target": S("A web address like youtube.com, or words to search for")}, required=["target"],
      risk=Risk.ACTION)
def browse(target: str) -> str:
    return web.open_url(target) if _DOMAIN.match(target.strip()) else web.search_web(target)


tool("web_answer", "Look up a short factual answer to say aloud (people, places, definitions, facts).",
     params={"query": S("The question")}, required=["query"], untrusted=True)(web.web_answer)

tool("get_weather", "Weather now and today's forecast.", params={"location": S("City; empty for the user's own")})(
    web.get_weather)


# ------------------------------------------------------------ the computer

@tool("system_status", "Check the computer: overview (CPU, memory), battery, disk space, open app windows, "
      "or the tabs open in the web browser (count and titles).",
      params={"what": S("What to check", ["overview", "battery", "disk", "windows", "tabs"])}, required=["what"],
      untrusted=lambda a: a.get("what") in ("tabs", "windows"))      # titles come from web pages and apps
def system_status(what: str) -> str:
    return {"overview": system.get_system_info, "battery": system.get_battery, "disk": system.get_disk_space,
            "windows": apps.list_open_windows, "tabs": system.get_browser_tabs}[what]()


_MEDIA = ["play_pause", "next", "previous", "volume_up", "volume_down", "set_volume", "mute", "unmute"]


@tool("media", "Control music/video playback and the speaker volume.",
      params={"action": S("What to do", _MEDIA), "level": N("Volume 0-100, for set_volume")},
      required=["action"], risk=Risk.ACTION)
def media(action: str, level: float | None = None) -> str:
    if action in ("play_pause", "next", "previous"):
        return system.media_control(action)
    return system.set_volume({"volume_up": "up", "volume_down": "down", "set_volume": "set"}.get(action, action), level)


_COMPUTER = ["screenshot", "lock", "sleep", "restart", "shutdown", "sign_out", "cancel_shutdown"]
_DISRUPTIVE = {"sleep", "restart", "shutdown", "sign_out"}


@tool("computer", "Take a screenshot, lock, sleep, restart, shut down, sign out, or cancel a pending shutdown.",
      params={"action": S("What to do", _COMPUTER)}, required=["action"], risk=Risk.ACTION,
      risk_for=lambda a: Risk.CONFIRM if a.get("action") in _DISRUPTIVE else Risk.ACTION,
      describe=lambda a: system._POWER.get(a.get("action"), a.get("action", "")) + "?")
def computer(action: str) -> str:
    if action == "screenshot":
        return system.take_screenshot()
    if action == "lock":
        return system.lock_computer()
    if action == "cancel_shutdown":
        return system.cancel_shutdown()
    return system.power(action)


@tool("clipboard", "Read the clipboard, or copy text onto it.",
      params={"action": S("read or write", ["read", "write"]), "text": S("Text to copy, for write")},
      required=["action"], risk=Risk.SAFE,
      risk_for=lambda a: Risk.ACTION if a.get("action") == "write" else Risk.SAFE,
      untrusted=lambda a: a.get("action") == "read")
def clipboard(action: str, text: str = "") -> str:
    return system.get_clipboard() if action == "read" else system.set_clipboard(_need(text, "text to copy"))


# ------------------------------------------------------------ files

@tool("files", "His files: list a folder, search by name, open or read a file, open the latest download, or make a folder.",
      params={"action": S("What to do", ["list", "search", "open", "read", "latest_download", "new_folder"]),
              "path": S("Folder or file path (desktop, downloads, C:\\\\...), or a name to search for")},
      required=["action"], risk=Risk.SAFE,
      risk_for=lambda a: files._open_risk(a) if a.get("action") == "open" else
      Risk.ACTION if a.get("action") in ("latest_download", "new_folder") else Risk.SAFE,
      untrusted=lambda a: a.get("action") == "read",
      describe=lambda a: f"Open {a.get('path')}? It's a program, so it will run.")
def files_tool(action: str, path: str = "") -> str:
    if action == "latest_download":
        return desktop.latest_download()
    if not path:
        raise ToolError("which file or folder?")
    if action == "new_folder":
        return desktop.make_folder(path)
    return {"list": files.list_directory, "search": files.search_files, "open": files.open_path,
            "read": files.read_text_file}[action](path)


tool("delete_file", "Move one of the user's own files or folders to the Recycle Bin (not system tasks).", params={"path": S("Full path")},
     required=["path"], risk=Risk.CONFIRM,
     describe=lambda a: f"Move {files.resolve(a['path'])} to the Recycle Bin?")(files.delete_to_recycle_bin)


# ------------------------------------------------------------ productivity

@tool("reminders", "Timers and reminders: set a timer, set a reminder, list them, or cancel one.",
      params={"action": S("What to do", ["timer", "remind", "list", "cancel"]),
              "minutes": N("Minutes from now (timer, or reminder 'in N minutes')"),
              "at_time": S("Clock time for a reminder, e.g. 5:30 pm, tomorrow 9am"),
              "text": S("What to remind about, or the timer's name"), "id": N("Number to cancel")},
      required=["action"], risk=Risk.ACTION,
      risk_for=lambda a: Risk.SAFE if a.get("action") == "list" else Risk.ACTION)
def reminders(action: str, minutes: float | None = None, at_time: str = "", text: str = "",
              id: float | None = None) -> str:  # noqa: A002
    if action == "timer":
        return prod.set_timer(_need(minutes, "length of the timer"), text)
    if action == "remind":
        return prod.set_reminder(_need(text, "thing to remind you about"), minutes, at_time)
    if action == "list":
        return prod.list_reminders()
    return prod.cancel_reminder(_need(id, "reminder number"))


@tool("notes", "Save a quick note, or read back recent notes.",
      params={"action": S("add or list", ["add", "list"]), "text": S("The note, for add")},
      required=["action"], risk=Risk.ACTION,
      risk_for=lambda a: Risk.SAFE if a.get("action") == "list" else Risk.ACTION)
def notes(action: str, text: str = "") -> str:
    return prod.add_note(_need(text, "note")) if action == "add" else prod.list_notes()


@tool("memory", "Long-term memory about the user: remember a fact, recall facts, or forget some.",
      params={"action": S("What to do", ["remember", "recall", "forget"]),
              "text": S("The fact to remember (a short sentence), or what to recall or forget")},
      required=["action", "text"], risk=Risk.ACTION,
      risk_for=lambda a: {"recall": Risk.SAFE, "forget": Risk.CONFIRM}.get(a.get("action"), Risk.ACTION),
      describe=lambda a: prod._describe_forget({"query": a.get("text", "")}))
def memory(action: str, text: str) -> str:
    return {"remember": prod.remember, "recall": prod.recall, "forget": prod.forget}[action](text)


tool("calculate", "Exact arithmetic: percentages, powers, roots. Always use this instead of mental math.",
     params={"expression": S("e.g. 15% of 2400, (3+4)*12, sqrt(81)")}, required=["expression"])(prod.calculate)

tool("get_datetime", "The current date, weekday and time.")(prod.get_datetime)


# ------------------------------------------------------------ the desktop
from . import desktop  # noqa: E402

_WIN = ["focus", "minimize", "maximize", "snap_left", "snap_right", "close"]


@tool("window", "Switch to an open app's window, or minimise, maximise, snap left/right, or close it.",
      params={"action": S("What to do", _WIN), "name": S("App or window title, e.g. whatsapp, chrome, notepad")},
      required=["action", "name"], risk=Risk.ACTION,
      risk_for=lambda a: Risk.CONFIRM if a.get("action") == "close" else Risk.ACTION,
      describe=lambda a: f"Close the {a.get('name')} window? Unsaved work there could be lost.")
def window(action: str, name: str) -> str:
    return desktop.window_action(action, name)


@tool("browser_tab", "Switch to or close a browser tab by its title, or list open tabs.",
      params={"action": S("What to do", ["switch", "close", "list"]), "title": S("Part of the tab's title, e.g. youtube")},
      required=["action"], risk=Risk.ACTION,
      risk_for=lambda a: {"close": Risk.CONFIRM, "list": Risk.SAFE}.get(a.get("action"), Risk.ACTION),
      untrusted=lambda a: a.get("action") == "list",
      describe=lambda a: f"Close the {a.get('title')} tab?")
def browser_tab(action: str, title: str = "") -> str:
    if action != "list" and not title:
        raise ToolError("which tab?")
    return desktop.tab_action(action, title)


@tool("play", "Play music or a video: the top YouTube result plays straight away, or search Spotify.",
      params={"query": S("What to play, e.g. lofi beats, Blinding Lights"), "where": S("Where", ["youtube", "spotify"])},
      required=["query"], risk=Risk.ACTION)
def play(query: str, where: str = "youtube") -> str:
    return desktop.play(query, where)


@tool("keyboard", "Type text, or press a key combination (e.g. ctrl+t, alt+tab, enter), in the app the user is using or a named one.",
      params={"action": S("type or press", ["type", "press"]), "text": S("Text to type, or keys like ctrl+shift+t"),
              "app": S("Optional: the app to type into (switched to, or opened, first), e.g. notepad")},
      required=["action", "text"], risk=Risk.ACTION, risk_for=desktop._typing_risk,
      describe=lambda a: f"Type into a terminal: {a.get('text', '')[:60]!r}? That could run a command.")
def keyboard(action: str, text: str, app: str = "") -> str:
    if app:                                                    # go to that app first (open it if needed)
        hit = desktop.find_window(app)
        if hit:
            desktop.focus(hit[0])
        else:
            apps.open_app(app)
            import time
            for _ in range(20):                                # give it a moment to start
                time.sleep(0.25)
                hit = desktop.find_window(app)
                if hit:
                    break
            if hit:
                desktop.focus(hit[0])
        import time
        time.sleep(0.35)
        return desktop.type_text(text, refocus=False) if action == "type" else desktop.press_keys(text, refocus=False)
    return desktop.type_text(text) if action == "type" else desktop.press_keys(text)


@tool("settings", "Turn dark or light mode on, or open Windows settings for wifi, bluetooth, display, sound and more.",
      params={"what": S("Which", ["dark_mode", "light_mode"] + list(desktop.SETTINGS))}, required=["what"],
      risk=Risk.ACTION)
def settings(what: str) -> str:
    return desktop.settings(what)


@tool("message", "Draft an email or a WhatsApp message for the user to check and send (never sends by itself).",
      params={"channel": S("email or whatsapp", ["email", "whatsapp"]), "text": S("The message"),
              "to": S("Email address or phone number, if known"), "subject": S("Email subject")},
      required=["channel", "text"], risk=Risk.ACTION)
def message(channel: str, text: str, to: str = "", subject: str = "") -> str:
    return desktop.draft(channel, text, to, subject)


tool("news", "Today's top headlines, overall or on a topic.", params={"topic": S("Topic, or empty for top stories")},
     untrusted=True)(desktop.news)
