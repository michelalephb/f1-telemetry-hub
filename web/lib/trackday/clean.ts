// Shared cleaning for every parser: units, outliers, time base. No imports from the parsers, so the format
// modules can depend on it without cycles.

import { ParseError, type Fix, type Parsed } from './types.ts'

const R = 6371008.8 // mean Earth radius, m

export function haversine(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const toRad = Math.PI / 180
  const dLat = (b.lat - a.lat) * toRad
  const dLon = (b.lon - a.lon) * toRad
  const s = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * toRad) * Math.cos(b.lat * toRad) * Math.sin(dLon / 2) ** 2
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(s)))
}

export const median = (xs: number[]) => {
  if (!xs.length) return NaN
  const s = [...xs].sort((a, b) => a - b)
  const m = s.length >> 1
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2
}

/** Speed units we recognise, as the factor that turns the file value into m/s. */
export const UNIT: Record<string, number> = { 'm/s': 1, kmh: 1 / 3.6, mph: 0.44704, knots: 0.514444 }

export function unitFromText(s: string | undefined): number | undefined {
  if (!s) return undefined
  const u = s.toLowerCase().replace(/\s+/g, '')
  if (/km\/?h|kph|kmh/.test(u)) return UNIT.kmh
  if (/mph|mi\/h/.test(u)) return UNIT.mph
  if (/knot|kn\b|kts/.test(u)) return UNIT.knots
  if (/m\/s|mps|ms-1|m\.s/.test(u)) return UNIT['m/s']
  return undefined
}

/**
 * Common last step. Sorts, removes duplicates and impossible jumps, rebases time to the first fix, and converts the
 * logged speed to m/s. When the unit is unknown we pick the one (m/s, km/h, mph, knots) that best matches the speed
 * computed from the positions, so a mislabelled column cannot put a 150 mph bike at 150 m/s.
 */
export function finalize(raw: Fix[], format: string, opts: { speedUnit?: number; device?: string; startTime?: Date; notes?: string[] } = {}): Parsed {
  const notes = [...(opts.notes ?? [])]
  let fixes = raw.filter((f) => Number.isFinite(f.t) && Number.isFinite(f.lat) && Number.isFinite(f.lon)
    && Math.abs(f.lat) <= 90 && Math.abs(f.lon) <= 180 && !(f.lat === 0 && f.lon === 0))
  if (fixes.length < 20) throw new ParseError(`${format}: only ${fixes.length} usable GPS fixes found. A session needs at least a few laps of data.`)
  fixes.sort((a, b) => a.t - b.t)
  // Duplicate timestamps (loggers that repeat the last fix) and time going backwards.
  const dedup: Fix[] = [fixes[0]]
  for (const f of fixes.slice(1)) if (f.t > dedup[dedup.length - 1].t + 1e-6) dedup.push(f)
  fixes = dedup

  // Drop teleports: more than 120 m/s (432 km/h) between consecutive fixes.
  const kept: Fix[] = [fixes[0]]
  let dropped = 0
  for (const f of fixes.slice(1)) {
    const p = kept[kept.length - 1]
    const v = haversine(p, f) / (f.t - p.t)
    if (v > 120) { dropped++; continue }
    kept.push(f)
  }
  if (dropped) notes.push(`${dropped} GPS jumps removed (impossible speed between two fixes).`)
  fixes = kept

  const t0 = fixes[0].t
  let startTime = opts.startTime
  if (!startTime && t0 > 946684800 && t0 < 4102444800) startTime = new Date(t0 * 1000) // absolute epoch seconds
  for (const f of fixes) f.t -= t0

  // Speed unit.
  const hasV = fixes.filter((f) => Number.isFinite(f.v)).length > fixes.length * 0.8
  let speedFromFile = false
  if (hasV) {
    let factor = opts.speedUnit
    if (factor === undefined) {
      const gps: number[] = []
      const raw: number[] = []
      for (let i = 1; i < fixes.length; i++) {
        const dt = fixes[i].t - fixes[i - 1].t
        if (dt <= 0 || dt > 2) continue
        const v = haversine(fixes[i - 1], fixes[i]) / dt
        const r = fixes[i].v as number
        if (v > 5 && r > 0) { gps.push(v); raw.push(r) }
      }
      let best = 1
      let err = Infinity
      for (const [name, k] of Object.entries(UNIT)) {
        const e = median(raw.map((r, i) => Math.abs(Math.log((r * k) / gps[i]))))
        if (e < err) { err = e; best = k; void name }
      }
      factor = best
      if (gps.length > 20) notes.push(`Speed unit detected as ${Object.entries(UNIT).find(([, k]) => k === best)?.[0]}.`)
    }
    for (const f of fixes) if (Number.isFinite(f.v)) f.v = (f.v as number) * factor
    speedFromFile = true
  } else {
    for (const f of fixes) delete f.v
  }

  const dts = fixes.slice(1).map((f, i) => f.t - fixes[i].t)
  const rate = 1 / median(dts)
  if (rate < 4) notes.push(`About ${rate.toFixed(1)} fixes per second. Corner detail is limited below 5 Hz; a 10 Hz or faster logger gives a much better debrief.`)
  return { fixes, format, device: opts.device, startTime, speedFromFile, notes }
}

