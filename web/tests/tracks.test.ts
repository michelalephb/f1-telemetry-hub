import { test } from 'node:test'
import assert from 'node:assert/strict'
import { buildSession, gateAt } from '../lib/trackday/analyze.ts'
import { sampleSession } from '../lib/trackday/sample.ts'
import { VENUES, detect, detectLayout, detectVenue, gateFromStart, lapDirection, nameCorners, trackDefinition, type Venue } from '../lib/trackday/tracks.ts'

const venue = (id: string) => VENUES.find((v) => v.id === id) as Venue
// Move a point north by metres (1 degree of latitude is about 111.2 km).
const north = (lat: number, m: number) => lat + m / 111195

test('track list: every venue and layout carries a source or a stated gap', () => {
  for (const v of VENUES) {
    assert.ok(v.refs.length, `${v.id} has no source`)
    for (const l of v.layouts) assert.ok(l.refs.length || l.note, `${v.id}/${l.id} has neither a source nor a note`)
    for (const l of v.layouts) assert.ok(l.lengthM === null || (l.lengthM > 1000 && l.lengthM < 8000), `${v.id}/${l.id} length`)
  }
})

test('venue by position: inside the radius matches, 50 km away does not', () => {
  const ls = venue('laguna-seca')
  assert.equal(detectVenue(north(ls.lat, 1000), ls.lon).venue?.id, 'laguna-seca')
  assert.equal(detectVenue(north(ls.lat, 50000), ls.lon).venue, null)
  const tw = venue('willow-springs')
  assert.equal(detectVenue(tw.lat, tw.lon).venue?.id, 'willow-springs')
})

test('layout by length: unique matches are confident, overlapping layouts are flagged', () => {
  const th = detectLayout(venue('thunderhill'), 4560, 'cw')
  assert.equal(th.layout?.id, 'east'); assert.equal(th.ambiguous, false); assert.equal(th.confidence, 'high')
  assert.equal(detectLayout(venue('thunderhill'), 3190, null).layout?.id, 'west')
  assert.equal(detectLayout(venue('willow-springs'), 3960, null).layout?.id, 'big-willow')
  // Sonoma Long (4.056 km) and WTCC (4.032 km) are 0.6% apart: the rider has to pick.
  const so = detectLayout(venue('sonoma'), 4040, null)
  assert.equal(so.ambiguous, true); assert.equal(so.confidence, 'low'); assert.ok(so.fits.length >= 2)
  // Buttonwillow 13CW has disputed lengths: never a confident match.
  assert.equal(detectLayout(venue('buttonwillow'), 4400, 'cw').ambiguous, true)
  // Nothing within tolerance.
  const none = detectLayout(venue('laguna-seca'), 2500, null)
  assert.equal(none.layout, null)
})

test('direction separates layouts of the same length', () => {
  assert.equal(detectLayout(venue('chuckwalla'), 4290, 'cw').layout?.id, 'cw')
  assert.equal(detectLayout(venue('chuckwalla'), 4290, 'ccw').layout?.id, 'ccw')
  assert.equal(detectLayout(venue('chuckwalla'), 4290, 'ccw').ambiguous, false)
})

test('lap direction from the trace', () => {
  const s = buildSession(sampleSession({ laps: 4, hz: 10, seed: 3 }))
  const tr = s.laps[s.best].trace
  const d = lapDirection(tr)
  assert.ok(d === 'cw' || d === 'ccw')
  const rev = { ...tr, x: [...tr.x].reverse(), y: [...tr.y].reverse() }
  assert.equal(lapDirection(rev), d === 'cw' ? 'ccw' : 'cw')
})

test('sample circuit is not mistaken for a real track', () => {
  const s = buildSession(sampleSession({ laps: 4, hz: 10, seed: 3 }))
  const d = detect(s)
  assert.equal(d.venue, null); assert.equal(d.confidence, 'none')
})

test('stored start line and turns are applied: re-timed laps and official names', () => {
  const p = sampleSession({ laps: 5, hz: 25, seed: 7 })
  const auto = buildSession(p)
  const L = auto.laps[auto.best].dist
  // A test venue at the sample location, with an official line a third of the way round the lap.
  const i = Math.floor(auto.points.length * 0.33)
  const g = gateAt(auto.points, i)
  const bearing = (Math.atan2(g.hx, g.hy) * 180) / Math.PI
  const turns = auto.corners.map((c, k) => {
    const d = trackDefinition(auto, detect(auto)).turns[k]
    return { name: `T${k + 1}`, lat: d.lat, lon: d.lon }
  })
  const test: Venue = {
    id: 'test', short: 'Test', name: 'Test circuit', lat: auto.origin.lat, lon: auto.origin.lon, radiusM: 3000, refs: [{ label: 'synthetic', url: '' }],
    layouts: [{ id: 'full', name: 'Full', lengthM: Math.round(L * 1.01), start: { lat: g.lat, lon: g.lon, bearing }, turns, refs: [{ label: 'synthetic', url: '' }] }],
  }
  const det = detect(auto, [test])
  assert.equal(det.layout?.id, 'full'); assert.equal(det.confidence, 'high')
  const gate = gateFromStart(det.layout!.start!)
  assert.ok(Math.abs(gate.hx - g.hx) < 1e-6 && Math.abs(gate.hy - g.hy) < 1e-6, 'bearing round trip')
  const off = buildSession(p, { origin: auto.origin, gate })
  assert.ok(off.laps.filter((l) => l.valid).length >= 3, 'laps on the official line')
  // Lap time does not depend on where the line is, within GPS interpolation.
  assert.ok(Math.abs(off.laps[off.best].time - auto.laps[auto.best].time) < 0.3)
  const named = nameCorners(off.corners, turns, off.origin)
  const hits = named.filter((c) => /^T\d+$/.test(c.name)).length
  assert.ok(hits >= Math.floor(auto.corners.length * 0.8), `${hits} of ${named.length} corners took official names`)
  // Names are not reused.
  const used = named.map((c) => c.name).filter((n) => n.startsWith('T'))
  assert.equal(new Set(used).size, used.length)
})

test('calibration export has a start line, a bearing and one point per corner', () => {
  const s = buildSession(sampleSession({ laps: 4, hz: 10, seed: 3 }))
  const def = trackDefinition(s, detect(s))
  assert.ok(def.start && def.start.bearing >= 0 && def.start.bearing < 360)
  assert.equal(def.turns.length, s.corners.length)
  assert.ok(def.measuredLapM && def.measuredLapM > 1000)
})
