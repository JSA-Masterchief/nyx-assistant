"""Real-time screenshots of the hologram over the DevTools protocol.

Unlike --screenshot (virtual time, few animation frames), this lets the page
run for real, then captures it, plus any console errors and a JS probe.

    python tools/cdp_shot.py OUT_DIR "state1,state2" [--w 440 --h 780 --wait 4 --eval "expr"]
"""
import argparse
import asyncio
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import psutil
import websockets

STATIC = Path(__file__).resolve().parent.parent / "nyx" / "ui" / "static"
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


async def shoot(ws_url, url, out, w, h, wait, probe, gif=0):
    async with websockets.connect(ws_url, max_size=50_000_000) as ws:
        n = 0
        logs = []

        async def call(method, **params):
            nonlocal n
            n += 1
            my = n
            await ws.send(json.dumps({"id": my, "method": method, "params": params}))
            while True:
                m = json.loads(await ws.recv())
                if m.get("method") in ("Runtime.consoleAPICalled", "Runtime.exceptionThrown"):
                    logs.append(m)
                if m.get("id") == my:
                    return m.get("result", {})

        await call("Runtime.enable")
        await call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False)
        if "overlay" in url:      # keep the page's transparency in the screenshot
            await call("Emulation.setDefaultBackgroundColorOverride", color={"r": 0, "g": 0, "b": 0, "a": 0})
        await call("Page.navigate", url=url)
        t_end = time.time() + wait
        while time.time() < t_end:
            try:
                m = json.loads(await asyncio.wait_for(ws.recv(), timeout=0.2))
                if m.get("method") in ("Runtime.consoleAPICalled", "Runtime.exceptionThrown"):
                    logs.append(m)
            except asyncio.TimeoutError:
                pass
        if gif:
            from io import BytesIO
            from PIL import Image
            frames, t_end = [], time.time() + gif
            while time.time() < t_end:
                t = time.time()
                shot = await call("Page.captureScreenshot", format="jpeg", quality=92)
                frames.append(Image.open(BytesIO(base64.b64decode(shot["data"]))).convert("RGB"))
                await asyncio.sleep(max(0, 0.1 - (time.time() - t)))
            box = (int(w * 0.08), int(h * 0.08), int(w * 0.92), int(h * 0.70))
            frames = [f.crop(box).resize((300, int(300 * (box[3] - box[1]) / (box[2] - box[0])))) for f in frames]
            frames = [f.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for f in frames]
            frames[0].save(out, save_all=True, append_images=frames[1:], duration=100, loop=0, optimize=True)
            print(f"   gif: {len(frames)} frames")
        else:
            shot = await call("Page.captureScreenshot", format="png")
            Path(out).write_bytes(base64.b64decode(shot["data"]))
        val = None
        if probe:
            r = await call("Runtime.evaluate", expression=probe, returnByValue=True)
            val = r.get("result", {}).get("value", r)
        for m in logs:
            p = m["params"]
            text = p.get("exceptionDetails", {}).get("exception", {}).get("description") or \
                " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))
            print("   console:", text[:300])
        return val


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out"); ap.add_argument("states")
    ap.add_argument("--w", type=int, default=440); ap.add_argument("--h", type=int, default=780)
    ap.add_argument("--wait", type=float, default=4); ap.add_argument("--eval", default="")
    ap.add_argument("--query", default="")
    ap.add_argument("--gif", type=float, default=0, help="record this many seconds as a GIF instead")
    ap.add_argument("--gpu", action="store_true", help="render with the GPU instead of SwiftShader")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    server = subprocess.Popen([sys.executable, "-m", "http.server", "8931", "--bind", "127.0.0.1"], cwd=STATIC,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    profile = Path(tempfile.mkdtemp(prefix="nyx-cdp-"))
    edge = subprocess.Popen([EDGE, "--headless=new", "--remote-debugging-port=9333", f"--user-data-dir={profile}",
                             *(["--use-angle=d3d11", "--enable-gpu"] if a.gpu else
                               ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]), "--hide-scrollbars",
                             "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9333/json"))
                page = next(t for t in tabs if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.2)
        for s in a.states.split(","):
            q = ("demo" if s == "cycle" else f"demo&state={s}&delay=200") + (("&" + a.query) if a.query else "")
            v = asyncio.run(shoot(page["webSocketDebuggerUrl"], f"http://127.0.0.1:8931/index.html?{q}",
                                  out / f"{s}.{'gif' if a.gif else 'png'}", a.w, a.h, a.wait, a.eval, a.gif))
            print(f"{s}: ok" + (f"  probe={v}" if a.eval else ""))
    finally:
        kill_tree(edge.pid)
        kill_tree(server.pid)
        for p in psutil.process_iter(["cmdline"]):
            try:
                if str(profile).lower() in " ".join(p.info["cmdline"] or []).lower():
                    p.kill()
            except psutil.Error:
                pass
        time.sleep(0.6)
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main()
