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
  camera.updateMatrixWorld();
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
const ref = S.drivers ? S.drivers[D0[0]] : null;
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


if (cfg.mode === "gaplines") {
  // Albano style qualifying duel (Michel, 5 Dec 2026): speed lines hovering over the lap, the track painted by who
  // gains in each mini sector, top speed callouts, the running gap (v23 method) and both lap clocks at the bottom.
  const G = S.gap, MS = S.mini, CA = S.drivers[0].color, CB = S.drivers[1].color;
  const colAt = (i) => { const m = MS.find((q) => i >= q.i0 && i <= q.i1) || MS[MS.length - 1]; return new THREE.Color(m.win === S.drivers[0].code ? CA : CB); };
  ribbon(cfg.trackW || 22, () => new THREE.Color(cfg.road || "#3A4458"));
  const paint = ribbon(cfg.trackW || 22, colAt, 0.05);
  const off = (cfg.spread || 4) * U;
  const ptsOf = (d, s) => P.map((p, i) => p.clone().addScaledVector(NRM[i], s * off).setY(hSpeed(S.drivers[d].speed[i])));
  const pa = ptsOf(0, -0.5), pb = ptsOf(1, 0.5);
  // a dark curtain from the track up to the higher line, so the lines read against it
  const cpos = [], cidx = [];
  for (let i = 0; i < N; i++) {
    const top = Math.max(pa[i].y, pb[i].y);
    cpos.push(P[i].x, 0.06, P[i].z, P[i].x, top, P[i].z);
    if (i < N - 1) { const q = 2 * i; cidx.push(q, q + 1, q + 2, q + 1, q + 3, q + 2); }
  }
  const cg = new THREE.BufferGeometry();
  cg.setAttribute("position", new THREE.Float32BufferAttribute(cpos, 3)); cg.setIndex(cidx);
  const curtain = new THREE.Mesh(cg, new THREE.MeshBasicMaterial({ color: "#0B0E14", transparent: true, opacity: cfg.curtain ?? 0.55, side: THREE.DoubleSide, depthWrite: false }));
  scene.add(curtain);
  const la = fatLine(pa, CA, cfg.lineW || 3.6), lb = fatLine(pb, CB, cfg.lineW || 3.6);
  const da = dot(CA, cfg.dotR || 7), db = dot(CB, cfg.dotR || 7);
  for (const c of S.tops) {
    const hi = Math.max(hSpeed(S.drivers[0].speed[c.i]), hSpeed(S.drivers[1].speed[c.i]));
    makeTag({ i: c.i, kind: "TOP SPEED", vals: [c.a, c.b] }, [0, 1], P[c.i].clone().setY(hi + 2.5));
  }
  const TB = S.drivers[1].t;
  const idxB = (t) => { if (t <= TB[0]) return 0; if (t >= TB[N - 1]) return N - 1; let lo = 0, hi = N - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (TB[m] <= t) lo = m; else hi = m; } return lo + (t - TB[lo]) / Math.max(1e-6, TB[hi] - TB[lo]); };
  const clock = (s) => `${Math.floor(s / 60)}:${(s % 60).toFixed(3).padStart(6, "0")}`;
  const lapA = S.drivers[0].lap_s, lapB = S.drivers[1].lap_s;
  hud.style.top = HUDY + "px";
  frame = (f) => {
    const u = lapU(f), t = u * lapA;
    const fa = idxAt(0, t), fb = idxB(t), n = Math.floor(fa);
    paint.geometry.setDrawRange(0, n * 6);
    curtain.geometry.setDrawRange(0, Math.max(0, n - 1) * 6);
    la.geometry.instanceCount = Math.max(0, n - 1);
    lb.geometry.instanceCount = Math.max(0, Math.floor(fb) - 1);
    da.position.copy(at(pa, fa)).setY(at(pa, fa).y); db.position.copy(at(pb, fb)).setY(at(pb, fb).y);
    da.visible = db.visible = f >= F0 && f < F1 + 10;
    // chase from behind and above the leading point, looking down the road; whole lap at the start and the end
    const fi = Math.min(fa, N - 1.001);
    const hd = at(PS, Math.min(N - 1, fi + 0.025 * N)).sub(at(PS, Math.max(0, fi - 0.025 * N))).setY(0).normalize();
    const tgt = at(PS, fi);
    const sd = new THREE.Vector3(-hd.z, 0, hd.x);
    const near = tgt.clone().addScaledVector(hd, -(cfg.back || 70)).addScaledVector(sd, cfg.side || 0).add(new THREE.Vector3(0, cfg.camH || 34, 0));
    const look = tgt.clone().addScaledVector(hd, cfg.lead || 30).setY(cfg.lookY || 6);
    const over = new THREE.Vector3(CEN.x + fitDist(cfg.zoom || 1.0) * Math.cos(cfg.elev || 0.95) * Math.cos(cfg.overAz || -1.57), fitDist(cfg.zoom || 1.0) * Math.sin(cfg.elev || 0.95),
      CEN.z + fitDist(cfg.zoom || 1.0) * Math.cos(cfg.elev || 0.95) * Math.sin(cfg.overAz || -1.57));
    const k = ease((f - (F0 - 20)) / 30) * (1 - ease((f - F1) / 45));
    camera.position.copy(over.clone().lerp(near, k)); camera.lookAt(CEN.clone().lerp(look, k));
    camera.updateMatrixWorld();
    for (const tg of tags) {                         // one callout at a time: in after the top, out 160 points later
      const pp = project(tg.anchor), w = tg.el.offsetWidth / 2 + 20;
      tg.el.style.left = Math.min(W - w, Math.max(w, pp.x)) + "px"; tg.el.style.top = Math.max(TOP + 110, pp.y) + "px";
      const on = ease((fa - tg.call.i) / 20) * (1 - ease((fa - tg.call.i - (cfg.tagHold || 160)) / 20)) * (1 - ease((f - F1 + 10) / 10));
      tg.el.style.opacity = pp.vis ? on : 0;
    }
    if (f >= F0 && f < F1 + 5) {
      const g = f >= F1 ? S.gap_final : val(G, fa), lead = g >= 0 ? 0 : 1, lvl = Math.abs(g) < 0.005;
      const ta = Math.min(lapA, t), tb = f >= F1 ? lapB : ta + g;
      hud.style.opacity = 1;
      hud.innerHTML = (lvl ? `<div class="big" style="font-size:72px;color:#8A93A3">LEVEL</div>`
        : `<div class="big" style="font-size:72px;color:${S.drivers[lead].color}">${Math.abs(g).toFixed(2)}<span class="unit"> S</span>` +
          `<span style="font-size:30px;font-weight:300;color:#F2F4F7;margin-left:18px"><b style="color:${S.drivers[lead].color};font-weight:600">${S.drivers[lead].code}</b> AHEAD</span></div>`) +
        `<div class="row" style="margin-top:12px;font-size:28px"><b style="color:${CA};font-weight:600">${S.drivers[0].code}</b> ${clock(ta)}` +
        `<span style="display:inline-block;width:60px"></span><b style="color:${CB};font-weight:600">${S.drivers[1].code}</b> ${clock(tb)}</div>`;
    } else hud.style.opacity = 0;
    endText(f);
  };
}


if (cfg.mode === "gapfilm") {
  // "Where it is won" (Michel, 5 Dec 2026), shot like a broadcast film: an establishing shot of the whole lap, a
  // tracking shot that always looks from the same side (180 degree rule: the map never flips), more height so the
  // speed lines read as profiles, lead room ahead of the cars, and at each decisive zone a slow motion push in and
  // a held frame with the gain; then the release: pull out to the whole lap with the decisive zones marked.
  const G = S.gap, MS = S.mini, Z = S.zones, KEY = S.key.map((k) => Z[k]);
  const A = S.drivers[0], B = S.drivers[1], CA = A.color, CB = B.color;
  const colOf = (code) => code === A.code ? CA : CB;
  const colAt = (i) => { const m = MS.find((q) => i >= q.i0 && i <= q.i1) || MS[MS.length - 1]; return new THREE.Color(colOf(m.win)); };
  ribbon(cfg.trackW || 22, () => new THREE.Color(cfg.road || "#3A4458"));
  const st = document.createElement("style"); st.textContent = ".tag { background: rgba(8,11,17,0.78); padding: 8px 12px 6px 12px; border-radius: 3px; }"; document.head.appendChild(st);
  const paint = ribbon(cfg.trackW || 22, colAt, 0.05);
  const off = (cfg.spread || 4) * U;
  const ptsOf = (d, s) => P.map((p, i) => p.clone().addScaledVector(NRM[i], s * off).setY(hSpeed(S.drivers[d].speed[i])));
  const pa = ptsOf(0, -0.5), pb = ptsOf(1, 0.5);
  const cpos = [], cidx = [];
  for (let i = 0; i < N; i++) {
    cpos.push(P[i].x, 0.06, P[i].z, P[i].x, Math.max(pa[i].y, pb[i].y), P[i].z);
    if (i < N - 1) { const q = 2 * i; cidx.push(q, q + 1, q + 2, q + 1, q + 3, q + 2); }
  }
  const cg = new THREE.BufferGeometry();
  cg.setAttribute("position", new THREE.Float32BufferAttribute(cpos, 3)); cg.setIndex(cidx);
  const curtain = new THREE.Mesh(cg, new THREE.MeshBasicMaterial({ color: "#0B0E14", transparent: true, opacity: cfg.curtain ?? 0.6, side: THREE.DoubleSide, depthWrite: false }));
  scene.add(curtain);
  // the whole drawn lap stays as a faint trace; the last stretch behind the cars is bright (where the eye should be)
  const la = fatLine(pa, CA, cfg.lineW || 4, cfg.trail || 0.22), lb = fatLine(pb, CB, cfg.lineW || 4, cfg.trail || 0.22);
  const wa = fatLine(pa.slice(0, 2), CA, (cfg.lineW || 4) + 1), wb = fatLine(pb.slice(0, 2), CB, (cfg.lineW || 4) + 1);
  const WIN = Math.round(N * (cfg.win || 0.16));
  const setWin = (l, pts, n) => { const a = Math.max(0, n - WIN), b = Math.max(a + 2, n + 1); l.geometry.dispose(); const g = new LineGeometry(); g.setPositions(pts.slice(a, Math.min(N, b)).flatMap((v) => [v.x, v.y, v.z])); l.geometry = g; l.visible = n > 1; };
  const da = dot(CA, cfg.dotR || 8), db = dot(CB, cfg.dotR || 8);
  // decisive zones: a bright edge on both sides of the track in the colour of who gains there
  const edges = KEY.map((z) => {
    const mk = (s) => fatLine([...Array(z.i1 - z.i0 + 1).keys()].map((k) => P[z.i0 + k].clone().addScaledVector(NRM[z.i0 + k], s * (cfg.trackW || 22) * U * 0.62).setY(0.12)), colOf(z.win), 5, 0);
    return [mk(-1), mk(1)];
  });
  const mid = (z) => Math.round((z.i0 + z.i1) / 2);
  const zt = KEY.map((z) => { const el = document.createElement("div"); el.className = "tag";
    el.innerHTML = `<div class="k">${z.name}</div><div class="r" style="color:${colOf(z.win)}">${z.win}<span class="v">${z.gain.toFixed(2)}</span><span class="u">S</span></div>`;
    document.body.appendChild(el); return { el, anchor: P[mid(z)].clone().setY(Math.max(pa[mid(z)].y, pb[mid(z)].y) + 2.5) }; });
  const tt = S.tops.map((c) => { const el = document.createElement("div"); el.className = "tag";
    el.innerHTML = `<div class="k">TOP SPEED</div>` + [[A, c.a], [B, c.b]].sort((x, y) => y[1] - x[1]).map(([d, v]) => `<div class="r" style="color:${d.color}">${d.code}<span class="v">${v}</span><span class="u">KM/H</span></div>`).join("");
    document.body.appendChild(el); return { el, c, anchor: P[c.i].clone().setY(Math.max(pa[c.i].y, pb[c.i].y) + 2.5) }; });

  // ---- the time script: lap time and state for every frame
  const FPS = 30, base = cfg.speed || 5.5, slow = cfg.slow || 0.4, hold = cfg.hold || 45;
  const intro = cfg.intro || 75, outro = cfg.outro || 170, ramp = cfg.ramp || 45;
  const wAt = (i) => Math.max(0, ...KEY.map((z) => Math.min(ease((i - z.i0 + ramp) / ramp), 1 - ease((i - z.i1) / ramp))));
  const script = [];
  for (let f = 0; f < intro; f++) script.push({ t: 0, ph: "intro", k: f / intro });
  let t = 0; const done = new Set();
  while (t < A.lap_s) {
    const i = idxAt(0, t);
    KEY.forEach((z, k) => { if (!done.has(k) && i >= z.i1) { done.add(k); for (let h = 0; h < hold; h++) script.push({ t, ph: "hold", z: k, h }); } });
    script.push({ t, ph: "lap" });
    t += base * (1 - (1 - slow) * wAt(i)) / FPS;
  }
  KEY.forEach((z, k) => { if (!done.has(k)) for (let h = 0; h < hold; h++) script.push({ t: A.lap_s, ph: "hold", z: k, h }); });
  const lapEnd = script.length;
  for (let f = 0; f < outro; f++) script.push({ t: A.lap_s, ph: "outro", k: f / outro });
  window.FRAMES = script.length;
  const TB = B.t;
  const idxB = (t) => { if (t <= TB[0]) return 0; if (t >= TB[N - 1]) return N - 1; let lo = 0, hi = N - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (TB[m] <= t) lo = m; else hi = m; } return lo + (t - TB[lo]) / Math.max(1e-6, TB[hi] - TB[lo]); };
  const fiOf = (f) => idxAt(0, script[Math.max(0, Math.min(script.length - 1, f))].t);
  const clock = (s) => `${Math.floor(s / 60)}:${(s % 60).toFixed(3).padStart(6, "0")}`;

  // ---- camera: one fixed side (azimuth), damped target with lead room, push in on decisive zones
  const AZ = cfg.az ?? -1.57, EL = cfg.el ?? 0.6, ELO = cfg.elOver ?? 0.95;
  const dirOf = (el) => new THREE.Vector3(Math.cos(el) * Math.cos(AZ), Math.sin(el), Math.cos(el) * Math.sin(AZ));
  const over = () => ({ pos: CEN.clone().addScaledVector(dirOf(ELO), fitDist(cfg.zoom || 0.9)), look: CEN.clone() });
  const follow = (f, push) => {
    const tgt = new THREE.Vector3(); let n = 0;
    for (let k = 0; k <= 14; k++) { const fi = fiOf(f - k); const h = at(PS, Math.min(N - 1, fi + 6)).sub(at(PS, Math.max(0, fi - 6))).setY(0).normalize();
      tgt.add(at(PS, Math.min(fi, N - 1.001)).addScaledVector(h, cfg.lead || 12)); n++; }
    tgt.multiplyScalar(1 / n).setY(cfg.lookY || 5);
    // on a decisive zone the frame widens to hold the whole zone (a long straight needs more room than a corner)
    const fi0 = fiOf(f), zk = KEY.findIndex((z) => fi0 > z.i0 - 2 * ramp && fi0 < z.i1 + 2 * ramp), z = KEY[zk];
    let near = cfg.near || 62;
    if (z) {
      const zm = at(P, (z.i0 + z.i1) / 2).setY(cfg.lookY || 5), zl = P[z.i0].distanceTo(P[z.i1]);
      tgt.lerp(zm, push * (cfg.zoneLook ?? 0.6));
      near = Math.max(near, zl * (cfg.zoneFit ?? 1.15));
    }
    const dist = lerp(cfg.dist || 95, near, push);
    return { pos: tgt.clone().addScaledVector(dirOf(lerp(EL, EL + 0.08, push)), dist), look: tgt };
  };
  const pushAt = (f) => { const s = script[f]; if (s.ph === "hold") return 1; if (s.ph !== "lap") return 0; return wAt(idxAt(0, s.t)); };
  let pushS = 0;
  const pushCache = [];
  for (let f = 0; f < script.length; f++) { pushS += (pushAt(f) - pushS) * 0.08; pushCache.push(pushS); }   // damped, so the push in breathes

  hud.style.top = HUDY + "px";
  frame = (f) => {
    const s = script[Math.min(f, script.length - 1)], t = s.t;
    const fa = idxAt(0, t), fb = idxB(t), n = Math.floor(fa);
    const inLap = s.ph === "lap" || s.ph === "hold";
    const shown = s.ph === "outro" ? N : n;
    paint.geometry.setDrawRange(0, shown * 6);
    curtain.geometry.setDrawRange(0, Math.max(0, shown - 1) * 6);
    la.geometry.instanceCount = Math.max(0, shown - 1);
    lb.geometry.instanceCount = Math.max(0, (s.ph === "outro" ? N : Math.floor(fb)) - 1);
    da.position.copy(at(pa, fa)); db.position.copy(at(pb, fb));
    da.visible = db.visible = inLap;
    if (s.ph === "outro") { wa.visible = wb.visible = false; la.material.opacity = lb.material.opacity = lerp(cfg.trail || 0.22, 1, ease(s.k / 0.4)); }
    else { setWin(wa, pa, n); setWin(wb, pb, Math.floor(fb)); la.material.opacity = lb.material.opacity = cfg.trail || 0.22; }
    // camera
    const fo = follow(f, pushCache[f]);
    let cam;
    if (s.ph === "intro") { const o = over(), k = ease((s.k - 0.55) / 0.45); cam = { pos: o.pos.clone().lerp(fo.pos, k), look: o.look.clone().lerp(fo.look, k) }; }
    else if (s.ph === "outro") { const o = over(), k = ease(s.k / 0.4); cam = { pos: fo.pos.clone().lerp(o.pos, k), look: fo.look.clone().lerp(o.look, k) }; }
    else cam = fo;
    camera.position.copy(cam.pos); camera.lookAt(cam.look); camera.updateMatrixWorld();
    // decisive zones: edges light up as the cars enter, hold at full during the freeze, stay on for the release
    KEY.forEach((z, k) => {
      const lit = s.ph === "outro" ? 1 : ease((fa - z.i0 + 10) / 20);
      const pulse = s.ph === "hold" && s.z === k ? 0.75 + 0.25 * Math.sin(s.h / 4) : 1;
      for (const e of edges[k]) { e.material.opacity = lit * pulse; e.geometry.instanceCount = s.ph === "outro" || fa >= z.i1 ? z.i1 - z.i0 : Math.max(0, Math.floor(fa) - z.i0); }
      const pp = project(zt[k].anchor), w = zt[k].el.offsetWidth / 2 + 20;
      zt[k].el.style.left = Math.min(W - w, Math.max(w, pp.x)) + "px"; zt[k].el.style.top = Math.min(TOP + H - 150, Math.max(TOP + 90, pp.y)) + "px";
      const on = s.ph === "outro" ? ease((s.k - 0.35) / 0.15) : (s.ph === "hold" && s.z === k ? 1 : ease((fa - z.i1 + 2) / 6) * (1 - ease((fa - z.i1 - 60) / 20)));
      zt[k].el.style.opacity = pp.vis ? on : 0;
    });
    // labels never sit on top of each other: push apart vertically
    const vis = zt.filter((q) => parseFloat(q.el.style.opacity) > 0.01).sort((a, b) => parseFloat(a.el.style.top) - parseFloat(b.el.style.top));
    for (let k = 1; k < vis.length; k++) {
      const a = vis[k - 1], b = vis[k], ax = parseFloat(a.el.style.left), bx = parseFloat(b.el.style.left);
      const minDy = 66, at_ = parseFloat(a.el.style.top), bt = parseFloat(b.el.style.top);
      if (Math.abs(ax - bx) < (a.el.offsetWidth + b.el.offsetWidth) / 2 + 10 && bt - at_ < minDy) b.el.style.top = (at_ + minDy) + "px";
    }
    const keyOn = KEY.some((z) => fa > z.i0 - 30 && fa < z.i1 + 80) || s.ph === "hold";
    for (const q of tt) {
      const pp = project(q.anchor), w = q.el.offsetWidth / 2 + 20;
      q.el.style.left = Math.min(W - w, Math.max(w, pp.x)) + "px"; q.el.style.top = Math.min(TOP + H - 150, Math.max(TOP + 90, pp.y)) + "px";
      const on = s.ph === "lap" && !keyOn ? ease((fa - q.c.i) / 15) * (1 - ease((fa - q.c.i - 140) / 15)) : 0;
      q.el.style.opacity = pp.vis ? on : 0;
    }
    // HUD
    const key = `<div class="k" style="margin-top:16px;font-size:15px">LINE HEIGHT = SPEED <span style="color:#C9A96E">·</span> TRACK COLOUR = WHO GAINS</div>`;
    if (s.ph === "intro") {
      hud.style.opacity = ease((f - 10) / 20);
      hud.innerHTML = `<div class="row" style="font-size:34px"><b style="color:${CA};font-weight:600">${A.code}</b> ${clock(A.lap_s)}<span style="display:inline-block;width:60px"></span><b style="color:${CB};font-weight:600">${B.code}</b> ${clock(B.lap_s)}</div>` + key;
    } else if (s.ph === "hold") {
      const z = KEY[s.z];
      hud.style.opacity = 1;
      hud.innerHTML = `<div class="k" style="font-size:18px">${z.name}</div><div class="big" style="font-size:96px;color:${colOf(z.win)}">${z.gain.toFixed(2)}<span class="unit"> S</span></div>` +
        `<div class="row"><b style="color:${colOf(z.win)};font-weight:600">${z.win}</b> GAINS HERE</div>`;
    } else if (s.ph === "lap") {
      const g = val(G, fa), lead = g >= 0 ? 0 : 1, lvl = Math.abs(g) < 0.005, d = S.drivers[lead];
      hud.style.opacity = 1;
      hud.innerHTML = (lvl ? `<div class="big" style="font-size:72px;color:#8A93A3">LEVEL</div>`
        : `<div class="big" style="font-size:72px;color:${d.color}">${Math.abs(g).toFixed(2)}<span class="unit"> S</span><span style="font-size:30px;font-weight:300;color:#F2F4F7;margin-left:18px"><b style="color:${d.color};font-weight:600">${d.code}</b> AHEAD</span></div>`) +
        `<div class="row" style="margin-top:10px;font-size:28px"><b style="color:${CA};font-weight:600">${A.code}</b> ${clock(t)}<span style="display:inline-block;width:60px"></span><b style="color:${CB};font-weight:600">${B.code}</b> ${clock(t + g)}</div>` + key;
    } else hud.style.opacity = 1 - ease(s.k / 0.2);
    if (cfg.end) { end.style.top = (cfg.endTop || HUDY) + "px"; end.innerHTML = cfg.end; end.style.opacity = s.ph === "outro" ? ease((s.k - 0.3) / 0.15) : 0; }
  };
}

// ================================================================ race modes
const TEAMMATE = {};
function carColors(cars) {                         // teammates share a colour: the second car (by code) goes champagne
  const seen = {}, out = {};
  for (const c of Object.keys(cars).sort()) {
    const k = (cars[c].color || "#C9A96E").toLowerCase();
    out[c] = seen[k] ? "#C9A96E" : k; seen[k] = 1;
  }
  return out;
}
function towerAt(t) {
  const cur = {};
  for (const o of S.order) { if (o.t > t) break; cur[o.code] = o.pos; }
  return Object.entries(cur).sort((a, b) => a[1] - b[1]);
}

if (cfg.mode === "replay") {
  // every car on a 3D track, the camera hangs over the car it follows, a P1 to P5 tower and the lap
  ribbon(16, () => BASE);
  const cols = carColors(S.cars);
  if (cfg.colors) Object.assign(cols, cfg.colors);
  const dots = {};
  for (const c of Object.keys(S.cars)) dots[c] = dot(cols[c], cfg.dotR || 9);
  const tagEl = {};
  for (const c of cfg.label || []) {
    const el = document.createElement("div"); el.className = "tag"; el.style.borderBottom = "none";
    el.innerHTML = `<div class="r" style="color:${cols[c]}">${c}</div>`; document.body.appendChild(el); tagEl[c] = el;
  }
  const pitEl = {};
  const T = S.t, dt = T[1] - T[0];
  const posAt = (c, t) => {
    const k = Math.min(T.length - 2, Math.max(0, Math.floor(t / dt))), f = t / dt - k;
    const X = S.cars[c].x, Y = S.cars[c].y;
    if (X[k] == null || X[k + 1] == null) return null;
    return new THREE.Vector3(lerp(X[k], X[k + 1], f) * U, 0, -lerp(Y[k], Y[k + 1], f) * U);
  };
  const t0 = cfg.t0 || 0, t1 = cfg.t1 || T[T.length - 1];
  hud.style.top = HUDY + "px";
  let camT = null;
  frame = (f) => {
    const u = lapU(f);
    const t = t0 + u * (t1 - t0);
    for (const c of Object.keys(dots)) {
      const p = posAt(c, t);
      dots[c].visible = !!p;
      if (p) dots[c].position.copy(p).setY(1.2);
      if (tagEl[c]) {
        const q = p ? project(p.clone().setY(4)) : null;
        tagEl[c].style.opacity = q && q.vis && f >= F0 && f < F1 ? 1 : 0;
        if (q) { tagEl[c].style.left = q.x + "px"; tagEl[c].style.top = (q.y - 14) + "px"; }
      }
    }
    const fp = posAt(cfg.follow, t) || camT || CEN;
    camT = camT ? camT.clone().lerp(fp, 0.12) : fp.clone();
    const az = (cfg.az0 || -1.2) + u * (cfg.turn || 0.6);
    const k = ease((f - (F0 - 20)) / 30) * (1 - ease((f - F1) / 40));
    const dist = lerp(fitDist(1.05), cfg.camD || 160, k), elev = lerp(1.1, cfg.elev || 0.75, k);
    orbitCam(az, elev, dist, CEN.clone().lerp(camT, k));
    const tw = towerAt(t).slice(0, 5);
    const lapNo = S.laps.filter((l) => l.t <= t).map((l) => l.lap).pop() || S.lap_from;
    const pit = S.pits.filter((q) => t >= q.t && t <= q.t + q.dur).map((q) => q.code);
    hud.innerHTML = f < F0 || f >= F1 ? "" :
      `<div class="row"><span class="unit">LAP</span> ${lapNo} / ${S.n_laps}</div>` +
      tw.map(([c, pp]) => `<div class="row" style="margin-top:4px"><span class="unit" style="color:#8A93A3">P${pp}</span> ` +
        `<span style="color:${cols[c]};font-weight:600">${c}</span>${pit.includes(c) ? ' <span class="unit" style="color:#C9A96E">PIT</span>' : ""}</div>`).join("");
    endText(f);
  };
}

if (cfg.mode === "passes") {
  // every pass after lap 1 rises as a block of light where it happened, stacked, in the overtaker's colour
  ribbon(16, () => BASE);
  const DRV = cfg.colors || {};
  const bins = {};
  const blocks = S.passes.map((q) => {
    const i = Math.min(N - 1, Math.round(q.frac * N));
    const b = Math.round(i / 25);
    bins[b] = (bins[b] || 0) + 1;
    const lvl = bins[b] - 1;
    const m = new THREE.Mesh(new THREE.BoxGeometry(2.6, 1.6, 2.6), new THREE.MeshBasicMaterial({ color: DRV[q.who] || "#C9A96E", transparent: true, opacity: 0.95 }));
    const p = P[b * 25 % N];
    m.position.set(p.x, 0.9 + lvl * 2.0, p.z);
    m.scale.set(1, 0.0001, 1);
    scene.add(m);
    return { m, at: q.lap - 1 + q.tfrac };
  });
  hud.style.top = HUDY + "px";
  frame = (f) => {
    const lapNow = 1 + lapU(f) * (S.laps - 1);
    let n = 0;
    for (const b of blocks) {
      const g = ease((lapNow - b.at) / 1.2);
      b.m.scale.y = Math.max(0.0001, g);
      if (lapNow >= b.at) n++;
    }
    orbitCam((cfg.az0 || -1.3) + (f / F) * (cfg.turn || 1.3 * Math.PI), cfg.elev || 0.62, fitDist(cfg.zoom || 1.0));
    hud.innerHTML = f < F0 || f >= F1 ? "" : `<div class="big">${n}</div><div class="row"><span class="unit">PASSES ON TRACK AFTER LAP 1</span></div>` +
      `<div class="row"><span class="unit">LAP</span> ${Math.min(S.laps, Math.floor(lapNow))} / ${S.laps}</div>`;
    endText(f);
  };
}

if (cfg.mode === "trace") {
  // the race trace as a 3D landscape: one lane per driver, laps run away from the camera, falling = losing time
  const tr = S.trace.slice(0, cfg.top || 6), n = S.n;
  const LX = cfg.lapX || 2.4, LZ = cfg.laneZ || 7, GY = cfg.gapY || 0.55;
  const ox = -n * LX / 2, oz = -(tr.length - 1) * LZ / 2;
  const cols = {}; { const seen = {}; for (const r of tr) { const k = r.color.toLowerCase(); cols[r.code] = seen[k] ? "#C9A96E" : k; seen[k] = 1; } }
  const lines = tr.map((r, j) => {
    const pts = r.gaps.map((gp, i) => new THREE.Vector3(ox + i * LX, -gp * GY, oz + j * LZ));
    const base = pts.map((p) => p.clone().setY(0));
    fatLine(base, "#2A3242", 1.5);
    const l = fatLine(pts, cols[r.code], 4);
    return { l, pts, r };
  });
  const tags = tr.map((r) => { const el = document.createElement("div"); el.className = "tag"; el.style.borderBottom = "none"; el.style.transform = "translate(8px,-50%)";
    el.innerHTML = `<div class="r" style="color:${cols[r.code]}">${r.code}<span class="v"></span></div>`; document.body.appendChild(el); return el; });
  const fin = cfg.final || {};
  frame = (f) => {
    const u = lapU(f), m = Math.max(1, u * (n - 1));
    const k = Math.floor(m);
    for (const L of lines) L.l.geometry.instanceCount = Math.max(0, k);
    const head = new THREE.Vector3(ox + m * LX, 0, 0);
    const kk = 1 - ease((f - F1) / 40);
    const near = new THREE.Vector3(head.x - 40, 22, 55), over = new THREE.Vector3(14, 75, 150);
    camera.position.copy(over.clone().lerp(near, kk * ease((f - F0 + 20) / 30)));
    camera.lookAt(new THREE.Vector3(14, -10, 0).lerp(head.clone().setY(-8), kk * ease((f - F0 + 20) / 30)));
    lines.forEach((L, j) => {
      const mm = Math.min(m, n - 1), i0 = Math.floor(mm), i1 = Math.min(i0 + 1, n - 1); const p = L.pts[i0].clone().lerp(L.pts[i1], mm - i0); const q = project(p);
      tags[j].style.left = q.x + "px"; tags[j].style.top = q.y + "px";
      tags[j].style.opacity = f >= F0 && q.vis ? 1 : 0;
      tags[j].querySelector(".v").textContent = f >= F1 ? (fin[L.r.code] || "") : "";
    });
    hud.style.top = HUDY + "px";
    hud.innerHTML = f < F0 || f >= F1 ? "" : `<div class="row"><span class="unit">LAP</span> ${Math.round(m) + 1} / ${n}</div>`;
    endText(f);
  };
}

if (cfg.mode === "stints") {
  // every strategy as a skyline: one lane per driver in finishing order, each stint a bar in the compound colour
  const CC = { SOFT: "#FF3333", MEDIUM: "#FFF200", HARD: "#FFFFFF", INTERMEDIATE: "#39B54A", WET: "#00AEEF" };
  const rows = S.tyre, n = S.n, LX = 1.6, LZ = 3.2;
  const ox = -n * LX / 2, oz = -(rows.length - 1) * LZ / 2;
  const bars = [];
  rows.forEach((r, j) => r.stints.forEach(([cp, a, b]) => {
    const len = (b - a + 1) * LX - 0.5;
    const m = new THREE.Mesh(new THREE.BoxGeometry(len, 1.4, 2.2), new THREE.MeshBasicMaterial({ color: CC[cp] || "#8A93A3", transparent: true, opacity: 0.92 }));
    m.position.set(ox + (a - 1) * LX + len / 2, 0.7, oz + j * LZ);
    m.scale.x = 0.0001;
    scene.add(m);
    bars.push({ m, a, b, len, x0: ox + (a - 1) * LX });
  }));
  const tags = rows.map((r, j) => { const el = document.createElement("div"); el.className = "tag"; el.style.borderBottom = "none"; el.style.transform = "translate(-100%,-50%)";
    el.innerHTML = `<div class="r" style="color:${r.color};font-size:20px">${r.code}</div>`; document.body.appendChild(el); return { el, p: new THREE.Vector3(ox - 1.5, 0.7, oz + j * LZ) }; });
  frame = (f) => {
    const lapNow = 1 + lapU(f) * n;
    for (const B of bars) {
      const done = Math.min(B.b - B.a + 1, Math.max(0, lapNow - B.a));
      const w = done * LX / (B.len + 0.5);
      B.m.scale.x = Math.max(0.0001, Math.min(1, w));
      B.m.visible = done > 0;
      B.m.position.x = B.x0 + (B.len * B.m.scale.x) / 2;
    }
    const k = ease((f - (F0 - 20)) / 30) * (1 - ease((f - F1) / 40));
    const u2 = lapU(f);
    const kk = 1 - ease((f - F1) / 40);
    const tgt = new THREE.Vector3(lerp(ox + 20, 0, 1 - kk) + kk * (lapNow * LX * 0.5), 0, 0);
    orbitCam(lerp(1.15, 1.45, u2) * kk + (Math.PI / 2) * (1 - kk), lerp(0.42, 1.2, 1 - kk), lerp(70, 120, 1 - kk), tgt);
    for (const t of tags) { const q = project(t.p); t.el.style.left = q.x + "px"; t.el.style.top = q.y + "px"; t.el.style.opacity = q.vis && q.y > TOP && q.y < TOP + H ? 1 : 0; }
    hud.style.top = HUDY + "px";
    hud.innerHTML = f < F0 || f >= F1 ? "" : `<div class="row"><span class="unit">LAP</span> ${Math.min(n, Math.floor(lapNow))} / ${n}</div>`;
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
