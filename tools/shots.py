"""Render the hologram's states to PNGs with headless Edge (for the README).

    python tools/shots.py OUT_DIR idle listening thinking speaking confirm

Starts one static server and one headless browser at a time, and always
stops both, including every child process of the browser.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil

STATIC = Path(__file__).resolve().parent.parent / "cortana" / "ui" / "static"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def kill_tree(pid):
    try:
        parent = psutil.Process(pid)
    except psutil.Error:
        return
    for p in parent.children(recursive=True) + [parent]:
        try:
            p.kill()
        except psutil.Error:
            pass


def main(out, states, size=(int(os.environ.get("SHOT_W", 440)), int(os.environ.get("SHOT_H", 780))), wait_ms=6500):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    server = subprocess.Popen([sys.executable, "-m", "http.server", "8931", "--bind", "127.0.0.1"],
                              cwd=STATIC, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    profile = Path(tempfile.mkdtemp(prefix="cortana-shot-"))
    try:
        time.sleep(1)
        for s in states:
            target = out / f"{s}.png"
            q = "demo&still" + (f"&state={s}&delay=300" if s != "demo" else "")
            edge = subprocess.Popen([EDGE, "--headless=new", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                                     "--hide-scrollbars", f"--user-data-dir={profile}", f"--window-size={size[0]},{size[1]}",
                                     f"--virtual-time-budget={wait_ms}", f"--screenshot={target}",
                                     f"http://127.0.0.1:8931/index.html?{q}"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                edge.wait(timeout=60)
            except subprocess.TimeoutExpired:
                pass
            kill_tree(edge.pid)
            print(f"{s}: {'ok' if target.exists() else 'FAILED'}")
    finally:
        kill_tree(server.pid)
        for p in psutil.process_iter(["name", "cmdline"]):       # anything still holding the profile
            try:
                if str(profile).lower() in " ".join(p.info["cmdline"] or []).lower():
                    p.kill()
            except psutil.Error:
                pass
        time.sleep(0.5)
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:] or ["idle"])
