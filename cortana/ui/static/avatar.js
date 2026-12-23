/* Cortana's hologram: a full-body, rigged 3D woman rendered as light.

   The model is the "avaturn" avatar from github.com/met4citizen/TalkingHead
   (made with Avaturn, non-commercial use). It isn't stored in this repo:
   the app caches it locally on first run (served as avatar.glb), and
   otherwise it is fetched from a pinned CDN copy.

   Look: her real mesh, drawn additively. The texture's brightness gives her
   eyes, lips, brows and hair; a rim light, scanlines, a sweep band, circuit
   traces and bloom make it a projection. A depth-only copy of each mesh is
   drawn first, so only her nearest surface glows.

   Motion: procedural, on her skeleton. Breathing, weight shift, gaze,
   arm poses per state (listening, thinking, speaking, confirming), hand
   gestures and lip-sync driven by her voice level, blinking.

   Holo.set(state) and Holo.level(v) drive it, as before. If anything fails
   (no WebGL2, no network for the model), the point-cloud hologram loads. */
import * as THREE from 'three';
import { GLTFLoader } from './vendor/jsm/loaders/GLTFLoader.js';
import { EffectComposer } from './vendor/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from './vendor/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from './vendor/jsm/postprocessing/UnrealBloomPass.js';
import { OutputPass } from './vendor/jsm/postprocessing/OutputPass.js';

const MODEL_URLS = [
  'avatar.glb',
  'https://cdn.jsdelivr.net/gh/met4citizen/TalkingHead@7dfb8c08d76ade04d399c9f93347d606cfa426f1/avatars/avaturn.glb'
];
const stub = window.Holo || {};
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
const still = /[?&]still\b/.test(location.search);

function fallback(why) {
  console.warn('Hologram avatar unavailable, using the point cloud:', why);
  document.body.classList.remove('avatar');
  const c = document.getElementById('holo3'); if (c) c.remove();
  const s = document.createElement('script'); s.src = 'hologram.js';
  s.onload = () => { window.Holo.set(api.state); window.Holo.level(api.lv); };
  document.body.appendChild(s);
}

const api = { ok: true, source: 'avatar', state: stub._s || 'booting', lv: 0,
  set(s) { api.state = s; }, level(v) { api.lv = Math.max(0, Math.min(1, +v || 0)); } };
window.Holo = api;

/* ------------------------------------------------------------ renderer */
const stage = document.querySelector('.stage');
const canvas = document.createElement('canvas'); canvas.id = 'holo3';
stage.insertBefore(canvas, document.getElementById('holo'));
let renderer;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
  if (!renderer.capabilities.isWebGL2) throw new Error('WebGL2 required');
} catch (e) { fallback(e); throw e; }
document.body.classList.add('avatar');
renderer.setClearColor(0x02060b, 1);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x02060b);
const camera = new THREE.PerspectiveCamera(26, 1, 0.05, 50);
const composer = new EffectComposer(renderer);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), 0.7, 0.45, 0.32);
composer.addPass(bloom);
composer.addPass(new OutputPass());

/* ------------------------------------------------------------ shared look */
const U = {
  uTime: { value: 0 }, uLevel: { value: 0 }, uBright: { value: 0 }, uReveal: { value: -0.2 },
  uGlitch: { value: 0.2 }, uTint: { value: new THREE.Color(0x3fb8ff) }, uRim: { value: new THREE.Color(0xbfefff) },
  uThink: { value: 0 }, uWarn: { value: 0 }
};
const COLORS = { base: new THREE.Color(0x3fb8ff), rim: new THREE.Color(0xbfefff), think: new THREE.Color(0x8a72ff),
  thinkRim: new THREE.Color(0xd8ccff), warn: new THREE.Color(0xffa63a), warnRim: new THREE.Color(0xffe2b0) };

const HOLO_VS = /* glsl */`
  #include <common>
  #include <morphtarget_pars_vertex>
  #include <skinning_pars_vertex>
  uniform float uTime, uGlitch;
  varying vec2 vUv; varying vec3 vN, vView, vWorld;
  void main() {
    vUv = uv;
    #include <beginnormal_vertex>
    #include <morphnormal_vertex>
    #include <skinbase_vertex>
    #include <skinnormal_vertex>
    #include <defaultnormal_vertex>
    #include <begin_vertex>
    #include <morphtarget_vertex>
    #include <skinning_vertex>
    vec4 wp = modelMatrix * vec4(transformed, 1.0);
    float row = floor(wp.y * 34.0), tick = floor(uTime * 13.0);
    float g = step(1.0 - uGlitch * 0.22, fract(sin(row * 12.9898 + tick * 78.233) * 43758.5453));
    wp.x += g * (fract(sin(row * 3.17 + tick) * 917.3) - 0.5) * 0.07;
    vWorld = wp.xyz;
    vec4 mv = viewMatrix * wp;
    vView = mv.xyz;
    vN = normalize(transformedNormal);
    gl_Position = projectionMatrix * mv;
  }`;
const HOLO_FS = /* glsl */`
  uniform sampler2D tMap; uniform float uHasMap, uAlphaTest, uWeight, uCircuit, uHair;
  uniform float uTime, uLevel, uBright, uReveal, uThink, uWarn;
  uniform vec3 uTint, uRim;
  varying vec2 vUv; varying vec3 vN, vView, vWorld;
  float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
  void main() {
    if (vWorld.y > uReveal) discard;
    vec4 tex = uHasMap > 0.5 ? texture2D(tMap, vUv) : vec4(0.55);
    if (tex.a < uAlphaTest) discard;
    float lum = pow(dot(tex.rgb, vec3(0.299, 0.587, 0.114)), 0.75);
    vec3 n = normalize(vN), v = normalize(-vView);
    float fres = pow(1.0 - clamp(abs(dot(n, v)), 0.0, 1.0), 2.2);
    float scan = 0.80 + 0.20 * sin(vWorld.y * 420.0 - uTime * 5.0);
    float sweep = exp(-pow((vWorld.y - (mod(uTime * 0.5, 2.8) - 0.3)) * 10.0, 2.0));
    // circuit traces: broken horizontal runs with pulses travelling along them
    float lane = floor(vWorld.y * 13.0), col = floor((vWorld.x + vWorld.z) * 7.0);
    float on = step(0.55, hash(vec2(lane, col)));
    float line = 1.0 - smoothstep(0.0, 0.06, abs(fract(vWorld.y * 13.0) - 0.5) * 2.0 - 0.0);
    float pulse = smoothstep(0.86, 1.0, fract((vWorld.x + vWorld.z) * 1.6 - uTime * 0.35 + hash(vec2(lane, 3.0))));
    float circuit = uCircuit * on * line * (0.35 + 1.8 * pulse);
    float edge = smoothstep(uReveal - 0.06, uReveal, vWorld.y) * 2.0;          // materialising edge
    vec3 tint = mix(uTint, vec3(0.62, 0.45, 1.0), uHair * 0.55 * (1.0 - uWarn));
    vec3 c = tint * (0.2 + 0.9 * lum) + uRim * (fres * 1.0 + circuit + edge);
    float a = (0.2 + 0.6 * lum + 0.85 * fres + 0.8 * circuit + 0.3 * sweep + edge) * scan * uBright * uWeight * 0.8;
    a *= 0.92 + 0.08 * hash(vec2(floor(uTime * 24.0), 1.0));               // projector flicker
    gl_FragColor = vec4(c, clamp(a, 0.0, 1.6));
  }`;

function holoMaterial(src, opts) {
  const map = src.map || null;
  return new THREE.ShaderMaterial({
    vertexShader: HOLO_VS, fragmentShader: HOLO_FS,
    uniforms: Object.assign({}, U, {
      tMap: { value: map }, uHasMap: { value: map ? 1 : 0 }, uAlphaTest: { value: opts.alphaTest ?? (src.alphaTest || 0) },
      uWeight: { value: opts.weight ?? 1 }, uCircuit: { value: opts.circuit ?? 0 }, uHair: { value: opts.hair ? 1 : 0 }
    }),
    transparent: true, depthWrite: false, depthTest: true, blending: THREE.AdditiveBlending,
    side: opts.double ? THREE.DoubleSide : THREE.FrontSide
  });
}

// per part: how bright, how much circuitry, and whether it hides what's behind it
const PARTS = [
  [/EyeAO/i, null],
  [/Eyelash/i, { weight: 0.7, alphaTest: 0.35, occlude: false }],
  [/^Eye_/i, { weight: 1.35 }],
  [/Teeth|Tongue/i, { weight: 0.45 }],
  [/hair_1/i, { weight: 0.55, hair: true, double: true, alphaTest: 0.15, occlude: false }],
  [/hair/i, { weight: 0.9, hair: true, double: true, circuit: 0.15 }],
  [/Head/i, { weight: 1.05, circuit: 0.12 }],
  [/look|shoes|Body/i, { weight: 0.8, circuit: 1.0 }]
];

/* ------------------------------------------------------------ the set */
const env = new THREE.Group(); scene.add(env);
function addShader(geom, frag, uniforms, opts = {}) {
  const m = new THREE.ShaderMaterial({
    vertexShader: 'varying vec2 vUv; varying vec3 vP; void main(){ vUv = uv; vP = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
    fragmentShader: frag, uniforms: Object.assign({}, U, uniforms || {}), transparent: true, depthWrite: false,
    blending: THREE.AdditiveBlending, side: opts.side || THREE.FrontSide
  });
  const mesh = new THREE.Mesh(geom, m); env.add(mesh); return mesh;
}
// soft glow behind her
const backdrop = addShader(new THREE.PlaneGeometry(6, 6),
  'uniform vec3 uTint; uniform float uBright; varying vec2 vUv; void main(){ float d = length(vUv - vec2(.5, .52)); float a = .035 * exp(-d * d * 16.) * (.5 + .5 * uBright); gl_FragColor = vec4(uTint, a); }');
backdrop.position.set(0, 1.1, -1.2);
// projector beam
const beam = addShader(new THREE.CylinderGeometry(0.95, 0.34, 2.35, 64, 1, true),
  'uniform vec3 uTint; uniform float uTime, uBright, uLevel; varying vec2 vUv; void main(){ float h = vUv.y; float lines = .6 + .4 * sin(h * 140. - uTime * 4.); float a = (1. - h) * (1. - h) * .028 * lines * (.6 + .4 * uBright + uLevel * .3); gl_FragColor = vec4(uTint, a); }',
  {}, { side: THREE.DoubleSide });
beam.position.y = 1.17;
// projector rings and base glow
const rings = [];
for (let i = 0; i < 6; i++) {
  const r = 0.2 + i * 0.11;
  const ring = addShader(new THREE.RingGeometry(r, r + (i % 2 ? 0.004 : 0.008), 128),
    `uniform vec3 uTint; uniform float uTime, uLevel, uBright; varying vec3 vP;
     void main(){ float ang = atan(vP.y, vP.x); float dash = step(.25, fract(ang * ${3 + i * 2}.0 / 6.2831 + uTime * ${(0.05 + i * 0.02).toFixed(2)} * ${i % 2 ? -1 : 1}.0));
       float wave = .5 + .5 * sin(${i}.0 * 1.3 - uTime * 4.0); float a = (.35 + uLevel * wave * 1.2) * (.5 + .5 * dash) * (.55 + .45 * uBright); gl_FragColor = vec4(uTint, a * .32); }`);
  ring.rotation.x = -Math.PI / 2; ring.position.y = 0.004; rings.push(ring);
}
const base = addShader(new THREE.CircleGeometry(0.72, 64),
  'uniform vec3 uTint; uniform float uLevel; varying vec2 vUv; void main(){ float d = length(vUv - .5) * 2.; float a = (.10 + uLevel * .12) * exp(-d * d * 4.5); gl_FragColor = vec4(uTint, a); }');
base.rotation.x = -Math.PI / 2; base.position.y = 0.002;
// data rings while thinking
const thinkRings = [];
for (let i = 0; i < 3; i++) {
  const r = addShader(new THREE.RingGeometry(0.5 + i * 0.09, 0.505 + i * 0.09, 160),
    `uniform vec3 uTint, uRim; uniform float uTime, uThink; varying vec3 vP;
     void main(){ float ang = atan(vP.y, vP.x); float d = step(.45, fract(ang * ${10 + i * 6}.0 / 6.2831 - uTime * ${0.25 + i * 0.12})); gl_FragColor = vec4(mix(uTint, uRim, .4), uThink * d * .9); }`,
    {}, { side: THREE.DoubleSide });
  r.position.y = 1.45 - i * 0.18; thinkRings.push(r);
}
// motes rising in the beam
{
  const n = 220, pos = new Float32Array(n * 3), seed = new Float32Array(n);
  for (let i = 0; i < n; i++) { const a = Math.random() * 6.283, rr = Math.sqrt(Math.random()); pos[i * 3] = Math.cos(a) * rr; pos[i * 3 + 2] = Math.sin(a) * rr; seed[i] = Math.random(); }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setAttribute('seed', new THREE.BufferAttribute(seed, 1));
  const m = new THREE.ShaderMaterial({
    uniforms: U, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: 'attribute float seed; uniform float uTime; varying float vA; void main(){ float y = fract(seed + uTime * .04) * 2.3; vec3 p = vec3(position.x * (.3 + y * .28), y, position.z * (.3 + y * .28)); vA = sin(y / 2.3 * 3.1416) * .55; vec4 mv = modelViewMatrix * vec4(p, 1.); gl_PointSize = 2.2 * (3.0 / -mv.z); gl_Position = projectionMatrix * mv; }',
    fragmentShader: 'uniform vec3 uRim; varying float vA; void main(){ float d = length(gl_PointCoord - .5); gl_FragColor = vec4(uRim, vA * smoothstep(.5, 0., d)); }'
  });
  env.add(new THREE.Points(g, m));
}

/* ------------------------------------------------------------ her */
let model = null, bones = {}, rest = {}, faces = [], side = 1;
async function loadModel() {
  const loader = new GLTFLoader();
  let lastErr;
  for (const url of MODEL_URLS) {
    try { return await loader.loadAsync(url); } catch (e) { lastErr = e; }
  }
  throw lastErr;
}

function setup(gltf) {
  model = gltf.scene;
  model.traverse(o => { if (o.isBone) bones[o.name] = o; });
  const meshes = []; model.traverse(o => { if (o.isMesh) meshes.push(o); });
  for (const mesh of meshes) {
    mesh.frustumCulled = false;
    const rule = PARTS.find(([re]) => re.test(mesh.name));
    const opts = rule ? rule[1] : { weight: 0.8, circuit: 0.6 };
    if (opts === null) { mesh.visible = false; continue; }
    const src = mesh.material;
    if (opts.occlude !== false) {           // depth-only twin, drawn first
      const twin = new THREE.SkinnedMesh(mesh.geometry, new THREE.MeshBasicMaterial({
        colorWrite: false, map: src.alphaTest ? src.map : null, alphaTest: src.alphaTest || 0, side: opts.double ? THREE.DoubleSide : THREE.FrontSide }));
      twin.position.copy(mesh.position); twin.quaternion.copy(mesh.quaternion); twin.scale.copy(mesh.scale);
      twin.bind(mesh.skeleton, mesh.bindMatrix);
      if (mesh.morphTargetInfluences) { twin.morphTargetInfluences = mesh.morphTargetInfluences; twin.morphTargetDictionary = mesh.morphTargetDictionary; }
      twin.frustumCulled = false; twin.renderOrder = -1;
      mesh.parent.add(twin);
    }
    mesh.material = holoMaterial(src, opts);
    if (mesh.morphTargetDictionary) faces.push(mesh);
  }
  scene.add(model);
  model.updateMatrixWorld(true);
  for (const k in bones) rest[k] = bones[k].quaternion.clone();
  const lh = new THREE.Vector3(); bones.LeftHand.getWorldPosition(lh); side = Math.sign(lh.x) || 1;
}

/* ------------------------------------------------------------ posing */
const _a = new THREE.Vector3(), _b = new THREE.Vector3(), _q = new THREE.Quaternion(), _w = new THREE.Quaternion(), _p = new THREE.Quaternion(), _e = new THREE.Euler();
function aim(name, childName, dir) {          // point a bone at a world direction
  const bone = bones[name], child = bones[childName]; if (!bone || !child) return;
  bone.updateWorldMatrix(true, true);
  bone.getWorldPosition(_a); child.getWorldPosition(_b);
  _q.setFromUnitVectors(_b.sub(_a).normalize(), dir);
  bone.getWorldQuaternion(_w); bone.parent.getWorldQuaternion(_p);
  bone.quaternion.copy(_p.invert().multiply(_q.multiply(_w)));
  bone.updateWorldMatrix(false, true);
}
function turn(name, x, y, z) {                // add a local rotation
  const b = bones[name]; if (!b) return;
  b.quaternion.multiply(_q.setFromEuler(_e.set(x, y, z)));
}
function face(name, v) { for (const m of faces) { const i = m.morphTargetDictionary[name]; if (i !== undefined) m.morphTargetInfluences[i] = v; } }
const V = (x, y, z) => new THREE.Vector3(x, y, z);
const mix = (a, b, t) => a.clone().lerp(b, t);

/* ------------------------------------------------------------ states */
const TARGET = {
  booting:   { bright: .9,  listen: 0, think: 0, speak: 0, warn: 0, glitch: .4,  close: 0 },
  idle:      { bright: .85, listen: 0, think: 0, speak: 0, warn: 0, glitch: .04, close: 0 },
  listening: { bright: 1.0, listen: 1, think: 0, speak: 0, warn: 0, glitch: 0,   close: 1 },
  thinking:  { bright: .95, listen: 0, think: 1, speak: 0, warn: 0, glitch: .08, close: .55 },
  speaking:  { bright: .97, listen: 0, think: 0, speak: 1, warn: 0, glitch: 0,   close: 1 },
  confirm:   { bright: 1.0, listen: 0, think: 0, speak: 0, warn: 1, glitch: 0,   close: 1 },
  offline:   { bright: .35, listen: 0, think: 0, speak: 0, warn: 0, glitch: .6,  close: 0 }
};
const cur = Object.assign({}, TARGET.booting, { bright: 0 });
let level = 0, kick = 1, lastState = null;

function animate(t, dt) {
  const tg = TARGET[api.state] || TARGET.idle;
  if (api.state !== lastState) { if (lastState) kick = 0.8; lastState = api.state; if (still) Object.assign(cur, tg); }
  const k = Math.min(1, dt * 2.6);
  for (const key in cur) cur[key] += (tg[key] - cur[key]) * k;
  level += (api.lv - level) * Math.min(1, dt * (api.lv > level ? 20 : 8));
  kick = Math.max(0, kick - dt * 1.8);

  U.uTime.value = reduce ? 3 : t; U.uLevel.value = level;
  U.uBright.value = cur.bright * (1 + cur.speak * level * 0.25 + kick * 0.25);
  U.uGlitch.value = Math.min(1, cur.glitch + kick * 0.5 + (Math.random() < 0.003 ? 0.6 : 0));
  U.uThink.value = cur.think; U.uWarn.value = cur.warn;
  U.uTint.value.copy(COLORS.base).lerp(COLORS.think, cur.think * 0.55).lerp(COLORS.warn, cur.warn * 0.75);
  U.uRim.value.copy(COLORS.rim).lerp(COLORS.thinkRim, cur.think * 0.5).lerp(COLORS.warnRim, cur.warn * 0.7);
  thinkRings.forEach((r, i) => { r.rotation.set(Math.PI / 2 + 0.35 * Math.sin(t * 0.3 + i), t * (0.4 + i * 0.15) * (i % 2 ? -1 : 1), 0.25 * i); });

  if (!model) return;
  for (const n in rest) bones[n].quaternion.copy(rest[n]);
  const m = reduce ? 0 : 1, s = side;
  // breathing, weight shift, attentive lean
  const breath = Math.sin(t * 1.25) * m;
  turn('Hips', 0, 0.04 * Math.sin(t * 0.31) * m, 0.03 * Math.sin(t * 0.31) * m);
  turn('Spine', 0.02 * cur.listen, 0, -0.03 * Math.sin(t * 0.31) * m);
  turn('Spine1', 0.012 * breath + 0.04 * cur.listen - 0.02 * cur.think, 0, 0);
  turn('Spine2', 0.012 * breath, 0.06 * cur.speak * Math.sin(t * 0.9) * m, 0);
  // gaze: wander when idle, at you when listening or speaking, up and aside when thinking
  const wander = 1 - Math.max(cur.listen, cur.speak, cur.warn);
  const yaw = (0.22 * Math.sin(t * 0.23) + 0.1 * Math.sin(t * 0.67)) * wander * m - 0.28 * cur.think * s;
  const pitch = (0.05 * Math.sin(t * 0.41)) * wander * m - 0.16 * cur.think + 0.05 * cur.listen
    + cur.speak * level * 0.07 * Math.sin(t * 6.5);
  const roll = 0.1 * cur.listen * s + 0.12 * cur.think * s + 0.04 * Math.sin(t * 0.5) * m;
  turn('Neck', pitch * 0.4, yaw * 0.4, roll * 0.35);
  turn('Head', pitch * 0.6, yaw * 0.6, roll * 0.65);
  turn('LeftEye', -pitch * 0.2, yaw * 0.25, 0); turn('RightEye', -pitch * 0.2, yaw * 0.25, 0);
  turn('LeftShoulder', 0, 0, -0.02 * breath * s); turn('RightShoulder', 0, 0, 0.02 * breath * s);

  // arms: blend the pose of each state, then add gestures
  const g1 = Math.sin(t * 2.3) * 0.5 + Math.sin(t * 3.7 + 1) * 0.5, g2 = Math.sin(t * 1.9 + 2);
  for (const L of [1, -1]) {                   // L=1 her left arm, -1 her right
    const x = L * s, right = L < 0;
    let up = V(x * 0.17, -1, 0.04), fore = V(x * 0.1, -1, 0.2);
    if (cur.listen > 0.01) { up = mix(up, V(x * 0.14, -0.97, 0.2), cur.listen); fore = mix(fore, V(-x * 0.62, -0.32, 0.72), cur.listen); }
    if (cur.think > 0.01) {
      up = mix(up, right ? V(x * 0.1, -0.7, 0.66) : V(x * 0.1, -0.9, 0.38), cur.think);
      fore = mix(fore, right ? V(-x * 0.5, 0.66, 0.34) : V(-x * 0.92, 0.08, 0.38), cur.think);
    }
    if (cur.speak > 0.01) {
      const amp = (right ? 1 : 0.55) * (0.45 + level * 1.4);
      up = mix(up, V(x * 0.13, -0.9, 0.34), cur.speak * (right ? 1 : 0.6));
      fore = mix(fore, V(x * (0.05 + 0.12 * g2), 0.08 + 0.28 * g1 * amp, 1), cur.speak * (right ? 1 : 0.6));
    }
    if (cur.warn > 0.01) { up = mix(up, V(x * 0.14, -0.9, 0.36), cur.warn); fore = mix(fore, V(x * 0.32, -0.05, 1), cur.warn); }
    up.x += 0.02 * Math.sin(t * 0.8 + L) * m;
    const nm = L > 0 ? 'Left' : 'Right';
    aim(nm + 'Arm', nm + 'ForeArm', up.normalize());
    aim(nm + 'ForeArm', nm + 'Hand', fore.normalize());
    turn(nm + 'Hand', 0, 0, 0.1 * Math.sin(t * 1.1 + L) * m);
  }

  // face: lip-sync from her loudness, blinks, a resting half-smile
  const talk = cur.speak * level;
  face('jawOpen', Math.min(0.5, talk * 0.75));
  face('viseme_aa', talk * (0.45 + 0.35 * Math.sin(t * 11)));
  face('viseme_O', talk * 0.45 * Math.max(0, Math.sin(t * 7.3)));
  face('viseme_E', talk * 0.4 * Math.max(0, Math.sin(t * 9.1 + 1)));
  face('mouthSmileLeft', 0.22 * (1 - cur.think) * (1 - cur.warn)); face('mouthSmileRight', 0.22 * (1 - cur.think) * (1 - cur.warn));
  face('browInnerUp', 0.25 * cur.think + 0.2 * cur.warn + 0.1 * cur.listen);
  face('mouthPressLeft', 0.3 * cur.think); face('mouthPressRight', 0.3 * cur.think);
  if (t > nextBlink) { blinkAt = t; nextBlink = t + 2.2 + Math.random() * 3.8; }
  const bt = (t - blinkAt) / 0.09, blink = bt >= 0 && bt < 2 ? 1 - Math.abs(bt - 1) : 0;
  face('eyeBlinkLeft', reduce ? 0 : blink); face('eyeBlinkRight', reduce ? 0 : blink);
}
let blinkAt = -9, nextBlink = 2;

/* ------------------------------------------------------------ camera */
const camT = new THREE.Vector3(), camP = new THREE.Vector3();
function frameCamera(aspect) {
  const fit = Math.max(1, 0.56 / aspect);
  const far = { y: 0.98, d: 5.3 * fit }, near = { y: 1.34, d: 3.0 * fit };
  const c = cur.close;
  camT.set(0, far.y + (near.y - far.y) * c, 0);
  camP.set(0, camT.y + 0.06, far.d + (near.d - far.d) * c);
  camera.position.copy(camP); camera.lookAt(camT);
}

/* ------------------------------------------------------------ loop */
let W = 0, H = 0;
function resize() {
  const r = canvas.getBoundingClientRect(); W = Math.max(1, r.width); H = Math.max(1, r.height);
  const dpr = Math.min(devicePixelRatio || 1, 1.5);
  renderer.setPixelRatio(dpr); renderer.setSize(W, H, false); composer.setPixelRatio(dpr); composer.setSize(W, H);
  bloom.resolution.set(W / 2, H / 2);
  camera.aspect = W / H; camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(canvas); resize();

let t0 = performance.now(), last = 0, running = false, raf = 0, revealStart = 0;
function frame(now) {
  if (!running) return;
  raf = requestAnimationFrame(frame);
  const busy = api.state !== 'idle' && api.state !== 'offline';
  if (now - last < (busy ? 15 : 30)) return;
  const dt = Math.min(0.1, (now - (last || now)) / 1000); last = now;
  const t = (now - t0) / 1000;
  animate(t, dt || 0.016);
  U.uReveal.value = still || reduce ? 3 : (model ? -0.1 + Math.min(1, (now - revealStart) / 2600) * 2.2 : -0.2);
  frameCamera(W / H);
  composer.render();
}
function start() { if (!running) { running = true; last = 0; raf = requestAnimationFrame(frame); } }
function stop() { running = false; cancelAnimationFrame(raf); }
document.addEventListener('visibilitychange', () => (document.hidden ? stop() : start()));
start();

loadModel().then(g => {
  setup(g); revealStart = performance.now();
  api.debug = () => ({ state: api.state, bones: Object.keys(bones).length, faces: faces.length, side, reveal: +U.uReveal.value.toFixed(2) });
  api.ready = true;
}).catch(e => { stop(); fallback(e); });
api.debug = () => ({ state: api.state, loading: true });
