"""Small Windows helpers shared by the tools."""
from __future__ import annotations

import ctypes
import subprocess
import time
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000


def powershell(command: str, timeout: float = 15) -> str:
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                       capture_output=True, text=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0 and r.stderr.strip():
        raise RuntimeError(r.stderr.strip().splitlines()[0])
    return r.stdout.strip()


def press(vk: int, times: int = 1, gap: float = 0.0) -> None:
    """Tap a virtual key (media and volume keys work from any window)."""
    user32 = ctypes.windll.user32
    for _ in range(times):
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)          # KEYEVENTF_KEYUP
        if gap:
            time.sleep(gap)


def known_folder(name: str) -> Path | None:
    """Real location of Desktop, Documents, ... (they may live in OneDrive)."""
    from win32com.shell import shell, shellcon
    ids = {"desktop": shellcon.FOLDERID_Desktop, "documents": shellcon.FOLDERID_Documents,
           "downloads": shellcon.FOLDERID_Downloads, "pictures": shellcon.FOLDERID_Pictures,
           "music": shellcon.FOLDERID_Music, "videos": shellcon.FOLDERID_Videos}
    fid = ids.get(name.lower().strip())
    if fid is None:
        return None
    try:
        return Path(shell.SHGetKnownFolderPath(fid, 0, None))
    except Exception:
        return Path.home() / name.capitalize()
