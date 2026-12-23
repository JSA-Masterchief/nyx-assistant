/* Cortana's hologram: a bust made of ~15,000 points of light, drawn with
   WebGL and additive blending so overlapping light glows.

   The figure comes from cortana.bin: points sampled from a public-domain
   (CC0) MakeHuman character by tools/face_from_glb.py, each carrying how it
   moves when her jaw opens and when she blinks. If that file is missing,
   a procedural bust is built instead. Around her: three data rings for
   thinking, the projector's rings and drifting motes. Every frame only
   uniforms change.

   Holo.set(state) switches between booting, idle, listening, thinking,
   speaking, confirm and offline; Holo.level(v) feeds live loudness (your
   voice while listening, hers while speaking). */
(function () {
  'use strict';

  var canvas = document.getElementById('holo');
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var still = /[?&]still/.test(location.search);       // screenshots: no intro, snap to states
  var gl = canvas && (canvas.getContext('webgl', { antialias: false, alpha: true, premultipliedAlpha: true }) ||
                      canvas.getContext('experimental-webgl'));
  var api = { set: function () {}, level: function () {}, ok: !!gl };
  window.Holo = api;
  if (!gl) { var f = document.getElementById('fallback'); if (f) f.hidden = false; return; }

  /* ----------------------------------------------------------- geometry */
  var seed = 7;
  function rnd() { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; }
  function gauss(x, w) { return Math.exp(-(x * x) / w); }
  function sphere() {                                        // uniform direction
    var u = rnd() * 2 - 1, t = rnd() * Math.PI * 2, s = Math.sqrt(1 - u * u);
    return [s * Math.cos(t), u, s * Math.sin(t)];
  }

  var HEAD_Y = 0.35, HS = 1.13, RX = 0.232 * HS, RY = 0.295 * HS, RZ = 0.27 * HS;
  // A unit direction -> a point on her head (local to the head centre).
  // Bumps and dents in direction space give brow, eye sockets, nose, lips, chin.
  function headLocal(d) {
    var x = d[0], y = d[1], z = d[2];
    var rx = RX, ry = RY, rz = RZ;
    if (y < 0) { var t = -y; rx *= 1 - 0.30 * Math.pow(t, 2.4) - 0.10 * Math.max(0, t - 0.75); rz *= 1 - 0.10 * t; }   // jaw: wide, then an angle into the chin
    if (y > 0.5) { rx *= 1 - 0.10 * (y - 0.5); }
    if (z < 0) rz *= 1.14;                                                              // fuller skull
    var p = [x * rx, y * ry, z * rz];
    if (z > 0) {
      var f = Math.pow(z, 1.4);
      p[2] += f * 0.062 * gauss(x, 0.005) * gauss(y + 0.13, 0.035) * (y < 0.12 ? 1 : 0.3);  // nose ridge
      p[2] += f * 0.022 * gauss(x, 0.012) * gauss(y + 0.27, 0.004);                         // nose tip
      for (var s = -1; s <= 1; s += 2) {
        p[2] -= f * 0.055 * gauss(x - s * 0.36, 0.014) * gauss(y + 0.01, 0.010);            // eye sockets
        p[2] += f * 0.022 * gauss(x - s * 0.34, 0.035) * gauss(y - 0.16, 0.004);            // brow
        p[0] += s * f * 0.012 * gauss(x - s * 0.62, 0.02) * gauss(y + 0.12, 0.02);          // cheekbones out
        p[2] -= f * 0.018 * gauss(x - s * 0.55, 0.02) * gauss(y + 0.48, 0.02);             // cheek hollows
        p[2] += f * 0.010 * gauss(x - s * 0.55, 0.02) * gauss(y + 0.18, 0.03);              // cheekbones
      }
      p[2] += f * 0.024 * gauss(x, 0.035) * gauss(y + 0.46, 0.002);                         // upper lip
      p[2] += f * 0.026 * gauss(x, 0.030) * gauss(y + 0.55, 0.0025);                        // lower lip
      p[2] += f * 0.028 * gauss(x, 0.040) * gauss(y + 0.84, 0.010);                         // chin
    }
    return p;
  }
  function head(d) { var p = headLocal(d); return [p[0], p[1] + HEAD_Y, p[2]]; }
  function norm(v) { var l = Math.hypot(v[0], v[1], v[2]) || 1; return [v[0] / l, v[1] / l, v[2] / l]; }
  // the front surface point at local (x, y): solve for the direction that lands there
  function face(x, y, lift) {
    x *= HS; y *= HS;
    var d = norm([x / RX, y / RY, Math.sqrt(Math.max(0.02, 1 - (x / RX) * (x / RX) - (y / RY) * (y / RY)))]);
    for (var it = 0; it < 4; it++) {
      var p = headLocal(d);
      d = norm([d[0] + (x - p[0]) / RX, d[1] + (y - p[1]) / RY, d[2]]);
    }
    p = headLocal(d);
    return [p[0], p[1] + HEAD_Y, p[2] + (lift || 0.004)];
  }
  function hairline(d) {
    return 0.42 - 0.62 * (1 - d[2]) / 2 + 0.04 * Math.abs(d[0])
      - 0.16 * gauss(d[0] + 0.42, 0.06) * Math.max(0, d[2]);          // side-swept fringe
  }

  // the shoulders: the top edge slopes down from the neck and rounds into the arms
  var SW = 0.52;                                          // half shoulder width
  function shoulderTop(ax) {
    if (ax < 0.08) return -0.02;
    var s = Math.min(1, (ax - 0.08) / (SW - 0.08));
    return -0.06 - 0.10 * s - 0.035 * s * s * s - 0.16 * Math.pow(Math.max(0, (s - 0.82) / 0.18), 2);
  }
  function chestZ(x, y) {                                 // front surface depth
    var w = Math.max(0, 1 - Math.pow(x / (SW + 0.04), 2));
    return 0.15 * Math.sqrt(w) * (0.75 + 0.25 * Math.min(1, (-0.05 - y) / 0.25)) - 0.035;
  }

  var P = [], S = [], K = [], T = [], J = [], JD = [], BD = [];
  function add(p, kind, t, jaw, jd, bd) {
    P.push(p[0], p[1], p[2]); S.push(rnd()); K.push(kind); T.push(t || 0); J.push(jaw || 0);
    jd = jd || [0, -0.045 * (kind < 4 || kind > 6 ? (jaw || 0) : 0), 0]; JD.push(jd[0], jd[1], jd[2]);
    bd = bd || [0, 0, 0]; BD.push(bd[0], bd[1], bd[2]);
  }
  function curve(n, fn, kind, jaw) { for (var i = 0; i <= n; i++) { var c = fn(i / n); add(face(c[0], c[1]), kind, i / n, jaw || 0); } }

  function procedural() {
  // 0 skin, sculpted by light: points gather where a key light from the
  // upper left hits and thin out in shadow (eye sockets, under the cheek-
  // bones and jaw). Density does the shading, so the face reads as a face.
  var LIGHT = norm([-0.38, 0.42, 0.82]);
  function lit(d) {
    var a = Math.abs(d[1]) > 0.95 ? [1, 0, 0] : [0, 1, 0];
    var t1 = norm([d[1] * a[2] - d[2] * a[1], d[2] * a[0] - d[0] * a[2], d[0] * a[1] - d[1] * a[0]]);
    var t2 = [d[1] * t1[2] - d[2] * t1[1], d[2] * t1[0] - d[0] * t1[2], d[0] * t1[1] - d[1] * t1[0]];
    var e = 0.012, p0 = headLocal(d);
    var p1 = headLocal(norm([d[0] + e * t1[0], d[1] + e * t1[1], d[2] + e * t1[2]]));
    var p2 = headLocal(norm([d[0] + e * t2[0], d[1] + e * t2[1], d[2] + e * t2[2]]));
    var u = [p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]], v = [p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]];
    var n = norm([u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]);
    if (n[0] * p0[0] + n[1] * p0[1] + n[2] * p0[2] < 0) n = [-n[0], -n[1], -n[2]];
    return Math.max(0, n[0] * LIGHT[0] + n[1] * LIGHT[1] + n[2] * LIGHT[2]);
  }
  for (var i = 0; i < 26000; i++) {
    var d = sphere();
    if (d[2] < 0 && rnd() < 0.7) continue;
    if (d[1] > hairline(d) + 0.03) continue;                             // under the hair
    var keep = 0.06 + 0.94 * Math.pow(lit(d), 2.2);
    if (d[2] > 0.35) keep *= 1.0; else keep *= 0.55;
    if (rnd() > keep * 0.42) continue;
    var jaw = d[2] > 0.2 && d[1] < -0.5 ? Math.min(1, (-0.5 - d[1]) * 5) : 0;
    add(head(d), 0, 0, jaw);
  }
  // 8 features, drawn as fine lines of light
  for (var side = -1; side <= 1; side += 2) {
    var ex = side * 0.083, ey = 0.0;
    curve(30, function (t) { var o = side > 0 ? t : 1 - t, flick = Math.max(0, o - 0.85) * 0.09;
      return [ex + (t - 0.5) * 0.078, ey + 0.012 * Math.sin(Math.PI * Math.min(1, t)) + flick]; }, 8);   // upper lid + flick
    curve(20, function (t) { return [ex + (t - 0.5) * 0.064, ey - 0.008 * Math.sin(Math.PI * t)]; }, 8);                              // lower lid
    curve(24, function (t) { return [side * 0.082 + (t - 0.5) * 0.085, 0.048 + 0.011 * Math.sin(Math.PI * t) - side * (t - 0.5) * 0.012]; }, 8); // brow
    for (var k = 0; k < 14; k++) { var a = rnd() * 6.283, rr = Math.sqrt(rnd()) * 0.011; add(face(ex + Math.cos(a) * rr, ey + 0.001 + Math.sin(a) * rr, 0.006), 7); }  // iris
    curve(10, function (t) { return [side * (0.012 + 0.016 * t), -0.088 + 0.006 * Math.sin(Math.PI * t)]; }, 8);                     // nostril
  }
  curve(16, function (t) { return [0.006, 0.015 - t * 0.085]; }, 8);                                                                  // nose bridge
  curve(34, function (t) { var x = (t - 0.5) * 0.094; return [x, -0.142 + 0.004 * Math.cos(x * 70) - 0.004]; }, 8);                  // lip line
  curve(26, function (t) { var x = (t - 0.5) * 0.08; return [x, -0.134 + 0.003 * Math.cos(x * 110)]; }, 8);                          // upper lip
  curve(24, function (t) { var x = (t - 0.5) * 0.07; return [x, -0.158 - 0.009 * Math.sin(Math.PI * t)]; }, 8, 1);                  // lower lip
  // 1 hair: short and swept. Strands start along a side parting and comb
  // across and back, sitting just off the skull with a little volume on top.
  for (var strand = 0; strand < 460; strand++) {
    var front = strand < 170;
    var lon0 = front ? 0.38 + (rnd() - 0.5) * 0.25 : (rnd() * 2 - 1) * Math.PI;
    var lat0 = front ? 0.80 + rnd() * 0.12 : 0.97;
    var dLon = front ? -(0.9 + rnd() * 0.9) : (lon0 > 0 ? 1 : -1) * (0.25 + rnd() * 0.35);
    var dLat = front ? -(0.18 + rnd() * 0.25) : -(1.2 + rnd() * 0.3);
    for (k = 0; k < 16; k++) {
      var tt = k / 15, lat = Math.max(-0.95, lat0 + dLat * tt), lon = lon0 + dLon * (front ? Math.sin(tt * 1.4) : tt);
      var cl = Math.sqrt(Math.max(0, 1 - lat * lat));
      d = [cl * Math.sin(lon), lat, cl * Math.cos(lon)];
      if (d[1] < hairline(d) - 0.03) break;
      var quiff = Math.max(0, d[2]) * Math.max(0, d[1] - 0.2) * (d[0] > -0.2 ? 1 : 0.45);
      var hp = headLocal(d), lift = 1.04 + 0.09 * Math.max(0, d[1]) + 0.16 * quiff - 0.02 * Math.max(0, -d[1]);
      add([hp[0] * lift, hp[1] * lift + HEAD_Y + 0.006, hp[2] * lift], 1, tt + strand * 0.37);
    }
  }
  // 2 neck
  for (i = 0; i < 520; i++) {
    var ny = 0.15 - rnd() * 0.23, na = rnd() * Math.PI * 2;
    if (Math.sin(na) < 0 && rnd() < 0.6) continue;
    var nr = 0.082 + 0.025 * Math.max(0, (-0.03 - ny) / 0.05);
    add([Math.cos(na) * nr, ny, Math.sin(na) * nr * 0.9 - 0.035], 2);
  }
  // 2 shoulders and chest: front surface, a thinner back, fading out downwards
  for (i = 0; i < 3300; i++) {
    var x = (rnd() * 2 - 1) * SW, yTop = shoulderTop(Math.abs(x)), y = -0.80 + rnd() * (yTop + 0.80);
    if (rnd() > 0.25 + 0.75 * Math.min(1, (y + 0.80) / 0.5)) continue;   // sparser towards the bottom
    var back = rnd() < 0.22, z = chestZ(x, y);
    add([x, y, back ? -z * 0.75 - 0.07 : z], 2);
  }
  // 9 contours: the shoulder line and collarbones, a little brighter
  for (i = 0; i < 360; i++) {
    x = (i / 359 * 2 - 1) * SW; if (Math.abs(x) < 0.07) continue;
    y = shoulderTop(Math.abs(x)); add([x, y, chestZ(x, y) * 0.6], 9, i / 359);
  }
  for (side = -1; side <= 1; side += 2) for (i = 0; i < 70; i++) {
    var u = i / 69; x = side * (0.025 + u * 0.27); y = -0.115 - 0.018 * Math.sin(u * 3.0) + u * 0.02;
    add([x, y, chestZ(x, y) + 0.004], 9, u);
  }
  // 3 circuit traces: right-angled paths over the chest, shoulders and temples
  for (var tr = 0; tr < 46; tr++) {
    var onHead = tr < 10, len = 18 + Math.floor(rnd() * 26), off = rnd(), dirH = rnd() < 0.5;
    var cx = onHead ? (rnd() < 0.5 ? -1 : 1) * (0.13 + rnd() * 0.06) : (rnd() * 2 - 1) * (SW - 0.06);
    var cy = onHead ? HEAD_Y - 0.06 + rnd() * 0.16 : shoulderTop(Math.abs(cx)) - 0.03 - rnd() * 0.3;
    var stepX = (rnd() < 0.5 ? -1 : 1) * 0.011;
    for (k = 0; k < len; k++) {
      if (k % 6 === 5) dirH = !dirH;
      if (dirH) cx += stepX; else cy -= 0.012;
      var q;
      if (onHead) {
        var lx = Math.max(-RX * 0.98, Math.min(RX * 0.98, cx)), ly = cy - HEAD_Y;
        if (Math.abs(lx) / RX + Math.abs(ly) / RY > 1.25 || Math.abs(lx) < 0.11) break;
        q = face(lx, ly, 0.006);
      } else {
        if (Math.abs(cx) > SW || cy > shoulderTop(Math.abs(cx)) - 0.01 || cy < -0.62) break;
        q = [cx, cy, chestZ(cx, cy) + 0.004];
      }
      add(q, 3, k / len + off);
    }
  }
  }

  function extras() {
    var i, r, rad, n, b;
  // 4 thinking rings: three tilted rings of dashes around her head
  for (var r = 0; r < 3; r++) for (i = 0; i < 260; i++) add([0, HEAD_Y, 0], 4, i / 260 + r, r);
  // 5 projector rings under her
  for (r = 0; r < 5; r++) {
    var rad = 0.16 + r * 0.11, n = 90 + r * 40;
    for (i = 0; i < n; i++) { var b = i / n * Math.PI * 2; add([Math.cos(b) * rad, -0.74, Math.sin(b) * rad], 5, rad, r); }
  }
  // 6 motes drifting up the beam
  for (i = 0; i < 160; i++) add([(rnd() - 0.5) * 0.9, rnd(), (rnd() - 0.5) * 0.5], 6, rnd());

  }

  // the scanned figure, if present: x y z kind  jaw(dx dy dz)  blink(dx dy dz)
  function fromScan(buf) {
    var f = new Float32Array(buf);
    for (var i = 0; i + 9 < f.length; i += 10)
      add([f[i], f[i + 1], f[i + 2]], f[i + 3], rnd(), 0, [f[i + 4], f[i + 5], f[i + 6]], [f[i + 7], f[i + 8], f[i + 9]]);
  }

  var COUNT = 0;

  /* ----------------------------------------------------------- shaders */
  var VS = [
    'precision highp float;',
    'attribute vec3 aPos, aJawD, aBlinkD; attribute float aSeed, aKind, aT, aJaw;',
    'uniform float uBlink, uTime, uYaw, uPitch, uLevel, uThink, uListen, uSpeak, uBright, uGlitch, uBoot, uWarn, uAspect, uScale, uPx, uPass;',
    'varying vec3 vColor; varying float vAlpha;',
    'float hash(float n){ return fract(sin(n) * 43758.5453); }',
    'vec3 yaw(vec3 p, float a){ float c = cos(a), s = sin(a); return vec3(c*p.x + s*p.z, p.y, -s*p.x + c*p.z); }',
    'vec3 pitch(vec3 p, float a){ float c = cos(a), s = sin(a); vec3 q = p - vec3(0., .1, 0.); return vec3(q.x, c*q.y - s*q.z, s*q.y + c*q.z) + vec3(0., .1, 0.); }',
    'void main(){',
    '  vec3 p = aPos; float alpha = 1.0, size = 1.0; vec3 col = vec3(.35, .82, 1.);',
    '  float body = step(aKind, 3.5) + step(6.5, aKind);',
    '  if (body > .5) {',
    '    p += aJawD * uSpeak * uLevel * .75 + aBlinkD * uBlink;',                // mouth and eyelids
    '    p.y += .006 * sin(uTime * 1.3) * step(p.y, .05);',                       // breathing
    '    p += .0035 * vec3(sin(uTime*1.7 + aSeed*40.), cos(uTime*1.3 + aSeed*30.), 0.) * (1. + uListen * uLevel * 4.);',
    '    float nod = .05 * uSpeak * uLevel * step(.08, aPos.y);',
    '    p = pitch(p, uPitch + nod * .6);',
    '    p = yaw(p, uYaw * (aPos.y > .1 ? 1. : .55));',                         // head turns more than shoulders
    '  }',
    '  if (aKind == 0.) { alpha = .62; size = .95; }',
    '  else if (aKind == 1.) { alpha = .62 + .2 * sin(aT * 9. + uTime * .8); col = vec3(.62, .48, 1.); size = .95; }',
    '  else if (aKind == 2.) { alpha = .45 * smoothstep(-.80, -.32, aPos.y); size = .95; }',
    '  else if (aKind == 3.) {',
    '    float speed = .22 + uThink * .6, ph = fract(aT - uTime * speed);',
    '    float pulse = exp(-ph * ph * 160.) + exp(-(ph - .5) * (ph - .5) * 160.) * .6;',
    '    alpha = (.12 + 1.4 * pulse) * smoothstep(-.66, -.30, aPos.y + .25 * step(0., aPos.y)); col = mix(col, vec3(.85, .97, 1.), .6); size = .8 + pulse * .7;',
    '  }',
    '  else if (aKind == 8.) { alpha = .5; col = mix(col, vec3(.8, .96, 1.), .5); size = .85; }',
    '  else if (aKind == 9.) { alpha = .7 * smoothstep(-.5, -.1, aPos.y); col = mix(col, vec3(.8, .96, 1.), .4); size = .9; }',
    '  else if (aKind == 7.) { alpha = .38; col = vec3(.75, .93, 1.); size = .75;',
    '    alpha *= 1. - uBlink * .85; }',
    '  else if (aKind == 4.) {',
    '    float ring = aJaw, ang = fract(aT) * 6.2831 + uTime * (.9 + ring * .45) * (mod(ring, 2.) > .5 ? -1. : 1.);',
    '    float rr = .54 + ring * .07;',
    '    vec3 q = vec3(cos(ang) * rr, 0., sin(ang) * rr);',
    '    float tilt = .35 + ring * .5;',
    '    q = vec3(q.x, q.y * cos(tilt) - q.z * sin(tilt), q.y * sin(tilt) + q.z * cos(tilt));',
    '    q = yaw(q, ring * 1.9 + uTime * .1);',
    '    p = q + vec3(0., .35, 0.);',
    '    alpha = uThink * .9 * step(.38, fract(aT * 23. + ring * .3)); col = mix(col, vec3(.62, .55, 1.), .5); size = 1.1;',
    '  }',
    '  else if (aKind == 5.) {',
    '    float r = aT, wave = sin(r * 34. - uTime * 5.) * .5 + .5;',
    '    alpha = .24 + uListen * (.25 + 1.2 * uLevel) * wave + uSpeak * uLevel * .5;',
    '    p = yaw(p, uTime * (.05 + aJaw * .02) * (mod(aJaw, 2.) > .5 ? -1. : 1.));',
    '    size = .95;',
    '  }',
    '  else if (aKind == 6.) {',
    '    float yy = fract(aT + uTime * .035); p.y = -.72 + yy * 1.35; p.x *= .3 + yy * .8; p.z *= .3 + yy * .8;',
    '    alpha = .35 * sin(yy * 3.14159); size = .9;',
    '  }',
    // scanlines, sweep band, flicker
    '  float scan = .78 + .22 * sin(aPos.y * 260. - uTime * 3.);',
    '  float by = (aPos.y - (fract(uTime * .16) * 1.9 - .8)) * 11.; float band = exp(-by * by);',
    '  alpha *= scan; alpha += band * .35 * body;',
    '  if (uGlitch > 0.) { float row = floor(aPos.y * 26.), g = step(1. - uGlitch * .25, hash(row + floor(uTime * 14.)));',
    '    p.x += g * (hash(row * 7. + floor(uTime * 14.)) - .5) * .12; alpha *= 1. - g * .4; }',
    // materialise from the projector upwards
    '  float rise = uBoot * 1.9 - .78, front = 1. - smoothstep(rise - .08, rise, aPos.y);',
    '  p += (1. - front) * (vec3(hash(aSeed * 91.), hash(aSeed * 37.), hash(aSeed * 13.)) - .5) * .5;',
    '  alpha *= front;',
    // depth: the far side shows through, dimmer
    '  float depth = smoothstep(-.42, .38, p.z);',
    '  if (body > .5) alpha *= .38 + .62 * depth;',
    '  col = mix(col, vec3(.62, .55, 1.), uThink * .35);',
    '  col = mix(col, vec3(1., .70, .32), uWarn * .62);',
    '  float cam = 3.1, persp = 2.2 / (cam - p.z);',
    '  vec2 xy = vec2(p.x, p.y - .05) * persp * uScale;',
    '  gl_Position = vec4(xy.x / uAspect, xy.y, 0., 1.);',
    '  float glow = uPass;',                                                     // pass 1 = soft halo
    '  gl_PointSize = uPx * size * persp * (glow > .5 ? 5.5 : 1.0);',
    '  vAlpha = alpha * uBright * (glow > .5 ? .07 : 1.);',
    '  vColor = col;',
    '}'].join('\n');
  var FS = [
    'precision mediump float; varying vec3 vColor; varying float vAlpha;',
    'void main(){ vec2 c = gl_PointCoord - .5; float d = dot(c, c) * 4.;',
    '  float a = exp(-d * 3.2) * (1. - smoothstep(.85, 1., d));',
    '  float l = a * vAlpha; gl_FragColor = vec4(vColor * l, l); }'].join('\n');

  function sh(type, src) {
    var s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  }
  var prog = gl.createProgram();
  try { gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(prog); }
  catch (e) { console.error(e); api.ok = false; document.getElementById('fallback').hidden = false; return; }
  gl.useProgram(prog);

  function attr(name, data, n) {
    var b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.STATIC_DRAW);
    var loc = gl.getAttribLocation(prog, name); gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, n, gl.FLOAT, false, 0, 0);
  }
  function upload() {
    attr('aPos', P, 3); attr('aSeed', S, 1); attr('aKind', K, 1); attr('aT', T, 1); attr('aJaw', J, 1);
    attr('aJawD', JD, 3); attr('aBlinkD', BD, 3);
    COUNT = K.length; api.points = COUNT;
  }
  var U = {};
  ['uTime', 'uYaw', 'uPitch', 'uLevel', 'uThink', 'uListen', 'uSpeak', 'uBright', 'uGlitch', 'uBoot', 'uWarn',
   'uAspect', 'uScale', 'uPx', 'uPass', 'uBlink'].forEach(function (n) { U[n] = gl.getUniformLocation(prog, n); });
  gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);                 // additive: light adds up
  gl.clearColor(0, 0, 0, 0);

  /* ----------------------------------------------------------- states */
  var TARGETS = {
    booting:   { bright: .8,  think: .3, listen: 0, speak: 0, warn: 0, glitch: .25, yawAmp: .15 },
    idle:      { bright: .78, think: 0,  listen: 0, speak: 0, warn: 0, glitch: 0,   yawAmp: .32 },
    listening: { bright: 1.0, think: 0,  listen: 1, speak: 0, warn: 0, glitch: 0,   yawAmp: .04 },
    thinking:  { bright: .92, think: 1,  listen: 0, speak: 0, warn: 0, glitch: .05, yawAmp: .12 },
    speaking:  { bright: .95, think: 0,  listen: 0, speak: 1, warn: 0, glitch: 0,   yawAmp: .08 },
    confirm:   { bright: 1.0, think: 0,  listen: .6, speak: 0, warn: 1, glitch: 0,  yawAmp: .02 },
    offline:   { bright: .32, think: 0,  listen: 0, speak: 0, warn: 0, glitch: .5,  yawAmp: .1 }
  };
  var cur = { bright: 0, think: 0, listen: 0, speak: 0, warn: 0, glitch: .3, yawAmp: .15 };
  var target = TARGETS.booting, level = 0, levelIn = 0, boot = reduce || still ? 1 : 0, kick = 0, state = 'booting';
  api.set = function (s) {
    if (!TARGETS[s] || s === state) return;
    if (state === 'booting' || s === 'listening' || s === 'confirm') kick = 1;     // a flicker on big changes
    state = s; target = TARGETS[s];
    if (still) { for (var k in target) cur[k] = target[k]; kick = 0; }
  };
  api.level = function (v) { levelIn = Math.max(0, Math.min(1, +v || 0)); };

  /* ----------------------------------------------------------- loop */
  var W = 0, H = 0, dpr = 1;
  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    var r = canvas.getBoundingClientRect(); W = Math.max(1, r.width); H = Math.max(1, r.height);
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    gl.viewport(0, 0, canvas.width, canvas.height);
  }
  window.addEventListener('resize', resize); resize();

  var t0 = performance.now(), last = 0, raf = 0, running = false, blinkAt = -9, nextBlink = 3;
  function frame(now) {
    if (!running) return;
    raf = requestAnimationFrame(frame);
    var busy = state !== 'idle' && state !== 'offline';
    if (now - last < (busy ? 15 : 32)) return;                           // 60 fps when active, 30 at rest
    var dt = Math.min(0.1, (now - last) / 1000); last = now;
    var t = (now - t0) / 1000;
    for (var k in cur) cur[k] += (target[k] - cur[k]) * Math.min(1, dt * 3.2);
    level += (levelIn - level) * Math.min(1, dt * (levelIn > level ? 22 : 7));
    kick = Math.max(0, kick - dt * 2.2);
    if (boot < 1) boot = Math.min(1, (now - t0) / 2600);                // wall clock: same on slow GPUs
    if (t > nextBlink) { blinkAt = t; nextBlink = t + 2.5 + Math.random() * 4; }
    var bt = (t - blinkAt) / 0.16, blinkv = bt >= 0 && bt < 2 ? 1 - Math.abs(bt - 1) : 0;
    gl.uniform1f(U.uBlink, reduce ? 0 : blinkv);
    var yawv = Math.sin(t * 0.21) * cur.yawAmp + Math.sin(t * 0.53) * cur.yawAmp * 0.25;
    document.documentElement.style.setProperty('--lv', level.toFixed(3));

    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform1f(U.uTime, reduce ? 4 : t); gl.uniform1f(U.uYaw, reduce ? 0 : yawv);
    gl.uniform1f(U.uPitch, -0.03 - cur.listen * 0.05 + cur.think * 0.06);
    gl.uniform1f(U.uLevel, level); gl.uniform1f(U.uThink, cur.think); gl.uniform1f(U.uListen, cur.listen);
    gl.uniform1f(U.uSpeak, cur.speak); gl.uniform1f(U.uWarn, cur.warn);
    gl.uniform1f(U.uBright, cur.bright * (1 + cur.speak * level * 0.35 + kick * 0.4));
    gl.uniform1f(U.uGlitch, Math.min(1, cur.glitch + kick * 0.6 + (Math.random() < 0.004 ? 0.5 : 0)));
    gl.uniform1f(U.uBoot, boot);
    var aspect = W / H, scale = 1.12 * Math.min(1, aspect / 0.66);
    gl.uniform1f(U.uAspect, aspect); gl.uniform1f(U.uScale, scale);
    gl.uniform1f(U.uPx, 2.1 * dpr * Math.max(0.8, Math.min(1.5, H / 430)));
    gl.uniform1f(U.uPass, 1); gl.drawArrays(gl.POINTS, 0, COUNT);           // soft glow
    gl.uniform1f(U.uPass, 0); gl.drawArrays(gl.POINTS, 0, COUNT);           // crisp points
  }
  function start() { if (!running) { running = true; last = 0; raf = requestAnimationFrame(frame); } }
  function stop() { running = false; cancelAnimationFrame(raf); }
  document.addEventListener('visibilitychange', function () { document.hidden ? stop() : start(); });
  function go(scan) {
    if (scan) { fromScan(scan); api.source = 'scan'; } else { procedural(); api.source = 'procedural'; }
    extras(); upload(); t0 = performance.now(); start();
  }
  var ctl = window.AbortController ? new AbortController() : null;
  setTimeout(function () { if (ctl) ctl.abort(); }, 4000);
  fetch('cortana.bin', ctl ? { signal: ctl.signal } : {})
    .then(function (r) { return r.ok ? r.arrayBuffer() : null; })
    .then(function (b) { go(b && b.byteLength > 4000 ? b : null); }, function () { go(null); });
  api.debug = function () { return { boot: +boot.toFixed(2), state: state, bright: +cur.bright.toFixed(2) }; };
})();
