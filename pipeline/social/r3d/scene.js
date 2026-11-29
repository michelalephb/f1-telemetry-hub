// 3D Reels for @f1telemetryhub (Three.js). One page, five modes; frames are driven from Playwright with
// window.renderFrame(f). The page is transparent: the house chrome (background, header, hook, footer) is
// composited underneath by ffmpeg.
import * as THREE from "three";
import { Line2 } from "three/addons/lines/Line2.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { LineGeometry } from "three/addons/lines/LineGeometry.js";

const Q = new URLSearchParams(location.search);
const cfg = await (await fetch(Q.get("cfg"))).json();
const S = await (await fetch(cfg.scene)).json();
const W = 1080, H = cfg.viewH || 720, TOP = cfg.viewTop || 560;
const HUDY = cfg.hudTop || 1300;
const U = 0.1;                                    // metres -> scene units
const N = S.x.length;
const BASE = new THREE.Color("#2A3242"), DARK = new THREE.Color("#141923");

const view = document.getElementById("view");
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1);
renderer.setSize(W, H);
renderer.setClearColor(0x000000, 0);
renderer.domElement.style.position = "absolute";
renderer.domElement.style.top = TOP + "px";
view.appendChild(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(cfg.fov || 38, W / H, 1, 5000);

// ---- geometry helpers
const P = [], NRM = [];
for (let i = 0; i < N; i++) P.push(new THREE.Vector3(S.x[i] * U, 0, -S.y[i] * U));
for (let i = 0; i < N; i++) {
  const a = P[(i - 2 + N) % N], b = P[(i + 2) % N];
  const d = new THREE.Vector3().subVectors(b, a).setY(0).normalize();
  NRM.push(new THREE.Vector3(-d.z, 0, d.x));
}
const box = new THREE.Box3().setFromPoints(P);
const CEN = box.getCenter(new THREE.Vector3());
const SIZE = box.getSize(new THREE.Vector3());
const RAD = Math.max(SIZE.x, SIZE.z) * 0.5;
function smooth(arr, k) {
  const out = [];
  for (let i = 0; i < N; i++) {
    const v = new THREE.Vector3();
    for (let j = -k; j <= k; j++) v.add(arr[(i + j + N) % N]);
    out.push(v.multiplyScalar(1 / (2 * k + 1)));
  }
  return out;
}
const PS = smooth(P, Math.round(N * 0.04));       // camera path, about 200 m of smoothing
const ease = (x) => x < 0 ? 0 : x > 1 ? 1 : x * x * (3 - 2 * x);
const lerp = (a, b, x) => a + (b - a) * x;

function ribbon(width, colorAt, y = 0) {
  const pos = [], col = [], idx = [];
  for (let i = 0; i <= N; i++) {
    const k = i % N, c = colorAt(k);
    for (const s of [-1, 1]) {
      const v = P[k].clone().addScaledVector(NRM[k], s * width * U * 0.5);
      pos.push(v.x, y, v.z); col.push(c.r, c.g, c.b);
    }
    if (i < N) { const a = 2 * i; idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  g.setIndex(idx);
  const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide, transparent: true, opacity: 1 }));
  scene.add(m);
  return m;
}
function fatLine(points, color, width, opacity = 1) {
  const g = new LineGeometry();
  g.setPositions(points.flatMap((v) => [v.x, v.y, v.z]));
  const m = new LineMaterial({ color: new THREE.Color(color), linewidth: width, transparent: true, opacity, resolution: new THREE.Vector2(W, H) });
  const l = new Line2(g, m);
  l.computeLineDistances();
  scene.add(l);
  return l;
}
function dot(color, r = 9) {
  const m = new THREE.Mesh(new THREE.SphereGeometry(r * U * 1.0, 24, 16), new THREE.MeshBasicMaterial({ color }));
  const halo = new THREE.Mesh(new THREE.SphereGeometry(r * U * 2.2, 24, 16),
    new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.25, depthWrite: false }));
  m.add(halo);
  scene.add(m);
  return m;
}
const hSpeed = (v) => (v - 60) * (cfg.hScale || 0.55) * U;   // speed -> height above the track

// progress: index along the lap at lap time t for driver d (time on the reference line)
function idxAt(d, t) {
  const T = S.drivers[d].t;
  if (t <= T[0]) return 0;
  if (t >= T[N - 1]) return N - 1;
  let lo = 0, hi = N - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T[m] <= t) lo = m; else hi = m; }
  return lo + (t - T[lo]) / Math.max(1e-6, T[hi] - T[lo]);
}
const at = (arr, fi) => { const i = Math.floor(fi), f = fi - i; return arr[Math.min(i, N - 1)].clone().lerp(arr[Math.min(i + 1, N - 1)], f); };
const val = (arr, fi) => { const i = Math.floor(fi), f = fi - i; return lerp(arr[Math.min(i, N - 1)], arr[Math.min(i + 1, N - 1)], f); };

function project(v) {
  const p = v.clone().project(camera);
  return { x: (p.x * 0.5 + 0.5) * W, y: TOP + (-p.y * 0.5 + 0.5) * H, vis: p.z < 1 };
}
function orbitCam(az, elev, dist, target = CEN) {
  camera.position.set(target.x + dist * Math.cos(elev) * Math.cos(az), target.y + dist * Math.sin(elev),
    target.z + dist * Math.cos(elev) * Math.sin(az));
  camera.lookAt(target);
}
const fitDist = (k = 1) => RAD * k / Math.tan((camera.fov * Math.PI / 180) / 2) * 1.05;

// ---- callout tags (DOM), anchored in 3D
const tags = [];
function makeTag(call, drivers, anchor) {
  const el = document.createElement("div");
  el.className = "tag";
  const rows = drivers.map((d) => ({ code: S.drivers[d].code, color: S.drivers[d].color, v: call.vals[d] }))
    .filter((r) => r.v != null)
    .sort((a, b) => call.kind === "APEX" ? b.v - a.v : b.v - a.v);
  el.innerHTML = `<div class="k">${call.kind === "APEX" ? "APEX" : "TOP SPEED"}</div>` +
    rows.map((r) => `<div class="r" style="color:${r.color}">${r.code}<span class="v">${r.v}</span><span class="u">KM/H</span></div>`).join("");
  document.body.appendChild(el);
  tags.push({ el, call, anchor });
}
function placeTags(prog, fade = 1) {
  for (const t of tags) {
    const p = project(t.anchor);
    t.el.style.left = p.x + "px";
    t.el.style.top = p.y + "px";
    const on = prog >= t.call.i ? Math.min(1, (prog - t.call.i) / 25) : 0;
    const inside = p.vis && p.y > TOP + 120 && p.y < TOP + H && p.x > 110 && p.x < W - 110;
    t.el.style.opacity = inside ? on * fade : 0;
  }
}
const hud = document.getElementById("hud"), end = document.getElementById("end");

// ---- modes
const F = cfg.frames;            // total frames
const F0 = cfg.intro || 30;      // hook hold
const F1 = F - (cfg.outro || 90);   // lap ends
const lapU = (f) => Math.min(1, Math.max(0, (f - F0) / (F1 - F0)));
const D0 = cfg.drivers || [0];
const ref = S.drivers[D0[0]];
let frame;

if (cfg.mode === "landscape") {
  // the pole lap as a wall of light: height = speed; one dot runs the top edge
  ribbon(16, () => BASE);
  const c = new THREE.Color(ref.color);
  const pos = [], col = [], idx = [];
  for (let i = 0; i < N; i++) {
    const h = hSpeed(ref.speed[i]);
    pos.push(P[i].x, 0, P[i].z, P[i].x, h, P[i].z);
    const top = DARK.clone().lerp(c, 0.35 + 0.65 * (ref.speed[i] - 80) / 260);
    col.push(DARK.r, DARK.g, DARK.b, top.r, top.g, top.b);
    if (i < N - 1) { const a = 2 * i; idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  g.setIndex(idx);
  const wall = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide, transparent: true, opacity: 0.85 }));
  scene.add(wall);
  const topPts = P.map((p, i) => new THREE.Vector3(p.x, hSpeed(ref.speed[i]), p.z));
  const edge = fatLine(topPts, ref.color, 4);
  const d = dot("#F2F4F7", 10);
  hud.style.top = HUDY + "px";
  frame = (f) => {
    const u = lapU(f);
    const fi = idxAt(D0[0], u * ref.t[N - 1]);
    const n = Math.max(0, Math.floor(fi));
    g.setDrawRange(0, n * 6);
    edge.geometry.instanceCount = Math.max(0, n - 1);
    d.position.copy(at(topPts, fi));
    d.visible = f >= F0 && f < F1 + 1;
    const az = (cfg.az0 || -0.9) + (f / F) * (cfg.turn || 1.6 * Math.PI);
    orbitCam(az, cfg.elev || 0.62, fitDist(cfg.zoom || 1.15));
    const sp = Math.round(val(ref.speed, fi));
    hud.innerHTML = f < F0 || f >= F1 ? "" : `<div class="big" style="color:${ref.color}">${sp}<span class="unit"> KM/H</span></div>` +
      `<div class="row">${ref.code}, ${(u * ref.lap_s).toFixed(1)} s into the lap</div>`;
    endText(f);
  };
}

if (cfg.mode === "chase") {
  // ride along: a chase camera behind the car, the track paints itself in the car's colour behind it
  const c = new THREE.Color(ref.color);
  const rib = ribbon(16, () => BASE);
  const trail = ribbon(16, () => c, 0.05);
  const d = dot("#F2F4F7", 7);
  hud.style.top = HUDY + "px";
  frame = (f) => {
    const u = lapU(f);
    const fi = idxAt(D0[0], u * ref.t[N - 1]);
    trail.geometry.setDrawRange(0, Math.floor(fi) * 6);
    const p = at(P, fi);
    d.position.copy(p).setY(1);
    const back = (cfg.back || 0.035) * N, ahead = (cfg.ahead || 0.03) * N;
    const cp = at(PS, (fi - back + N) % N), lp = at(PS, (fi + ahead) % N);
    const tgt = p.clone().lerp(lp, 0.5);
    const chase = cp.clone().setY(cfg.camH || 55);
    const over = CEN.clone().add(new THREE.Vector3(0, fitDist(1.0), 1));
    // intro and outro from above, the lap from behind the car
    const k = ease((f - (F0 - 20)) / 25) * (1 - ease((f - F1) / 30));
    camera.position.copy(over.clone().lerp(chase, k));
    camera.lookAt(CEN.clone().lerp(tgt, k));
    const sp = Math.round(val(ref.speed, fi)), th = val(ref.throttle, fi), br = ref.brake[Math.round(fi)];
    hud.innerHTML = f < F0 || f >= F1 ? "" : `<div class="big">${sp}<span class="unit"> KM/H</span></div>` +
      `<div class="row"><span class="unit">THROTTLE</span><span class="bar"><i style="width:${th}%;background:${ref.color}"></i></span>` +
      `<span class="unit">BRAKE</span><span class="bar"><i style="width:${br ? 100 : 0}%;background:#C9A96E"></i></span></div>`;
    endText(f);
  };
}

if (cfg.mode === "sectors") {
  // who owned each mini sector: a block rises in the winner's colour as the lap passes
  ribbon(16, () => BASE);
  const E = S.sector_edges, B = S.sector_best;
  const blocks = [];
  for (let k = 0; k < B.length; k++) {
    const pos = [], idx = [];
    const c = new THREE.Color(S.drivers[B[k]].color);
    for (let i = E[k], j = 0; i <= E[k + 1]; i++, j++) {
      const v = P[i % N];
      pos.push(v.x, 0, v.z, v.x, 1, v.z);
      if (i < E[k + 1]) { const a = 2 * j; idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2); }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setIndex(idx);
    const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: c, side: THREE.DoubleSide, transparent: true, opacity: 0.9 }));
    m.scale.y = 0.0001;
    scene.add(m);
    const capPts = []; for (let i = E[k]; i <= E[k + 1]; i++) capPts.push(P[i % N].clone().setY(1));
    const cap = fatLine(capPts, S.drivers[B[k]].color, 5);
    cap.scale.y = 0.0001;
    blocks.push({ m, cap, k });
  }
  const d = dot("#F2F4F7", 9);
  hud.style.top = HUDY + "px";
  frame = (f) => {
    const u = lapU(f);
    const fi = idxAt(0, u * S.drivers[0].t[N - 1]);
    d.position.copy(at(P, fi)).setY(2);
    d.visible = f >= F0 && f < F1;
    const hMax = (cfg.blockH || 60) * U;
    const counts = S.drivers.map(() => 0);
    for (const b of blocks) {
      const grow = ease((fi - E[b.k + 1]) / 30);
      const h = Math.max(0.0001, grow * hMax);
      b.m.scale.y = h; b.cap.scale.y = h;
      if (fi >= E[b.k + 1] - 0.5) counts[B[b.k]]++;
    }
    const az = (cfg.az0 || -1.2) + (f / F) * (cfg.turn || 1.2 * Math.PI);
    orbitCam(az, cfg.elev || 0.75, fitDist(cfg.zoom || 1.15));
    hud.innerHTML = f < F0 ? "" : `<div class="row">` + S.drivers.map((dd, k) =>
      `<span style="color:${dd.color};font-weight:600;margin:0 18px">${dd.code} <span style="font-weight:300">${counts[k]}</span></span>`).join("") +
      `</div><div class="row"><span class="unit">MINI SECTORS WON, OF ${B.length}</span></div>`;
    endText(f);
  };
}

if (cfg.mode === "lines") {
  // simpler Albano: each driver's speed as a line floating above the track, three callouts, camera flies
  const best = S.sector_best, E = S.sector_edges;
  const colAt = (i) => { let k = 0; while (k < best.length - 1 && i >= E[k + 1]) k++; return new THREE.Color(S.drivers[best[k]].color); };
  const base = ribbon(18, () => BASE);
  const paint = ribbon(18, colAt, 0.05);
  const lines = D0.map((d, j) => {
    const off = (j - (D0.length - 1) / 2) * (cfg.spread || 5) * U;
    const pts = P.map((p, i) => p.clone().addScaledVector(NRM[i], off).setY(hSpeed(S.drivers[d].speed[i])));
    return { l: fatLine(pts, S.drivers[d].color, 3.2), pts };
  });
  const picks = cfg.calls ? S.calls.filter((c) => cfg.calls.includes(c.i)) : S.calls;
  for (const c of picks) {
    const hi = Math.max(...D0.map((d) => hSpeed(S.drivers[d].speed[c.i])));
    makeTag(c, D0, P[c.i].clone().setY(hi + 3));
  }
  frame = (f) => {
    const u = lapU(f);
    const fi = idxAt(D0[0], u * ref.t[N - 1]);
    const n = Math.floor(fi);
    paint.geometry.setDrawRange(0, n * 6);
    for (const L of lines) L.l.geometry.instanceCount = Math.max(0, n - 1);
    // drone: follows the smoothed progress point, slowly turning; pulls back to the full lap at the end
    const tgt = at(PS, Math.min(fi, N - 1)).setY(12);
    const az = (cfg.az0 || 0.6) + u * (cfg.turn || 0.9 * Math.PI);
    const cd = cfg.camD || 85;
    const near = new THREE.Vector3(tgt.x + cd * Math.cos(az), cfg.camH || 70, tgt.z + cd * Math.sin(az));
    const k = ease((f - (F0 - 20)) / 30) * (1 - ease((f - F1) / 40));
    const overAz = cfg.overAz || -1.3;
    const over = new THREE.Vector3(CEN.x + fitDist(1.05) * Math.cos(0.95) * Math.cos(overAz), fitDist(1.05) * Math.sin(0.95),
      CEN.z + fitDist(1.05) * Math.cos(0.95) * Math.sin(overAz));
    if (cfg.orbit) orbitCam((cfg.az0 || -1.3) + (f / F) * (cfg.turn || 0.8 * Math.PI), cfg.elev || 0.55, fitDist(cfg.zoom || 1.0));
    else { camera.position.copy(over.clone().lerp(near, k)); camera.lookAt(CEN.clone().lerp(tgt, k)); }
    placeTags(fi, 1);
    endText(f);
  };
}

if (cfg.mode === "duel") {
  // two cars, one lap: dots on the track, the camera stays on the pair, a gap in metres between them
  ribbon(16, () => BASE);
  const [a, b] = D0;
  const da = dot(S.drivers[a].color, 9), db = dot(S.drivers[b].color, 9);
  const L = S.len_m;
  hud.style.top = HUDY + "px";
  frame = (f) => {
    const u = lapU(f);
    const t = u * Math.max(S.drivers[a].t[N - 1], S.drivers[b].t[N - 1]);
    const fa = idxAt(a, t), fb = idxAt(b, t);
    da.position.copy(at(P, fa)).setY(1.5); db.position.copy(at(P, fb)).setY(1.4);
    const mid = at(PS, (fa + fb) / 2).setY(0);
    const hd = at(PS, (Math.max(fa, fb) + 0.03 * N) % N).sub(at(PS, Math.max(0, Math.min(fa, fb) - 0.03 * N))).setY(0).normalize();
    const near = mid.clone().addScaledVector(hd, -(cfg.back || 120) * U * 10).setY(cfg.camH || 60);
    const k = ease((f - (F0 - 20)) / 30) * (1 - ease((f - F1) / 40));
    const over = CEN.clone().add(new THREE.Vector3(0, fitDist(1.0), 1));
    camera.position.copy(over.clone().lerp(near, k));
    camera.lookAt(CEN.clone().lerp(mid, k));
    const gm = Math.abs(fa - fb) * L / N;
    const lead = fa >= fb ? a : b;
    hud.innerHTML = f < F0 || f >= F1 ? "" : `<div class="big" style="color:${S.drivers[lead].color}">${Math.round(gm)}<span class="unit"> M</span></div>` +
      `<div class="row">${S.drivers[lead].code} AHEAD ON THE ROAD</div>`;
    endText(f);
  };
}

function endText(f) {
  if (!cfg.end) return;
  end.style.top = (cfg.endTop || HUDY) + "px";
  end.innerHTML = cfg.end;
  end.style.opacity = ease((f - F1 - 10) / 20);
}

window.renderFrame = (f) => { frame(f); renderer.render(scene, camera); return true; };
window.ready = true;
