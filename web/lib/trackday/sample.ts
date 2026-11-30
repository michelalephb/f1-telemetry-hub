// A made up circuit and a made up rider, for the "Try sample data" button and for tests. Speeds come from a
// simple vehicle model (lean limited corner speed, power limited acceleration, brake limited deceleration),
// with lap to lap variation in brake points and corner speeds so the debrief has something to find.
// Nothing here is real data; the UI labels it as a sample.

import type { Fix, Parsed } from './types.ts'
import { finalize } from './clean.ts'
import { unproject } from './analyze.ts'

// Control points of a fictional 3.3 km circuit, metres. Closed loop, driven counterclockwise.
const CTRL: [number, number][] = [
  [0, 0], [420, 0], [620, 10], [700, 80], [690, 190], [560, 300], [470, 330], [460, 420], [560, 520], [700, 560],
  [760, 680], [690, 780], [520, 800], [300, 790], [200, 720], [230, 600], [330, 520], [310, 430], [180, 380],
  [60, 400], [-60, 330], [-110, 200], [-80, 70],
]

function catmull(points: [number, number][], per = 40): { x: number; y: number }[] {
  const out: { x: number; y: number }[] = []
  const n = points.length
  for (let i = 0; i < n; i++) {
    const p0 = points[(i - 1 + n) % n]
    const p1 = points[i]
    const p2 = points[(i + 1) % n]
    const p3 = points[(i + 2) % n]
    for (let k = 0; k < per; k++) {
      const t = k / per
      const t2 = t * t
      const t3 = t2 * t
      const f = (a: number, b: number, c: number, d: number) => 0.5 * (2 * b + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t2 + (-a + 3 * b - 3 * c + d) * t3)
      out.push({ x: f(p0[0], p1[0], p2[0], p3[0]), y: f(p0[1], p1[1], p2[1], p3[1]) })
    }
  }
  return out
}

/** Small deterministic random generator so tests and the sample are repeatable. */
function rng(seed: number) {
  let s = seed >>> 0
  return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296 }
}

export type SampleOptions = { laps?: number; hz?: number; seed?: number; noise?: number; skill?: number; origin?: { lat: number; lon: number } }

export function sampleFixes(o: SampleOptions = {}): Fix[] {
  const laps = o.laps ?? 8
  const hz = o.hz ?? 25
  const rand = rng(o.seed ?? 7)
  const noise = o.noise ?? 0.35
  const skill = o.skill ?? 1
  const origin = o.origin ?? { lat: 36.0, lon: -120.0 }
  // Centreline resampled every 2 m.
  const raw = catmull(CTRL)
  const pts: { x: number; y: number }[] = [raw[0]]
  for (let i = 1; i <= raw.length; i++) {
    const a = pts[pts.length - 1]
    const b = raw[i % raw.length]
    const d = Math.hypot(b.x - a.x, b.y - a.y)
    const k = Math.floor(d / 2)
    for (let j = 1; j <= k; j++) pts.push({ x: a.x + ((b.x - a.x) * j * 2) / d, y: a.y + ((b.y - a.y) * j * 2) / d })
  }
  const n = pts.length
  const ds = 2
  // Curvature from three points.
  const curv = pts.map((p, i) => {
    const a = pts[(i - 4 + n) % n]
    const c = pts[(i + 4) % n]
    const ab = Math.hypot(p.x - a.x, p.y - a.y)
    const bc = Math.hypot(c.x - p.x, c.y - p.y)
    const ac = Math.hypot(c.x - a.x, c.y - a.y)
    const area = Math.abs((p.x - a.x) * (c.y - a.y) - (p.y - a.y) * (c.x - a.x)) / 2
    return ab * bc * ac > 0 ? (4 * area) / (ab * bc * ac) : 0
  })
  const ks = curv.map((_, i) => { let s = 0; for (let k = -6; k <= 6; k++) s += curv[(i + k + n) % n]; return s / 13 })

  const fixes: Fix[] = []
  let t = 0
  let nextEmit = 0
  const total = laps + 2 // out lap, hot laps, in lap
  for (let lap = 0; lap < total; lap++) {
    const pace = lap === 0 ? 0.62 : lap === total - 1 ? 0.7 : 1
    // Every 250 m of the lap gets its own grip and braking on each lap, so different laps are best in
    // different corners, as with a real rider.
    const zones = Math.ceil(n / 125)
    const gz = Array.from({ length: zones }, () => (1.0 + 0.1 * rand()) * 9.81 * skill)
    const bz = Array.from({ length: zones }, () => (0.72 + 0.26 * rand()) * skill)
    const vcorner = ks.map((k, i) => Math.min(72, Math.sqrt(gz[Math.floor(i / 125)] / Math.max(k, 1e-4))) * pace)
    // Forward pass (power limited), backward pass (brake limited).
    const v = [...vcorner]
    for (let pass = 0; pass < 2; pass++) {
      for (let i = 1; i < n * 2; i++) {
        const a = (i - 1) % n
        const b = i % n
        const acc = Math.min(7, 900 / Math.max(v[a], 5))
        v[b] = Math.min(v[b], Math.sqrt(v[a] * v[a] + 2 * acc * ds))
      }
      for (let i = n * 2; i > 0; i--) {
        const a = i % n
        const b = (i - 1) % n
        const dec = 9.0 * bz[Math.floor(b / 125)]
        v[b] = Math.min(v[b], Math.sqrt(v[a] * v[a] + 2 * dec * ds))
      }
    }
    // Integrate time along the lap and emit fixes at the logger rate.
    const start = lap === 0 ? Math.floor(n * 0.55) : 0
    const end = lap === total - 1 ? Math.floor(n * 0.6) : n
    for (let i = start; i < end; i++) {
      const j = (i + 1) % n
      const vm = (v[i] + v[j]) / 2
      const dt = ds / Math.max(vm, 1)
      while (nextEmit <= t + dt) {
        const f = (nextEmit - t) / dt
        const x = pts[i].x + f * (pts[j].x - pts[i].x) + (rand() - 0.5) * 2 * noise
        const y = pts[i].y + f * (pts[j].y - pts[i].y) + (rand() - 0.5) * 2 * noise
        const ll = unproject(x, y, origin)
        fixes.push({ t: 1767225600 + nextEmit, lat: ll.lat, lon: ll.lon, alt: 80 + 6 * Math.sin((i / n) * Math.PI * 2), v: v[i] + f * (v[j] - v[i]) + (rand() - 0.5) * 0.3 })
        nextEmit += 1 / hz
      }
      t += dt
    }
  }
  return fixes
}

export function sampleSession(o: SampleOptions = {}): Parsed {
  const p = finalize(sampleFixes(o), 'Sample data', { speedUnit: 1, device: 'Sample rider (synthetic)' })
  p.notes.unshift('This is generated sample data on a made up circuit, so you can try every view without a file.')
  return p
}
