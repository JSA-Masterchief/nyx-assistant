"""System status, volume and media keys, screenshots, clipboard and power."""
from __future__ import annotations

import ctypes
import datetime
import subprocess
import time
from pathlib import Path

from ..registry import ToolError
from ._win import CREATE_NO_WINDOW, known_folder, powershell, press

VK_MUTE, VK_DOWN, VK_UP = 0xAD, 0xAE, 0xAF
VK_NEXT, VK_PREV, VK_PLAY = 0xB0, 0xB1, 0xB3


def _gb(n: float) -> str:
    return f"{n / 2**30:.1f} GB"


def get_system_info() -> str:
    import platform
    import psutil
    vm = psutil.virtual_memory()
    up = datetime.timedelta(seconds=int(time.time() - psutil.boot_time()))
    return (f"CPU {psutil.cpu_percent(interval=0.4):.0f}% across {psutil.cpu_count()} threads. "
            f"Memory {vm.percent:.0f}% used ({_gb(vm.used)} of {_gb(vm.total)}). "
            f"Up {up.days}d {up.seconds // 3600}h {up.seconds % 3600 // 60}m. "
            f"{platform.system()} {platform.release()} (build {platform.version()}).")


def get_battery() -> str:
    import psutil
    b = psutil.sensors_battery()
    if b is None:
        return "This computer has no battery."
    state = "charging" if b.power_plugged else "on battery"
    left = ""
    if not b.power_plugged and b.secsleft not in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN):
        left = f", about {b.secsleft // 3600}h {b.secsleft % 3600 // 60}m left"
    return f"Battery {b.percent:.0f}%, {state}{left}."


def get_disk_space() -> str:
    import psutil
    rows = []
    for part in psutil.disk_partitions():
        try:
            u = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        rows.append(f"{part.device.rstrip(chr(92))} {_gb(u.free)} free of {_gb(u.total)} ({u.percent:.0f}% used)")
    return "; ".join(rows) or "No drives found."


# ------------------------------------------------------------ volume

_AUDIO_CS = r'''
using System; using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume { int f(); int g(); int h(); int i();
  int SetMasterVolumeLevelScalar(float fLevel, Guid ctx); int j();
  int GetMasterVolumeLevelScalar(out float pfLevel); int k(); int l(); int m(); int n();
  int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, Guid ctx); int GetMute(out bool pbMute); }
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice { int Activate(ref Guid id, int clsCtx, int p, out IAudioEndpointVolume aev); }
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator { int f(); int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ep); }
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorComObject { }
public class NyxAudio {
  static IAudioEndpointVolume Vol() {
    var e = new MMDeviceEnumeratorComObject() as IMMDeviceEnumerator; IMMDevice d = null;
    Marshal.ThrowExceptionForHR(e.GetDefaultAudioEndpoint(0, 1, out d));
    IAudioEndpointVolume v = null; var id = typeof(IAudioEndpointVolume).GUID;
    Marshal.ThrowExceptionForHR(d.Activate(ref id, 23, 0, out v)); return v; }
  public static float Get() { float v; Marshal.ThrowExceptionForHR(Vol().GetMasterVolumeLevelScalar(out v)); return v; }
  public static void Set(float v) { Marshal.ThrowExceptionForHR(Vol().SetMasterVolumeLevelScalar(v, Guid.Empty)); }
  public static void Mute(bool m) { Marshal.ThrowExceptionForHR(Vol().SetMute(m, Guid.Empty)); }
}'''


def _audio(expr: str) -> str:
    return powershell(f"Add-Type -TypeDefinition @'\n{_AUDIO_CS}\n'@\n{expr}", timeout=20)


def set_volume(action: str, level: float | None = None) -> str:
    if action == "set":
        if level is None:
            raise ToolError("tell me what level to set, from 0 to 100")
        lv = max(0.0, min(100.0, float(level)))
        _audio(f"[NyxAudio]::Mute($false); [NyxAudio]::Set({lv / 100:.2f})")
        return f"Volume set to {lv:.0f}%."
    if action in ("up", "down"):
        press(VK_UP if action == "up" else VK_DOWN, times=5)          # 5 steps = 10%
    elif action in ("mute", "unmute"):
        _audio(f"[NyxAudio]::Mute(${'true' if action == 'mute' else 'false'})")
        return "Muted." if action == "mute" else "Unmuted."
    try:
        return f"Volume is now {float(_audio('[NyxAudio]::Get()')) * 100:.0f}%."
    except Exception:
        return f"Volume {action}."


def media_control(action: str) -> str:
    press({"play_pause": VK_PLAY, "next": VK_NEXT, "previous": VK_PREV}[action])
    return {"play_pause": "Toggled play/pause.", "next": "Skipped to the next track.",
            "previous": "Went back a track."}[action]


def take_screenshot() -> str:
    from PIL import ImageGrab
    folder = (known_folder("pictures") or Path.home() / "Pictures") / "Nyx"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / time.strftime("screenshot-%Y%m%d-%H%M%S.png")
    ImageGrab.grab(all_screens=True).save(path)
    return f"Screenshot saved to {path}."


# ------------------------------------------------------------ clipboard

def get_clipboard() -> str:
    import win32clipboard as cb
    cb.OpenClipboard()
    try:
        if not cb.IsClipboardFormatAvailable(cb.CF_UNICODETEXT):
            return "The clipboard has no text on it."
        return cb.GetClipboardData(cb.CF_UNICODETEXT)[:3000]
    finally:
        cb.CloseClipboard()


def set_clipboard(text: str) -> str:
    import win32clipboard as cb
    cb.OpenClipboard()
    try:
        cb.EmptyClipboard()
        cb.SetClipboardText(text, cb.CF_UNICODETEXT)
    finally:
        cb.CloseClipboard()
    return "Copied to the clipboard."


# ------------------------------------------------------------ power

def lock_computer() -> str:
    ctypes.windll.user32.LockWorkStation()
    return "Locked."


_POWER = {"sleep": "Put the computer to sleep", "restart": "Restart the computer in 20 seconds",
          "shutdown": "Shut down the computer in 20 seconds", "sign_out": "Sign out of Windows"}


def power(action: str) -> str:
    run = lambda *c: subprocess.run(list(c), creationflags=CREATE_NO_WINDOW, check=False)  # noqa: E731
    if action == "sleep":
        run("rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0")
        return "Going to sleep."
    if action == "sign_out":
        run("shutdown", "/l")
        return "Signing out."
    run("shutdown", "/r" if action == "restart" else "/s", "/t", "20")
    return f"{'Restarting' if action == 'restart' else 'Shutting down'} in 20 seconds. Say cancel shutdown to stop it."


def cancel_shutdown() -> str:
    r = subprocess.run(["shutdown", "/a"], capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
    return "Cancelled the shutdown." if r.returncode == 0 else "There was no shutdown pending."


# ------------------------------------------------------------ browser tabs

_TABS_PS = r"""
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]
$root = $A::RootElement
$wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children,
  (New-Object System.Windows.Automation.PropertyCondition($A::ClassNameProperty, 'Chrome_WidgetWin_1')))
$tab = New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, [System.Windows.Automation.ControlType]::TabItem)
$out = @()
foreach ($w in $wins) {
  try { $name = (Get-Process -Id $w.Current.ProcessId).ProcessName } catch { continue }
  if ($name -notin 'brave', 'chrome', 'msedge', 'opera', 'vivaldi') { continue }
  # only the browser's own tab strip: tab-like buttons inside web pages sit under a Document
  $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
  $titles = @($w.FindAll([System.Windows.Automation.TreeScope]::Descendants, $tab) | Where-Object {
    $e = $walker.GetParent($_); $inPage = $false
    while ($e -ne $null -and -not $e.Equals($w)) {
      if ($e.Current.ControlType -eq [System.Windows.Automation.ControlType]::Document) { $inPage = $true; break }
      $e = $walker.GetParent($e)
    }
    -not $inPage
  } | ForEach-Object { $_.Current.Name -replace ' - (Memory usage|Inactive tab|Audio playing|Network error).*$', '' })
  if ($titles.Count) { $out += [pscustomobject]@{ browser = $name; tabs = $titles } }
}
$out | ConvertTo-Json -Depth 3 -Compress
"""
_BROWSER = {"brave": "Brave", "chrome": "Chrome", "msedge": "Edge", "opera": "Opera", "vivaldi": "Vivaldi"}


def get_browser_tabs() -> str:
    """Tabs open in Chromium browsers (Brave, Chrome, Edge...), read through
    Windows UI Automation, the same interface screen readers use."""
    import json
    raw = powershell(_TABS_PS, timeout=25)
    if not raw:
        return "I don't see any Brave, Chrome or Edge windows open."
    data = json.loads(raw)
    windows = data if isinstance(data, list) else [data]
    total = sum(len(w["tabs"] if isinstance(w["tabs"], list) else [w["tabs"]]) for w in windows)
    import re
    suffix = re.compile(r"\s+[-–—]\s+(?:High memory usage|Memory usage|Inactive tab|Audio playing|Network error|Muted).*$", re.I)
    lines = []
    for w in windows:
        tabs = w["tabs"] if isinstance(w["tabs"], list) else [w["tabs"]]
        tabs = [suffix.sub("", t) for t in tabs]
        shown = "; ".join(t[:60] for t in tabs[:12]) + (f"; and {len(tabs) - 12} more" if len(tabs) > 12 else "")
        lines.append(f"{_BROWSER.get(w['browser'], w['browser'])} window with {len(tabs)} tab{'s' if len(tabs) != 1 else ''}: {shown}")
    head = f"{total} tab{'s' if total != 1 else ''} open across {len(windows)} browser window{'s' if len(windows) != 1 else ''}."
    return head + "\n" + "\n".join(lines)


def run_powershell(command: str, timeout: float = 30) -> str:
    """Run one PowerShell command (he has already approved it) and return what it printed."""
    import subprocess
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                           capture_output=True, text=True, timeout=timeout, creationflags=0x08000000)
    except subprocess.TimeoutExpired:
        raise ToolError(f"the command was still running after {int(timeout)} seconds, so I stopped waiting")
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    if r.returncode != 0 and not out:
        raise ToolError("the command failed: " + (err.splitlines()[0][:200] if err else f"exit code {r.returncode}"))
    out = out or "Done, no output."
    return out[:1500] + (" [...]" if len(out) > 1500 else "")
