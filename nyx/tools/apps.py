"""Opening, closing and listing applications."""
from __future__ import annotations

import difflib
import os
import re
import time
from pathlib import Path

from ..registry import ToolError

# Things people say that don't match a Start Menu name.
ALIASES = {
    "calculator": "calc.exe", "calc": "calc.exe", "notepad": "notepad.exe",
    "file explorer": "explorer.exe", "explorer": "explorer.exe", "files": "explorer.exe",
    "task manager": "taskmgr.exe", "command prompt": "cmd.exe", "cmd": "cmd.exe",
    "powershell": "powershell.exe", "terminal": "wt.exe", "paint": "mspaint.exe",
    "settings": "ms-settings:", "snipping tool": "snippingtool.exe", "control panel": "control.exe",
    "chrome": "google chrome", "vs code": "visual studio code", "vscode": "visual studio code",
    "code": "visual studio code", "edge": "microsoft edge", "browser": "microsoft edge",
    "word": "word", "excel": "excel", "powerpoint": "powerpoint", "outlook": "outlook",
}
# Executable names for closing apps by their everyday name.
PROCESS_ALIASES = {
    "chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "microsoft edge": "msedge",
    "word": "winword", "excel": "excel", "powerpoint": "powerpnt", "vs code": "code",
    "visual studio code": "code", "vscode": "code", "file explorer": "explorer",
    "calculator": "calculatorapp", "brave": "brave", "firefox": "firefox",
}
# Never closed, whatever the request says: closing these breaks Windows or Nyx.
PROTECTED = {"explorer", "csrss", "winlogon", "wininit", "lsass", "services", "svchost", "smss",
             "dwm", "system", "registry", "python", "pythonw", "ollama", "ollama app", "conhost",
             "fontdrvhost", "searchhost", "startmenuexperiencehost", "sihost", "ctfmon", "msmpeng"}
_JUNK = re.compile(r"uninstall|readme|help|documentation|license|website|release notes|support", re.I)

_index: dict[str, str] | None = None
_index_at = 0.0


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+ ]", " ", s.lower())).strip()


def app_index(refresh: bool = False) -> dict[str, str]:
    """Display name -> launch target, from the Start Menu and installed Store apps."""
    global _index, _index_at
    if _index is not None and not refresh and time.time() - _index_at < 600:
        return _index
    idx: dict[str, str] = {}
    roots = [Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")),
             Path(os.environ.get("APPDATA", str(Path.home())))]
    for root in roots:
        sm = root / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        for p in sm.rglob("*"):
            if p.suffix.lower() in (".lnk", ".url") and not _JUNK.search(p.stem):
                idx.setdefault(_norm(p.stem), str(p))
    try:
        from ._win import powershell
        out = powershell("Get-StartApps | ForEach-Object { $_.Name + '|' + $_.AppID }", timeout=20)
        for line in out.splitlines():
            if "|" in line:
                name, appid = line.rsplit("|", 1)
                if not _JUNK.search(name):
                    idx.setdefault(_norm(name), "shell:AppsFolder\\" + appid.strip())
    except Exception:
        pass
    _index, _index_at = idx, time.time()
    return idx


def resolve_app(name: str, index: dict[str, str] | None = None) -> tuple[str, str] | None:
    """Best (display name, target) for what the person said, or None."""
    q = _norm(name)
    if not q:
        return None
    alias = ALIASES.get(q)
    if alias and (alias.endswith((".exe", ":"))):
        return q, alias
    idx = app_index() if index is None else index
    key = _norm(alias) if alias else q
    if key in idx:
        return key, idx[key]
    starts = sorted((k for k in idx if k.startswith(key)), key=len)
    if starts:
        return starts[0], idx[starts[0]]
    words = sorted((k for k in idx if re.search(r"\b" + re.escape(key) + r"\b", k)), key=len)
    if words:
        return words[0], idx[words[0]]
    close = difflib.get_close_matches(key, list(idx), n=1, cutoff=0.72)
    if close:
        return close[0], idx[close[0]]
    return None


def open_app(name: str, args: str = "") -> str:
    """Open an app, optionally with command-line options (--incognito, a file to open, ...)."""
    hit = resolve_app(name)
    if not hit:
        raise ToolError(f"I couldn't find an app called {name} in the Start Menu")
    label, target = hit
    args = (args or "").strip()
    if args:
        import win32api
        win32api.ShellExecute(0, "open", target, args, None, 1)
        return f"Opened {label.title()} with {args}."
    os.startfile(target)
    return f"Opened {label.title()}."


# ------------------------------------------------------------ closing

def _proc_key(name: str) -> str:
    q = _norm(name)
    return PROCESS_ALIASES.get(q, q.replace(" ", ""))


def matching_processes(name: str) -> list:
    import psutil
    key = _proc_key(name)
    if not key or key in PROTECTED:
        return []
    out = []
    for p in psutil.process_iter(["name", "pid"]):
        stem = (p.info["name"] or "").lower().removesuffix(".exe")
        if stem in PROTECTED:
            continue
        if stem == key or (len(key) >= 4 and stem.startswith(key)):
            out.append(p)
    return out


def _describe_close(args: dict) -> str:
    procs = matching_processes(args.get("name", ""))
    n = len(procs)
    what = args.get("name", "that app")
    return f"Close {what}" + (f" ({n} process{'es' if n != 1 else ''})" if n else "") + "? Unsaved work there could be lost."


def close_app(name: str) -> str:
    import psutil
    if _proc_key(name) in PROTECTED:
        raise ToolError(f"{name} is part of Windows or of me, so I won't close it")
    procs = matching_processes(name)
    if not procs:
        raise ToolError(f"{name} doesn't seem to be running")
    pids = {p.pid for p in procs}
    try:                                          # ask politely first: lets apps save
        import win32con
        import win32gui
        import win32process

        def ask(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] in pids:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        win32gui.EnumWindows(ask, None)
    except Exception:
        pass
    gone, alive = psutil.wait_procs(procs, timeout=4)
    for p in alive:
        try:
            p.terminate()
        except psutil.Error:
            pass
    return f"Closed {name}."


def list_open_windows() -> str:
    import psutil
    import win32gui
    import win32process
    seen: dict[str, list[str]] = {}

    def visit(hwnd, _):
        title = win32gui.GetWindowText(hwnd)
        if win32gui.IsWindowVisible(hwnd) and title.strip() and title not in ("Program Manager",):
            try:
                pname = psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1]).name()
            except psutil.Error:
                return
            stem = pname.removesuffix(".exe")
            if stem.lower() in ("electron", "textinputhost", "applicationframehost", "shellexperiencehost", "searchhost"):
                return                                   # her own windows and Windows' invisible helpers
            seen.setdefault(stem, []).append(title[:60])
    win32gui.EnumWindows(visit, None)
    if not seen:
        return "No application windows are open."
    return "\n".join(f"{p}: {'; '.join(t[:3])}" for p, t in sorted(seen.items()))
