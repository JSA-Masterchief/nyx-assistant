"""Finding, opening, reading and deleting (to the Recycle Bin) files."""
from __future__ import annotations

import os
import time
from pathlib import Path

from ..registry import ToolError
from ..safety import Risk, is_within
from ._win import known_folder

SKIP = {"appdata", "node_modules", ".git", "__pycache__", ".venv", "venv", "$recycle.bin",
        ".cache", ".npm", ".gradle", ".m2", "site-packages", ".vscode", ".idea"}
# Opening these runs code, so it needs a yes even though opening is normally an ACTION.
EXECUTABLE = {".exe", ".bat", ".cmd", ".com", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh",
              ".msi", ".msp", ".scr", ".hta", ".cpl", ".jar", ".reg", ".py", ".pyw"}
TEXT = {".txt", ".md", ".csv", ".json", ".log", ".py", ".js", ".ts", ".html", ".css", ".xml",
        ".yaml", ".yml", ".ini", ".cfg", ".toml", ".tex", ".rst", ".java", ".c", ".cpp", ".h"}


def resolve(path: str) -> Path:
    """'downloads', '~/x', 'Desktop\notes.txt' -> an absolute path."""
    p = (path or "").strip().strip('"')
    if not p:
        raise ToolError("no path given")
    head, _, rest = p.replace("/", "\\").partition("\\")
    base = known_folder(head) or ({"home": Path.home(), "~": Path.home()}.get(head.lower()))
    if base is not None:
        return (base / rest) if rest else base
    return Path(os.path.expandvars(os.path.expanduser(p)))


def _search(name: str, kind: str = "any", limit: int = 15, budget: float = 4.0) -> list[Path]:
    needle = name.lower().strip()
    t0, exact, partial = time.time(), [], []
    for root, dirs, files in os.walk(Path.home()):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP and not d.startswith(".")]
        pool = (dirs if kind == "folder" else files if kind == "file" else dirs + files)
        for n in pool:
            low = n.lower()
            if needle in low:
                (exact if low == needle or Path(low).stem == needle else partial).append(Path(root) / n)
        if len(exact) >= limit or time.time() - t0 > budget:
            break
    return (exact + partial)[:limit]


def list_directory(path: str) -> str:
    p = resolve(path)
    if not p.is_dir():
        raise ToolError(f"{p} is not a folder")
    items = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
    shown = [f"{x.name}{'/' if x.is_dir() else ''}" for x in items[:60]]
    more = f" ...and {len(items) - 60} more" if len(items) > 60 else ""
    return f"{p} ({len(items)} items): " + ", ".join(shown) + more if items else f"{p} is empty."


def search_files(name: str, kind: str = "any") -> str:
    hits = _search(name, kind)
    return "\n".join(str(h) for h in hits) if hits else f"Nothing named like {name} in your home folder."


def _open_risk(args: dict) -> Risk:
    try:
        p = resolve(args.get("path", ""))
    except ToolError:
        return Risk.ACTION
    return Risk.CONFIRM if p.suffix.lower() in EXECUTABLE else Risk.ACTION


def open_path(path: str) -> str:
    p = resolve(path)
    if not p.exists():
        hits = _search(Path(path).name, limit=5)
        if len(hits) == 1 or (hits and hits[0].name.lower() == Path(path).name.lower()):
            p = hits[0]
        elif hits:
            return "Which one? " + "; ".join(str(h) for h in hits)
        else:
            raise ToolError(f"I couldn't find {path}")
    if p.suffix.lower() in EXECUTABLE and _open_risk({"path": path}) < Risk.CONFIRM:
        raise ToolError(f"{p.name} is a program; ask me to open it by its full path so I can check with you")
    os.startfile(str(p))
    return f"Opened {p}."


def read_text_file(path: str) -> str:
    p = resolve(path)
    if not p.is_file():
        raise ToolError(f"{p} is not a file")
    if p.suffix.lower() not in TEXT:
        raise ToolError(f"I can only read text files, not {p.suffix or 'this kind'}")
    if p.stat().st_size > 2_000_000:
        raise ToolError("that file is too large to read aloud")
    text = p.read_text(encoding="utf-8", errors="replace")
    return text[:4000] + ("\n[...truncated]" if len(text) > 4000 else "")


def deletable(p: Path) -> str | None:
    """Why this path must not be deleted, or None if it may be."""
    home = Path.home()
    if not p.exists():
        return f"{p} doesn't exist"
    if not is_within(p, home):
        return "I only delete things inside your user folder"
    protected = {home} | {f for f in (known_folder(n) for n in
                          ("desktop", "documents", "downloads", "pictures", "music", "videos")) if f}
    if any(p.resolve() == f.resolve() for f in protected):
        return f"{p.name} is one of your main folders"
    if is_within(p, home / "AppData") or any(part.lower() in (".ssh", ".git") for part in p.parts):
        return "that's app or system data"
    return None


def delete_to_recycle_bin(path: str) -> str:
    p = resolve(path)
    why = deletable(p)
    if why:
        raise ToolError(why)
    from win32com.shell import shell, shellcon
    flags = shellcon.FOF_ALLOWUNDO | shellcon.FOF_NOCONFIRMATION | shellcon.FOF_SILENT | shellcon.FOF_NOERRORUI
    code, aborted = shell.SHFileOperation((0, shellcon.FO_DELETE, str(p.resolve()), None, flags, None, None))
    if code or aborted:
        raise ToolError(f"Windows couldn't move it to the Recycle Bin (code {code})")
    return f"Moved {p.name} to the Recycle Bin."
