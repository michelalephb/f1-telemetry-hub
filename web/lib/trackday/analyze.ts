// From GPS fixes to a session debrief: laps, ideal lap, corners, brake points, time lost per corner.
// Pure functions, no DOM: runs in the browser now and in a server ingest later.
// Method notes are in the comments next to each step; every number shown to a rider comes from here.

import { haversine, median } from './clean.ts'
import type { Parsed } from './types.ts'

const G = 9.80665

export type Point = { t: number; x: number; y: number; s: number; v: number; lat: number; lon: number }
/** Start and finish line: a centre point, the direction of travel (unit vector) and half its width in metres. */
export type Gate = { lat: number; lon: number; hx: number; hy: number; half: number }
export type Origin = { lat: number; lon: number }

export type LapTrace = { s: number[]; t: number[]; v: number[]; x: number[]; y: number[] }
export type Lap = { n: number; tStart: number; time: number; dist: number; valid: boolean; why?: string; trace: LapTrace }

export type Corner = { n: number; name: string; apex: number; from: number; to: number; x: number; y: number }
export type CornerLap = { time: number; minV: number; apexS: number; brakeDist: number | null; brakeV: number | null; decelG: number | null; entryTime: number; exitTime: number }

export type Debrief = { corner: number; loss: number; text: string; refLap: number }

export type Quality = { score: number; label: 'Good' | 'Fair' | 'Poor'; rateHz: number; reasons: string[] }

export type Session = {
  source: Parsed
  origin: Origin
  points: Point[]
  gate: Gate | null
  laps: Lap[]
  best: number // index into laps, -1 when none
  corners: Corner[]
  /** cornerLaps[lapIndex][cornerIndex] for valid laps, undefined for invalid ones */
  cornerLaps: (CornerLap[] | undefined)[]
  /** Best time through each corner zone and the lap index that set it. */
  bestSeg: { time: number; lap: number }[]
  ideal: number | null
  topSpeed: number
  quality: Quality
  debrief: Debrief[]
  notes: string[]
}

// ---------- geometry ----------

export function project(lat: number, lon: number, o: Origin): { x: number; y: number } {
  const k = Math.PI / 180
  const R = 6371008.8
  return { x: R * (lon - o.lon) * k * Math.cos(o.lat * k), y: R * (lat - o.lat) * k }
}
export function unproject(x: number, y: number, o: Origin): Origin {
  const k = Math.PI / 180
  const R = 6371008.8
  return { lat: o.lat + y / R / k, lon: o.lon + x / (R * k * Math.cos(o.lat * k)) }
}

/** Linear interpolation of ys at x on increasing xs. */
export function interp(x: number, xs: number[], ys: number[]): number {
  const n = xs.length
  if (!n) return NaN
  if (x <= xs[0]) return ys[0]
  if (x >= xs[n - 1]) return ys[n - 1]
  let lo = 0
  let hi = n - 1
  while (hi - lo > 1) {
    const m = (lo + hi) >> 1
    if (xs[m] <= x) lo = m
    else hi = m
  }
  const f = (x - xs[lo]) / (xs[hi] - xs[lo] || 1)
  return ys[lo] + f * (ys[hi] - ys[lo])
}

function smooth(ys: number[], half: number): number[] {
  if (half < 1) return [...ys]
  const out = new Array(ys.length)
  let sum = 0
  let cnt = 0
  let lo = 0
  let hi = -1
  for (let i = 0; i < ys.length; i++) {
    const a = Math.max(0, i - half)
    const b = Math.min(ys.length - 1, i + half)
    while (hi < b) { hi++; sum += ys[hi]; cnt++ }
    while (lo < a) { sum -= ys[lo]; lo++; cnt-- }
    out[i] = sum / cnt
  }
  return out
}

// ---------- points ----------

export function toPoints(p: Parsed, origin?: Origin): { points: Point[]; origin: Origin } {
  const f = p.fixes
  const o = origin ?? { lat: median(f.map((q) => q.lat)), lon: median(f.map((q) => q.lon)) }
  const xy = f.map((q) => project(q.lat, q.lon, o))
  const dt = median(f.slice(1).map((q, i) => q.t - f[i].t))
  const half = Math.max(1, Math.round(0.25 / dt)) // about half a second of smoothing in total
  let v: number[]
  if (p.speedFromFile) v = f.map((q) => q.v ?? NaN)
  else {
    v = f.map((_, i) => {
      const a = Math.max(0, i - 1)
      const b = Math.min(f.length - 1, i + 1)
      const d = Math.hypot(xy[b].x - xy[a].x, xy[b].y - xy[a].y)
      const tt = f[b].t - f[a].t
      return tt > 0 ? d / tt : 0
    })
  }
  for (let i = 0; i < v.length; i++) if (!Number.isFinite(v[i])) v[i] = i ? v[i - 1] : 0
  v = smooth(v, half)
  const points: Point[] = []
  let s = 0
  for (let i = 0; i < f.length; i++) {
    if (i) s += Math.hypot(xy[i].x - xy[i - 1].x, xy[i].y - xy[i - 1].y)
    points.push({ t: f[i].t, x: xy[i].x, y: xy[i].y, s, v: v[i], lat: f[i].lat, lon: f[i].lon })
  }
  return { points, origin: o }
}

function heading(points: Point[], i: number): { hx: number; hy: number } {
  const a = points[Math.max(0, i - 3)]
  const b = points[Math.min(points.length - 1, i + 3)]
  const d = Math.hypot(b.x - a.x, b.y - a.y) || 1
  return { hx: (b.x - a.x) / d, hy: (b.y - a.y) / d }
}

export function gateAt(points: Point[], i: number, half = 20): Gate {
  const { hx, hy } = heading(points, i)
  return { lat: points[i].lat, lon: points[i].lon, hx, hy, half }
}

/** Automatic start line: the fastest point of the session, which sits on a straight on almost every circuit. */
export function autoGate(points: Point[]): Gate | null {
  if (points.length < 50) return null
  const lo = Math.floor(points.length * 0.03)
  const hi = Math.ceil(points.length * 0.97)
  let k = lo
  for (let i = lo; i < hi; i++) if (points[i].v > points[k].v) k = i
  return gateAt(points, k)
}

/** Times where the track crosses the gate in the direction of travel, with interpolated time and distance. */
export function crossings(points: Point[], gate: Gate, origin: Origin): { t: number; s: number; i: number }[] {
  const g = project(gate.lat, gate.lon, origin)
  const out: { t: number; s: number; i: number }[] = []
  for (let i = 0; i + 1 < points.length; i++) {
    const a = points[i]
    const b = points[i + 1]
    const da = (a.x - g.x) * gate.hx + (a.y - g.y) * gate.hy
    const db = (b.x - g.x) * gate.hx + (b.y - g.y) * gate.hy
    if (!(da < 0 && db >= 0)) continue
    const f = -da / (db - da)
    const x = a.x + f * (b.x - a.x)
    const y = a.y + f * (b.y - a.y)
    const lateral = Math.abs((x - g.x) * -gate.hy + (y - g.y) * gate.hx)
    if (lateral > gate.half) continue
    const t = a.t + f * (b.t - a.t)
    if (out.length && t - out[out.length - 1].t < 15) continue // GPS jitter on the line
    out.push({ t, s: a.s + f * (b.s - a.s), i })
  }
  return out
}

function lapTrace(points: Point[], c0: { t: number; s: number; i: number }, c1: { t: number; s: number; i: number }): LapTrace {
  const tr: LapTrace = { s: [], t: [], v: [], x: [], y: [] }
  const push = (t: number, s: number, v: number, x: number, y: number) => { tr.t.push(t - c0.t); tr.s.push(s - c0.s); tr.v.push(v); tr.x.push(x); tr.y.push(y) }
  const at = (c: { t: number; s: number; i: number }) => {
    const a = points[c.i]
    const b = points[c.i + 1]
    const f = (c.t - a.t) / (b.t - a.t || 1)
    return { v: a.v + f * (b.v - a.v), x: a.x + f * (b.x - a.x), y: a.y + f * (b.y - a.y) }
  }
  const p0 = at(c0)
  push(c0.t, c0.s, p0.v, p0.x, p0.y)
  for (let i = c0.i + 1; i <= c1.i; i++) push(points[i].t, points[i].s, points[i].v, points[i].x, points[i].y)
  const p1 = at(c1)
  push(c1.t, c1.s, p1.v, p1.x, p1.y)
  return tr
}

// ---------- corners ----------

/** Corners from the best lap: speed minima with at least 2.5 m/s (or 8%) of drop before and rise after. */
export function findCorners(tr: LapTrace): Corner[] {
  const L = tr.s[tr.s.length - 1]
  if (!(L > 200)) return []
  const step = 2
  const n = Math.floor(L / step)
  const s = Array.from({ length: n }, (_, i) => i * step)
  const v = smooth(s.map((x) => interp(x, tr.s, tr.v)), 7)
  const vmax = Math.max(...v)
  const need = Math.max(2.5, 0.08 * vmax)
  const W = 20 // 40 m either side for a local minimum
  const mins: number[] = []
  for (let i = 0; i < n; i++) {
    let isMin = true
    for (let k = Math.max(0, i - W); k <= Math.min(n - 1, i + W); k++) if (v[k] < v[i] || (v[k] === v[i] && k < i)) { isMin = false; break }
    if (!isMin) continue
    const back = v.slice(Math.max(0, i - 200), i + 1)
    const fwd = v.slice(i, Math.min(n, i + 200))
    // On a closed lap the zone before the line belongs to the end of the lap: wrap around.
    const backMax = Math.max(...back, i < 200 ? Math.max(...v.slice(n - (200 - i))) : 0)
    const fwdMax = Math.max(...fwd, i > n - 200 ? Math.max(...v.slice(0, 200 - (n - i))) : 0)
    if (backMax - v[i] >= need && fwdMax - v[i] >= need) mins.push(i)
  }
  const merged: number[] = []
  for (const i of mins) {
    const last = merged[merged.length - 1]
    if (last !== undefined && (i - last) * step < 60) { if (v[i] < v[last]) merged[merged.length - 1] = i } else merged.push(i)
  }
  const apex = merged.map((i) => (i * step) / L)
  return apex.map((a, k) => {
    const from = k === 0 ? 0 : (apex[k - 1] + a) / 2
    const to = k === apex.length - 1 ? 1 : (a + apex[k + 1]) / 2
    const sA = a * L
    return { n: k + 1, name: `C${k + 1}`, apex: a, from, to, x: interp(sA, tr.s, tr.x), y: interp(sA, tr.s, tr.y) }
  })
}

/** Time through a corner zone, apex speed, and the brake point read from the speed trace. */
export function cornerOnLap(tr: LapTrace, c: Corner): CornerLap {
  const L = tr.s[tr.s.length - 1]
  const sF = c.from * L
  const sT = c.to * L
  const time = interp(sT, tr.s, tr.t) - interp(sF, tr.s, tr.t)
  // Apex: the slowest sample within 6% of the lap around the reference apex.
  const win = 0.06 * L
  let ia = -1
  for (let i = 0; i < tr.s.length; i++) {
    if (Math.abs(tr.s[i] - c.apex * L) > win || tr.s[i] < sF || tr.s[i] > sT) continue
    if (ia < 0 || tr.v[i] < tr.v[ia]) ia = i
  }
  if (ia < 0) return { time, minV: NaN, apexS: NaN, brakeDist: null, brakeV: null, decelG: null, entryTime: NaN, exitTime: NaN }
  // Brake point: walk back from the apex while the bike is still decelerating (more than 0.08 g),
  // tolerating up to 0.3 s of noise. Where that stops is where the rider started braking.
  const acc = (i: number) => (tr.v[i + 1] - tr.v[i]) / ((tr.t[i + 1] - tr.t[i]) || 1)
  let ib = ia
  let calm = 0
  for (let i = ia - 1; i >= 0 && tr.s[i] >= sF; i--) {
    if (acc(i) < -0.08 * G) { ib = i; calm = 0 } else { calm += tr.t[i + 1] - tr.t[i]; if (calm > 0.3) break }
  }
  const drop = tr.v[ib] - tr.v[ia]
  const dt = tr.t[ia] - tr.t[ib]
  const decel = dt > 0 ? drop / dt / G : 0
  const braked = drop >= 3 && decel >= 0.15
  return {
    time,
    minV: tr.v[ia],
    apexS: tr.s[ia],
    brakeDist: braked ? tr.s[ia] - tr.s[ib] : null,
    brakeV: braked ? tr.v[ib] : null,
    decelG: braked ? decel : null,
    entryTime: tr.t[ia] - interp(sF, tr.s, tr.t),
    exitTime: interp(sT, tr.s, tr.t) - tr.t[ia],
  }
}

// ---------- quality ----------

export function quality(p: Parsed, points: Point[], laps: Lap[]): Quality {
  const dts = points.slice(1).map((q, i) => q.t - points[i].t)
  const dt = median(dts)
  const rate = 1 / dt
  const reasons: string[] = []
  let score = rate >= 10 ? 100 : 35 + (65 * Math.max(0, rate - 1)) / 9
  if (rate < 10) reasons.push(`${rate.toFixed(rate < 2 ? 1 : 0)} Hz logging; 10 Hz or more is best for corners.`)
  const gaps = dts.filter((d) => d > 3 * dt).length
  if (gaps) { score -= Math.min(30, gaps * 2); reasons.push(`${gaps} gaps in the recording.`) }
  if (!p.speedFromFile) { score -= 10; reasons.push('Speed derived from positions (the file has no logged speed).') }
  const valid = laps.filter((l) => l.valid)
  if (valid.length >= 3) {
    const d = valid.map((l) => l.dist)
    const spread = (Math.max(...d) - Math.min(...d)) / median(d)
    if (spread > 0.04) { score -= 15; reasons.push(`Lap lengths vary by ${(spread * 100).toFixed(0)}%: a noisy GPS track.`) }
  }
  score = Math.max(0, Math.min(100, Math.round(score)))
  if (!reasons.length) reasons.push('Clean, high rate GPS.')
  return { score, label: score >= 80 ? 'Good' : score >= 55 ? 'Fair' : 'Poor', rateHz: rate, reasons }
}

// ---------- session ----------

export type BuildOptions = { origin?: Origin; gate?: Gate | null; corners?: Corner[] }

export function buildSession(src: Parsed, opts: BuildOptions = {}): Session {
  const notes = [...src.notes]
  const { points, origin } = toPoints(src, opts.origin)
  const gate = opts.gate === undefined ? autoGate(points) : opts.gate
  const cross = gate ? crossings(points, gate, origin) : []
  const laps: Lap[] = []
  for (let k = 0; k + 1 < cross.length; k++) {
    const tr = lapTrace(points, cross[k], cross[k + 1])
    laps.push({ n: k + 1, tStart: cross[k].t, time: cross[k + 1].t - cross[k].t, dist: cross[k + 1].s - cross[k].s, valid: true, trace: tr })
  }
  // Validity: a real flying lap has a normal length and is not a cool down, pit or red flag lap.
  if (laps.length) {
    const md = median(laps.map((l) => l.dist))
    for (const l of laps) {
      if (l.time < 20 || l.dist < 300) { l.valid = false; l.why = 'too short' }
      else if (Math.abs(l.dist - md) / md > 0.15) { l.valid = false; l.why = 'not a full lap (pit lane or a cut)' }
    }
    // Out laps, in laps, traffic and cool down laps: more than 15% slower than the fastest full lap.
    const fastest = Math.min(...laps.filter((l) => l.valid).map((l) => l.time))
    for (const l of laps) if (l.valid && l.time > fastest * 1.15) { l.valid = false; l.why = 'slow lap (out, in, traffic or cool down)' }
  }
  if (!laps.length) notes.push('No complete laps found. The file needs at least two passes over the start line; you can move the line on the map.')

  let best = -1
  laps.forEach((l, i) => { if (l.valid && (best < 0 || l.time < laps[best].time)) best = i })
  const corners = best >= 0 ? (opts.corners ?? findCorners(laps[best].trace)) : []
  const cornerLaps = laps.map((l) => (l.valid ? corners.map((c) => cornerOnLap(l.trace, c)) : undefined))
  const bestSeg = corners.map((_, ci) => {
    let b = { time: Infinity, lap: -1 }
    cornerLaps.forEach((cl, li) => { if (cl && cl[ci].time < b.time) b = { time: cl[ci].time, lap: li } })
    return b
  })
  const ideal = corners.length && best >= 0 ? bestSeg.reduce((a, b) => a + b.time, 0) : null

  const topSpeed = Math.max(...points.map((p) => p.v))
  const q = quality(src, points, laps)
  const debrief = best >= 0 ? makeDebrief(laps, best, corners, cornerLaps, bestSeg) : []
  return { source: src, origin, points, gate, laps, best, corners, cornerLaps, bestSeg, ideal, topSpeed, quality: q, debrief, notes }
}

/** Three changes for next session: the corners where the best lap is furthest from the rider's own best. */
export function makeDebrief(laps: Lap[], best: number, corners: Corner[], cornerLaps: (CornerLap[] | undefined)[], bestSeg: { time: number; lap: number }[]): Debrief[] {
  const bl = cornerLaps[best]
  if (!bl) return []
  const rows = corners.map((c, ci) => ({ ci, loss: bl[ci].time - bestSeg[ci].time })).filter((r) => r.loss >= 0.03).sort((a, b) => b.loss - a.loss).slice(0, 3)
  return rows.map(({ ci, loss }) => {
    const refLap = bestSeg[ci].lap
    const ref = cornerLaps[refLap]![ci]
    const me = bl[ci]
    const parts: string[] = []
    if (me.brakeDist !== null && ref.brakeDist !== null && me.brakeDist - ref.brakeDist >= 4) {
      parts.push(`Brake about ${Math.round(me.brakeDist - ref.brakeDist)} m later, as you did on lap ${laps[refLap].n}.`)
    }
    if (Number.isFinite(ref.minV) && ref.minV - me.minV >= 0.9) parts.push(`Carry ${fmtSpeedDelta(ref.minV - me.minV)} more to the apex.`)
    const entry = me.entryTime - ref.entryTime
    const exit = me.exitTime - ref.exitTime
    if (exit >= 0.05 && exit >= entry) parts.push(`Drive out sooner: lap ${laps[refLap].n} was ${exit.toFixed(2)} s quicker from the apex to the next corner.`)
    else if (!parts.length && entry >= 0.05) parts.push(`Faster in: lap ${laps[refLap].n} reached the apex ${entry.toFixed(2)} s sooner. Compare your brake marker and turn in on the speed trace.`)
    if (!parts.length) parts.push(`Lap ${laps[refLap].n} was quicker here; compare the two speed traces.`)
    return { corner: ci, loss, text: parts.join(' '), refLap }
  })
}

// ---------- compare ----------

/** Two laps on a common grid of lap fraction: speeds and the running time difference (b minus a, seconds). */
export function compareLaps(a: LapTrace, b: LapTrace, steps = 500): { f: number[]; va: number[]; vb: number[]; delta: number[] } {
  const La = a.s[a.s.length - 1]
  const Lb = b.s[b.s.length - 1]
  const f: number[] = []
  const va: number[] = []
  const vb: number[] = []
  const delta: number[] = []
  for (let i = 0; i <= steps; i++) {
    const x = i / steps
    f.push(x)
    va.push(interp(x * La, a.s, a.v))
    vb.push(interp(x * Lb, b.s, b.v))
    delta.push(interp(x * Lb, b.s, b.t) - interp(x * La, a.s, a.t))
  }
  return { f, va, vb, delta }
}

// ---------- formatting ----------

export type SpeedUnit = 'mph' | 'kmh'
export const toUnit = (ms: number, u: SpeedUnit) => (u === 'mph' ? ms / 0.44704 : ms * 3.6)
export function fmtSpeed(ms: number, u: SpeedUnit) { return `${Math.round(toUnit(ms, u))} ${u === 'mph' ? 'mph' : 'km/h'}` }
function fmtSpeedDelta(ms: number) { return `${Math.round(ms / 0.44704)} mph (${Math.round(ms * 3.6)} km/h)` }
export function fmtLap(sec: number | null | undefined): string {
  if (sec === null || sec === undefined || !Number.isFinite(sec)) return 'n/a'
  const m = Math.floor(sec / 60)
  const s = sec - m * 60
  return m ? `${m}:${s.toFixed(3).padStart(6, '0')}` : s.toFixed(3)
}
export const lapDistance = (s: Session) => (s.best >= 0 ? s.laps[s.best].dist : NaN)
export { haversine }
