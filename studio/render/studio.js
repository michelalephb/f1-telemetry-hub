// Studio: 3D lap analysis Reels for any circuit (Three.js). Templates: brakes, classes, duel, sectors.
// One scene file from studio/prep.py drives everything; frames are stepped from Playwright: window.renderFrame(f).
import * as THREE from "three";
import { Line2 } from "three/addons/lines/Line2.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { LineGeometry } from "three/addons/lines/LineGeometry.js";

const Q = new URLSearchParams(location.search);
const S = await (await fetch(Q.get("scene"))).json();
const MODE = Q.get("mode") || S.templates[0];
const TX = S.texts[MODE] || {};
const W = 1080, TOP = 520, H = 800;
const N = S.x.length;
const U = 540 / S.len_m;                           // every circuit is drawn the size of a 5.4 km lap: one set of cameras and sizes
const V = (m) => m * N / 5400;                     // metres of that 5.4 km lap -> index steps (camera leads, label windows)
const CHAMP = "#C9A96E", TEXT = "#F2F4F7", MUTED = "#8A93A3";
const TW = 2.8;                                    // track width on screen (units): wider than life, to read on a phone
const nameOf = Object.fromEntries(S.drivers.map((d) => [d.code, d.name])), colorOf = Object.fromEntries(S.drivers.map((d) => [d.code, d.color]));
const sec = (s, n = 2) => Math.abs(s).toFixed(n);  // never a minus sign on screen
const unit = (u, px = 15) => `<span class="u" style="font-size:${px}px">${u}</span>`;

// ---------------------------------------------------------------- chrome: the client's name, the hook, the source
document.documentElement.style.setProperty("--accent", S.job.accent || "#00E5FF");
document.getElementById("kick").textContent = [S.job.client, S.job.event].filter(Boolean).join(" · ");
document.getElementById("hook").innerHTML = (TX.hook || []).map((l) => `<div>${l}</div>`).join("");
document.getElementById("sub").textContent = TX.sub || "";
document.getElementById("src").textContent = S.job.source || "";
document.getElementById("brand").textContent = [S.job.track, `${Math.round(S.len_m).toLocaleString("en-US")} M`].filter(Boolean).join(" · ");

const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1); renderer.setSize(W, H); renderer.setClearColor(0x000000, 0);
renderer.domElement.style.position = "absolute"; renderer.domElement.style.top = TOP + "px";
document.getElementById("view").appendChild(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(42, W / H, 0.5, 4000);
const hud = document.getElementById("hud");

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

function ribbon(i0, i1, half0, half1, color, y = 0, opacity = 1) {
  // strip between two lateral offsets (units) from index i0 to i1 (may run past the line)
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
// base track: dark bed, lighter kerb lines, the line in champagne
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
  glow.rotation.x = -Math.PI / 2; glow.position.y = 0.04; m.add(glow);
  scene.add(m);
  m.userData.setH = (h) => { m.scale.y = Math.max(0.0001, h); glow.position.y = 0.04 / Math.max(0.0001, h); m.visible = h > 0.001; };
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
    const ok = p.z < 1 && x > 70 && x < W - 70 && y > TOP + 70 && y < TOP + H + 10;
    const half = t.el.offsetWidth / 2 + 16;                    // a label never leaves the frame
    t.el.style.left = Math.min(W - half, Math.max(half, x)) + "px"; t.el.style.top = y + "px"; t.el.style.opacity = ok ? t.on : 0;
  }
}

// ---------------------------------------------------------------- cameras
const fit = () => Math.max(SIZE.x / (2 * Math.tan(camera.fov * Math.PI / 360) * camera.aspect), SIZE.z / (2 * Math.tan(camera.fov * Math.PI / 360))) * 1.12;
function overview(f, o = {}) {
  // the whole lap in frame: the distance is solved from the projected track, whatever the angle
  const az = (o.az0 ?? -Math.PI / 2) + f * (o.rate ?? 0.0011), el = o.el ?? 1.02;
  let d = fit();
  const posAt = (q) => new THREE.Vector3(CEN.x + q * Math.cos(el) * Math.cos(az), q * Math.sin(el), CEN.z + q * Math.cos(el) * Math.sin(az));
  const sx = camera.position.clone(), sq = camera.quaternion.clone();
  for (let it = 0; it < 3; it++) {
    camera.position.copy(posAt(d)); camera.lookAt(CEN); camera.updateMatrixWorld();
    let m = 0;
    for (let i = 0; i < N; i += 5) { const v = P[i].clone().setY(o.top ?? 6).project(camera); m = Math.max(m, Math.abs(v.x), Math.abs(v.y)); const w = P[i].clone().project(camera); m = Math.max(m, Math.abs(w.x), Math.abs(w.y)); }
    d *= m / (o.fill ?? 0.8);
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
const fmtLap = (ms) => ms >= 60000 ? `${Math.floor(ms / 60000)}:${(ms % 60000 / 1000).toFixed(3).padStart(6, "0")}` : `${(ms / 1000).toFixed(3)}${unit("S", 30)}`;
const SEG = 82;                                    // frames per braking zone
const flight = Math.max(300, Math.min(480, 62 * S.corners.length));
const F0 = MODE === "brakes" ? 30 : 36;
const F = MODE === "brakes" ? F0 + SEG * S.stops.length + 120 : MODE === "sectors" ? F0 + 300 + 130 : F0 + flight + 120;
const F1 = F - (MODE === "sectors" ? 130 : 120);
const lapU = (f) => Math.min(1, Math.max(0, (f - F0) / (F1 - F0)));
const flightK = (f) => ease((f - (F0 - 18)) / 40) * (1 - ease((f - F1) / 50));
let frame;

// ================================================================ corner classes: who is quickest where
if (MODE === "classes") {
  const C = S.corners, lo = Math.min(...C.map((c) => c.vmin)), hi = Math.max(...C.map((c) => c.vmin));
  const hOf = (v) => 3 + (v - lo) / Math.max(1, hi - lo) * 11;
  const pil = C.map((c) => { const m = pillar(c.color); m.position.copy(P[c.i]); return m; });
  const tg = C.map((c) => tag(`<div class="t">T${c.n} <span style="color:${c.color};font-weight:600">${c.win}</span></div>` +
    `<div class="k">${c.cls} · ${c.vmin}<span style="margin-left:4px">KM/H</span></div>`, P[c.i].clone().setY(hOf(c.vmin) + 1.2)));
  const i0 = -0.03 * N, i1 = N * 0.985;
  const kinds = ["SLOW", "MEDIUM", "FAST"].filter((k) => S.classes[k]);
  frame = (f) => {
    const fi = lerp(i0, i1, lapU(f));
    const seen = [];
    C.forEach((c, k) => {
      const g = ease((fi - (c.i - V(330))) / V(170));
      pil[k].userData.setH(g * hOf(c.vmin));
      const near = fi > c.i - V(330) && fi < c.i + V(260);
      tg[k].on = f < F1 ? (near ? ease((fi - (c.i - V(250))) / V(80)) : 0) : 0;
      if (fi >= c.i - V(200)) seen.push(c.n);
    });
    setCam(overview(f), drone(fi, { back: 36, height: 23, lead: 12 }), flightK(f));
    const done = ease((f - F1 - 20) / 30);
    hud.innerHTML = kinds.map((kl) => {
      const cl = S.classes[kl], top = cl.order[0][0], second = cl.order[1][0];
      const chips = cl.corners.map((n) => { const c = C[n - 1], on = seen.includes(n);
        return `<span class="chip ${on ? "" : "off"}" style="${on ? "background:" + c.color : ""}">T${n}</span>`; }).join("");
      const verd = cl.by < 0.005 ? `<span class="verd">${nameOf[top]} and ${nameOf[second]} level</span>`
        : `<span class="verd"><b style="color:${colorOf[top]}">${nameOf[top]}</b> quickest, ${sec(cl.by)}${unit("S")} ahead of ${nameOf[second]}</span>`;
      return `<div class="row"><span class="lab k">${kl}</span><span style="opacity:${1 - done};${done >= 1 ? "display:none" : ""}">${chips}</span>` +
        `<span style="opacity:${done};${done <= 0 ? "display:none" : ""}">${verd}</span></div>`;
    }).join("") + `<div class="k" style="margin-top:16px;opacity:${done}">TIME THROUGH EVERY CORNER OF A CLASS, ADDED UP</div>`;
    hud.style.opacity = f < F0 - 10 ? 0 : 1;
    placeTags();
  };
}

// ================================================================ duel: two drivers, corner by corner
if (MODE === "duel") {
  const C = S.duel.rows, mx = Math.max(0.01, ...C.map((c) => c.gap));
  const lvl = (c) => c.gap < 0.005;
  const hOf = (c) => Math.max(0.3, c.gap / mx * 14);
  const col = (c) => lvl(c) ? MUTED : c.color;
  const top3 = [...C].sort((a, b) => b.gap - a.gap).slice(0, 3).map((c) => c.n);
  const pil = C.map((c) => { const m = pillar(col(c), 3.0); m.position.copy(P[c.i]); return m; });
  const tg = C.map((c) => tag(lvl(c) ? `<div class="k">TURN ${c.n} · LEVEL</div>`
    : `<div class="t"><span style="color:${c.color};font-weight:600">${c.win}</span> ${sec(c.gap)}${unit("S", 15)}</div><div class="k">TURN ${c.n}</div>`,
    P[c.i].clone().setY(hOf(c) + 1.2), top3.includes(c.n) ? "big" : ""));
  const i0 = -0.03 * N, i1 = N * 0.985;
  frame = (f) => {
    const fi = lerp(i0, i1, lapU(f));
    let cur = null;
    C.forEach((c, k) => {
      const g = ease((fi - (c.i - V(330))) / V(170));
      pil[k].userData.setH(g * hOf(c));
      const near = fi > c.i - V(330) && fi < c.i + V(260);
      tg[k].on = f < F1 ? (near ? ease((fi - (c.i - V(250))) / V(80)) : 0) : (top3.includes(c.n) ? ease((f - F1 - 30) / 20) : 0);
      if (fi >= c.i - V(250)) cur = c;
    });
    setCam(overview(f), drone(fi, { back: 36, height: 23, lead: 12 }), flightK(f));
    if (f >= F1 + 20) {
      hud.style.opacity = ease((f - F1 - 20) / 25);
      hud.innerHTML = `<div class="mid">${TX.verdict || ""}</div><div class="sm">${TX.note || ""}</div>` +
        `<div class="k" style="margin-top:14px">FASTEST LAP OF EACH · TIME THROUGH EACH CORNER, ENTRY TO EXIT</div>`;
    } else {
      hud.style.opacity = f < F0 - 10 ? 0 : 1 - ease((f - F1) / 15);
      hud.innerHTML = !cur ? `<div class="sm">${nameOf[S.duel.a]} against ${nameOf[S.duel.b]}. One corner at a time.</div>`
        : lvl(cur) ? `<div class="k">TURN ${cur.n} · ${cur.cls} CORNER</div><div class="big" style="color:${MUTED}">LEVEL</div><div class="sm">Nothing between them here</div>`
        : `<div class="k">TURN ${cur.n} · ${cur.cls} CORNER</div><div class="big" style="color:${cur.color}">${sec(cur.gap)}${unit("S", 40)}</div>` +
          `<div class="sm"><b style="color:${cur.color};font-weight:600">${nameOf[cur.win]}</b> is quicker through here</div>`;
    }
    placeTags();
  };
}

// ================================================================ fastest sectors, the lap nobody drove
if (MODE === "sectors") {
  const B = S.sectors.bounds, SE = S.sectors.rows;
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
  const mids = SE.map((s, k) => at(P, (B[k] + B[k + 1]) / 2).setY(HW + 3));
  const tg = SE.map((s, k) => tag(`<div class="k">SECTOR ${k + 1}</div><div class="t"><span style="color:${s[0].color};font-weight:600">${s[0].code}</span> ${(s[0].ms / 1000).toFixed(3)}${unit("S", 20)}</div>` +
    `<div class="sec">` + s.slice(1, 3).map((r) => `<div class="s" style="color:${MUTED};font-weight:300"><span style="color:${r.color};font-weight:600">${r.code}</span> ${(r.ms / 1000).toFixed(3)} s</div>`).join("") + `</div>`, mids[k], "big"));
  const d = dot(TEXT, 0.8);
  const T = S.ref_t, lapS = S.ref_lap_s;
  const idxAt = (t) => { if (t >= T[N - 1]) return N - 1 + (t - T[N - 1]) / Math.max(1e-6, lapS - T[N - 1]); let lo = 0, hi = N - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T[m] <= t) lo = m; else hi = m; } return lo + (t - T[lo]) / Math.max(1e-6, T[hi] - T[lo]); };
  frame = (f) => {
    const u = lapU(f), fi = f < F0 ? 0 : idxAt(u * lapS);
    d.position.copy(at(P, fi)).setY(1); d.visible = f < F1 + 5;
    let shown = 0;
    SE.forEach((s, k) => {
      const g = ease((fi - B[k + 1] + 4) / 28);                // rises once the dot completes the sector
      walls[k].m.scale.y = Math.max(0.0001, g * HW); walls[k].top.scale.y = Math.max(0.0001, g * HW); walls[k].top.visible = g > 0.01 || u >= 1; walls[k].m.visible = g > 0.01 || u >= 1;
      walls[k].paint.visible = fi > B[k]; walls[k].paint.geometry.setDrawRange(0, Math.max(0, Math.min(walls[k].paint.userData.n, Math.floor(fi - B[k]))) * 6);
      tg[k].on = g;
      if (fi >= B[k + 1] - 4 || (k === 2 && u >= 1)) shown++;
    });
    if (u >= 1) SE.forEach((s, k) => { walls[k].m.scale.y = HW; walls[k].top.scale.y = HW; tg[k].on = 1; });
    for (const t of tg) t.el.querySelector(".sec").style.display = f >= F1 ? "none" : "";   // overview: the winner only, nothing over the walls
    setCam(overview(f, { el: 0.9, fill: 0.74, top: HW }), drone(fi, { back: 44, height: 30, lead: 14 }), flightK(f));
    const parts = SE.map((s, k) => `<span style="color:${k < shown ? s[0].color : "#2A3242"};font-weight:${k < shown ? 400 : 300}">${k < shown ? (s[0].ms / 1000).toFixed(3) : "··.···"}<span class="u" style="font-size:15px;${k < shown ? "" : "opacity:0"}">S</span></span>`).join(`<span style="color:${MUTED}"> + </span>`);
    const fin = ease((f - F1 - 15) / 25);
    hud.style.opacity = f < F0 - 10 ? 0 : 1;
    hud.innerHTML = `<div class="k">THE IDEAL LAP, BEST SECTOR OF ANYONE</div><div class="mid" style="margin-top:6px">${parts}</div>` +
      `<div class="big" style="font-size:84px;opacity:${shown === 3 ? 1 : 0.0}">${fmtLap(S.sectors.ideal_ms)}</div>` +
      `<div class="sm" style="opacity:${fin}">Nobody drove it. ${TX.verdict || ""}</div>`;
    placeTags();
  };
}

// ================================================================ who brakes latest: the big stops
if (MODE === "brakes") {
  const ST = S.stops, rowsN = Math.max(...ST.map((s) => s.rows.length)), LANE = TW / rowsN;
  const lanes = (s) => {
    // one lane per driver: a streak of his colour runs to his brake point, where a board lights up
    const from = Math.max(V(320), Math.max(...s.rows.map((r) => r.di)) * 1.3);
    return s.rows.map((r, j) => {
      const off = -TW / 2 + LANE * (j + 0.5), i0 = s.i - from, i1 = s.i - r.di;
      const trail = ribbon(i0, i1, off - LANE * 0.42, off + LANE * 0.42, r.color, 0.06, 0.95);
      trail.visible = false;
      const b = pillar(r.color, LANE * 0.95, 0.35);
      const p = at(P, i1).addScaledVector(at(NR, i1).normalize(), off); b.position.copy(p);
      const h = at(P, i1 + 3).sub(at(P, i1 - 3)); b.rotation.y = Math.atan2(h.x, h.z);
      return { trail, board: b, i0, i1, r, p, from, latest: j === 0 };
    });
  };
  const run = (L, front) => {
    for (const l of L) {
      const done = Math.min(l.i1, front) - l.i0;
      l.trail.visible = done > 0;
      l.trail.geometry.setDrawRange(0, Math.max(0, Math.min(l.trail.userData.n, Math.floor(done / (l.i1 - l.i0) * l.trail.userData.n))) * 6);
      l.board.userData.setH(ease((front - l.i1) / V(25)) * (l.latest ? 3.4 : 1.8));
    }
  };
  const stopCam = (s, L, o = {}) => {
    const a = s.i - Math.min(L[0].from * 0.55, Math.max(...s.rows.map((r) => r.di)) * 1.05 + V(40));
    const h = at(PH, a + 14).sub(at(PH, a - 14)).setY(0).normalize(), side = new THREE.Vector3(-h.z, 0, h.x);
    const c = at(P, a);
    return { pos: c.clone().addScaledVector(h, -(o.back ?? 22)).addScaledVector(side, 8).setY(13), look: c.clone().addScaledVector(h, 6).setY(0.8) };
  };
  const sets = ST.map(lanes);                                   // rows come sorted, latest first
  const tg = ST.map((s, k) => tag(`<div class="t"><span style="color:${s.rows[0].color};font-weight:600">${s.rows[0].code}</span> ${s.rows[0].m}${unit("M", 22)}</div><div class="k">LATEST INTO TURN ${s.n}</div>`,
    sets[k][0].p.clone().setY(4.6), "big"));
  const endP = ST.map((s) => { const m = pillar(s.rows[0].color, 3.2); m.position.copy(P[s.i]); return m; });
  const endT = ST.map((s) => tag(`<div class="t">T${s.n} <span style="color:${s.rows[0].color};font-weight:600">${s.rows[0].code}</span></div>`, P[s.i].clone().setY(10.4)));
  const cams = ST.map((s, k) => stopCam(s, sets[k]));
  const frontOf = (j, lf) => ST[j].i - sets[j][0].from + ease((lf - 18) / (SEG - 44)) * (sets[j][0].from + V(10));
  frame = (f) => {
    const g = f - F0, k = Math.max(0, Math.min(ST.length - 1, Math.floor(g / SEG))), lf = g - k * SEG;
    const inTour = f >= F0 && f < F1;
    sets.forEach((L, j) => {
      run(L, j < k || f >= F1 ? 1e9 : j > k || f < F0 ? -1e9 : frontOf(j, lf));
      tg[j].on = j === k && inTour ? ease((lf - (SEG - 30)) / 10) * (1 - ease((lf - (SEG - 4)) / 4)) : 0;
      endP[j].userData.setH(f >= F1 ? ease((f - F1 - 10 - j * 6) / 20) * 9 : 0);
      endT[j].on = f >= F1 ? ease((f - F1 - 30 - j * 6) / 20) : 0;
    });
    // camera: glide from the stop before, then creep forward along the braking zone
    const here = stopCam(ST[k], sets[k], { back: 22 - 5 * ease(lf / SEG) });
    const prev = k > 0 ? cams[k - 1] : overview(f);
    const a = { pos: prev.pos.clone().lerp(here.pos, ease(lf / 20)), look: prev.look.clone().lerp(here.look, ease(lf / 20)) };
    if (f < F0) setCam(overview(f)); else if (f < F1) setCam(a); else setCam(cams[ST.length - 1], overview(f, { el: 0.95, top: 12 }), ease((f - F1) / 45));
    const s = ST[k], front = frontOf(k, lf);
    if (f >= F1 + 15) {
      hud.style.opacity = ease((f - F1 - 15) / 25);
      hud.innerHTML = `<div class="mid" style="font-size:38px">${TX.verdict || ""}</div>` +
        `<div class="sm">${ST.map((q) => `T${q.n} <b style="color:${q.rows[0].color};font-weight:600">${q.rows[0].code}</b> ${q.rows[0].m} m`).join(` <span style="color:${MUTED}">·</span> `)}</div>` +
        `<div class="k" style="margin-top:14px">BRAKE POINT, METRES BEFORE THE APEX${ST.some((q) => q.level) ? " · LEVEL = SAME METRE" : ""}</div>`;
    } else if (inTour) {
      hud.style.opacity = 1 - ease((f - F1 + 12) / 12);
      hud.innerHTML = `<div class="k">TURN ${s.n} · ${s.entry} KM/H · BRAKE POINT, METRES BEFORE THE APEX</div><table class="t">` +
        s.rows.map((r, j) => { const on = front >= s.i - r.di && lf > 18;
          return `<tr style="opacity:${on ? 1 : 0.12}"><td class="c" style="color:${r.color}">${r.code}</td><td class="${j === 0 && on ? "best" : ""}">${on ? r.m : "···"}${unit("M", 14)}</td>` +
            `<td style="font-size:17px;letter-spacing:0.2em;color:${CHAMP};font-weight:600;text-align:left;width:110px">${on && r.m === s.rows[0].m ? (s.level ? "LEVEL" : "LATEST") : ""}</td></tr>`; }).join("") + `</table>`;
    } else hud.style.opacity = 0;
    placeTags();
  };
}

window.FRAMES = F;
window.renderFrame = (f) => { frame(f); renderer.render(scene, camera); return true; };
window.ready = true;
