/* Nyx's avatar: a full-body, rigged 3D character on the desktop.

   The figure is a VRoid Studio character (models/nyx.vrm), drawn with its own
   anime (MToon) materials, hair and cloth physics. A VRM or glTF of your own
   saved as avatar.glb in the data folder replaces it; ?model=URL tries another.
   ?holo renders any figure as a hologram of light instead (rim light,
   scanlines, circuit traces and bloom, with a depth-only twin per mesh).

   Motion: procedural, on her skeleton. Breathing, weight shift, gaze,
   arm poses and gestures per state (listening, thinking, speaking,
   confirming), lip-sync driven by her voice level, blinking.

   Holo.set(state), Holo.level(v), Holo.say(text) and Holo.appear() drive it.
   If anything fails (no WebGL2, no model), the point-cloud hologram loads. */
import * as THREE from 'three';
import { GLTFLoader } from './vendor/jsm/loaders/GLTFLoader.js';
import { EffectComposer } from './vendor/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from './vendor/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from './vendor/jsm/postprocessing/UnrealBloomPass.js';
import { OutputPass } from './vendor/jsm/postprocessing/OutputPass.js';
import { VRMLoaderPlugin, VRMUtils } from './vendor/three-vrm.module.min.js';

const QS = new URLSearchParams(location.search);
// Desktop overlay: a transparent window, no background, just her (desktop/main.js).
const OVERLAY = QS.has('overlay') || !!window.nyxDesktop;
const OUTFIT = QS.get('outfit') === 'gown' ? 'gown' : 'suit';       // ?holo on other rigs: a bodysuit, or the gown
const HAIR = QS.get('hair') === 'own' ? 'own' : 'buns';
const HIDE = QS.get('hide') ? new RegExp(QS.get('hide'), 'i') : null;   // e.g. ?hide=shoes
const WAVY = false;
const MODEL_URLS = QS.get('model') ? [QS.get('model')] : ['avatar.glb', 'models/nyx.vrm'];
// bone names differ between rigs; the animation code uses Mixamo's
const ALIAS = {
  Hips: /^(pelvis|CC_Base_Hip_\d+)$/, Spine: /^(spine_01|CC_Base_Waist_\d+)$/, Spine1: /^(spine_02|CC_Base_Spine01_\d+)$/,
  Spine2: /^(spine_03|CC_Base_Spine02_\d+)$/, Neck: /^(neck_01|CC_Base_NeckTwist01_\d+)$/, Head: /^(head|CC_Base_Head_\d+)$/i,
  LeftShoulder: /^(clavicle_l|CC_Base_L_Clavicle_\d+)$/, LeftArm: /^(upperarm_l|CC_Base_L_Upperarm_\d+)$/,
  LeftForeArm: /^(lowerarm_l|CC_Base_L_Forearm_\d+)$/, LeftHand: /^(hand_l|CC_Base_L_Hand_\d+)$/,
  RightShoulder: /^(clavicle_r|CC_Base_R_Clavicle_\d+)$/, RightArm: /^(upperarm_r|CC_Base_R_Upperarm_\d+)$/,
  RightForeArm: /^(lowerarm_r|CC_Base_R_Forearm_\d+)$/, RightHand: /^(hand_r|CC_Base_R_Hand_\d+)$/,
  LeftEye: /^CC_Base_L_Eye_\d+$/, RightEye: /^CC_Base_R_Eye_\d+$/, Jaw: /^(CC_Base_JawRoot_\d+|jaw)$/i
};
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
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: OVERLAY, premultipliedAlpha: true, powerPreference: 'high-performance' });
  if (!renderer.capabilities.isWebGL2) throw new Error('WebGL2 required');
} catch (e) { fallback(e); throw e; }
document.body.classList.add('avatar');
renderer.setClearColor(0x02060b, OVERLAY ? 0 : 1);
if (OVERLAY) document.body.classList.add('overlay');

const scene = new THREE.Scene();
scene.background = OVERLAY ? null : new THREE.Color(0x02060b);
// light for figures that keep their own materials (VRoid's anime shading needs it)
scene.add(new THREE.HemisphereLight(0xffffff, 0x50607a, 1.6));
{ const key = new THREE.DirectionalLight(0xffffff, 1.9); key.position.set(1.2, 2.5, 3); scene.add(key); }
const camera = new THREE.PerspectiveCamera(26, 1, 0.05, 50);
const composer = new EffectComposer(renderer);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), 0.7, 0.45, 0.32);
if (!OVERLAY) composer.addPass(bloom);
composer.addPass(new OutputPass());

/* ------------------------------------------------------------ shared look */
const U = {
  uTime: { value: 0 }, uLevel: { value: 0 }, uBright: { value: 0 }, uReveal: { value: -0.2 },
  uGlitch: { value: 0.2 }, uTint: { value: new THREE.Color(0x3fb8ff) }, uRim: { value: new THREE.Color(0xbfefff) },
  uThink: { value: 0 }, uWarn: { value: 0 }, uHeadPos: { value: new THREE.Vector3(0, 1.6, 0) },
  uHip: { value: new THREE.Vector3(0, 0.95, 0) }, uHem: { value: 0.2 }, uCollar: { value: 1.45 }
};
const COLORS = { base: new THREE.Color(0x3fb8ff), rim: new THREE.Color(0xbfefff), think: new THREE.Color(0x8a72ff),
  thinkRim: new THREE.Color(0xd8ccff), warn: new THREE.Color(0xffa63a), warnRim: new THREE.Color(0xffe2b0) };

const HOLO_VS = /* glsl */`
  #include <common>
  #include <morphtarget_pars_vertex>
  #include <skinning_pars_vertex>
  uniform float uTime, uGlitch, uHair, uWavy, uDress, uHem;
  uniform vec3 uHeadPos, uHip;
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
    if (uHair > 0.5 && uWavy > 0.5) {
      // below the ears, hair is pulled down to mid-back and falls in waves
      vec3 rel = wp.xyz - uHeadPos;
      float below = max(0.0, -(rel.y - 0.1));          // from ear height down
      wp.y -= below * 2.1;
      float fall = below * 3.1;
      float grow = smoothstep(0.0, 0.15, fall);
      float w = sin(fall * 15.0 - uTime * 1.1 + rel.z * 12.0) * 0.032 * grow;
      wp.x += w * sign(rel.x) + rel.x * fall * 0.45;                 // waves, and fuller as it falls
      wp.z += cos(fall * 13.0 - uTime * 0.9 + rel.x * 10.0) * 0.022 * grow - fall * 0.06;
    }
    float gownTop = uHip.y - 0.08;
    if (uDress > 0.5 && wp.y < gownTop) {
      // her fitted midi dress becomes a floor-length gown of light:
      // below the hips it is stretched to the floor, flares out and ripples
      float top = gownTop;
      float below = top - wp.y;
      float k = (top - 0.005) / max(0.05, top - uHem);
      float t = clamp(below * k / top, 0.0, 1.0);
      vec2 off = wp.xz - uHip.xz;
      float ang = atan(off.y, off.x);
      wp.y = top - below * k;
      wp.xz = uHip.xz + off * (1.0 + t * t * 1.9 + t * 0.15);
      wp.xz += vec2(cos(ang), sin(ang)) * sin(ang * 7.0 + uTime * 1.3 + t * 6.0) * 0.022 * t * t;
    }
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
  uniform sampler2D tMap; uniform float uHasMap, uAlphaTest, uWeight, uCircuit, uHair, uSuit, uCollar, uHalo;
  uniform vec3 uHip;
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
    float suitLine = 0.0;
    if (uHalo > 0.5) {
      // her circuitry: angular traces with nodes, wrapped around her body,
      // data pulses running along them, blue at her feet to violet at her shoulders
      vec2 ax = vWorld.xz - uHip.xz;
      vec2 uv = vec2(atan(ax.y, ax.x) * 0.15, vWorld.y) * 30.0;
      vec2 id = floor(uv), f = fract(uv) - 0.5;
      float h = hash(id), h2 = hash(id + 7.31);
      float th = 0.075;
      float tr = 0.0;
      tr = max(tr, (1.0 - smoothstep(0.0, th, abs(f.y))) * step(0.45, h));                     // runs across
      tr = max(tr, (1.0 - smoothstep(0.0, th, abs(f.x))) * step(h, 0.28));                     // runs up
      tr = max(tr, (1.0 - smoothstep(0.0, th, abs(f.x - f.y))) * step(0.28, h) * step(h, 0.45)); // 45-degree jogs
      float node = (1.0 - smoothstep(0.1, 0.2, length(f))) * step(0.86, h2);
      float pulse = smoothstep(0.82, 1.0, fract(uv.x * 0.07 + uv.y * 0.045 - uTime * 0.28 + h2));
      suitLine = (tr * (0.45 + 1.6 * pulse) + node * 1.3) * 0.9;
      lum = 0.22;
      fres *= 0.75;
    }
    // a fitted bodysuit of light, up to a rounded neckline: an even fill
    // instead of skin, with fine seams, a belt and boots
    vec2 axis = vWorld.xz - uHip.xz;
    float neckR = length(vec2(axis.x, (vWorld.z - uHip.z - 0.01) * 1.3));
    float neckline = uCollar - 0.05 + smoothstep(0.05, 0.16, neckR) * 0.09;     // dips at the front, rises to the shoulders
    if (uSuit > 0.5 && vWorld.y < neckline) {
      float rx = vWorld.x - uHip.x;
      float chevron = fract(vWorld.y * 6.0 + abs(rx) * 4.0);
      float seam = abs(abs(rx) - 0.075 - 0.03 * smoothstep(0.7, 1.3, vWorld.y));
      suitLine = (1.0 - smoothstep(0.0, 0.03, abs(chevron - 0.5) * 2.0 - 0.95)) * 0.22
               + (1.0 - smoothstep(0.002, 0.008, seam)) * step(0.5, vWorld.y) * 0.4
               + smoothstep(0.018, 0.0, neckline - vWorld.y) * 1.1                  // neckline trim
               + smoothstep(0.012, 0.0, abs(vWorld.y - (uHip.y + 0.07))) * 0.55     // belt
               + smoothstep(0.012, 0.0, abs(vWorld.y - 0.42)) * 0.55                // boot tops
               + step(vWorld.y, 0.42) * 0.18;                                        // boots
      lum = 0.26;
      fres *= 0.6;
    }
    float scan = 0.80 + 0.20 * sin(vWorld.y * 420.0 - uTime * 5.0);
    float sweep = exp(-pow((vWorld.y - (mod(uTime * 0.5, 2.8) - 0.3)) * 10.0, 2.0));
    // circuit traces: broken horizontal runs with pulses travelling along them
    float lane = floor(vWorld.y * 13.0), col = floor((vWorld.x + vWorld.z) * 7.0);
    float on = step(0.55, hash(vec2(lane, col)));
    float line = 1.0 - smoothstep(0.0, 0.06, abs(fract(vWorld.y * 13.0) - 0.5) * 2.0 - 0.0);
    float pulse = smoothstep(0.86, 1.0, fract((vWorld.x + vWorld.z) * 1.6 - uTime * 0.35 + hash(vec2(lane, 3.0))));
    float circuit = uCircuit * on * line * (0.35 + 1.8 * pulse);
    float edge = smoothstep(uReveal - 0.06, uReveal, vWorld.y) * 2.0;          // materialising edge
    vec3 tint = mix(uTint, vec3(0.58, 0.42, 1.0), uHair * 0.75 * (1.0 - uWarn));
    tint = mix(tint, vec3(0.55, 0.45, 1.0), uHalo * smoothstep(0.9, 1.6, vWorld.y) * 0.6 * (1.0 - uWarn));
    vec3 c = tint * (0.2 + 0.9 * lum) + uRim * (fres * 1.0 + circuit + edge + suitLine);
    float a = (0.2 + 0.6 * lum + 0.85 * fres + 0.8 * circuit + 0.3 * sweep + edge + suitLine) * scan * uBright * uWeight * 0.8;
    a *= 0.92 + 0.08 * hash(vec2(floor(uTime * 24.0), 1.0));               // projector flicker
    gl_FragColor = vec4(c, clamp(a, 0.0, 1.6));
  }`;

function holoMaterial(src, opts) {
  const map = src.map || null;
  return new THREE.ShaderMaterial({
    vertexShader: HOLO_VS, fragmentShader: HOLO_FS,
    uniforms: Object.assign({}, U, {
      tMap: { value: map }, uHasMap: { value: map ? 1 : 0 }, uAlphaTest: { value: opts.alphaTest ?? (src.alphaTest || 0) },
      uWeight: { value: opts.weight ?? 1 }, uCircuit: { value: opts.circuit ?? 0 }, uHair: { value: opts.hair ? 1 : 0 },
      uWavy: { value: WAVY ? 1 : 0 }, uDress: { value: opts.dress ? 1 : 0 }, uSuit: { value: opts.suit ? 1 : 0 },
      uHalo: { value: opts.halo ? 1 : 0 }
    }),
    transparent: true, depthWrite: false, depthTest: true, blending: THREE.AdditiveBlending,
    side: opts.double ? THREE.DoubleSide : THREE.FrontSide
  });
}

// per part: how bright, how much circuitry, and whether it hides what's behind it
const PARTS = [
  [/EyeHighlight/i, { weight: 1.2, occlude: false }],
  [/FaceEyeline|FaceEyelash|FaceBrow|EyeExtra/i, { weight: 0.75, alphaTest: 0.3, occlude: false }],
  [/EyeIris|EyeWhite/i, { weight: 1.0 }],
  [/_HAIR|Hair0\d\d/i, { weight: 0.55, hair: true, double: true, alphaTest: 0.3 }],
  [/_FACE|Face_00_SKIN/i, { weight: 1.05 }],
  [/Tops|Bottoms|Shoes|Onepiece|Accessory|_CLOTH/i, { weight: 0.95, circuit: 0.8 }],
  [/Body_00_SKIN|_SKIN/i, { weight: 0.95, circuit: 0.3 }],
  [/skintight|bodysuit|_suit/i, { weight: 0.95, halo: true }],               // Halo 4 style circuitry
  [/braid|_bun/i, { weight: 0.55, hair: true, double: true }],
  [/eyebrow\d/i, { weight: 0.5, occlude: false }],
  [/eyelashes\d/i, { weight: 0.4, alphaTest: 0.3, occlude: false }],
  [/high-poly|low-poly/i, { weight: 1.1 }],
  [/^base\d+/i, { weight: 1.0, circuit: 0.12 }],
  [/Cornea|EyeAO/i, null],
  [/Std_Eyelash/i, { weight: 0.45, alphaTest: 0.3, occlude: false }],
  [/Std_Eye_/i, { weight: 1.1 }],
  [/Std_Skin_Leg/i, OUTFIT === 'suit' || QS.has('legs') ? { weight: 0.95, suit: true } : null],
  [/obj_default|Haircut/i, HAIR === 'own' ? { weight: 0.26, hair: true, double: true, alphaTest: 0.45, occlude: false } : null],
  [/Hair_Buns/i, { weight: 0.5, hair: true, double: true, circuit: 0.0 }],
  [/FABRIC|dress/i, OUTFIT === 'gown' ? { weight: 0.9, circuit: 1.0, dress: true, double: true } : null],
  [/Std_Skin_Head/i, { weight: 1.05, circuit: 0.1 }],
  [/Std_Skin_Body|Std_Skin_Arm/i, { weight: 0.95, suit: OUTFIT === 'suit' }],
  [/Std_Nails/i, OUTFIT === 'suit' ? null : { weight: 0.95, circuit: 0.5 }],
  [/Std_Skin/i, { weight: 0.95, circuit: 0.5 }],
  [/Eyebrows/i, { weight: 0.5, occlude: false }],
  [/^Eyes$/i, { weight: 1.2 }],
  [/Superhero/i, { weight: 0.95, circuit: 1.0 }],
  [/Eyelash/i, { weight: 0.7, alphaTest: 0.35, occlude: false }],
  [/^Eye_/i, { weight: 1.35 }],
  [/Teeth|Tongue/i, { weight: 0.45 }],
  [/hair_1/i, { weight: 0.55, hair: true, double: true, alphaTest: 0.15, occlude: false }],
  [/hair/i, { weight: 0.38, hair: true, double: true, circuit: 0.0, occlude: false }],
  [/Head/i, { weight: 1.05, circuit: 0.12 }],
  [/look|shoes|Body/i, { weight: 0.8, circuit: 1.0 }]
];

/* ------------------------------------------------------------ the set */
const env = new THREE.Group(); scene.add(env);
env.visible = !OVERLAY;            // on the desktop it's just her: no rings, beam or motes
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
backdrop.visible = !OVERLAY;
// halo arcs behind her: slow, thin, with ticks
const halo = [];
for (let i = 0; i < 3; i++) {
  const r0 = 0.62 + i * 0.12, arc = [Math.PI * 1.3, Math.PI * 0.8, Math.PI * 1.6][i];
  const m = addShader(new THREE.RingGeometry(r0, r0 + (i === 1 ? 0.012 : 0.005), 160, 1, 0, arc),
    `uniform vec3 uTint, uRim; uniform float uTime, uLevel, uBright; varying vec3 vP;
     void main(){ float ang = atan(vP.y, vP.x); float ticks = step(.6, fract(ang * ${(24 + i * 16).toFixed(1)}));
       float a = (.28 + .25 * ticks + uLevel * .3) * (.6 + .4 * uBright); gl_FragColor = vec4(mix(uTint, uRim, .35), a * .55); }`,
    {}, { side: THREE.DoubleSide });
  m.position.set(0, 1.32, -0.45); halo.push(m);
}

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
  loader.register(parser => new VRMLoaderPlugin(parser, { autoUpdateHumanBones: false }));
  let lastErr;
  for (const url of MODEL_URLS) {
    try {
      const g = await loader.loadAsync(url);
      g.parts = [];
      return g;
    } catch (e) { lastErr = e; }
  }
  throw lastErr;
}

// hair and brows come as separate files skinned to a copy of her skeleton:
// rebind them to her real bones, by name
function attach(model, parts) {
  const byName = {}; model.traverse(o => { if (o.isBone) byName[o.name] = o; });
  for (const part of parts) {
    if (!part) continue;
    const meshes = []; part.scene.traverse(o => { if (o.isMesh) meshes.push(o); });
    part.scene.updateMatrixWorld(true);
    for (const m of meshes) {
      if (m.isSkinnedMesh) {
        m.bind(new THREE.Skeleton(m.skeleton.bones.map(b => byName[b.name] || b), m.skeleton.boneInverses), m.bindMatrix);
      }
      m.userData.part = true;
      model.attach(m);                     // keeps its world transform, so its skinning still lines up
    }
  }
}

let vrm = null;
const VRM_BONES = { Hips: 'hips', Spine: 'spine', Spine1: 'chest', Spine2: 'upperChest', Neck: 'neck', Head: 'head',
  LeftShoulder: 'leftShoulder', LeftArm: 'leftUpperArm', LeftForeArm: 'leftLowerArm', LeftHand: 'leftHand',
  RightShoulder: 'rightShoulder', RightArm: 'rightUpperArm', RightForeArm: 'rightLowerArm', RightHand: 'rightHand',
  LeftEye: 'leftEye', RightEye: 'rightEye' };
// what my animation calls a face shape, under VRoid's names
const FACE_ALIAS = { jawOpen: 'Fcl_MTH_A', viseme_aa: 'Fcl_MTH_A', viseme_O: 'Fcl_MTH_O', viseme_E: 'Fcl_MTH_E',
  mouthFunnel: 'Fcl_MTH_U', eyeBlinkLeft: 'Fcl_EYE_Close_L', eyeBlinkRight: 'Fcl_EYE_Close_R',
  mouthSmileLeft: 'Fcl_MTH_Fun', browInnerUp: 'Fcl_BRW_Surprised' };

let KEEP_LOOK = false;
function setup(gltf) {
  model = gltf.scene;
  vrm = gltf.userData && gltf.userData.vrm || null;
  KEEP_LOOK = !!vrm && !QS.has('holo');
  bloom.enabled = !KEEP_LOOK;                    // glow is for the light-hologram look; it washes out anime skin
  if (vrm) {
    VRMUtils.rotateVRM0(vrm);                     // old VRM files face away from the camera
    for (const k in VRM_BONES) { const b = vrm.humanoid.getRawBoneNode(VRM_BONES[k]); if (b) bones[k] = b; }
  }
  model.updateMatrixWorld(true);
  const h = new THREE.Box3().setFromObject(model, true).getSize(new THREE.Vector3()).y;
  if (h > 3 || h < 1) { model.scale.multiplyScalar(1.72 / h); model.updateMatrixWorld(true); }   // to metres
  attach(model, gltf.parts || []);
  model.traverse(o => { if (o.isBone) bones[o.name] = o; });
  for (const k in ALIAS) if (!bones[k]) { const b = Object.values(bones).find(x => ALIAS[k].test(x.name)); if (b) bones[k] = b; }
  if (!bones.Head && bones.Head === undefined) { const h = Object.values(bones).find(b => /^head$/i.test(b.name)); if (h) bones.Head = h; }
  if (gltf.bun) fitHair(gltf.bun[0], gltf.bun[1]);
  const meshes = []; model.traverse(o => { if (o.isMesh) meshes.push(o); });
  for (const mesh of meshes) {
    mesh.frustumCulled = false;
    const label = mesh.name + ' ' + (mesh.material && mesh.material.name || '');
    mesh.userData.label = label;
    const rule = PARTS.find(([re]) => re.test(label));
    const opts = rule ? rule[1] : { weight: 0.8, circuit: 0.6 };
    if (opts === null || (HIDE && HIDE.test(label))) { mesh.visible = false; continue; }
    const src = mesh.material;
    if (KEEP_LOOK) { if (mesh.morphTargetDictionary) faces.push(mesh); continue; }   // exactly as designed
    if (opts.occlude !== false && !QS.has('nooccl')) {           // depth-only twin, drawn first
      const twin = new (mesh.isSkinnedMesh ? THREE.SkinnedMesh : THREE.Mesh)(mesh.geometry, new THREE.MeshBasicMaterial({
        colorWrite: false, map: src.alphaTest ? src.map : null, alphaTest: src.alphaTest || 0, side: opts.double ? THREE.DoubleSide : THREE.FrontSide,
        polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 4 }));   // a hair behind, so it never z-fights the glow
      twin.position.copy(mesh.position); twin.quaternion.copy(mesh.quaternion); twin.scale.copy(mesh.scale);
      if (mesh.isSkinnedMesh) twin.bind(mesh.skeleton, mesh.bindMatrix);
      if (mesh.morphTargetInfluences) { twin.morphTargetInfluences = mesh.morphTargetInfluences; twin.morphTargetDictionary = mesh.morphTargetDictionary; }
      twin.frustumCulled = false; twin.renderOrder = -1;
      mesh.parent.add(twin);
    }
    mesh.material = holoMaterial(src, opts);
    if (mesh.morphTargetDictionary) faces.push(mesh);
  }
  scene.add(model);
  model.updateMatrixWorld(true);
  // three-vrm's toon materials don't pass their alpha cut-off to the shader with this three.js, so the
  // see-through parts of clothes (and outfit layers VRoid hides that way) were drawn solid black
  model.traverse(o => { if (o.isMesh) for (const m of [].concat(o.material))
    if (m.uniforms && m.uniforms.alphaTest && m.alphaTest > 0) m.uniforms.alphaTest.value = m.alphaTest; });
  if (QS.has('mats')) { window.__model = model; window.__keep = KEEP_LOOK; }
  if (QS.has('nooutline')) model.traverse(o => { if (o.isMesh) for (const m of [].concat(o.material)) if (m.isOutline) m.visible = false; });
  if (QS.has('mats')) console.log('SHAPE', !!bones.thigh_l, Object.keys(bones).filter(k => /thigh|calf|spine_0/.test(k)).join(','));
  if (bones.thigh_l) shapeFigure();
  if (bones.Hips) { bones.Hips.getWorldPosition(U.uHip.value); }
  if (bones.Head) {                         // centre the halo arcs on her head, whatever her height
    const hp = new THREE.Vector3(); bones.Head.getWorldPosition(hp);
    halo.forEach(m => { m.position.y = hp.y - 0.05; });
    thinkRings.forEach((r, i) => { r.position.y = hp.y + 0.02 - i * 0.18; });
  }
  if (bones.Neck) { const nk = new THREE.Vector3(); bones.Neck.getWorldPosition(nk); U.uCollar.value = nk.y - 0.015; }
  model.traverse(o => { if (o.isMesh && o.renderOrder !== -1 && /FABRIC|dress/i.test(o.userData.label || '')) U.uHem.value = new THREE.Box3().setFromObject(o, true).min.y; });
  for (const k in bones) rest[k] = bones[k].quaternion.clone();
  if (!faces.length) api.noFace = true;           // no face shapes: speech shows as glow and nods
  const lh = new THREE.Vector3(); bones.LeftHand.getWorldPosition(lh); side = Math.sign(lh.x) || 1;
}

/* ------------------------------------------------------------ fitted hair */
// Hair from another figure, fitted to hers: the eyes and the top of the head
// of both figures line up (a uniform scale and a shift), then the hair is
// attached to her head bone so it moves with her.
function fitHair(donor, hairGltf) {
  const box = o => new THREE.Box3().setFromObject(o, true);
  donor.scene.updateMatrixWorld(true);
  let dEyes = null, dBody = null;
  donor.scene.traverse(o => { if (o.isMesh && /^Eyes$/i.test(o.name)) dEyes = o; if (o.isMesh && /Superhero/i.test(o.name)) dBody = o; });
  const her = { eyes: new THREE.Box3(), top: -Infinity };
  model.updateMatrixWorld(true);
  model.traverse(o => {
    const l = o.userData.label || (o.name + ' ' + (o.material && o.material.name));
    if (o.isMesh && /Std_Eye_[LR]/.test(l)) her.eyes.union(box(o));
    if (o.isMesh && /Std_Skin_Head/.test(l)) her.top = box(o).max.y;
  });
  if (!dEyes || !dBody || her.eyes.isEmpty()) return;
  const dEye = box(dEyes).getCenter(new THREE.Vector3()), dTop = box(dBody).max.y;
  const hEye = her.eyes.getCenter(new THREE.Vector3());
  const k = (her.top - hEye.y) / (dTop - dEye.y);
  const fit = new THREE.Matrix4().makeTranslation(hEye.x, hEye.y, hEye.z)
    .multiply(new THREE.Matrix4().makeScale(k, k, k))
    .multiply(new THREE.Matrix4().makeTranslation(-dEye.x, -dEye.y, -dEye.z));
  hairGltf.scene.updateMatrixWorld(true);
  const meshes = []; hairGltf.scene.traverse(o => { if (o.isMesh) meshes.push(o); });
  for (const m of meshes) {
    const hair = new THREE.Mesh(m.geometry, m.material);             // rigid: it only needs to follow her head
    hair.name = 'Hair_Buns';
    const world = fit.clone().multiply(m.isSkinnedMesh ? m.bindMatrix : m.matrixWorld);
    world.decompose(hair.position, hair.quaternion, hair.scale);
    scene.add(hair); hair.updateMatrixWorld(true);
    (bones.Head || model).attach(hair);
  }
}

/* ------------------------------------------------------------ figure */
// Taller and slimmer, like a runway model: lengthen bones by pushing their
// children further out, slim limbs by scaling across (never along) the bone,
// then put her feet back on the projector.
function shapeFigure() {
  const ball = bones.ball_l || bones.foot_l, before = new THREE.Vector3(), after = new THREE.Vector3();
  model.updateMatrixWorld(true); ball.getWorldPosition(before);
  const lengthen = (child, k) => { if (bones[child]) bones[child].position.multiplyScalar(k); };
  const slim = (name, childName, k, comp) => {
    const b = bones[name], c = bones[childName]; if (!b || !c) return;
    const a = c.position.clone(), ax = [Math.abs(a.x), Math.abs(a.y), Math.abs(a.z)];
    const along = ax.indexOf(Math.max(...ax)), v = [k, k, k]; v[along] = 1;
    b.scale.set(v[0], v[1], v[2]);
    if (comp) { const u = [1 / k, 1 / k, 1 / k]; u[along] = 1; c.scale.set(u[0], u[1], u[2]); }
  };
  for (const s of ['l', 'r']) {
    lengthen('calf_' + s, 1.08); lengthen('foot_' + s, 1.07);           // longer legs
    slim('thigh_' + s, 'calf_' + s, 0.88);                               // slimmer thighs (and calves)
    slim('upperarm_' + s, 'lowerarm_' + s, 0.9);                         // slimmer arms
    if (bones['thigh_' + s]) bones['thigh_' + s].position.x *= 0.9;      // narrower hips
  }
  slim('spine_01', 'spine_02', 0.9, true);                               // slimmer waist only
  lengthen('Head', 1.07);                                                 // a longer neck
  model.updateMatrixWorld(true); ball.getWorldPosition(after);
  model.position.y += before.y - after.y;                                 // feet back on the floor
  model.updateMatrixWorld(true);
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
function face(name, v) {
  for (const m of faces) {
    if (!m.userData.shapes) {        // by short name too: some exports prefix them ("Face_Blendshape.Fcl_MTH_A")
      m.userData.shapes = {};
      for (const [k, i] of Object.entries(m.morphTargetDictionary)) { m.userData.shapes[k] = i; m.userData.shapes[k.split('.').pop()] = i; }
    }
    let i = m.userData.shapes[name];
    if (i === undefined && FACE_ALIAS[name]) i = m.userData.shapes[FACE_ALIAS[name]];
    if (i !== undefined) m.morphTargetInfluences[i] = v;
  }
}
const V = (x, y, z) => new THREE.Vector3(x, y, z);
const JAW_AXIS = 'z', JAW_SIGN = 1;      // Character Creator's JawRoot opens around its local z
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
let level = 0, kick = 1, lastState = null, handoffAt = -9;
api.handoff = () => { handoffAt = performance.now() / 1000; kick = 0.9; };

/* ------------------------------------------------------------ gestures */
// A small library of movements, blended in and out over her base pose.
// Each returns, for progress p (0..1), arm directions (x carries which side
// she's using), and offsets for her head [pitch, yaw, roll], spine and shoulders.
const both = f => ({ L: f, R: f });
const GESTURES = {
  wave:    { dur: 1.9, arms: { R: (p, x) => ({ up: V(x * 0.45, 0.72, 0.3), fore: V(x * (0.12 + 0.38 * Math.sin(p * Math.PI * 7)), 1, 0.15) }) },
             head: () => [0, 0, 0.09] },
  shrug:   { dur: 1.4, arms: both((p, x) => ({ up: V(x * 0.22, -0.92, 0.2), fore: V(x * 0.42, 0.28, 0.86) })),   // elbows in, palms up
             shoulders: 0.18, head: () => [0.05, 0, 0.13] },
  present: { dur: 1.7, arms: both((p, x) => ({ up: V(x * 0.26, -0.85, 0.45), fore: V(x * 0.5, 0.06, 1) })) },
  point:   { dur: 1.4, arms: { R: (p, x) => ({ up: V(x * 0.12, -0.35, 0.95), fore: V(x * 0.05, 0.03, 1) }) }, head: () => [0.04, 0, 0] },
  chest:   { dur: 2.3, arms: { R: (p, x) => ({ up: V(x * 0.15, -0.9, 0.4), fore: V(-x * 0.75, 0.5, 0.45) }) }, head: () => [0.07, 0, 0.06] },
  hips:    { dur: 2.6, arms: both((p, x) => ({ up: V(x * 0.55, -0.75, -0.12), fore: V(-x * 0.6, -0.55, 0.25) })), head: () => [0, 0, 0.11] },
  crossed: { dur: 3.4, arms: { L: (p, x) => ({ up: V(x * 0.1, -0.85, 0.5), fore: V(-x * 0.95, 0.12, 0.3) }),
                               R: (p, x) => ({ up: V(x * 0.1, -0.8, 0.52), fore: V(-x * 0.95, 0.22, 0.32) }) } },
  temple:  { dur: 3.0, arms: { R: (p, x) => ({ up: V(x * 0.35, 0.15, 0.6), fore: V(-x * 0.3, 0.9, 0.15) }) }, head: () => [-0.08, 0, 0.1] },
  lookup:  { dur: 2.6, head: () => [-0.24, 0.16, 0.05] },
  nod:     { dur: 0.9, head: p => [0.13 * Math.sin(p * Math.PI * 2), 0, 0] },
  shake:   { dur: 1.0, head: p => [0, 0.14 * Math.sin(p * Math.PI * 3), 0] },
  hair:    { dur: 2.1, arms: { R: (p, x) => ({ up: V(x * 0.45, 0.5, 0.35), fore: V(-x * 0.25, 0.9, -0.2) }) }, head: () => [0, 0, 0.13] },
  bow:     { dur: 1.4, spine: p => 0.16 * Math.sin(p * Math.PI), head: p => [0.12 * Math.sin(p * Math.PI), 0, 0] },
  beat:    { dur: 1.1, arms: { R: (p, x) => ({ up: V(x * 0.15, -0.85, 0.42), fore: V(x * 0.1, 0.35 * Math.sin(p * Math.PI * 3), 1) }) } }
};
let gest = null, lastGest = '';
function playGesture(name, force) {
  if (reduce || !GESTURES[name] || (gest && !force)) return;
  gest = { name, t0: performance.now() / 1000, def: GESTURES[name] }; lastGest = name;
}
function gestureNow(now) {                       // [weight, progress]
  if (QS.get('gesture') && GESTURES[QS.get('gesture')]) {      // testing: hold one gesture
    gest = { name: QS.get('gesture'), t0: 0, def: GESTURES[QS.get('gesture')] }; return [1, Number(QS.get('gp') || 0.5)];
  }
  if (!gest) return [0, 0];
  const p = (now - gest.t0) / gest.def.dur;
  if (p >= 1) { gest = null; return [0, 0]; }
  const e = Math.min(1, p / 0.18, (1 - p) / 0.22);
  return [e * e * (3 - 2 * e), p];
}
const pickFrom = list => { const opts = list.filter(n => n !== lastGest); return opts[Math.floor(Math.random() * opts.length)]; };

// expressions, using eyes and brows (and the mouth's corners) so lip-sync stays free
const EMO = {
  joy:       { Fcl_EYE_Joy: 0.45, Fcl_BRW_Joy: 0.5, mouthSmileLeft: 0.4, mouthSmileRight: 0.4, cheekSquintLeft: 0.3, cheekSquintRight: 0.3 },
  fun:       { Fcl_EYE_Fun: 0.35, Fcl_BRW_Fun: 0.45, mouthSmileLeft: 0.32, mouthSmileRight: 0.14, browOuterUpLeft: 0.3 },
  sorrow:    { Fcl_BRW_Sorrow: 0.55, Fcl_EYE_Sorrow: 0.3, browInnerUp: 0.5, mouthFrownLeft: 0.2, mouthFrownRight: 0.2 },
  surprised: { Fcl_BRW_Surprised: 0.6, Fcl_EYE_Surprised: 0.35, browInnerUp: 0.4, eyeWideLeft: 0.3, eyeWideRight: 0.3 },
  warm:      { Fcl_BRW_Joy: 0.3, Fcl_EYE_Joy: 0.2, browInnerUp: 0.25, mouthSmileLeft: 0.25, mouthSmileRight: 0.25 }
};
const EMO_KEYS = [...new Set(Object.values(EMO).flatMap(e => Object.keys(e)))];
const emo = { name: null, w: 0, until: 0 };
function emote(name, secs) { emo.name = name; emo.until = performance.now() / 1000 + (secs || 3); }

// what she says decides how she moves
api.say = text => {
  const t = (text || '').toLowerCase().trim();
  if (/\b(sorry|can't|couldn't|no luck|don't know|not sure|hit a wall|didn't (work|go)|tripped)\b/.test(t)) { playGesture('shrug', true); emote('sorrow', 3); }
  else if (t.length < 70 && /^(hey|hi|hello|morning|good (morning|afternoon|evening)|evening|afternoon|back online)\b/.test(t)) { greet(); }
  else if (/\b(anytime|you're welcome|my pleasure|thank)/.test(t)) { playGesture('nod', true); emote('joy', 2.5); }
  else if (/\b(miss you|proud|together|here for you|i'm here|promise|always|believe in you)\b/.test(t)) { playGesture('chest', true); emote('warm', 3); }
  else if (/\?\s*$/.test(t) && /\b(you|me|really|sure|miss|admit)\b/.test(t)) { playGesture('hips', true); emote('fun', 3); }
  else if (/!\s*$/.test(t)) { playGesture('present', true); emote('surprised', 2); }
  else { const g = pickFrom(['present', 'point', 'beat', 'nod', 'beat']); playGesture(g); if (Math.random() < 0.45) emote(Math.random() < 0.6 ? 'fun' : 'joy', 2.2); }
};
let lastWave = -1e9;                         // she waves on her first appearance and after a long break
function greet() {
  const now = performance.now() / 1000;
  if (now - lastWave > 600) { lastWave = now; playGesture('wave', true); emote('joy', 2.5); }
  else { playGesture('nod', true); emote('joy', 1.6); }
}
api.appear = greet;

let stateSince = 0, nextIdleMove = 0, hairDone = false;
function stateGestures(now) {
  const inState = now - stateSince;
  if (api.state === 'thinking' && !gest && inState > 0.4 && now > nextIdleMove) {
    playGesture(pickFrom(['crossed', 'temple', 'lookup', 'crossed'])); nextIdleMove = now + 3.5 + Math.random() * 1.5;
  } else if (api.state === 'listening' && !gest && now > nextIdleMove) {
    if (inState > 6 && !hairDone) { playGesture('hair'); hairDone = true; } else playGesture('nod');
    nextIdleMove = now + 2.4 + Math.random() * 1.4;
  } else if (api.state === 'idle' && !gest && now > nextIdleMove && inState > 1.5) {
    playGesture(pickFrom(['lookup', 'nod'])); nextIdleMove = now + 7 + Math.random() * 6;
  }
}

function animate(t, dt) {
  const tg = TARGET[api.state] || TARGET.idle;
  if (api.state !== lastState) {
    if (lastState) kick = 0.8;
    if (lastState === 'speaking' && api.state !== 'speaking') playGesture('nod');
    lastState = api.state; if (still) Object.assign(cur, tg);
    stateSince = performance.now() / 1000; hairDone = false; nextIdleMove = 0;
  }
  const k = Math.min(1, dt * 2.6);
  for (const key in cur) cur[key] += (tg[key] - cur[key]) * k;
  level += (api.lv - level) * Math.min(1, dt * (api.lv > level ? 20 : 8));
  kick = Math.max(0, kick - dt * 1.8);

  const pulse = Math.max(0, 1 - Math.abs((performance.now() / 1000 - handoffAt) - 0.5) / 0.5);
  U.uTime.value = reduce ? 3 : t; U.uLevel.value = Math.min(1, level + pulse * 0.8);
  U.uBright.value = cur.bright * (1 + cur.speak * level * 0.25 + kick * 0.25);
  U.uGlitch.value = Math.min(1, cur.glitch + kick * 0.5 + (Math.random() < 0.003 ? 0.6 : 0));
  U.uThink.value = cur.think; U.uWarn.value = cur.warn;
  U.uTint.value.copy(COLORS.base).lerp(COLORS.think, cur.think * 0.55).lerp(COLORS.warn, cur.warn * 0.75);
  U.uRim.value.copy(COLORS.rim).lerp(COLORS.thinkRim, cur.think * 0.5).lerp(COLORS.warnRim, cur.warn * 0.7);
  halo.forEach((r, i) => { r.rotation.z = t * (0.06 + i * 0.03) * (i % 2 ? -1 : 1) + i; });
  thinkRings.forEach((r, i) => { r.rotation.set(Math.PI / 2 + 0.35 * Math.sin(t * 0.3 + i), t * (0.4 + i * 0.15) * (i % 2 ? -1 : 1), 0.25 * i); });

  if (!model) return;
  if (bones.Head) bones.Head.getWorldPosition(U.uHeadPos.value);
  for (const n in rest) bones[n].quaternion.copy(rest[n]);
  const m = reduce ? 0 : 1, s = side;
  const now = performance.now() / 1000;
  stateGestures(now);
  const [gw, gp] = gestureNow(now), gd = gest ? gest.def : null;
  const gh = gd && gd.head ? gd.head(gp) : [0, 0, 0];
  // breathing, weight shift, attentive lean
  const breath = Math.sin(t * 1.25) * m;
  turn('Hips', 0, 0.04 * Math.sin(t * 0.31) * m, 0.03 * Math.sin(t * 0.31) * m);
  turn('Spine', 0.02 * cur.listen, 0, -0.03 * Math.sin(t * 0.31) * m);
  turn('Spine1', 0.012 * breath + 0.04 * cur.listen - 0.02 * cur.think + (gd && gd.spine ? gd.spine(gp) * gw : 0), 0, 0);
  turn('Spine2', 0.012 * breath, 0.06 * cur.speak * Math.sin(t * 0.9) * m, 0);
  // gaze: wander when idle, at you when listening or speaking, up and aside when thinking
  const wander = 1 - Math.max(cur.listen, cur.speak, cur.warn);
  const yaw = (0.22 * Math.sin(t * 0.23) + 0.1 * Math.sin(t * 0.67)) * wander * m - 0.28 * cur.think * s;
  const pitch = (0.05 * Math.sin(t * 0.41)) * wander * m - 0.16 * cur.think + 0.05 * cur.listen
    + cur.speak * level * 0.07 * Math.sin(t * 6.5);
  const roll = 0.1 * cur.listen * s + 0.12 * cur.think * s + 0.04 * Math.sin(t * 0.5) * m;
  const hp = pitch + gh[0] * gw, hy = yaw + gh[1] * gw * s, hr = roll + gh[2] * gw * s;
  turn('Neck', hp * 0.4, hy * 0.4, hr * 0.35);
  turn('Head', hp * 0.6, hy * 0.6, hr * 0.65);
  turn('LeftEye', -pitch * 0.2, yaw * 0.25, 0); turn('RightEye', -pitch * 0.2, yaw * 0.25, 0);
  const shrug = gd && gd.shoulders ? gd.shoulders * gw : 0;
  turn('LeftShoulder', 0, 0, (-0.02 * breath - shrug) * s); turn('RightShoulder', 0, 0, (0.02 * breath + shrug) * s);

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
    // the hand-off: her right arm sweeps out toward the screen as your app comes forward
    const ho = Math.max(0, 1 - Math.abs((performance.now() / 1000 - handoffAt) - 0.7) / 0.7);
    if (right && ho > 0.01) { const e = ho * ho * (3 - 2 * ho); up = mix(up, V(x * 0.75, 0.08, 0.45), e); fore = mix(fore, V(x * 0.85, 0.2, 0.35), e); }
    const ga = gd && gd.arms ? gd.arms[right ? 'R' : 'L'] : null;
    if (ga && gw > 0.001) { const gpose = ga(gp, x); up = mix(up, gpose.up, gw); fore = mix(fore, gpose.fore, gw); }
    up.x += 0.02 * Math.sin(t * 0.8 + L) * m;
    const nm = L > 0 ? 'Left' : 'Right';
    aim(nm + 'Arm', nm + 'ForeArm', up.normalize());
    aim(nm + 'ForeArm', nm + 'Hand', fore.normalize());
    turn(nm + 'Hand', 0, 0, 0.1 * Math.sin(t * 1.1 + L) * m);
  }

  // face: lip-sync from her loudness, blinks, a resting half-smile
  const talk = cur.speak * level;
  if (bones.Jaw) {                       // a jaw bone opens her mouth when there are no face shapes
    const open = QS.has('jawtest') ? 1 : Math.min(1, talk * 1.3) * (0.7 + 0.3 * Math.sin(t * 17));
    const ax = QS.get('jawaxis') || JAW_AXIS, amt = 0.22 * open * (QS.get('jawsign') === '-' ? -1 : JAW_SIGN);
    turn('Jaw', ax === 'x' ? amt : 0, ax === 'y' ? amt : 0, ax === 'z' ? amt : 0);
  }
  face('jawOpen', Math.min(0.5, talk * 0.75));
  face('viseme_aa', talk * (0.45 + 0.35 * Math.sin(t * 11)));
  face('viseme_O', talk * 0.45 * Math.max(0, Math.sin(t * 7.3)));
  face('viseme_E', talk * 0.4 * Math.max(0, Math.sin(t * 9.1 + 1)));
  face('mouthFunnel', talk * 0.35 * Math.max(0, Math.sin(t * 7.3)));
  face('mouthStretchLeft', talk * 0.25 * Math.max(0, Math.sin(t * 9.1 + 1))); face('mouthStretchRight', talk * 0.25 * Math.max(0, Math.sin(t * 9.1 + 1)));
  face('mouthLowerDownLeft', talk * 0.3); face('mouthLowerDownRight', talk * 0.3);
  face('mouthSmileLeft', 0.22 * (1 - cur.think) * (1 - cur.warn)); face('mouthSmileRight', 0.22 * (1 - cur.think) * (1 - cur.warn));
  face('browInnerUp', 0.25 * cur.think + 0.2 * cur.warn + 0.1 * cur.listen);
  face('mouthPressLeft', 0.3 * cur.think); face('mouthPressRight', 0.3 * cur.think);
  // expressions blend on top of her resting face, never below it
  emo.w += ((emo.name && now < emo.until ? 1 : 0) - emo.w) * Math.min(1, dt * 4);
  const restSmile = 0.22 * (1 - cur.think) * (1 - cur.warn), restBrow = 0.25 * cur.think + 0.2 * cur.warn + 0.1 * cur.listen;
  const base = { mouthSmileLeft: restSmile, mouthSmileRight: restSmile, browInnerUp: restBrow };
  const active = emo.name ? EMO[emo.name] : {};
  for (const k of EMO_KEYS) {
    const v = (active[k] || 0) * emo.w;
    face(k, k in base ? Math.max(base[k], v) : v);
  }
  if (t > nextBlink) { blinkAt = t; nextBlink = t + 2.2 + Math.random() * 3.8; }
  const bt = (t - blinkAt) / 0.09, blink = bt >= 0 && bt < 2 ? 1 - Math.abs(bt - 1) : 0;
  face('eyeBlinkLeft', reduce ? 0 : blink); face('eyeBlinkRight', reduce ? 0 : blink);
}
let blinkAt = -9, nextBlink = 2;

/* ------------------------------------------------------------ camera */
const camT = new THREE.Vector3(), camP = new THREE.Vector3();
function frameCamera(aspect) {
  if (QS.get('cam') === 'body') {           // testing: a close-up of her torso and outfit
    camT.set(0, 1.0, 0); camera.position.set(0.25, 1.05, 2.1); camera.lookAt(camT); return;
  }
  if (QS.get('cam') === 'face') {           // testing: a close-up of her face
    camT.set(0, U.uHeadPos.value.y + 0.09, 0); camera.position.set(0, camT.y, 0.75); camera.lookAt(camT); return;
  }
  const fit = Math.max(1, 0.56 / aspect) * (document.body.classList.contains('desktop') ? 0.86 : 1);   // the corner window: a little closer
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
  if (vrm && vrm.springBoneManager && model && !QS.has('nophys')) { model.updateMatrixWorld(true); vrm.springBoneManager.update(Math.min(dt || 0.016, 0.05)); }
  composer.render();
}
function start() { if (!running) { running = true; last = 0; raf = requestAnimationFrame(frame); } }
function stop() { running = false; cancelAnimationFrame(raf); }
document.addEventListener('visibilitychange', () => (document.hidden ? stop() : start()));
start();

loadModel().then(g => {
  setup(g); revealStart = performance.now();
  const names = []; model.traverse(o => { if (o.isMesh && o.renderOrder !== -1) names.push(o.name); });
  const morphs = faces.length ? Object.keys(faces[0].morphTargetDictionary).slice(0, 80) : [];
  api.debug = () => ({ morphs, state: api.state, bones: Object.keys(bones).length, faces: faces.length, side, meshes: names, hip: U.uHip.value.toArray().map(v => +v.toFixed(3)), hem: +U.uHem.value.toFixed(3), scale: +model.scale.x.toFixed(4), jaw: !!bones.Jaw, head: U.uHeadPos.value.toArray().map(v => +v.toFixed(3)) });
  api.ready = true;
}).catch(e => { stop(); fallback(e); });
api.debug = () => ({ state: api.state, loading: true });
const _box = new THREE.Box3(), _c = new THREE.Vector3();
api.hit = (x, y) => {                       // is this window point on her?
  if (!model) return false;
  _box.setFromObject(model);
  const r = canvas.getBoundingClientRect();
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let i = 0; i < 8; i++) {
    _c.set(i & 1 ? _box.max.x : _box.min.x, i & 2 ? _box.max.y : _box.min.y, i & 4 ? _box.max.z : _box.min.z).project(camera);
    const px = r.left + (_c.x + 1) / 2 * r.width, py = r.top + (1 - _c.y) / 2 * r.height;
    x0 = Math.min(x0, px); x1 = Math.max(x1, px); y0 = Math.min(y0, py); y1 = Math.max(y1, py);
  }
  const w = x1 - x0;
  return x >= x0 + w * 0.18 && x <= x1 - w * 0.18 && y >= y0 && y <= y1;   // the trunk, not the outstretched arms
};
