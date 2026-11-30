// Channels derived from GPS for the lap comparison view: longitudinal g (braking and drive) and
// lateral g with the lean angle it implies. GPS has no throttle, brake or gear, so these stand in.
//
// Longitudinal g: dv/dt on a uniform 20 Hz time grid, speed smoothed over about 0.5 s first.
// Lateral g: v² times path curvature, the path smoothed over about 20 m first.
// Lean angle: atan(lateral g), the ideal lean of a zero width tyre with the rider in line with the
// bike. Real lean differs with tyre profile and body position, so the UI calls it an estimate.
// Below 5 Hz logging these are too noisy to show; channelsUsable() says so.

import { interp, type LapTrace } from './analyze.ts'

const G = 9.80665

export type Channels = {
  L: number
  s: number[] // distance from the line, metres, uniform grid
  t: number[]
  v: number[]
  x: number[]
  y: number[]
  ax: number[] // longitudinal, g; negative is braking
  ay: number[] // lateral, g; positive is a left hand turn
  lean: number[] // degrees, signed like ay
}

/** Centred moving average, window of 2k+1 samples, edges use what is available. Applied `passes` times. */
export function boxSmooth(a: number[], k: number, passes = 2): number[] {
  let cur = a
  for (let p = 0; p < passes; p++) {
    const n = cur.length
    const pre = new Float64Array(n + 1)
    for (let i = 0; i < n; i++) pre[i + 1] = pre[i] + cur[i]
    const out = new Array<number>(n)
    for (let i = 0; i < n; i++) {
      const lo = Math.max(0, i - k)
      const hi = Math.min(n - 1, i + k)
      out[i] = (pre[hi + 1] - pre[lo]) / (hi - lo + 1)
    }
    cur = out
  }
  return cur
}

export function channelsUsable(rateHz: number) { return rateHz >= 5 }

export function lapChannels(tr: LapTrace, ds = 2): Channels {
  const L = tr.s[tr.s.length - 1]
  const n = Math.max(2, Math.floor(L / ds) + 1)
  const s = Array.from({ length: n }, (_, i) => Math.min(L, i * ds))
  const t = s.map((d) => interp(d, tr.s, tr.t))
  const v = s.map((d) => interp(d, tr.s, tr.v))
  const x = s.map((d) => interp(d, tr.s, tr.x))
  const y = s.map((d) => interp(d, tr.s, tr.y))

  // Longitudinal: uniform time grid.
  const dt = 0.05
  const T = tr.t[tr.t.length - 1]
  const m = Math.max(3, Math.floor(T / dt) + 1)
  const tt = Array.from({ length: m }, (_, i) => Math.min(T, i * dt))
  const vv = boxSmooth(tt.map((q) => interp(q, tr.t, tr.v)), 5) // ±0.25 s, two passes
  const acc = vv.map((_, i) => {
    const a = Math.max(0, i - 2)
    const b = Math.min(m - 1, i + 2)
    return (vv[b] - vv[a]) / ((tt[b] - tt[a]) || dt)
  })
  const accS = boxSmooth(acc, 3, 1)
  const ax = t.map((q) => interp(q, tt, accS) / G)

  // Lateral: smooth the path, heading, curvature.
  const k = Math.max(1, Math.round(10 / ds)) // ±10 m
  const xs = boxSmooth(x, k)
  const ys = boxSmooth(y, k)
  const h = Math.max(1, Math.round(4 / ds))
  const head: number[] = []
  for (let i = 0; i < n; i++) {
    const a = Math.max(0, i - h)
    const b = Math.min(n - 1, i + h)
    head.push(Math.atan2(ys[b] - ys[a], xs[b] - xs[a]))
  }
  for (let i = 1; i < n; i++) { // unwrap
    let d = head[i] - head[i - 1]
    while (d > Math.PI) d -= 2 * Math.PI
    while (d < -Math.PI) d += 2 * Math.PI
    head[i] = head[i - 1] + d
  }
  const kap: number[] = []
  for (let i = 0; i < n; i++) {
    const a = Math.max(0, i - h)
    const b = Math.min(n - 1, i + h)
    kap.push((head[b] - head[a]) / ((s[b] - s[a]) || ds))
  }
  const kapS = boxSmooth(kap, k, 1)
  const ay = kapS.map((c, i) => (v[i] * v[i] * c) / G)
  const lean = ay.map((g) => (Math.sign(g) * Math.atan(Math.abs(g)) * 180) / Math.PI)
  return { L, s, t, v, x, y, ax, ay, lean }
}

/** Value of channel `ys` at fraction f of the lap (0 at the line, 1 at the next crossing). */
export function atFraction(c: Channels, ys: number[], f: number) { return interp(f * c.L, c.s, ys) }
