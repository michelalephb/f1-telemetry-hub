import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { parseText, parseFile } from '../lib/trackday/parse.ts'
import { parseFit } from '../lib/trackday/fit.ts'
import { readGpmf, payloadsToParsed, parseGoPro } from '../lib/trackday/gopro.ts'
import { buildSession, fmtLap } from '../lib/trackday/analyze.ts'
import { sampleFixes, sampleSession } from '../lib/trackday/sample.ts'
import type { Fix } from '../lib/trackday/types.ts'

// One synthetic session written out in every format we claim to read. Each parse must give the same laps.
const FIX = sampleFixes({ laps: 5, hz: 25, seed: 11 })
const every = (n: number) => FIX.filter((_, i) => i % n === 0)
const REF = buildSession(sampleSession({ laps: 5, hz: 25, seed: 11 }))
const refBest = REF.laps[REF.best].time

const iso = (t: number) => new Date(t * 1000).toISOString()
const hms = (t: number) => { const d = new Date(t * 1000); const p = (n: number, w = 2) => String(n).padStart(w, '0'); return `${p(d.getUTCHours())}${p(d.getUTCMinutes())}${p(d.getUTCSeconds())}.${p(Math.round(d.getUTCMilliseconds() / 10) % 100)}` }
const nmeaLL = (v: number, deg: number) => { const a = Math.abs(v); const d = Math.floor(a); return `${String(d).padStart(deg, '0')}${((a - d) * 60).toFixed(6).padStart(9, '0')}` }
const cks = (s: string) => { let x = 0; for (const c of s) x ^= c.charCodeAt(0); return x.toString(16).toUpperCase().padStart(2, '0') }

function checkLaps(name: string, fixes: { laps: number; best: number }, tol: number) {
  assert.equal(fixes.laps, REF.laps.filter((l) => l.valid).length, `${name}: valid lap count`)
  assert.ok(Math.abs(fixes.best - refBest) < tol, `${name}: best lap ${fmtLap(fixes.best)} vs ${fmtLap(refBest)}`)
}
const run = (text: string, name: string) => {
  const p = parseText(text, name)
  const s = buildSession(p)
  return { p, s, laps: s.laps.filter((l) => l.valid).length, best: s.laps[s.best].time }
}

test('sample session: laps, ideal lap and debrief', () => {
  assert.equal(REF.laps.length, 5)
  assert.ok(REF.ideal !== null && REF.ideal < refBest && refBest - REF.ideal < 3)
  assert.ok(REF.corners.length >= 8)
  assert.ok(REF.debrief.length >= 1)
  // Time lost per corner on the best lap adds up to the gap to the ideal lap.
  const bl = REF.cornerLaps[REF.best]!
  const sum = bl.reduce((a, c, i) => a + c.time - REF.bestSeg[i].time, 0)
  assert.ok(Math.abs(sum - (refBest - (REF.ideal as number))) < 0.01)
})

test('GPX with speed extension', () => {
  const body = FIX.map((f) => `<trkpt lat="${f.lat.toFixed(8)}" lon="${f.lon.toFixed(8)}"><ele>${f.alt}</ele><time>${iso(f.t)}</time><extensions><gpxtpx:TrackPointExtension><gpxtpx:speed>${(f.v as number).toFixed(3)}</gpxtpx:speed></gpxtpx:TrackPointExtension></extensions></trkpt>`).join('\n')
  const r = run(`<?xml version="1.0"?><gpx version="1.1" creator="TestApp"><trk><trkseg>${body}</trkseg></trk></gpx>`, 'a.gpx')
  assert.equal(r.p.format, 'GPX')
  assert.equal(r.p.speedFromFile, true)
  checkLaps('gpx', r, 0.05)
})

test('GPX without timestamps is refused with a clear message', () => {
  assert.throws(() => parseText('<gpx><trk><trkseg><trkpt lat="1" lon="2"></trkpt></trkseg></trk></gpx>', 'a.gpx'), /no timestamps/)
})

test('TCX', () => {
  const body = every(5).map((f) => `<Trackpoint><Time>${iso(f.t)}</Time><Position><LatitudeDegrees>${f.lat}</LatitudeDegrees><LongitudeDegrees>${f.lon}</LongitudeDegrees></Position><AltitudeMeters>${f.alt}</AltitudeMeters></Trackpoint>`).join('')
  const r = run(`<?xml version="1.0"?><TrainingCenterDatabase><Activities><Activity><Lap><Track>${body}</Track></Lap></Activity></Activities></TrainingCenterDatabase>`, 'a.tcx')
  assert.equal(r.p.speedFromFile, false)
  checkLaps('tcx 5 Hz, speed from positions', r, 0.15)
})

test('KML gx:Track', () => {
  const pts = every(2)
  const r = run(`<kml xmlns:gx="http://www.google.com/kml/ext/2.2"><Placemark><gx:Track>${pts.map((f) => `<when>${iso(f.t)}</when>`).join('')}${pts.map((f) => `<gx:coord>${f.lon} ${f.lat} ${f.alt}</gx:coord>`).join('')}</gx:Track></Placemark></kml>`, 'a.kml')
  checkLaps('kml', r, 0.1)
})

test('NMEA RMC and GGA at 5 Hz with checksums', () => {
  const lines: string[] = []
  for (const f of every(5)) {
    const lat = nmeaLL(f.lat, 2)
    const lon = nmeaLL(f.lon, 3)
    const ns = f.lat >= 0 ? 'N' : 'S'
    const ew = f.lon >= 0 ? 'E' : 'W'
    const gga = `GPGGA,${hms(f.t)},${lat},${ns},${lon},${ew},1,12,0.8,${f.alt},M,0,M,,`
    const rmc = `GPRMC,${hms(f.t)},A,${lat},${ns},${lon},${ew},${((f.v as number) / 0.514444).toFixed(2)},90.0,010126,,,A`
    lines.push(`$${gga}*${cks(gga)}`, `$${rmc}*${cks(rmc)}`)
  }
  lines.push('$GPRMC,000000.00,A,0000.0000,N,00000.0000,E,0,0,010126,,,A*00') // bad checksum
  const r = run(lines.join('\r\n'), 'a.nmea')
  assert.equal(r.p.format, 'NMEA 0183')
  assert.ok(r.p.notes.some((n) => /checksum/.test(n)))
  checkLaps('nmea', r, 0.1)
})

test('VBOX .vbo: minutes, longitude positive west, km/h', () => {
  const rows = FIX.map((f) => `012 ${hms(f.t)} ${(f.lat * 60).toFixed(6)} ${(-f.lon * 60).toFixed(6)} ${((f.v as number) * 3.6).toFixed(3)} 090.00 ${(f.alt as number).toFixed(2)}`)
  const txt = `File created on 01/01/2026\r\n\r\n[header]\r\nsatellites\r\ntime\r\nlatitude\r\nlongitude\r\nvelocity kmh\r\nheading\r\nheight\r\n\r\n[column names]\r\nsats time lat long velocity heading height\r\n\r\n[data]\r\n${rows.join('\r\n')}\r\n`
  const r = run(txt, 'a.vbo')
  assert.equal(r.p.format, 'VBOX .vbo')
  assert.ok(Math.abs(r.p.fixes[0].lon - FIX[0].lon) < 1e-6, 'longitude sign')
  checkLaps('vbo', r, 0.05)
})

test('RaceChrono CSV v3 style: metadata, header, units and source rows', () => {
  const head = 'This file is created using RaceChrono Pro v10.3.1 ( http://racechrono.com/ ).\nFormat,3\nSession title,"Test"\nSession type,Lap timing\nTrack name,Coastline\nDriver name,\nCreated,01/01/2026,10:00\nNote,\n\n'
  const cols = 'Time (s),Fragment ID,Lap #,Elapsed time (s),Distance (m),Accuracy (m),Altitude (m),Bearing (deg),Latitude (deg),Longitude (deg),Satellites (sats),Speed (m/s)'
  const units = 's,,,s,m,m,m,deg,deg,deg,sats,m/s'
  const src = ',,,,,100: gps,100: gps,100: gps,100: gps,100: gps,100: gps,100: gps'
  const rows = FIX.map((f) => `${f.t.toFixed(3)},0,,,,0.5,${f.alt},0,${f.lat.toFixed(8)},${f.lon.toFixed(8)},14,${(f.v as number).toFixed(3)}`)
  const r = run(head + [cols, units, src, ...rows].join('\n'), 'session.csv')
  assert.equal(r.p.format, 'RaceChrono CSV')
  checkLaps('racechrono', r, 0.05)
})

test('AiM CSV, semicolon and decimal comma, km/h on a units row', () => {
  const meta = ['"Format";"AiM CSV File"', '"Session";"Coastline"', '"Vehicle";"R1"', '"Sample Rate";"25"', '"Beacon Markers";"86.5";"173.1"', '']
  const head = '"Time";"GPS Speed";"GPS Latitude";"GPS Longitude";"GPS Altitude"'
  const unit = '"s";"km/h";"deg";"deg";"m"'
  const rows = FIX.map((f) => [f.t - FIX[0].t, (f.v as number) * 3.6, f.lat, f.lon, f.alt as number].map((x, i) => `"${x.toFixed(i === 2 || i === 3 ? 8 : 3).replace('.', ',')}"`).join(';'))
  const r = run([...meta, head, unit, '', ...rows].join('\n'), 'aim.csv')
  assert.equal(r.p.format, 'AiM Race Studio CSV')
  assert.ok(Math.abs((r.p.fixes[100].v as number) - (FIX[100].v as number)) < 0.01, 'km/h converted')
  checkLaps('aim', r, 0.05)
})

test('Generic CSV: epoch milliseconds, mph speed detected from positions', () => {
  const rows = FIX.map((f) => `${Math.round(f.t * 1000)},${f.lat.toFixed(8)},${f.lon.toFixed(8)},${((f.v as number) / 0.44704).toFixed(2)}`)
  const r = run(['timestamp,lat,lng,speed', ...rows].join('\n'), 'log.csv')
  assert.ok(r.p.notes.some((n) => /mph/.test(n)), r.p.notes.join(' | '))
  checkLaps('generic', r, 0.05)
})

test('CSV without position columns is refused', () => {
  assert.throws(() => parseText('time,rpm\n0,1000\n1,2000', 'x.csv'), /latitude and longitude/)
})

function fitFile(fixes: Fix[]): ArrayBuffer {
  const recs: number[] = []
  const u8 = (v: number) => recs.push(v & 255)
  const u16 = (v: number) => { u8(v); u8(v >> 8) }
  const u32 = (v: number) => { u16(v & 0xffff); u16((v >>> 16) & 0xffff) }
  // definition: local 0, global 20 (record): timestamp, lat, long, speed
  u8(0x40); u8(0); u8(0); u16(20); u8(4)
  for (const [n, s, b] of [[253, 4, 0x86], [0, 4, 0x85], [1, 4, 0x85], [6, 2, 0x84]]) { u8(n); u8(s); u8(b) }
  for (const f of fixes) {
    u8(0x00)
    u32(Math.round(f.t - 631065600))
    u32(Math.round((f.lat / 180) * 2 ** 31) | 0)
    u32(Math.round((f.lon / 180) * 2 ** 31) | 0)
    u16(Math.round((f.v as number) * 1000))
  }
  const head = [14, 0x10, 0, 0, ...[recs.length & 255, (recs.length >> 8) & 255, (recs.length >> 16) & 255, 0], 46, 70, 73, 84, 0, 0]
  return new Uint8Array([...head, ...recs, 0, 0]).buffer
}

test('Garmin FIT at 1 Hz (smart watch), and a real FIT file from the Garmin SDK', () => {
  const p = parseFit(fitFile(FIX.filter((_, i) => i % 25 === 0)))
  assert.equal(p.format, 'Garmin FIT')
  // At 1 Hz the automatic line can land elsewhere; use the reference line so the laps are the same laps.
  const s = buildSession(p, { origin: REF.origin, gate: REF.gate })
  assert.equal(s.laps.filter((l) => l.valid).length, REF.laps.filter((l) => l.valid).length)
  assert.ok(Math.abs(s.laps[s.best].time - refBest) < 1.2, '1 Hz is coarse')
  const real = '/home/claude/samples_dl/fitsdk/test/data/Activity.fit'
  if (existsSync(real)) {
    const b = readFileSync(real)
    const q = parseFit(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength))
    assert.equal(q.fixes.length, 3600)
  }
})

test('GoPro GPMF: real HERO7 (GPS5) and HERO11 (GPS9) samples', () => {
  const dir = '/home/claude/samples_dl/gt/samples/'
  if (!existsSync(dir + 'hero7.raw')) return
  const h7 = payloadsToParsed(readGpmf(new Uint8Array(readFileSync(dir + 'hero7.raw'))), 'GoPro MP4')
  assert.equal(h7.format, 'GoPro MP4 (GPS5)')
  assert.ok(Math.abs(h7.fixes[0].lat - 42.342584) < 1e-5)
  const h11 = payloadsToParsed(readGpmf(new Uint8Array(readFileSync(dir + 'hero11.raw'))), 'GoPro MP4')
  assert.equal(h11.format, 'GoPro MP4 (GPS9)')
  assert.equal(h11.startTime?.toISOString(), '2022-09-20T13:29:36.899Z')
})

test('GoPro MP4 container: moov at the end, gpmd track, samples read by offset', async () => {
  const dir = '/home/claude/samples_dl/gt/samples/'
  if (!existsSync(dir + 'hero7.raw')) return
  const raw = new Uint8Array(readFileSync(dir + 'hero7.raw'))
  // Split the raw stream into its DEVC payloads (one per second), as the camera stores them.
  const payloads: Uint8Array[] = []
  for (let o = 0; o + 8 <= raw.length;) {
    const size = 8 + ((raw[o + 5] * ((raw[o + 6] << 8) | raw[o + 7]) + 3) & ~3)
    payloads.push(raw.subarray(o, o + size))
    o += size
  }
  const be32 = (v: number) => [(v >>> 24) & 255, (v >>> 16) & 255, (v >>> 8) & 255, v & 255]
  const box = (type: string, ...parts: number[][]) => { const body = parts.flat(); return [...be32(body.length + 8), ...[...type].map((c) => c.charCodeAt(0)), ...body] }
  const ftyp = box('ftyp', [...'mp41'].map((c) => c.charCodeAt(0)), be32(0))
  const mdatBody = payloads.flatMap((p) => [...p])
  const mdat = box('mdat', mdatBody)
  const first = ftyp.length + 8
  const offs: number[] = []
  let acc = first
  for (const p of payloads) { offs.push(acc); acc += p.length }
  const stsd = box('stsd', be32(0), be32(1), box('gpmd', new Array(8).fill(0)))
  const stsz = box('stsz', be32(0), be32(0), be32(payloads.length), ...payloads.map((p) => be32(p.length)))
  const stco = box('stco', be32(0), be32(offs.length), ...offs.map(be32))
  const stsc = box('stsc', be32(0), be32(1), be32(1), be32(1), be32(1))
  const moov = box('moov', box('trak', box('mdia', box('hdlr', be32(0), be32(0), [...'meta'].map((c) => c.charCodeAt(0))), box('minf', box('stbl', stsd, stsz, stco, stsc)))))
  const bytes = new Uint8Array([...ftyp, ...mdat, ...moov])
  const blob = new Blob([bytes])
  const p = await parseGoPro(blob)
  assert.equal(p.format, 'GoPro MP4 (GPS5)')
  assert.ok(Math.abs(p.fixes[0].lat - 42.342584) < 1e-5)
  const viaDispatch = await parseFile(Object.assign(blob, { name: 'GX010001.MP4' }) as Blob & { name: string })
  assert.equal(viaDispatch.fixes.length, p.fixes.length)
})

test('AiM .xrk gets a clear instruction instead of a failure', async () => {
  const blob = Object.assign(new Blob([new Uint8Array(64)]), { name: 'a.xrk' })
  await assert.rejects(parseFile(blob as Blob & { name: string }), /export it as CSV/)
})

test('a friend compared on the same start line and corners', () => {
  const me = REF
  const friend = buildSession(sampleSession({ laps: 4, seed: 99, skill: 1.04 }), { origin: me.origin, gate: me.gate, corners: me.corners })
  assert.equal(friend.laps.filter((l) => l.valid).length, 4)
  assert.equal(friend.corners.length, me.corners.length)
  assert.ok(friend.laps[friend.best].time < refBest, 'the more skilled rider is faster')
})
