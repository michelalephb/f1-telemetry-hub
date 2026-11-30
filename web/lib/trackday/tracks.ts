// Track database and automatic detection.
//
// Step 1, venue: the median GPS position of the session against each venue's reference point.
// Step 2, layout: the best lap's length (and its direction, when the layout name states one)
//   against each stored layout at that venue. If more than one layout fits, the result is
//   flagged as ambiguous and the rider picks; we never silently guess.
// Step 3, official data: when a layout has a stored start line and turn reference points,
//   the session is re-timed on that line and corners take the official turn names.
//
// Data policy: every number below carries a source. Fields we could not source are left empty
// (null or absent), never estimated. Start lines and turn points are captured from real rider
// files with trackDefinition() and checked against the circuit map before they are entered.
// This module has no DOM dependency so a server function can reuse it.

import { project, unproject, type Corner, type Gate, type LapTrace, type Origin, type Session } from './analyze.ts'
import { haversine, median } from './clean.ts'

export type Ref = { label: string; url: string }
export type Direction = 'cw' | 'ccw'
export type TurnRef = { name: string; lat: number; lon: number }
export type StartLine = { lat: number; lon: number; bearing: number; halfWidth?: number } // bearing: degrees from north, direction of travel

export type Layout = {
  id: string
  name: string
  /** Official length in metres; null when sources disagree or none was found. */
  lengthM: number | null
  /** Plausible range when sources disagree. Used for matching, always reported as ambiguous. */
  lengthRangeM?: [number, number]
  /** Only set when the official layout name states it (for example 13CW). */
  direction?: Direction
  start?: StartLine
  turns?: TurnRef[]
  note?: string
  refs: Ref[]
}

export type Venue = { id: string; name: string; short: string; lat: number; lon: number; radiusM: number; layouts: Layout[]; note?: string; refs: Ref[] }

const MI = 1609.344
const W = (title: string) => ({ label: `Wikipedia, ${title}`, url: `https://en.wikipedia.org/wiki/${title.replace(/ /g, '_')}` })

export const VENUES: Venue[] = [
  {
    id: 'buttonwillow', short: 'Buttonwillow', name: 'Buttonwillow Raceway Park', lat: 35.491306, lon: -119.544944, radiusM: 3000,
    note: 'More than 40 configurations, so layout matching by length is rarely conclusive here; the rider confirms the layout.',
    refs: [W('Buttonwillow Raceway Park')],
    layouts: [
      {
        id: '13cw', name: 'Classic, 13CW', lengthM: null, lengthRangeM: [Math.round(2.68 * MI), Math.round(3.0 * MI)], direction: 'cw',
        note: 'Length conflict: Wikipedia lists 3.000 mi, SCCA lists 2.68 mi. Not resolved.',
        refs: [W('Buttonwillow Raceway Park'), { label: 'SCCA, Buttonwillow Raceway Park', url: 'https://www.scca.com/locations/1985538-buttonwillow-raceway-park' }],
      },
      { id: '14cw', name: 'Classic, 14CW', lengthM: Math.round(2.64 * MI), direction: 'cw', refs: [W('Buttonwillow Raceway Park')] },
      { id: '13ccw', name: 'Classic, 13CCW', lengthM: null, direction: 'ccw', note: 'Length not verified from an official source.', refs: [] },
      { id: 'circuit', name: 'The Circuit', lengthM: null, note: 'Newer standalone course; length not verified from an official source.', refs: [W('Buttonwillow Raceway Park')] },
    ],
  },
  {
    id: 'laguna-seca', short: 'Laguna Seca', name: 'WeatherTech Raceway Laguna Seca', lat: 36.58417, lon: -121.75361, radiusM: 3000,
    refs: [W('Laguna Seca'), { label: 'WeatherTech Raceway, track information', url: 'https://weathertechraceway.com/pages/track-information' }],
    layouts: [{ id: 'gp', name: 'Grand Prix Circuit', lengthM: 3602, refs: [W('Laguna Seca')] }],
  },
  {
    id: 'thunderhill', short: 'Thunderhill', name: 'Thunderhill Raceway Park', lat: 39.540333, lon: -122.330694, radiusM: 3000,
    note: 'East also runs with a bypass; that variant is not entered yet and may match East.',
    refs: [W('Thunderhill Raceway Park')],
    layouts: [
      { id: 'east', name: 'East', lengthM: 4612, refs: [W('Thunderhill Raceway Park')] },
      { id: 'west', name: 'West', lengthM: 3219, refs: [W('Thunderhill Raceway Park')] },
      { id: 'thunderschleife', name: 'Thunderschleife (East and West combined)', lengthM: 7403, refs: [W('Thunderhill Raceway Park')] },
    ],
  },
  {
    id: 'sonoma', short: 'Sonoma', name: 'Sonoma Raceway', lat: 38.16083, lon: -122.455, radiusM: 3000,
    refs: [W('Sonoma Raceway')],
    layouts: [
      { id: 'long', name: 'Long Circuit', lengthM: 4056, refs: [W('Sonoma Raceway')] },
      { id: 'wtcc', name: 'WTCC Circuit', lengthM: 4032, refs: [W('Sonoma Raceway')] },
      { id: 'indycar', name: 'IndyCar Circuit', lengthM: 3838, refs: [W('Sonoma Raceway')] },
      { id: 'moto-alt', name: 'Alternative Motorcycle Circuit', lengthM: 3701, refs: [W('Sonoma Raceway')] },
      { id: 'club', name: 'Club Circuit', lengthM: 3203, refs: [W('Sonoma Raceway')] },
    ],
  },
  {
    id: 'chuckwalla', short: 'Chuckwalla', name: 'Chuckwalla Valley Raceway', lat: 33.75361, lon: -115.31972, radiusM: 3000,
    refs: [W('Chuckwalla Valley Raceway')],
    layouts: [
      { id: 'cw', name: 'Clockwise', lengthM: 4310, direction: 'cw', refs: [W('Chuckwalla Valley Raceway')] },
      { id: 'ccw', name: 'Counterclockwise', lengthM: 4310, direction: 'ccw', refs: [W('Chuckwalla Valley Raceway')] },
    ],
  },
  {
    id: 'willow-springs', short: 'Willow Springs', name: 'Willow Springs International Motorsports Park', lat: 34.875, lon: -118.26444, radiusM: 3000,
    refs: [W('Willow Springs Raceway')],
    layouts: [
      { id: 'big-willow', name: 'Big Willow', lengthM: 4023, refs: [W('Willow Springs Raceway')] },
      { id: 'streets-extended', name: 'Streets of Willow, Extended', lengthM: 2897, refs: [W('Willow Springs Raceway')] },
      { id: 'streets-long', name: 'Streets of Willow, Long', lengthM: 2414, refs: [W('Willow Springs Raceway')] },
      { id: 'streets-1300', name: 'Streets of Willow, 1.3 mile', lengthM: 2092, note: 'Wikipedia labels two layouts "Long Course"; this is the 1.300 mi one.', refs: [W('Willow Springs Raceway')] },
      { id: 'horse-thief', name: 'Horse Thief Mile', lengthM: 1609, refs: [W('Willow Springs Raceway')] },
    ],
  },
]

// ---------- detection ----------

export type LayoutFit = { layout: Layout; err: number } // relative length error, 0.02 = 2%
export type Detection = {
  venue: Venue | null
  venueDistM: number | null
  layout: Layout | null
  fits: LayoutFit[]
  ambiguous: boolean
  direction: Direction | null
  lapM: number | null
  confidence: 'high' | 'medium' | 'low' | 'none'
  reason: string
}

/** Length tolerance. GPS lap length differs from the published centre line length by the racing line and by sampling. */
export const LAYOUT_TOL = 0.06

/** Direction of travel of a closed lap: the sign of its enclosed area (x east, y north). */
export function lapDirection(tr: LapTrace): Direction | null {
  const n = tr.x.length
  if (n < 10) return null
  let a = 0
  for (let i = 0; i < n; i++) { const j = (i + 1) % n; a += tr.x[i] * tr.y[j] - tr.x[j] * tr.y[i] }
  if (Math.abs(a) < 1000) return null // under ~500 m² enclosed: not a usable loop
  return a > 0 ? 'ccw' : 'cw'
}

export function detectVenue(lat: number, lon: number, venues: Venue[] = VENUES): { venue: Venue | null; distM: number | null } {
  let best: Venue | null = null
  let bd = Infinity
  for (const v of venues) { const d = haversine({ lat, lon }, v); if (d < bd) { bd = d; best = v } }
  if (!best || bd > best.radiusM) return { venue: null, distM: best ? bd : null }
  return { venue: best, distM: bd }
}

function lengthErr(l: Layout, lapM: number): number | null {
  if (l.lengthM) return (lapM - l.lengthM) / l.lengthM
  if (l.lengthRangeM) {
    const [lo, hi] = l.lengthRangeM
    if (lapM >= lo && lapM <= hi) return 0
    return lapM < lo ? (lapM - lo) / lo : (lapM - hi) / hi
  }
  return null
}

export function detectLayout(venue: Venue, lapM: number | null, dir: Direction | null): Omit<Detection, 'venue' | 'venueDistM'> {
  const none = (reason: string): Omit<Detection, 'venue' | 'venueDistM'> => ({ layout: null, fits: [], ambiguous: false, direction: dir, lapM, confidence: 'low', reason })
  if (lapM === null) return none('No timed lap, so the layout cannot be matched. Pick it below.')
  const fits: LayoutFit[] = []
  let unknownLength = 0
  for (const l of venue.layouts) {
    if (l.direction && dir && l.direction !== dir) continue
    const e = lengthErr(l, lapM)
    if (e === null) { unknownLength++; continue }
    if (Math.abs(e) <= LAYOUT_TOL) fits.push({ layout: l, err: e })
  }
  fits.sort((a, b) => Math.abs(a.err) - Math.abs(b.err))
  if (!fits.length) return none(`Best lap is ${(lapM / 1000).toFixed(2)} km; no stored layout here is within ${LAYOUT_TOL * 100}%. Pick it below.`)
  const top = fits[0]
  // A layout stored without a firm length, or a second layout of the same direction that also fits, makes it ambiguous.
  const ambiguous = fits.length > 1 || !top.layout.lengthM || unknownLength > 0
  const confidence = ambiguous ? 'low' : Math.abs(top.err) <= 0.03 ? 'high' : 'medium'
  const reason = ambiguous
    ? `Best lap is ${(lapM / 1000).toFixed(2)} km. ${fits.length > 1 ? `${fits.length} layouts fit that length` : 'Other layouts here have no verified length'}; please confirm.`
    : `Best lap is ${(lapM / 1000).toFixed(2)} km, ${(top.err * 100).toFixed(1)}% from the published ${((top.layout.lengthM as number) / 1000).toFixed(3)} km${dir ? `, ${dir === 'cw' ? 'clockwise' : 'counterclockwise'}` : ''}.`
  return { layout: top.layout, fits, ambiguous, direction: dir, lapM, confidence, reason }
}

export function detect(s: Session, venues: Venue[] = VENUES): Detection {
  if (!s.points.length) return { venue: null, venueDistM: null, layout: null, fits: [], ambiguous: false, direction: null, lapM: null, confidence: 'none', reason: 'No GPS points.' }
  const lat = median(s.points.map((p) => p.lat))
  const lon = median(s.points.map((p) => p.lon))
  const { venue, distM } = detectVenue(lat, lon, venues)
  const bestLap = s.best >= 0 ? s.laps[s.best] : null
  const dir = bestLap ? lapDirection(bestLap.trace) : null
  if (!venue) return { venue: null, venueDistM: distM, layout: null, fits: [], ambiguous: false, direction: dir, lapM: bestLap?.dist ?? null, confidence: 'none', reason: 'This circuit is not in the track list yet.' }
  return { venue, venueDistM: distM, ...detectLayout(venue, bestLap?.dist ?? null, dir) }
}

// ---------- applying official data ----------

export function gateFromStart(st: StartLine): Gate {
  const b = (st.bearing * Math.PI) / 180
  return { lat: st.lat, lon: st.lon, hx: Math.sin(b), hy: Math.cos(b), half: st.halfWidth ?? 20 }
}

/** Give detected corners the official turn names: nearest stored turn point within maxM metres of the apex. */
export function nameCorners(corners: Corner[], turns: TurnRef[] | undefined, origin: Origin, maxM = 60): Corner[] {
  if (!turns?.length) return corners
  const pts = turns.map((t) => ({ ...t, ...project(t.lat, t.lon, origin) }))
  const used = new Set<string>()
  return corners.map((c) => {
    let best: (typeof pts)[number] | null = null
    let bd = maxM
    for (const p of pts) { const d = Math.hypot(p.x - c.x, p.y - c.y); if (d <= bd && !used.has(p.name)) { bd = d; best = p } }
    if (!best) return c
    used.add(best.name)
    return { ...c, name: best.name }
  })
}

/** Calibration export: start line and corner apexes of this session, as a layout entry to check and paste into VENUES. */
export function trackDefinition(s: Session, det: Detection) {
  const r = (x: number) => Math.round(x * 1e6) / 1e6
  const g = s.gate
  const bearing = g ? Math.round(((Math.atan2(g.hx, g.hy) * 180) / Math.PI + 360) % 360) : null
  const corners = s.corners.map((c) => {
    const p = unproject(c.x, c.y, s.origin)
    return { name: c.name, lat: r(p.lat), lon: r(p.lon) }
  })
  return {
    venue: det.venue?.id ?? null,
    layout: det.layout?.id ?? null,
    measuredLapM: s.best >= 0 ? Math.round(s.laps[s.best].dist) : null,
    direction: det.direction,
    start: g && bearing !== null ? { lat: r(g.lat), lon: r(g.lon), bearing } : null,
    turns: corners,
    checklist: [
      'Move the start line on the map to the painted start and finish line first.',
      'Rename each corner to the official turn number from the circuit map; delete kinks that are not turns.',
      'Add a source for the turn map in refs.',
    ],
  }
}
