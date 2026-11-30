// 3D race analysis Reels for @f1telemetryhub (Three.js). Modes: classes, brakes, t6, rus, sectors.
// Frames are driven from Playwright: window.renderFrame(f). Transparent page; the house chrome is composited by ffmpeg.
import * as THREE from "three";
import { Line2 } from "three/addons/lines/Line2.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { LineGeometry } from "three/addons/lines/LineGeometry.js";

const Q = new URLSearchParams(location.search);
const cfg = await (await fetch(Q.get("cfg"))).json();
const S = await (await fetch(cfg.scene)).json();
const W = 1080, TOP = cfg.viewTop || 520, H = cfg.viewH || 800, HUDY = cfg.hudTop || 1336;
const U = 0.1, N = S.x.length, M_PER = S.len_m / N;
const CHAMP = "#C9A96E", TEXT = "#F2F4F7", MUTED = "#8A93A3";
const TW = 2.8;                                   // track width on screen (units): wider than life, to read on a phone

const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1); renderer.setSize(W, H); renderer.setClearColor(0x000000, 0);
renderer.domElement.style.position = "absolute"; renderer.domElement.style.top = TOP + "px";
document.getElementById("view").appendChild(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(cfg.fov || 42, W / H, 0.5, 4000);
const hud = document.getElementById("hud"); hud.style.top = HUDY + "px";

// ---------------------------------------------------------------- track
const P = [], NR = [];
for (let i = 0; i < N; i++) P.push(new THREE.Vector3(S.x[i] * U, 0, -S.y[i] * U));
for (let i = 0; i < N; i++) {
  const d = new THREE.Vector3().subVectors(P[(i + 2) % N], P[(i - 2 + N) % N]).setY(0).normalize();
  NR.push(new THREE.Vector3(-d.z, 0, d.x));
}
function smooth(arr, k) {
  return arr.map((_, i) => { const v = new THREE.Vector3(); for (let j = -k; j <= k; j++) v.add(arr[(i + j + N) % N]); return v.multiplyScalar(1 / (2 * k + 1)); });
}
const PS = smooth(P, Math.round(N * 0.035)), PH = smooth(P, Math.round(N * 0.07));
const box = new THREE.Box3().setFromPoints(P), CEN = box.getCenter(new THREE.Vector3()), SIZE = box.getSize(new THREE.Vector3());
const ease = (x) => x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x);
const lerp = (a, b, x) => a + (b - a) * x;
const mod = (a) => ((a % N) + N) % N;
const at = (arr, fi) => { const g = mod(fi), i = Math.floor(g), f = g - i; return arr[i].clone().lerp(arr[(i + 1) % N], f); };
const idxM = (m) => m / M_PER;                    // metres -> index steps

function ribbon(i0, i1, half0, half1, color, y = 0, opacity = 1) {
  // strip between lateral offsets half0..half1 (units) from index i0 to i1 (may exceed N)
  const pos = [], idx = [];
  const n = Math.max(1, Math.round(i1 - i0));
  for (let k = 0; k <= n; k++) {
    const fi = i0 + (i1 - i0) * k / n, c = at(P, fi), nr = at(NR, fi).normalize();
    const a = c.clone().addScaledVector(nr, half0), b = c.clone().addScaledVector(nr, half1);
    pos.push(a.x, y, a.z, b.x, y, b.z);
    if (k < n) { const q = 2 * k; idx.push(q, q + 1, q + 2, q + 1, q + 3, q + 2); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setIndex(idx);
  const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide, transparent: opacity < 1, opacity, depthWrite: opacity >= 1 }));
  m.userData.n = n; scene.add(m); return m;
}
function fatLine(pts, color, width, opacity = 1) {
  const g = new LineGeometry(); g.setPositions(pts.flatMap((v) => [v.x, v.y, v.z]));
  const l = new Line2(g, new LineMaterial({ color: new THREE.Color(color), linewidth: width, transparent: true, opacity, resolution: new THREE.Vector2(W, H) }));
  scene.add(l); return l;
}
// base track: dark bed, lighter kerb lines, the start line in champagne
ribbon(0, N, -TW / 2 - 0.5, TW / 2 + 0.5, "#10151E", -0.03);
ribbon(0, N, -TW / 2, TW / 2, "#2A3242", 0);
for (const s of [-1, 1]) fatLine([...Array(N + 1).keys()].map((i) => at(P, i).addScaledVector(at(NR, i), s * TW / 2).setY(0.02)), "#465066", 1.6, 0.9);
fatLine([at(P, 0).addScaledVector(NR[0], -TW / 2).setY(0.05), at(P, 0).addScaledVector(NR[0], TW / 2).setY(0.05)], CHAMP, 3);

function pillar(color, w = 3.2, d = null) {
  // box that grows from the ground: dark foot, full colour at the top, a bright cap
  const g = new THREE.BoxGeometry(w, 1, d || w); g.translate(0, 0.5, 0);
  const c = new THREE.Color(color), dark = c.clone().multiplyScalar(0.18), col = [];
  const pa = g.attributes.position;
  for (let i = 0; i < pa.count; i++) { const k = pa.getY(i) > 0.5 ? c : dark; col.push(k.r, k.g, k.b); }
  g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.94 }));
  const cap = new THREE.Mesh(new THREE.BoxGeometry(w * 1.12, 0.001, (d || w) * 1.12), new THREE.MeshBasicMaterial({ color: c.clone().lerp(new THREE.Color("#FFFFFF"), 0.35) }));
  cap.position.y = 1; m.add(cap);
  const glow = new THREE.Mesh(new THREE.CircleGeometry(w * 1.6, 40), new THREE.MeshBasicMaterial({ color: c, transparent: true, opacity: 0.22, depthWrite: false }));
  glow.rotation.x = -Math.PI / 2; glow.position.y = 0.04; glow.userData.flat = true; m.add(glow);
  m.scale.y = 0.0001; scene.add(m);
  m.userData.setH = (h) => { m.scale.y = Math.max(0.0001, h); cap.scale.y = 1; glow.scale.set(1, 1, 1); glow.position.y = 0.04 / Math.max(0.0001, h); m.visible = h > 0.001; };
  m.userData.setH(0);
  return m;
}
function dot(color, r = 0.9) {
  const m = new THREE.Mesh(new THREE.SphereGeometry(r, 24, 16), new THREE.MeshBasicMaterial({ color }));
  m.add(new THREE.Mesh(new THREE.SphereGeometry(r * 2.1, 24, 16), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.25, depthWrite: false })));
  scene.add(m); return m;
}
const tags = [];
function tag(html, anchor, cls = "") {
  const el = document.createElement("div"); el.className = "tag " + cls; el.innerHTML = html; document.body.appendChild(el);
  const t = { el, anchor, on: 0 }; tags.push(t); return t;
}
function placeTags() {
  camera.updateMatrixWorld();
  for (const t of tags) {
    const p = t.anchor.clone().project(camera);
    const x = (p.x * 0.5 + 0.5) * W, y = TOP + (-p.y * 0.5 + 0.5) * H;
    const ok = p.z < 1 && x > 90 && x < W - 90 && y > TOP + 70 && y < TOP + H + 10;
    t.el.style.left = (cfg.clampTags ? Math.min(Math.max(x, 260), W - 260) : x) + "px"; t.el.style.top = y + "px"; t.el.style.opacity = ok ? t.on : 0;
  }
}

// ---------------------------------------------------------------- cameras
const fit = (k = 1) => Math.max(SIZE.x / (2 * Math.tan(camera.fov * Math.PI / 360) * camera.aspect), SIZE.z / (2 * Math.tan(camera.fov * Math.PI / 360))) * 1.12 * k;
function overview(f, o = {}) {
  // the whole lap in frame: the distance is solved from the projected track, whatever the angle
  const az = (o.az0 ?? -Math.PI / 2) + f * (o.rate ?? 0.0011), el = o.el ?? 1.02;
  let d = fit(1);
  const posAt = (q) => new THREE.Vector3(CEN.x + q * Math.cos(el) * Math.cos(az), q * Math.sin(el), CEN.z + q * Math.cos(el) * Math.sin(az));
  const sx = camera.position.clone(), sq = camera.quaternion.clone();
  for (let it = 0; it < 3; it++) {
    camera.position.copy(posAt(d)); camera.lookAt(CEN); camera.updateMatrixWorld();
    let m = 0;
    for (let i = 0; i < N; i += 5) { const v = P[i].clone().setY(o.top ?? 6).project(camera); m = Math.max(m, Math.abs(v.x), Math.abs(v.y)); const w = P[i].clone().project(camera); m = Math.max(m, Math.abs(w.x), Math.abs(w.y)); }
    d *= m / (o.fill ?? 0.94);
  }
  camera.position.copy(sx); camera.quaternion.copy(sq);
  return { pos: posAt(d), look: CEN.clone() };
}
function drone(fi, o = {}) {
  // follows the lap from behind and above, looking ahead; heading from a heavily smoothed line so it never jerks
  const h = at(PH, fi + 30).sub(at(PH, fi - 30)).setY(0).normalize();
  const side = new THREE.Vector3(-h.z, 0, h.x);
  const c = at(PS, fi);
  return { pos: c.clone().addScaledVector(h, -(o.back ?? 34)).addScaledVector(side, o.side ?? 0).setY(o.height ?? 24),
           look: c.clone().addScaledVector(h, o.lead ?? 10).setY(o.lookY ?? 3) };
}
function setCam(a, b = null, k = 0) {
  const pos = b ? a.pos.clone().lerp(b.pos, k) : a.pos, look = b ? a.look.clone().lerp(b.look, k) : a.look;
  camera.position.copy(pos); camera.lookAt(look);
}
const F = cfg.frames, F0 = cfg.intro ?? 36, F1 = F - (cfg.outro ?? 120);
const lapU = (f) => Math.min(1, Math.max(0, (f - F0) / (F1 - F0)));
const flightK = (f) => ease((f - (F0 - 18)) / 40) * (1 - ease((f - F1) / 50));
const fmtLap = (ms) => `${Math.floor(ms / 60000)}:${(ms % 60000 / 1000).toFixed(3).padStart(6, "0")}`;
const CLSN = { SLOW: "slow", MEDIUM: "medium", FAST: "fast" };
let frame;

// ================================================================ 1. corner classes: who was quickest where
if (cfg.mode === "classes") {
  const C = S.corners;
  const hOf = (v) => 3 + (v - 80) / 190 * 12;
  const pil = C.map((c) => { const m = pillar(c.color); m.position.copy(P[c.i]); return m; });
  const tg = C.map((c) => tag(`<div class="t">T${c.n} <span style="color:${c.color};font-weight:600">${c.win}</span></div>` +
    `<div class="k">${c.cls} · ${c.vmin}<span style="margin-left:4px">KM/H</span></div>`, P[c.i].clone().setY(hOf(c.vmin) + 1.2)));
  const i0 = -0.03 * N, i1 = N * 0.985;
  const cl = S.classes;
  frame = (f) => {
    const fi = lerp(i0, i1, lapU(f));
    const seen = [];
    C.forEach((c, k) => {
      const g = ease((fi - (c.i - idxM(330))) / idxM(170));
      pil[k].userData.setH(g * hOf(c.vmin));
      const near = fi > c.i - idxM(330) && fi < c.i + idxM(260);
      tg[k].on = f < F1 ? (near ? ease((fi - (c.i - idxM(250))) / idxM(80)) : 0) : 0;
      if (fi >= c.i - idxM(200)) seen.push(c.n);
    });
    setCam(overview(f), drone(fi, { back: 36, height: 23, lead: 12 }), flightK(f));
    const done = ease((f - F1 - 20) / 30);
    hud.innerHTML = ["SLOW", "MEDIUM", "FAST"].map((kl) => {
      const top = cl[kl].order[0][0], second = cl[kl].order[1][0];
      const chips = cl[kl].corners.map((n) => { const c = C[n - 1], on = seen.includes(n);
        return `<span class="chip ${on ? "" : "off"}" style="${on ? "background:" + c.color : ""}">T${n}</span>`; }).join("");
      const verd = `<span class="verd"><b style="color:${S.colors[top]}">${top}</b> quickest, ${cl[kl].by.toFixed(2)}<span class="u" style="font-size:15px">S</span> ahead of ${second}</span>`;
      return `<div class="row"><span class="lab k">${kl}</span><span style="opacity:${1 - done};${done >= 1 ? "display:none" : ""}">${chips}</span>` +
        `<span style="opacity:${done};${done <= 0 ? "display:none" : ""}">${verd}</span></div>`;
    }).join("");
    hud.style.opacity = f < F0 - 10 ? 0 : 1;
    placeTags();
  };
}

// ================================================================ 4. Russell against Antonelli, corner by corner
if (cfg.mode === "rus") {
  const C = S.loss, mx = Math.max(...C.map((c) => c.loss));
  const hOf = (v) => Math.max(0.15, v / mx * 15);
  const top3 = [...C].sort((a, b) => b.loss - a.loss).slice(0, 3).map((c) => c.n);
  const pil = C.map((c) => { const m = pillar(CHAMP, 3.0); m.position.copy(P[c.i]); return m; });
  const tg = C.map((c) => tag(`<div class="t">${Math.max(0, c.loss).toFixed(2)}<span class="u">S</span></div><div class="k">TURN ${c.n}</div>`,
    P[c.i].clone().setY(hOf(c.loss) + 1.2), top3.includes(c.n) ? "big" : ""));
  const i0 = -0.03 * N, i1 = N * 0.985;
  frame = (f) => {
    const fi = lerp(i0, i1, lapU(f));
    let cur = null;
    C.forEach((c, k) => {
      const g = ease((fi - (c.i - idxM(330))) / idxM(170));
      pil[k].userData.setH(g * hOf(c.loss));
      const near = fi > c.i - idxM(330) && fi < c.i + idxM(260);
      tg[k].on = f < F1 ? (near ? ease((fi - (c.i - idxM(250))) / idxM(80)) : 0) : (top3.includes(c.n) ? ease((f - F1 - 30) / 20) : 0);
      if (fi >= c.i - idxM(250)) cur = c;
    });
    setCam(overview(f), drone(fi, { back: 36, height: 23, lead: 12 }), flightK(f));
    const b = [...C].sort((x, y) => y.loss - x.loss)[0];
    if (f >= F1 + 20) {
      hud.style.opacity = ease((f - F1 - 20) / 25);
      hud.innerHTML = `<div class="mid">Turn ${b.n}: <span style="color:${CHAMP}">${b.loss.toFixed(2)}<span class="u">S</span></span> lost on every lap</div>` +
        `<div class="sm">Flat out through Turns 12 and 13: nothing lost</div>` +
        `<div class="k" style="margin-top:14px">RUSSELL AGAINST ANTONELLI, LAPS 39 TO 57, SAME TYRES</div>`;
    } else {
      hud.style.opacity = f < F0 - 10 ? 0 : 1 - ease((f - F1) / 15);
      hud.innerHTML = cur ? `<div class="k">TURN ${cur.n} · ${cur.cls} CORNER</div><div class="big" style="color:${CHAMP}">${Math.max(0, cur.loss).toFixed(2)}<span class="u">S</span></div>` +
        `<div class="sm">Russell loses to Antonelli here, every lap</div>` : `<div class="sm">Same car. Same tyres. Laps 39 to 57.</div>`;
    }
    placeTags();
  };
}

// ================================================================ 5. fastest sectors, the lap nobody drove
if (cfg.mode === "sectors") {
  const B = S.bounds, SE = S.sectors;
  const walls = SE.map((s, k) => {
    // the sector's stretch of track, raised as a wall of light in the owner's colour
    const pos = [], col = [], idx = [], n = B[k + 1] - B[k];
    const c = new THREE.Color(s[0].color), dark = c.clone().multiplyScalar(0.12);
    for (let j = 0; j <= n; j++) {
      const p = at(P, B[k] + j);
      pos.push(p.x, 0, p.z, p.x, 1, p.z); col.push(dark.r, dark.g, dark.b, c.r, c.g, c.b);
      if (j < n) { const q = 2 * j; idx.push(q, q + 1, q + 2, q + 1, q + 3, q + 2); }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3)); g.setIndex(idx);
    const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide, transparent: true, opacity: 0.88, depthWrite: false }));
    m.scale.y = 0.0001; scene.add(m);
    const top = fatLine([...Array(n + 1).keys()].map((j) => at(P, B[k] + j).setY(1)), s[0].color, 4); top.scale.y = 0.0001;
    const paint = ribbon(B[k], B[k + 1], -TW / 2, TW / 2, s[0].color, 0.03, 0.55); paint.visible = false;
    return { m, top, paint };
  });
  const HW = 7;
  const mids = SE.map((s, k) => at(P, (B[k] + B[k + 1]) / 2).setY(HW + 1.5));
  const tg = SE.map((s, k) => tag(`<div class="k">SECTOR ${k + 1}</div><div class="t"><span style="color:${s[0].color};font-weight:600">${s[0].code}</span> ${(s[0].ms / 1000).toFixed(3)}<span class="u">S</span></div>` +
    `<div class="sec">` + s.slice(1).map((r) => `<div class="s" style="color:${MUTED};font-weight:300"><span style="color:${r.color};font-weight:600">${r.code}</span> ${(r.ms / 1000).toFixed(3)} s</div>`).join("") + `</div>`, mids[k], "big"));
  const d = dot(TEXT, 0.8);
  const T = S.ref_t, lapS = T[N - 1];
  const idxAt = (t) => { let lo = 0, hi = N - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T[m] <= t) lo = m; else hi = m; } return lo + (t - T[lo]) / Math.max(1e-6, T[hi] - T[lo]); };
  frame = (f) => {
    const u = lapU(f), fi = f < F0 ? 0 : idxAt(u * lapS);
    d.position.copy(at(P, fi)).setY(1); d.visible = f < F1 + 5;
    let sum = 0, shown = 0;
    SE.forEach((s, k) => {
      const g = ease((fi - B[k + 1] + 4) / 28);                // rises once the dot completes the sector
      walls[k].m.scale.y = Math.max(0.0001, g * HW); walls[k].top.scale.y = Math.max(0.0001, g * HW); walls[k].top.visible = g > 0.01 || u >= 1; walls[k].m.visible = g > 0.01 || u >= 1;
      walls[k].paint.visible = fi > B[k]; walls[k].paint.geometry.setDrawRange(0, Math.max(0, Math.min(walls[k].paint.userData.n, Math.floor(fi - B[k]))) * 6);
      tg[k].on = g;
      if (fi >= B[k + 1] - 4 || (k === 2 && u >= 1)) { sum += s[0].ms; shown++; }
    });
    if (u >= 1) SE.forEach((s, k) => { walls[k].m.scale.y = HW; walls[k].top.scale.y = HW; tg[k].on = 1; });
    for (const t of tg) t.el.querySelector(".sec").style.display = f >= F1 ? "none" : "";   // overview: the winner only, nothing over the walls
    setCam(overview(f, { el: 0.9 }), drone(fi, { back: 44, height: 30, lead: 14 }), flightK(f));
    const parts = SE.map((s, k) => `<span style="color:${k < shown ? s[0].color : "#2A3242"};font-weight:${k < shown ? 400 : 300}">${k < shown ? (s[0].ms / 1000).toFixed(3) : "··.···"}<span class="u" style="font-size:15px;${k < shown ? "" : "opacity:0"}">S</span></span>`).join(`<span style="color:${MUTED}"> + </span>`);
    const fin = ease((f - F1 - 15) / 25);
    hud.style.opacity = f < F0 - 10 ? 0 : 1;
    hud.innerHTML = `<div class="k">THE IDEAL RACE LAP, BEST SECTOR OF ANYONE</div><div class="mid" style="margin-top:6px">${parts}</div>` +
      `<div class="big" style="font-size:84px;opacity:${shown === 3 ? 1 : 0.0}">${fmtLap(S.ideal_ms)}</div>` +
      `<div class="sm" style="opacity:${fin}">Nobody drove it. Best real lap: <b style="color:${SE[0][0].color};font-weight:600">${S.best.code}</b> ${fmtLap(S.best.ms)}, lap ${S.best.lap}</div>`;
    placeTags();
  };
}

// ---------------------------------------------------------------- braking helpers (modes brakes and t6)
const LANE = TW / 4;
function brakeLanes(apexI, rows, fromM = 320) {
  // one lane per car: a streak of its colour runs to its brake point, where a board lights up
  return rows.map((r, j) => {
    const off = -TW / 2 + LANE * (j + 0.5), i0 = apexI - idxM(fromM), i1 = apexI - idxM(r.m);
    const trail = ribbon(i0, i1, off - LANE * 0.42, off + LANE * 0.42, r.color, 0.06, 0.95);
    trail.visible = false;
    const b = pillar(r.color, LANE * 0.95, 0.35);
    const p = at(P, i1).addScaledVector(at(NR, i1).normalize(), off); b.position.copy(p);
    const h = at(P, i1 + 3).sub(at(P, i1 - 3)); b.rotation.y = Math.atan2(h.x, h.z);
    return { trail, board: b, i0, i1, r, p };
  });
}
function runLanes(lanes, front) {
  for (const L of lanes) {
    const done = Math.min(L.i1, front) - L.i0;
    L.trail.visible = done > 0;
    L.trail.geometry.setDrawRange(0, Math.max(0, Math.min(L.trail.userData.n, Math.floor(done / (L.i1 - L.i0) * L.trail.userData.n))) * 6);
    L.board.userData.setH(ease((front - L.i1) / idxM(25)) * (L.latest ? 3.4 : 1.8));
  }
}
function stopCam(apexI, o = {}) {
  const a = apexI - idxM(o.atM ?? 170);
  const h = at(PH, a + 14).sub(at(PH, a - 14)).setY(0).normalize(), side = new THREE.Vector3(-h.z, 0, h.x);
  const c = at(P, a);
  return { pos: c.clone().addScaledVector(h, -(o.back ?? 22)).addScaledVector(side, o.side ?? 7).setY(o.height ?? 13), look: c.clone().addScaledVector(h, o.lead ?? 6).setY(0.8) };
}

// ================================================================ 2. who braked latest: six stops
if (cfg.mode === "brakes") {
  const ST = S.stops, SEG = cfg.seg || 82;
  const sets = ST.map((s) => { const L = brakeLanes(s.i, s.rows); L[0].latest = true; return L; });   // rows sorted latest first
  const tg = ST.map((s, k) => tag(`<div class="t"><span style="color:${s.rows[0].color};font-weight:600">${s.rows[0].code}</span> ${s.rows[0].m}<span class="u">M</span></div><div class="k">LATEST INTO TURN ${s.n}</div>`,
    sets[k][0].p.clone().setY(4.6), "big"));
  const endP = ST.map((s) => { const m = pillar(s.rows[0].color, 3.2); m.position.copy(P[s.i]); return m; });
  const cams = ST.map((s) => stopCam(s.i, { side: 8, height: 13, back: 22 }));
  frame = (f) => {
    const g = f - F0, k = Math.max(0, Math.min(ST.length - 1, Math.floor(g / SEG))), lf = g - k * SEG;
    const inTour = f >= F0 && f < F1;
    sets.forEach((L, j) => {
      const front = j < k || f >= F1 ? 1e9 : j > k || f < F0 ? -1e9 : ST[j].i - idxM(320) + ease((lf - 18) / (SEG - 44)) * idxM(330);
      runLanes(L, front);
      tg[j].on = j === k && inTour ? ease((lf - (SEG - 30)) / 10) * (1 - ease((lf - (SEG - 4)) / 4)) : 0;
      endP[j].userData.setH(f >= F1 ? ease((f - F1 - 10 - j * 6) / 20) * 9 : 0);
    });
    // camera: glide from the previous stop, then creep forward along the braking zone
    const here = stopCam(ST[k].i, { side: 8, height: 13, back: 22 - 5 * ease(lf / SEG) });
    const prev = k > 0 ? cams[k - 1] : overview(f);
    const a = { pos: prev.pos.clone().lerp(here.pos, ease(lf / 20)), look: prev.look.clone().lerp(here.look, ease(lf / 20)) };
    if (f < F0) setCam(overview(f)); else if (f < F1) setCam(a); else setCam(cams[ST.length - 1], overview(f, { el: 0.95 }), ease((f - F1) / 45));
    const s = ST[k], front = s.i - idxM(320) + ease((lf - 18) / (SEG - 44)) * idxM(330);
    if (f >= F1 + 15) {
      hud.style.opacity = ease((f - F1 - 15) / 25);
      hud.innerHTML = `<div class="mid" style="font-size:38px">6 big stops. Latest on the brakes: <b style="color:${ST[0].rows[0].color};font-weight:400">Ferrari</b>, every time</div>` +
        `<div class="sm">${ST.map((q) => `T${q.n} <b style="color:${q.rows[0].color};font-weight:600">${q.rows[0].code}</b>`).join(` <span style="color:${MUTED}">·</span> `)}</div>` +
        `<div class="k" style="margin-top:14px">MEDIAN OF EVERY CLEAN RACE LAP · T10 AND T16 WITHIN 1 M OF THE NEXT CAR</div>`;
    } else if (inTour) {
      hud.style.opacity = 1 - ease((f - F1 + 12) / 12);
      const rows = [...s.rows].reverse();                        // earliest braker first: the latest arrives last
      hud.innerHTML = `<div class="k">TURN ${s.n} · ${s.entry} KM/H · BRAKE POINT, METRES BEFORE THE APEX</div><table class="t">` +
        s.rows.map((r, j) => { const on = front >= s.i - idxM(r.m) && lf > 18;
          return `<tr style="opacity:${on ? 1 : 0.12}"><td class="c" style="color:${r.color}">${r.code}</td><td class="${j === 0 && on ? "best" : ""}">${on ? r.m : "···"}<span class="u" style="font-size:14px">M</span></td>` +
            `<td style="font-size:17px;letter-spacing:0.2em;color:${CHAMP};font-weight:600;text-align:left">${on && r.m === s.rows[0].m ? (s.rows[1].m === s.rows[0].m ? "LEVEL" : "LATEST") : ""}</td></tr>`; }).join("") + `</table>`;
    } else hud.style.opacity = 0;
    placeTags();
  };
}

// ================================================================ 3. Turn 6 dissected: brake, apex, exit
if (cfg.mode === "t6") {
  const T = S.teams, I = S.i;
  const byBrake = [...T].sort((a, b) => a.brake - b.brake);
  const lanes = brakeLanes(I, byBrake.map((t) => ({ ...t, code: t.team, m: t.brake })), 260);
  lanes[0].latest = true;
  const laneOf = Object.fromEntries(lanes.map((L, j) => [L.r.team, -TW / 2 + LANE * (j + 0.5)]));
  const apexP = T.map((t) => { const m = pillar(t.color, LANE * 0.9); m.position.copy(at(P, I).addScaledVector(at(NR, I).normalize(), laneOf[t.team])); return m; });
  const exitI = I + idxM(100);
  const exitT = T.map((t) => { const off = laneOf[t.team]; const r = ribbon(I + idxM(8), exitI, off - LANE * 0.42, off + LANE * 0.42, t.color, 0.06, 0.95); r.visible = false; return r; });
  const exitP = T.map((t) => { const m = pillar(t.color, LANE * 0.9); m.position.copy(at(P, exitI).addScaledVector(at(NR, exitI).normalize(), laneOf[t.team])); return m; });
  const hA = (v) => 1.5 + (v - 84) * 0.75, hE = (v) => 1.5 + (v - 166) * 0.6;
  const PH1 = cfg.ph || 120, a0 = F0, a1 = F0 + PH1, a2 = F0 + 2 * PH1, a3 = F0 + 3 * PH1;
  const tA = tag(`<div class="k">APEX SPEED</div>`, at(P, I).setY(10), ""), tE = tag(`<div class="k">EXIT, 100 M AFTER THE APEX</div>`, at(P, exitI).setY(11.5), "");
  const tB = tag(`<div class="k">BRAKE POINT</div>`, at(P, I - idxM(110)).setY(5), "");
  const best = { brake: Math.min(...T.map((t) => t.brake)), apex: Math.max(...T.map((t) => t.apex)), exit: Math.max(...T.map((t) => t.exit)) };
  frame = (f) => {
    const front = f < a0 ? -1e9 : I - idxM(260) + ease((f - a0 - 10) / (PH1 - 40)) * idxM(270);
    runLanes(lanes, front);
    const gA = ease((f - a1 - 8) / 30), gE = ease((f - a2 - 30) / 30), run = ease((f - a2) / 40);
    T.forEach((t, k) => {
      apexP[k].userData.setH(gA * hA(t.apex));
      exitT[k].visible = run > 0; exitT[k].geometry.setDrawRange(0, Math.floor(run * exitT[k].userData.n) * 6);
      exitP[k].userData.setH(gE * hE(t.exit));
    });
    tB.on = f >= a0 + 50 && f < a1 ? 1 : 0; tA.on = f >= a1 + 20 && f < a2 ? 1 : 0; tE.on = f >= a2 + 45 && f < a3 ? 1 : 0;
    // camera: slow orbit of the corner, stepping round with each phase
    const c = at(P, I + idxM(lerp(-90, 40, ease((f - a0) / (3 * PH1))))).setY(1.5);
    const az = lerp(2.3, 4.6, ease((f - a0) / (3 * PH1 + 40))), d = lerp(46, 34, ease((f - a0) / 60)) + 10 * ease((f - a3) / 60);
    const orb = { pos: new THREE.Vector3(c.x + d * Math.cos(0.5) * Math.cos(az), d * Math.sin(0.5), c.z + d * Math.cos(0.5) * Math.sin(az)), look: c };
    setCam(overview(f), orb, ease((f - (F0 - 24)) / 40));
    const show = { brake: f >= a0 + 50, apex: f >= a1 + 30, exit: f >= a2 + 55 };
    const cell = (t, key, unit) => `<td class="${show[key] && t[key] === best[key] ? "best" : ""}" style="opacity:${show[key] ? 1 : 0.12}">${show[key] ? t[key] : "···"}<span class="u" style="font-size:14px">${unit}</span></td>`;
    const verdict = ease((f - a3 - 10) / 25);
    hud.style.opacity = f < F0 - 10 ? 0 : 1;
    hud.innerHTML = `<table class="t"><tr><th></th><th class="k">BRAKES, BEFORE APEX</th><th class="k">APEX</th><th class="k">EXIT</th></tr>` +
      T.map((t) => `<tr><td class="c" style="color:${t.color}">${t.team}</td>${cell(t, "brake", "M")}${cell(t, "apex", "KM/H")}${cell(t, "exit", "KM/H")}</tr>`).join("") + `</table>` +
      `<div class="sm" style="opacity:${verdict};font-size:25px;margin-top:4px">${cfg.verdict || ""}</div>`;
    placeTags();
  };
}

// ================================================================ 6. corner dissection: latest braker against the quickest
// Michel, 30 Nov 2026: Turn 1 and Turn 6, brake point, apex speed, exit speed; braking latest is not always quicker.
if (cfg.mode === "dissect") {
  const C = S.corners, SEG = cfg.seg || 300;
  const segs = C.map((c) => {
    const two = [c.late, c.quick];                                   // lane 0 latest braker, lane 1 quickest
    const lanes = brakeLanes(c.i, two.map((r) => ({ ...r, m: r.brake })), 300).map((L, j) => {
      // only two lanes: centre them on the track
      return L;
    });
    lanes[0].latest = true;
    const off = (j) => -TW / 2 + LANE * (j + 0.5);
    const lo = Math.min(c.late.apex, c.quick.apex, c.late.exit, c.quick.exit) - 12;
    const hi = Math.max(c.late.exit, c.quick.exit, c.late.apex, c.quick.apex);
    const hV = (v) => 2 + (v - lo) * 8 / (hi - lo);                // tallest pillar 10 units in each corner
    const apexP = two.map((r, j) => { const m = pillar(r.color, LANE * 0.9); m.position.copy(at(P, c.i).addScaledVector(at(NR, c.i).normalize(), off(j))); return m; });
    const exitI = c.i + idxM(100);
    const exitT = two.map((r, j) => { const q = ribbon(c.i + idxM(6), exitI, off(j) - LANE * 0.42, off(j) + LANE * 0.42, r.color, 0.06, 0.95); q.visible = false; return q; });
    const exitP = two.map((r, j) => { const m = pillar(r.color, LANE * 0.9); m.position.copy(at(P, exitI).addScaledVector(at(NR, exitI).normalize(), off(j))); return m; });
    const tB = tag(`<div class="t"><span style="color:${c.late.color};font-weight:600">${c.late.code}</span> ${Math.round(c.late.brake)}<span class="u">M</span></div><div class="k">LATEST ON THE BRAKES</div>`,
      lanes[0].p.clone().setY(4.6), "big");
    const tA = tag(`<div class="k">APEX SPEED</div>`, at(P, c.i).setY(hV(Math.max(c.late.apex, c.quick.apex)) + 1.6));
    const tE = tag(`<div class="k">EXIT, 100 M AFTER THE APEX</div>`, at(P, exitI).setY(hV(Math.max(c.late.exit, c.quick.exit)) + 1.6));
    return { c, two, lanes, apexP, exitT, exitP, tB, tA, tE, hV, exitI, cam: stopCam(c.i, { atM: 200, side: 8, height: 14, back: 24 }) };
  });
  const orbit = (s, f0, f) => {
    const cc = at(P, s.c.i + idxM(lerp(-55, 25, ease((f - f0 - 60) / 90)))).setY(2.5);
    const az0 = Math.atan2(s.cam.pos.z - cc.z, s.cam.pos.x - cc.x);
    const az = az0 + lerp(0, 0.9, ease((f - f0) / 170)), d = 46, el = 0.88;
    return { pos: new THREE.Vector3(cc.x + d * Math.cos(el) * Math.cos(az), d * Math.sin(el), cc.z + d * Math.cos(el) * Math.sin(az)), look: cc };
  };
  const PHB = 110, PHA = 165, PHE = 215;                            // phase starts inside a segment (frames)
  const camOf = (k, lf, f) => {
    const s = segs[k];
    const brakeCam = { pos: s.cam.pos.clone(), look: s.cam.look.clone() };
    const fwd = stopCam(s.c.i, { atM: 90, side: 8, height: 14, back: 24 });
    const b = { pos: brakeCam.pos.clone().lerp(fwd.pos, ease((lf - 20) / (PHB - 20))), look: brakeCam.look.clone().lerp(fwd.look, ease((lf - 20) / (PHB - 20))) };
    const o = orbit(s, F0 + k * SEG + PHB, f);
    return { pos: b.pos.clone().lerp(o.pos, ease((lf - PHB + 10) / 45)), look: b.look.clone().lerp(o.look, ease((lf - PHB + 10) / 45)) };
  };
  const cellOf = (v, unit, on, best, dec = 0) => `<td class="${on && best ? "best" : ""}" style="opacity:${on ? 1 : 0.12}">${on ? v.toFixed(dec) : "···"}<span class="u" style="font-size:14px">${unit}</span></td>`;
  frame = (f) => {
    const g = f - F0, k = Math.max(0, Math.min(C.length - 1, Math.floor(g / SEG))), lf = g - k * SEG;
    const inTour = f >= F0 && f < F1;
    segs.forEach((s, j) => {
      const past = j < k || f >= F1, now = j === k && inTour;
      const l = past ? 1e9 : now ? lf : -1e9;
      const front = l < 0 ? -1e9 : s.c.i - idxM(300) + ease((l - 24) / (PHB - 40)) * idxM(310);
      runLanes(s.lanes, front);
      const shrink = 1 - 0.55 * ease((l - PHA) / 30);                // brake boards step back once the apex phase starts
      s.lanes.forEach((L) => { if (L.board.visible) L.board.scale.y *= shrink; });
      const gA = ease((l - PHA) / 28), run = ease((l - PHE) / 30), gE = ease((l - PHE - 26) / 26);
      s.two.forEach((r, q) => {
        s.apexP[q].userData.setH(gA * s.hV(r.apex));
        s.exitT[q].visible = run > 0; s.exitT[q].geometry.setDrawRange(0, Math.floor(run * s.exitT[q].userData.n) * 6);
        s.exitP[q].userData.setH(gE * s.hV(r.exit));
      });
      s.tB.on = now && lf > PHB - 14 && lf < PHA ? 1 : 0;
      s.tA.on = now && lf > PHA + 20 && lf < PHE + 10 ? 1 : 0;
      s.tE.on = now && lf > PHE + 40 && lf < SEG - 4 ? 1 : 0;
    });
    // camera
    if (f < F0) setCam(overview(f));
    else if (inTour) {
      const here = camOf(k, lf, f);
      if (k > 0 && lf < 40) { const prev = camOf(k - 1, SEG, f); setCam(prev, here, ease(lf / 40)); }
      else if (k === 0 && lf < 40) setCam(overview(f), here, ease(lf / 40));
      else setCam(here);
    } else setCam(camOf(C.length - 1, SEG, F1), overview(f, { el: 0.95 }), ease((f - F1) / 45));
    // HUD
    if (inTour) {
      const s = segs[k], c = s.c;
      const on = { entry: lf > 30, brake: lf > PHB - 10, apex: lf > PHA + 24, exit: lf > PHE + 44, t: lf > SEG - 100 };
      const best = (key, fn) => fn(c.late[key], c.quick[key]);
      const rowsH = s.two.map((r) => `<tr><td class="c" style="color:${r.color}">${r.code}</td>` +
        cellOf(r.entry, "KM/H", on.entry, false) +
        cellOf(r.brake, "M", on.brake, r.brake === Math.min(c.late.brake, c.quick.brake)) +
        cellOf(r.apex, "KM/H", on.apex, r.apex === Math.max(c.late.apex, c.quick.apex)) +
        cellOf(r.exit, "KM/H", on.exit, r.exit === Math.max(c.late.exit, c.quick.exit)) +
        cellOf(r.t, "S", on.t, r.t === Math.min(c.late.t, c.quick.t), 2) + `</tr>`).join("");
      const vk = ease((lf - (SEG - 82)) / 18);
      const dt = c.d_t.toFixed(2);
      hud.style.opacity = (k === 0 ? ease((lf - 10) / 20) : 1) * (1 - ease((f - F1 + 12) / 12));
      hud.innerHTML = `<div class="k">TURN ${c.n} · LATEST ON THE BRAKES AGAINST QUICKEST THROUGH</div>` +
        `<table class="t" style="margin-top:10px"><tr><th></th><th class="k">TOP SPEED</th><th class="k">BRAKES</th><th class="k">APEX</th><th class="k">EXIT</th><th class="k">CORNER</th></tr>${rowsH}</table>` +
        `<div class="sm" style="opacity:${vk};font-size:30px;margin-top:14px"><b style="color:${c.quick.color};font-weight:600">${c.quick.code}</b> brakes ${c.d_brake.toFixed(0)}<span class="u" style="font-size:15px">M</span> earlier ` +
        `and is ${dt}<span class="u" style="font-size:15px">S</span> quicker through Turn ${c.n}</div>`;
    } else if (f >= F1 + 12) {
      hud.style.opacity = ease((f - F1 - 12) / 25);
      hud.innerHTML = `<div class="mid" style="font-size:40px">Latest on the brakes,<br>not quickest through</div>` +
        C.map((c) => `<div class="sm" style="font-size:28px;margin-top:8px">T${c.n} <b style="color:${c.late.color};font-weight:600">${c.late.code}</b> latest · ` +
          `<b style="color:${c.quick.color};font-weight:600">${c.quick.code}</b> ${c.d_t.toFixed(2)}<span class="u" style="font-size:15px">S</span> quicker</div>`).join("") +
        `<div class="k" style="margin-top:14px">CORNER TIME: 250 M BEFORE TO 150 M AFTER THE APEX</div>`;
    } else hud.style.opacity = 0;
    placeTags();
  };
}

// ================================================================ 7. corner dissection v04: the same three drivers in two corners
// Michel, 30 Nov 2026 on v03: three drivers, the same in both corners, the traces fill the track, the camera close.
if (cfg.mode === "dissect3") {
  const C = S.corners, DR = S.drivers, SEG = cfg.seg || 380, ARR = cfg.arr || 60;
  const L3 = TW / 3, HW = L3 * 0.47;                                // three lanes across the full tarmac
  const off = (j) => -TW / 2 + L3 * (j + 0.5);
  const darker = (hex, k) => "#" + new THREE.Color(hex).multiplyScalar(k).getHexString();
  function grower(i0, i1, o, color, y) {
    const r = ribbon(i0, i1, o - HW, o + HW, color, y, 1); r.visible = false;
    return { r, i0, i1, set(front) { const u = (front - i0) / (i1 - i0); r.visible = u > 0;
      r.geometry.setDrawRange(0, Math.max(0, Math.min(r.userData.n, Math.floor(u * r.userData.n))) * 6); } };
  }
  const segs = C.map((c) => {
    const I = c.i, exitI = I + idxM(100), endI = I + idxM(135), startI = I - idxM(330);
    const lo = Math.min(...c.rows.map((r) => r.apex)) - 12, hi = Math.max(...c.rows.map((r) => r.exit));
    const hV = (v) => 1.4 + (v - lo) * 3.4 / (hi - lo);
    const lanes = c.rows.map((r, j) => {
      const o = off(j), bI = I - idxM(r.brake);
      const parts = [grower(startI, bI, o, r.color, 0.07), grower(bI, I, o, darker(r.color, 0.13), 0.07), grower(I, endI, o, r.color, 0.07)];
      const board = pillar(r.color, L3 * 0.92, 0.3); const bp = at(P, bI).addScaledVector(at(NR, bI).normalize(), o); board.position.copy(bp);
      const h = at(P, bI + 2).sub(at(P, bI - 2)); board.rotation.y = Math.atan2(h.x, h.z);
      const ap = pillar(r.color, L3 * 0.8); ap.position.copy(at(P, I).addScaledVector(at(NR, I).normalize(), o));
      const ep = pillar(r.color, L3 * 0.8); ep.position.copy(at(P, exitI).addScaledVector(at(NR, exitI).normalize(), o));
      return { r, o, bI, parts, board, bp, ap, ep, latest: r.code === c.late };
    });
    const L = lanes.find((q) => q.latest);
    const tB = tag(`<div class="t"><span style="color:${L.r.color};font-weight:600">${L.r.code}</span> ${Math.round(L.r.brake)}<span class="u">M</span></div><div class="k">LATEST ON THE BRAKES</div>`,
      L.bp.clone().setY(3.4), "big");
    const tA = tag(`<div class="k">APEX SPEED</div>`, at(P, I).setY(hV(Math.max(...c.rows.map((r) => r.apex))) + 1.2));
    const tE = tag(`<div class="k">EXIT, 100 M AFTER THE APEX</div>`, at(P, exitI).setY(hV(hi) + 1.2));
    // camera: three quarter view from behind the braking zone, on the outside of the corner
    const hIn = at(PH, I - idxM(110)).sub(at(PH, I - idxM(260))).setY(0).normalize();
    const hOut = at(PH, I + idxM(120)).sub(at(PH, I + idxM(20))).setY(0).normalize();
    const turn = Math.sign(hIn.x * hOut.z - hIn.z * hOut.x) || 1;
    const az0 = Math.atan2(-hIn.z, -hIn.x) - turn * (cfg.side ?? 0.55);
    return { c, I, exitI, endI, startI, hV, lanes, tB, tA, tE, az0, turn };
  });
  const cornerCam = (s, lf) => {
    const u = ease((lf - ARR + 20) / 260);
    const look = at(P, s.I + idxM(lerp(-240, 40, u))).setY(1.0);
    const az = s.az0 + s.turn * lerp(-0.12, 0.42, ease((lf - ARR + 30) / (SEG - ARR + 30)));
    const d = lerp(cfg.d0 ?? 31, cfg.d1 ?? 27, u), el = cfg.el ?? 0.8;
    return { pos: new THREE.Vector3(look.x + d * Math.cos(el) * Math.cos(az), d * Math.sin(el), look.z + d * Math.cos(el) * Math.sin(az)), look };
  };
  const arriveCam = (k, lf) => {
    const s = segs[k], from = k === 0 ? s.I - idxM(780) : segs[k - 1].I + idxM(90), to = s.I - idxM(360);
    return drone(lerp(from, to, ease(lf / (ARR + 10))), { back: 15, height: 9, lead: 14, lookY: 1 });
  };
  const camAt = (k, lf) => {
    const kk = ease((lf - ARR + 28) / 40);
    if (kk <= 0) return arriveCam(k, lf);
    const a = arriveCam(k, Math.min(lf, ARR + 10)), b = cornerCam(segs[k], lf);
    return { pos: a.pos.clone().lerp(b.pos, kk), look: a.look.clone().lerp(b.look, kk) };
  };
  const cell = (v, unit, on, best, dec = 0) => `<td class="${on && best ? "best" : ""}" style="opacity:${on ? 1 : 0.12}">${on ? v.toFixed(dec) : "···"}<span class="u" style="font-size:14px">${unit}</span></td>`;
  frame = (f) => {
    const g = f - F0, k = Math.max(0, Math.min(C.length - 1, Math.floor(g / SEG))), lf = g - k * SEG;
    const inTour = f >= F0 && f < F1;
    let front = -1e9;
    segs.forEach((s, j) => {
      const fr = j < k || f >= F1 ? 1e9 : j > k ? -1e9 : f < F0 ? -1e9 : s.startI + ease((lf - ARR + 6) / 200) * (s.endI - s.startI + 2);
      if (j === k) front = fr;
      s.lanes.forEach((q) => {
        q.parts.forEach((p) => p.set(fr));
        q.board.userData.setH(ease((fr - q.bI) / idxM(18)) * (q.latest ? 2.6 : 1.2));
        q.ap.userData.setH(ease((fr - s.I) / idxM(26)) * s.hV(q.r.apex));
        q.ep.userData.setH(ease((fr - s.exitI) / idxM(22)) * s.hV(q.r.exit));
      });
      const now = j === k && inTour, L = s.lanes.find((q) => q.latest);
      s.tB.on = now && fr > L.bI + idxM(8) && fr < s.I - idxM(10) ? 1 : 0;
      s.tA.on = now && fr > s.I + idxM(30) && fr < s.exitI + idxM(12) ? 1 : 0;
      s.tE.on = now && fr > s.exitI + idxM(30) && lf < SEG - 10 ? 1 : 0;
    });
    // camera
    if (f < F0) setCam(arriveCam(0, 0));
    else if (inTour) setCam(camAt(k, lf));
    else { const a = camAt(C.length - 1, SEG), s = segs[C.length - 1];
      const up = { pos: a.pos.clone().add(new THREE.Vector3(0, 6, 0)).lerp(at(P, s.I).setY(a.pos.y + 6), 0.12), look: a.look.clone() };
      setCam(a, up, ease((f - F1) / 80)); }
    // HUD
    if (inTour && lf >= 10) {
      const s = segs[k], c = s.c;
      const shown = (q, key) => key === "entry" ? lf > ARR - 10 : key === "brake" ? front > q.bI : key === "apex" ? front > s.I + idxM(30)
        : key === "exit" ? front > s.exitI + idxM(30) : lf > SEG - 105;
      // best at the precision shown on screen, so two equal numbers on screen are both marked
      const R0 = (v) => Math.round(v), R2 = (v) => Math.round(v * 100);
      const best = { brake: Math.min(...c.rows.map((r) => R0(r.brake))), apex: Math.max(...c.rows.map((r) => R0(r.apex))),
                     exit: Math.max(...c.rows.map((r) => R0(r.exit))), t: Math.min(...c.rows.map((r) => R2(r.t))) };
      const rowsH = s.lanes.map((q) => { const r = q.r;
        return `<tr><td class="c" style="color:${r.color}">${r.code}</td>${cell(r.entry, "KM/H", shown(q, "entry"), false)}` +
          `${cell(r.brake, "M", shown(q, "brake"), R0(r.brake) === best.brake)}${cell(r.apex, "KM/H", shown(q, "apex"), R0(r.apex) === best.apex)}` +
          `${cell(r.exit, "KM/H", shown(q, "exit"), R0(r.exit) === best.exit)}${cell(r.t, "S", shown(q, "t"), R2(r.t) === best.t, 2)}</tr>`; }).join("");
      const lateR = c.rows.find((r) => r.code === c.late), quickR = c.rows.find((r) => r.code === c.quick);
      const vk = ease((lf - (SEG - 88)) / 18);
      hud.style.opacity = (k === 0 ? ease((lf - 10) / 20) : 1) * (1 - ease((f - F1 + 12) / 12));
      hud.innerHTML = `<div class="k">TURN ${c.n} · BRAKE POINT, APEX AND EXIT</div>` +
        `<table class="t" style="margin-top:8px"><tr><th></th><th class="k">TOP SPEED</th><th class="k">BRAKES</th><th class="k">APEX</th><th class="k">EXIT</th><th class="k">CORNER</th></tr>${rowsH}</table>` +
        `<div class="sm" style="opacity:${vk};font-size:29px;margin-top:12px"><b style="color:${lateR.color};font-weight:600">${c.late}</b> brakes latest. ` +
        `<b style="color:${quickR.color};font-weight:600">${c.quick}</b> is quickest through, ${c.d_t.toFixed(2)}<span class="u" style="font-size:15px">S</span> ahead</div>`;
    } else if (f >= F1 + 10) {
      hud.style.opacity = ease((f - F1 - 10) / 25);
      const late = C[0].late, col = C[0].rows.find((r) => r.code === late).color, same = C.every((c) => c.late === late && c.slow === late);
      hud.innerHTML = (same ? `<div class="mid" style="font-size:42px"><b style="color:${col};font-weight:300">${late}</b> brakes latest in both corners</div>` +
          `<div class="mid" style="font-size:42px">and is slowest through both</div>` : `<div class="mid" style="font-size:42px">Latest on the brakes,<br>not quickest through</div>`) +
        C.map((c) => { const q = c.rows.find((r) => r.code === c.quick);
          return `<div class="sm" style="font-size:28px;margin-top:8px">Turn ${c.n}: <b style="color:${q.color};font-weight:600">${c.quick}</b> quickest, ${c.d_t.toFixed(2)}<span class="u" style="font-size:15px">S</span> ahead of ${c.late}</div>`; }).join("") +
        `<div class="k" style="margin-top:12px">CORNER TIME: 250 M BEFORE TO 150 M AFTER THE APEX</div>`;
    } else hud.style.opacity = 0;
    placeTags();
  };
}

window.renderFrame = (f) => { frame(f); renderer.render(scene, camera); return true; };
window.ready = true;
