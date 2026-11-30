import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { analyse, delta, findCorners, fmtLap, MINI, N, parseCsv, parseFile, parseVbo, sessionFromCsv, splitLaps } from '../lib/trackday.ts'

// A stadium circuit: two 400 m straights joined by two half circles of 50 m radius (lap 1,114.2 m).
// The rider holds 40 m/s on the straights and `corner` m/s in the turns, with 8 m/s2 on the brakes and 4 m/s2 on the gas.
const LAP = 800 + 2 * Math.PI * 50
function pos(d: number): [number, number] {
  d = ((d % LAP) + LAP) % LAP
  if (d < 400) return [d - 200, -50]
  if (d < 400 + Math.PI * 50) { const a = -Math.PI / 2 + (d - 400) / 50; return [200 + 50 * Math.cos(a), 50 * Math.sin(a)] }
  if (d < 800 + Math.PI * 50) return [200 - (d - 400 - Math.PI * 50), 50]
  const a = Math.PI / 2 + (d - 800 - Math.PI * 50) / 50
  return [-200 + 50 * Math.cos(a), 50 * Math.sin(a)]
}
function speeds(corner: number): number[] { // m/s every metre of the lap
  const lim = Array.from({ length: Math.round(LAP) }, (_, i) => (i < 400 || (i >= 400 + Math.PI * 50 && i < 800 + Math.PI * 50) ? 40 : corner))
  const v = [...lim], n = v.length
  for (let p = 0; p < 2; p++) {
    for (let i = 0; i < n; i++) v[(i + 1) % n] = Math.min(lim[(i + 1) % n], Math.sqrt(v[i] ** 2 + 2 * 4))
    for (let i = n - 1; i >= 0; i--) v[i] = Math.min(v[i], Math.sqrt(v[(i + 1) % n] ** 2 + 2 * 8))
  }
  return v
}
function session(corner: number[], hz = 20, start = 150): { t: number; x: number; y: number; v: number }[] {
  const out: { t: number; x: number; y: number; v: number }[] = []
  let d = start, t = 0
  for (const c of corner) {
    const v = speeds(c), end = d + LAP
    while (d < end) {
      const q = v[Math.floor(((d % LAP) + LAP) % LAP) % v.length]
      const [x, y] = pos(d)
      out.push({ t, x, y, v: q })
      d += q / hz; t += 1 / hz
    }
  }
  return out
}
const R = 6371000, deg = 180 / Math.PI
const asCsv = (S: { t: number; x: number; y: number; v: number }[], head: string, speed: (ms: number) => string, sep = ',', time = (t: number) => t.toFixed(2)) =>
  [head, ...S.map((s) => [time(s.t), ((s.y / R) * deg + 35).toFixed(8), ((s.x / (R * Math.cos(35 / deg))) * deg - 119).toFixed(8), speed(s.v)].join(sep))].join('\n')

test('a plain CSV in km/h: laps are found without a lap column and timed to the hundredth', () => {
  const S = session([19, 20, 21, 20.5, 19.5])
  const p = parseCsv(asCsv(S, 'time_s,latitude,longitude,speed_kph', (v) => (v * 3.6).toFixed(2)))
  assert.equal(p.speedFrom, 'file'); assert.equal(p.speedUnit, 'km/h'); assert.equal(p.lap, null)
  const { laps, how } = splitLaps(p.samples)
  assert.match(how, /fastest straight/)
  const s = analyse(laps, how)
  assert.equal(s.laps.length, 4) // five laps ridden from mid lap: four full passes of the line
  assert.ok(Math.abs(s.len - LAP) < 0.01 * LAP, `lap length ${s.len}`)
  assert.equal(s.corners.length, 2)
  assert.ok(Math.abs(s.top - 144) < 1.5, `top ${s.top}`)
  const quick = s.laps[s.best]
  assert.ok(quick.time > 30 && quick.time < 45 && s.laps.every((l) => l.time >= quick.time))
  assert.ok(s.mini.ideal <= quick.time + 1e-9 && s.mini.ideal > quick.time - 1.5)
  for (const l of s.laps) assert.ok(Math.abs(s.mini.times[s.laps.indexOf(l)].reduce((a, b) => a + b, 0) - l.time) < 1e-6)
  assert.equal(s.mini.times[0].length, MINI); assert.equal(quick.v.length, N); assert.equal(quick.t.length, N + 1)
})

test('corner numbers: minimum speed, brake point before the apex and lean from speed and radius', () => {
  const S = session([20, 20, 20, 20])
  const s = analyse(splitLaps(parseCsv(asCsv(S, 'time,lat,lon,speed', (v) => v.toFixed(3))).samples).laps)
  for (const r of s.rows[s.best]) {
    assert.ok(Math.abs(r.vmin - 72) < 2, `vmin ${r.vmin}`)
    // 40 to 20 m/s at 8 m/s2 takes 75 m; the apex (lowest speed) sits somewhere on the 157 m arc that follows
    assert.ok(r.brake_m !== null && r.brake_m > 60 && r.brake_m < 260, `brake ${r.brake_m}`)
    const lean = (Math.atan(20 ** 2 / 50 / 9.80665) * 180) / Math.PI // 39.2 degrees
    assert.ok(Math.abs(r.lean - lean) < 4, `lean ${r.lean} against ${lean}`)
    assert.ok(r.time > 0 && r.vexit >= r.vmin - 1)
  }
  assert.ok(Math.min(...s.laps[s.best].g) < -0.6 && Math.min(...s.laps[s.best].g) > -1.0) // 8 m/s2 is 0.82 g
})

test('the speed unit is read from the data: m/s, mph, a semicolon file, clock times and a preamble', () => {
  const S = session([20, 20.5, 21])
  const ms = parseCsv(asCsv(S, 'timestamp,latitude,longitude,speed', (v) => v.toFixed(3)))
  assert.equal(ms.speedUnit, 'm/s')
  const mph = parseCsv(asCsv(S, 'Time;Latitude;Longitude;Speed (mph)', (v) => (v * 2.2369).toFixed(2), ';'))
  assert.equal(mph.speedUnit, 'mph')
  const clock = (t: number) => `14:${String(Math.floor(t / 60) + 3).padStart(2, '0')}:${(t % 60).toFixed(2).padStart(5, '0')}`
  const pre = 'This file is created using a lap timer\nSession title,Morning\nTrack name,Somewhere\n\n'
  const aim = parseCsv(pre + asCsv(S, '"Time","GPS_Latitude","GPS_Longitude","GPS_Speed"', (v) => `"${(v * 3.6).toFixed(2)}"`, ',', (t) => `"${clock(t)}"`).replace('\n', '\n"s","deg","deg","km/h"\n'))
  assert.equal(aim.speedUnit, 'km/h')
  for (const p of [ms, mph, aim]) {
    assert.ok(Math.abs(Math.max(...p.samples.map((s) => s.v)) - 144) < 1.5)
    assert.ok(Math.abs(p.samples[p.samples.length - 1].t - S[S.length - 1].t) < 0.02)
  }
  // a RaceBox style file: a record counter before the time, ISO clock times, more channels after the speed
  const iso = (t: number) => new Date(Date.UTC(2026, 10, 28, 10, 0, 0) + Math.round(t * 1000)).toISOString()
  const box = parseCsv(['Record,Time,Latitude,Longitude,Altitude,Speed,GForceX', ...S.map((s, i) => [i, iso(s.t), ((s.y / R) * deg + 35).toFixed(8), ((s.x / (R * Math.cos(35 / deg))) * deg - 119).toFixed(8), '80.0', (s.v * 3.6).toFixed(2), '0.01'].join(','))].join('\n'))
  assert.equal(box.speedUnit, 'km/h')
  assert.ok(Math.abs(box.samples[box.samples.length - 1].t - S[S.length - 1].t) < 0.02)
  const none = parseCsv(asCsv(S, 'time,latitude,longitude,note', () => ''))
  assert.equal(none.speedFrom, 'gps')
  assert.ok(Math.abs(Math.max(...none.samples.map((s) => s.v)) - 144) < 4)
})

test('a lap column in the file is used as it is', () => {
  const S = session([20, 21, 20.5], 20, 0)
  let lap = 1, d = 0
  const rows = S.map((s, i) => { if (i) { d += Math.hypot(s.x - S[i - 1].x, s.y - S[i - 1].y); if (d >= LAP) { d -= LAP; lap++ } } return lap })
  const text = ['time,latitude,longitude,speed_kph,lap', ...S.map((s, i) => [s.t.toFixed(2), ((s.y / R) * deg).toFixed(8), ((s.x / R) * deg).toFixed(8), (s.v * 3.6).toFixed(2), rows[i]].join(','))].join('\n')
  const p = parseCsv(text)
  assert.ok(p.lap)
  const { laps, how } = splitLaps(p.samples, p.lap)
  assert.equal(how, 'laps from the file'); assert.equal(laps.length, 3)
  assert.equal(analyse(laps).laps.length, 3)
})

test('a .vbo file: minutes of arc, west positive, clock time', () => {
  const S = session([20, 20.5, 21])
  const hms = (t: number) => { const q = 51000 + t; return `${String(Math.floor(q / 3600)).padStart(2, '0')}${String(Math.floor(q / 60) % 60).padStart(2, '0')}${(q % 60).toFixed(2).padStart(5, '0')}` }
  const vbo = ['File created on 30/11/2026 at 14:10:00', '', '[header]', 'satellites', 'time', 'latitude', 'longitude', 'velocity kmh', '', '[column names]', 'sats time lat long velocity', '', '[data]',
    ...S.map((s) => `010 ${hms(s.t)} +${(((s.y / R) * deg + 35) * 60).toFixed(5)} +${(-((s.x / (R * Math.cos(35 / deg))) * deg - 119) * 60).toFixed(5)} ${(s.v * 3.6).toFixed(3)}`)].join('\r\n')
  const p = parseVbo(vbo)
  assert.equal(p.speedUnit, 'km/h')
  assert.deepEqual(parseFile(vbo).samples.length, p.samples.length)
  const s = analyse(splitLaps(p.samples).laps)
  assert.equal(s.laps.length, 2); assert.ok(Math.abs(s.len - LAP) < 0.01 * LAP); assert.equal(s.corners.length, 2)
  // west positive: the track must not come out mirrored (the first straight runs east, at the south side)
  assert.ok(p.samples[20].x > p.samples[0].x)
})

test('delta, corner finder and helpers', () => {
  const S = session([19, 21])
  const s = analyse(splitLaps(parseCsv(asCsv(S, 'time,lat,lon,speed', (v) => v.toFixed(3))).samples).laps)
  if (s.laps.length === 2) {
    const d = delta(s.laps[s.best], s.laps[1 - s.best])
    assert.equal(d.length, N + 1); assert.ok(Math.abs(d[0]) < 1e-9 && d[N] > 0)
  }
  assert.deepEqual(findCorners([9, 8, 3, 8, 9, 9, 8.9, 9, 9, 5, 9, 9], 2, 2), [2, 9])
  assert.equal(fmtLap(82.369), '1:22.369'); assert.equal(fmtLap(59.5), '0:59.500')
  assert.throws(() => parseCsv('a,b\n1,2'), /header/)
  assert.throws(() => parseCsv('time,lat,lon\n1,2,3'), /200/)
})

test('the demo session on the site: eight laps, a line of its own, an ideal lap below the best', () => {
  const dir = new URL('../public/trackday/', import.meta.url)
  const { parsed, session: s } = sessionFromCsv(readFileSync(new URL('demo_session.csv', dir), 'utf8'))
  const meta = JSON.parse(readFileSync(new URL('demo_session.meta.json', dir), 'utf8'))
  assert.equal(parsed.speedUnit, 'km/h')
  assert.equal(s.laps.length, 8)
  assert.ok(Math.abs(s.len - meta.length_m) < 0.005 * meta.length_m)
  assert.ok(Math.abs(s.laps[s.best].time - Math.min(...meta.laps_s)) < 0.15) // the tool's line is not the model's line
  assert.ok(s.mini.ideal < s.laps[s.best].time && s.mini.ideal > s.laps[s.best].time - 1)
  assert.equal(s.corners.length, 6)
  assert.ok(s.maxLean > 44 && s.maxLean < 54) // the model corners at 1.12 g: 48 degrees
  assert.ok(Math.abs(s.top - meta.top_kph) < 2)
})
