"""Doing things on the desktop: windows, browser tabs, keyboard, media,
settings, drafted messages, news, and a few file conveniences."""
from __future__ import annotations

import ctypes
import json
import os
import re
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

from ..registry import ToolError
from . import CTX
from ._win import known_folder

user32 = ctypes.windll.user32 if os.name == "nt" else None
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


# ------------------------------------------------------------ windows

def _windows():
    """Visible top-level windows: (hwnd, title, process name)."""
    import psutil
    import win32gui
    import win32process
    out = []

    def visit(h, _):
        title = win32gui.GetWindowText(h)
        if win32gui.IsWindowVisible(h) and title.strip() and title not in ("Program Manager",):
            try:
                name = psutil.Process(win32process.GetWindowThreadProcessId(h)[1]).name().lower().removesuffix(".exe")
            except psutil.Error:
                return
            if name not in ("electron", "textinputhost"):       # not her own windows
                out.append((h, title, name))
    win32gui.EnumWindows(visit, None)
    return out


def find_window(name: str):
    q = re.sub(r"\s+", " ", name.lower()).strip()
    from .apps import PROCESS_ALIASES
    proc = PROCESS_ALIASES.get(q, q.replace(" ", ""))
    wins = _windows()
    for h, title, pname in wins:                    # by app first, then by window title
        if pname == proc or (len(proc) >= 4 and pname.startswith(proc)):
            return h, title
    for h, title, _ in wins:
        if q in title.lower():
            return h, title
    return None


def focus(hwnd) -> None:
    import win32con
    import win32gui
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    user32.keybd_event(0x12, 0, 0, 0); user32.keybd_event(0x12, 0, 2, 0)   # Alt tap: lets us take the foreground
    win32gui.SetForegroundWindow(hwnd)


def _keys(*vks: int) -> None:
    for vk in vks:
        user32.keybd_event(vk, 0, 0, 0)
    for vk in reversed(vks):
        user32.keybd_event(vk, 0, 2, 0)


def window_action(action: str, name: str) -> str:
    import win32con
    import win32gui
    hit = find_window(name)
    if not hit:
        raise ToolError(f"I don't see a {name} window open")
    h, title = hit
    short = title if len(title) < 40 else title[:37] + "..."
    if action == "focus":
        focus(h); return f"Switched to {short}."
    if action == "minimize":
        win32gui.ShowWindow(h, win32con.SW_MINIMIZE); return f"Minimised {short}."
    if action == "maximize":
        focus(h); win32gui.ShowWindow(h, win32con.SW_MAXIMIZE); return f"Maximised {short}."
    if action in ("snap_left", "snap_right"):
        focus(h); time.sleep(0.15); _keys(0x5B, 0x25 if action == "snap_left" else 0x27)
        return f"Snapped {short} to the {'left' if action == 'snap_left' else 'right'}."
    if action == "close":
        win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0); return f"Closed {short}."
    raise ToolError(f"unknown window action {action}")


# ------------------------------------------------------------ browser tabs

_TAB_PS = r"""
param([string]$Do, [int]$Hwnd = 0, [int]$Index = -1)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]
$T = [System.Windows.Automation.TreeScope]
$wins = $A::RootElement.FindAll($T::Children, (New-Object System.Windows.Automation.PropertyCondition($A::ClassNameProperty, 'Chrome_WidgetWin_1')))
$tab = New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, [System.Windows.Automation.ControlType]::TabItem)
$walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
$out = @()
foreach ($w in $wins) {
  try { $p = (Get-Process -Id $w.Current.ProcessId).ProcessName } catch { continue }
  if ($p -notin 'brave','chrome','msedge','opera','vivaldi') { continue }
  if ($Hwnd -ne 0 -and $w.Current.NativeWindowHandle -ne $Hwnd) { continue }
  $i = 0
  foreach ($t in $w.FindAll($T::Descendants, $tab)) {
    $e = $walker.GetParent($t); $inPage = $false
    while ($e -ne $null -and -not $e.Equals($w)) { if ($e.Current.ControlType -eq [System.Windows.Automation.ControlType]::Document) { $inPage = $true; break }; $e = $walker.GetParent($e) }
    if ($inPage) { continue }
    if ($Do -eq 'dump') {
      $out += [pscustomobject]@{ hwnd = $w.Current.NativeWindowHandle; index = $i; title = $t.Current.Name }
    } elseif ($i -eq $Index) {
      if ($Do -eq 'close') {
        $btn = $t.FindFirst($T::Descendants, (New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)))
        if ($btn) { $btn.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke() }
      } else { $t.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select() }
      'ok'; exit
    }
    $i++
  }
}
if ($Do -eq 'dump') { ConvertTo-Json @($out) -Compress }
"""


def _tab_ps(*args: str) -> str:
    import subprocess
    from ._win import CREATE_NO_WINDOW
    path = Path(os.environ.get("TEMP", ".")) / "nyx_tab.ps1"
    path.write_text(_TAB_PS.strip(), encoding="utf-8")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(path), *args],
                       capture_output=True, text=True, timeout=25, creationflags=CREATE_NO_WINDOW)
    return r.stdout.strip()


_STOP = set("the a an my that this tab tabs one which with is of on in for to and video song playing".split())


def _clean_title(t: str) -> str:
    return re.sub(r"\s+[-\u2013]\s+(Memory usage|Inactive tab|High memory usage|Audio playing|Muted)\b.*$", "", t).strip()


def best_tab(query: str, tabs: list[dict]) -> dict | None:
    """The tab a person most likely means: by words in the title, or the one
    playing audio when they talk about something playing."""
    q = query.lower()
    words = [w for w in re.findall(r"[a-z0-9']+", q) if w not in _STOP]
    def score(t):
        title = t["title"].lower()
        s = sum(2 if w in title else 0 for w in words)
        s += sum(1 for w in words if any(x.startswith(w[:4]) for x in re.findall(r"[a-z0-9']+", title) if len(w) >= 4))
        if re.search(r"\b(playing|music|song|audio)\b", q) and "audio playing" in title:
            s += 3
        return s
    ranked = sorted(tabs, key=score, reverse=True)
    return ranked[0] if ranked and score(ranked[0]) > 0 else None


def tab_action(action: str, title: str) -> str:
    from .system import get_browser_tabs
    if action == "list":
        return get_browser_tabs()
    if re.fullmatch(r"(that|this|it|the|that one|this one)?\s*(tab|video|song|one)?", title.strip().lower()) and CTX.last_opened:
        title = CTX.last_opened                                # "that tab": the one she opened last
    raw = _tab_ps("-Do", "dump")
    tabs = json.loads(raw) if raw else []
    hit = best_tab(title, tabs if isinstance(tabs, list) else [tabs])
    if not hit:
        raise ToolError(f"I couldn't find a tab matching {title}")
    if _tab_ps("-Do", action, "-Hwnd", str(hit["hwnd"]), "-Index", str(hit["index"])) != "ok":
        raise ToolError("that tab moved before I could get to it; try again")
    name = _clean_title(hit["title"])
    if action == "switch":
        focus(hit["hwnd"])
        return f"Switched to the {name} tab."
    return f"Closed the {name} tab."


# ------------------------------------------------------------ keyboard

VK = {"ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "windows": 0x5B, "enter": 0x0D,
      "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "space": 0x20, "backspace": 0x08, "delete": 0x2E,
      "del": 0x2E, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23,
      "pageup": 0x21, "pagedown": 0x22, **{f"f{i}": 0x6F + i for i in range(1, 13)}}


def _to_user_window() -> None:
    """Typing goes to the window the person was using, not to her bar."""
    if CTX.return_focus:
        CTX.return_focus()
        time.sleep(0.25)


def press_keys(keys: str, refocus: bool = True) -> str:
    parts = [k.strip().lower() for k in re.split(r"[+\s]+", keys) if k.strip()]
    codes = []
    for k in parts:
        if k in VK:
            codes.append(VK[k])
        elif len(k) == 1 and k.isalnum():
            codes.append(ord(k.upper()))
        else:
            raise ToolError(f"I don't know the key {k}")
    if refocus:
        _to_user_window()
    _keys(*codes)
    return f"Pressed {'+'.join(parts)}."


class _KI(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _IN(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KI), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_ulong), ("u", _U)]


def type_text(text: str, refocus: bool = True) -> str:
    if len(text) > 2000:
        raise ToolError("that's a lot of text; I type up to 2000 characters at a time")
    if refocus:
        _to_user_window()
    for ch in text:
        for flags in (0x0004, 0x0004 | 0x0002):              # KEYEVENTF_UNICODE, then key up
            inp = _IN(type=1); inp.ki = _KI(0, ord(ch), flags, 0, None)
            user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_IN))
        time.sleep(0.004)
    return f"Typed {len(text)} characters."


def _typing_risk(args: dict):
    """Typing or key presses into a terminal could run commands: that needs a yes."""
    from ..safety import Risk
    try:
        import win32gui
        import win32process
        import psutil
        h = CTX.user_window() if CTX.user_window else win32gui.GetForegroundWindow()
        name = psutil.Process(win32process.GetWindowThreadProcessId(h)[1]).name().lower()
        if name in ("cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "bash.exe", "wsl.exe"):
            return Risk.CONFIRM
    except Exception:
        pass
    return Risk.ACTION


# ------------------------------------------------------------ media

def play(query: str, where: str = "youtube") -> str:
    if where == "spotify":
        os.startfile("spotify:search:" + urllib.parse.quote(query))
        return f"Searching Spotify for {query}."
    vid = title = None
    try:
        html = requests.get("https://www.youtube.com/results", params={"search_query": query}, headers=UA, timeout=8).text
        m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})".{0,4000}?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"', html, re.S)
        if m:
            vid, title = m.group(1), json.loads('"' + m.group(2) + '"')
        else:
            m = re.search(r'"videoId":"([\w-]{11})"', html)
            vid = m.group(1) if m else None
    except (requests.RequestException, ValueError):
        pass
    if CTX.last_opened and CTX.last_opened_kind == "video":     # one video at a time: replace the one she opened
        try:
            raw = _tab_ps("-Do", "dump")
            tabs = json.loads(raw) if raw else []
            old = next((t for t in (tabs if isinstance(tabs, list) else [tabs])
                        if CTX.last_opened.lower()[:40] in t["title"].lower()), None)
            if old:
                _tab_ps("-Do", "close", "-Hwnd", str(old["hwnd"]), "-Index", str(old["index"]))
        except Exception:
            pass
    if vid:
        webbrowser.open(f"https://www.youtube.com/watch?v={vid}")
        CTX.last_opened, CTX.last_opened_kind = (title or query), "video"
        return f"Playing {title}." if title else f"Playing the top YouTube result for {query}."
    webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query))
    return f"Opened YouTube results for {query}."


# ------------------------------------------------------------ settings

SETTINGS = {"wifi": "ms-settings:network-wifi", "bluetooth": "ms-settings:bluetooth", "display": "ms-settings:display",
            "sound": "ms-settings:sound", "battery": "ms-settings:batterysaver", "notifications": "ms-settings:notifications",
            "night_light": "ms-settings:nightlight", "apps": "ms-settings:appsfeatures", "updates": "ms-settings:windowsupdate",
            "personalization": "ms-settings:personalization", "storage": "ms-settings:storagesense"}


def settings(what: str) -> str:
    if what in ("dark_mode", "light_mode"):
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", 0,
                             winreg.KEY_SET_VALUE)
        v = 0 if what == "dark_mode" else 1
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, v)
        winreg.CloseKey(key)
        return "Dark mode on." if v == 0 else "Light mode on."
    os.startfile(SETTINGS[what])
    return f"Opened {what.replace('_', ' ')} settings."


# ------------------------------------------------------------ messages (drafted, never sent by her)

def draft(channel: str, text: str, to: str = "", subject: str = "") -> str:
    if channel == "email":
        q = urllib.parse.urlencode({"subject": subject, "body": text}, quote_via=urllib.parse.quote)
        os.startfile(f"mailto:{urllib.parse.quote(to)}?{q}")
        return "Email drafted. Check it and hit send."
    digits = re.sub(r"\D", "", to)
    url = "whatsapp://send?" + urllib.parse.urlencode({**({"phone": digits} if len(digits) >= 8 else {}), "text": text},
                                                       quote_via=urllib.parse.quote)
    os.startfile(url)
    return ("WhatsApp message ready. Hit send." if len(digits) >= 8 else
            "WhatsApp is open with your message; pick who it goes to and hit send.")


# ------------------------------------------------------------ news

def news(topic: str = "") -> str:
    import xml.etree.ElementTree as ET
    url = ("https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": topic, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
           if topic else "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en")
    try:
        root = ET.fromstring(requests.get(url, headers=UA, timeout=8).content)
    except Exception as e:
        raise ToolError(f"the news feed didn't answer ({e.__class__.__name__})")
    items = [i.findtext("title") for i in root.iter("item")][:5]
    if not items:
        return f"No headlines found for {topic}."
    return "Top headlines" + (f" on {topic}" if topic else "") + ":\n" + "\n".join(f"- {t}" for t in items)


# ------------------------------------------------------------ files

def latest_download() -> str:
    folder = known_folder("downloads") or Path.home() / "Downloads"
    files = [p for p in folder.iterdir() if p.is_file() and not p.name.endswith((".crdownload", ".part", ".tmp"))]
    if not files:
        raise ToolError("your Downloads folder is empty")
    newest = max(files, key=lambda p: p.stat().st_mtime)
    from .files import EXECUTABLE
    if newest.suffix.lower() in EXECUTABLE:
        return f"Your latest download is {newest.name}. It's a program, so I won't run it without you asking by name."
    os.startfile(str(newest))
    return f"Opened {newest.name}."


def make_folder(path: str) -> str:
    from .files import resolve
    from ..safety import is_within
    p = resolve(path)
    if not is_within(p, Path.home()):
        raise ToolError("I only create folders inside your user folder")
    p.mkdir(parents=True, exist_ok=True)
    return f"Created {p}."

