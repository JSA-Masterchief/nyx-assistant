"""Build Cortana's hologram figure from a glTF character.

Loads the model in headless Edge with three.js (to decode any compression),
reads every mesh with its jawOpen / viseme / eyeBlink morph targets, and
samples points over the surface: denser where a key light falls, so the
face is shaded by point density; no skin under the hair or the clothes.
Writes cortana/ui/static/cortana.bin (x y z kind, jaw delta, blink delta).

    python tools/face_from_glb.py                  # the default CC0 character
    python tools/face_from_glb.py my_avatar.glb    # any glTF you may use

The default model is "mpfb.glb" from github.com/met4citizen/TalkingHead,
made with MakeHuman's MPFB and released under CC0 (public domain).
"""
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

import numpy as np
import psutil
import websockets

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "cortana" / "ui" / "static" / "cortana.bin"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
DEFAULT = "https://raw.githubusercontent.com/met4citizen/TalkingHead/main/avatars/mpfb.glb"   # CC0
THREE = "https://cdn.jsdelivr.net/npm/three@0.160.0"

EXTRACT = """
(async () => {
  const im = document.createElement('script'); im.type = 'importmap';
  im.textContent = JSON.stringify({ imports: { three: '%(three)s/build/three.module.js', 'three/addons/': '%(three)s/examples/jsm/' } });
  document.head.append(im);
  const THREE = await import('three');
  const { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js');
  const { KTX2Loader } = await import('three/addons/loaders/KTX2Loader.js');
  const { MeshoptDecoder } = await import('three/addons/libs/meshopt_decoder.module.js');
  const renderer = new THREE.WebGLRenderer();
  const ktx2 = new KTX2Loader().setTranscoderPath('%(three)s/examples/jsm/libs/basis/').detectSupport(renderer);
  const gltf = await new GLTFLoader().setKTX2Loader(ktx2).setMeshoptDecoder(MeshoptDecoder).parseAsync(
    Uint8Array.from(atob('%(glb)s'), c => c.charCodeAt(0)).buffer, '');
  gltf.scene.updateMatrixWorld(true);
  const meshes = [];
  gltf.scene.traverse(o => {
    if (!o.isMesh) return;
    const g = o.geometry.index ? o.geometry : o.geometry;
    const pos = g.attributes.position, m = o.matrixWorld, v = new THREE.Vector3();
    const P = []; for (let i = 0; i < pos.count; i++) { v.fromBufferAttribute(pos, i).applyMatrix4(m); P.push(v.x, v.y, v.z); }
    const morph = {}, dict = o.morphTargetDictionary || {};
    const rel = g.morphTargetsRelative;
    for (const name of ['jawOpen', 'eyeBlink_L', 'eyeBlink_R', 'eyeBlinkLeft', 'eyeBlinkRight', 'mouthSmile_L', 'mouthSmile_R', 'viseme_aa', 'viseme_O']) {
      if (!(name in dict)) continue;
      const a = g.morphAttributes.position[dict[name]], n3 = new THREE.Matrix3().setFromMatrix4(m);
      const D = []; for (let i = 0; i < a.count; i++) { v.fromBufferAttribute(a, i);
        if (!rel) v.sub(new THREE.Vector3().fromBufferAttribute(pos, i));
        v.applyMatrix3(n3); D.push(v.x, v.y, v.z); }
      morph[name] = D;
    }
    meshes.push({ name: o.name, P, I: g.index ? Array.from(g.index.array) : null, morph,
                  morphNames: Object.keys(dict).length });
  });
  return JSON.stringify(meshes);
})()
"""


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


async def run_js(ws_url, expr):
    async with websockets.connect(ws_url, max_size=200_000_000) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                                  "params": {"expression": expr, "awaitPromise": True, "returnByValue": True}}))
        while True:
            m = json.loads(await ws.recv())
            if m.get("id") == 1:
                r = m["result"]
                if "exceptionDetails" in r:
                    raise SystemExit("extraction failed: " + json.dumps(r["exceptionDetails"])[:600])
                return json.loads(r["result"]["value"])


def extract(glb: bytes) -> list[dict]:
    profile = Path(tempfile.mkdtemp(prefix="cortana-face-"))
    edge = subprocess.Popen([EDGE, "--headless=new", "--remote-debugging-port=9334", f"--user-data-dir={profile}",
                             "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "https://example.com/"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9334/json"))
                page = next(t for t in tabs if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.25)
        time.sleep(1.5)
        expr = EXTRACT % {"three": THREE, "glb": base64.b64encode(glb).decode()}
        return asyncio.run(run_js(page["webSocketDebuggerUrl"], expr))
    finally:
        kill_tree(edge.pid)
        for p in psutil.process_iter(["cmdline"]):
            try:
                if str(profile).lower() in " ".join(p.info["cmdline"] or []).lower():
                    p.kill()
            except psutil.Error:
                pass
        time.sleep(0.5)
        shutil.rmtree(profile, ignore_errors=True)



# ------------------------------------------------------------ sampling
LIGHT = np.array([-0.38, 0.42, 0.82]) / np.linalg.norm([-0.38, 0.42, 0.82])
KIND = {"skin": 0, "hair": 1, "clothes": 2, "eye": 7, "feature": 8}


def part_of(name: str) -> str | None:
    n = name.lower()
    if "teeth" in n or "tongue" in n or "lash" in n:   # lashes are tiny and dense: a white glare as light
        return None
    if "hair" in n or "ponytail" in n or "bob" in n or "braid" in n:
        return "hair"
    if "eyebrow" in n or "eyelash" in n or "brow" in n or "lash" in n:
        return "feature"
    if "suit" in n or "shirt" in n or "cloth" in n or "top" in n or "dress" in n or "jacket" in n:
        return "clothes"
    if "eye" in n or "high-poly" in n:
        return "eye"
    return "skin"


def sample(mesh, n, rng, keep_tri=None, lit=True):
    P = np.array(mesh["P"], np.float64).reshape(-1, 3)
    I = np.array(mesh["I"] or range(len(P)), np.int64).reshape(-1, 3)
    D = {k: np.array(v, np.float64).reshape(-1, 3) for k, v in mesh["morph"].items()}
    a, b, c = P[I[:, 0]], P[I[:, 1]], P[I[:, 2]]
    cross = np.cross(b - a, c - a)
    area = np.linalg.norm(cross, axis=1) / 2
    normal = cross / np.maximum(1e-12, 2 * area)[:, None]
    cen = (a + b + c) / 3
    w = area.copy()
    if keep_tri is not None:
        w *= keep_tri(cen, normal)
    if lit:   # shading by density: more points where the key light falls
        w *= 0.07 + 0.93 * np.clip(normal @ LIGHT, 0, 1) ** 1.6
    if w.sum() <= 0:
        return np.zeros((0, 9))
    tri = rng.choice(len(I), size=n, p=w / w.sum())
    u, v = rng.random(n), rng.random(n)
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    bary = np.stack([1 - u - v, u, v], 1)

    def interp(arr):
        return (arr[I[tri]] * bary[:, :, None]).sum(1)
    pos = interp(P)
    jaw = interp(D["jawOpen"]) if "jawOpen" in D else np.zeros_like(pos)
    if "viseme_aa" in D:
        jaw = 0.6 * jaw + 0.6 * interp(D["viseme_aa"])
    blink = np.zeros_like(pos)
    for k in ("eyeBlinkLeft", "eyeBlinkRight", "eyeBlink_L", "eyeBlink_R"):
        if k in D:
            blink += interp(D[k])
    return np.hstack([pos, jaw, blink])


def build(meshes, total=15000, seed=3):
    rng = np.random.default_rng(seed)
    parts = {m["name"]: part_of(m["name"]) for m in meshes}
    head = [m for m in meshes if parts[m["name"]] == "eye"]
    allP = np.concatenate([np.array(m["P"]).reshape(-1, 3) for m in meshes])
    top = allP[:, 1].max()
    eye_y = np.mean([np.array(m["P"]).reshape(-1, 3)[:, 1].mean() for m in head]) if head else top - 0.11
    head_h = (top - eye_y) * 2.05                       # crown to chin, roughly
    cut = top - head_h * 1.85                           # keep head, neck and upper chest
    shoulder = lambda c: (np.abs(c[:, 0]) < head_h * 1.1)    # drop the arms   # noqa: E731
    budget = {"skin": 0.46, "hair": 0.28, "clothes": 0.20, "feature": 0.025, "eye": 0.008}
    clothes = [np.array(m["P"]).reshape(-1, 3) for m in meshes if parts[m["name"]] == "clothes"]
    neckline = max(c[:, 1].max() for c in clothes) - 0.02 if clothes else cut
    # skin under the hair would glow through it and hide the hairline
    from scipy.spatial import cKDTree
    hair = [np.array(m["P"]).reshape(-1, 3) for m in meshes if parts[m["name"]] == "hair"]
    hair_tree = cKDTree(np.concatenate(hair)) if hair else None
    under_hair = lambda c: (hair_tree.query(c)[0] < head_h * 0.06) if hair_tree is not None else np.zeros(len(c), bool)  # noqa: E731
    out = []
    for m in meshes:
        part = parts[m["name"]]
        if part is None:
            continue
        P = np.array(m["P"]).reshape(-1, 3)
        if P[:, 1].max() < cut:
            continue
        n = int(total * budget[part] / max(1, sum(1 for x in meshes if parts[x["name"]] == part
                                                   and np.array(x["P"]).reshape(-1, 3)[:, 1].max() >= cut)))
        if part == "eye":   # only the front of the eyeballs: irises
            cz = P[:, 2].mean()
            keep = lambda c, nrm, cz=cz: (c[:, 2] > cz + 0.006).astype(float)   # noqa: E731
        elif part == "skin":   # skin under the clothes would show through the light
            keep = lambda c, nrm: ((c[:, 1] > neckline) & shoulder(c) & ~under_hair(c)).astype(float)  # noqa: E731
        else:
            keep = lambda c, nrm: ((c[:, 1] > cut) & shoulder(c)).astype(float)  # noqa: E731
        pts = sample(m, n, rng, keep, lit=part in ("skin", "clothes"))
        pts = np.hstack([pts[:, :3], np.full((len(pts), 1), KIND[part]), pts[:, 3:]])
        out.append(pts)
    pts = np.concatenate(out)
    # into the hologram's space: head centred at y=0.35, about 0.67 tall
    center = np.array([0, top - head_h / 2, np.median(pts[pts[:, 1] > top - head_h, 2])])
    k = 0.74 / head_h
    pts[:, 0:3] = (pts[:, 0:3] - center) * k + np.array([0, 0.35, 0])
    pts[:, 4:10] *= k
    pts[:, 1] = np.maximum(pts[:, 1], -0.82)
    return pts.astype(np.float32)


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
    glb = Path(src).read_bytes() if Path(src).exists() else urllib.request.urlopen(src).read()
    meshes = extract(glb)
    for m in meshes:
        print(f"  {m['name']:28} -> {part_of(m['name'])}")
    pts = build(meshes)
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else OUT
    out.write_bytes(pts.tobytes())
    print(f"wrote {out}: {len(pts)} points, {out.stat().st_size // 1024} KB")
