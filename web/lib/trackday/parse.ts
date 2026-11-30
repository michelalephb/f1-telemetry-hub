// Reads the GPS files riders already have. Text formats live here; FIT (binary) in fit.ts, GoPro MP4 in gopro.ts.
// Rule for every parser: return fixes with absolute or relative seconds, degrees, and speed in the unit the file
// says; finalize() rebases time, cleans the track and settles the speed unit against the positions themselves.

import { ParseError, type Fix, type Parsed } from './types.ts'
import { finalize, UNIT, unitFromText } from './clean.ts'
import { parseFit } from './fit.ts'
import { parseGoPro } from './gopro.ts'

export { finalize, haversine } from './clean.ts'

// ---------- time parsing ----------

/** Seconds from a time cell: plain seconds, epoch seconds or milliseconds, hh:mm:ss.sss, or an ISO date. */
export function parseTimeCell(s: string): number {
  const v = s.trim().replace(/^"|"$/g, '')
  if (!v) return NaN
  if (/^-?\d+(\.\d+)?$/.test(v)) {
    const n = Number(v)
    if (n > 1e11) return n / 1000 // epoch ms
    return n // epoch s or elapsed s, both fine after rebasing
  }
  const hms = v.match(/^(\d{1,2}):(\d{2}):(\d{2}(?:\.\d+)?)$/) ?? v.match(/^(\d{1,2}):(\d{2}(?:\.\d+)?)$/)
  if (hms) {
    if (hms.length === 4) return Number(hms[1]) * 3600 + Number(hms[2]) * 60 + Number(hms[3])
    return Number(hms[1]) * 60 + Number(hms[2])
  }
  const d = Date.parse(v.includes('T') || v.includes('-') ? v : v.replace(/\//g, '-'))
  return Number.isFinite(d) ? d / 1000 : NaN
}

// ---------- XML family: GPX, TCX, KML ----------
// Regex based on purpose: no DOMParser in Node or Deno workers, and these files are machine written.

const tag = (body: string, name: string): string | undefined => {
  const m = body.match(new RegExp(`<(?:\\w+:)?${name}\\b[^>]*>([^<]*)</(?:\\w+:)?${name}>`, 'i'))
  return m ? m[1].trim() : undefined
}
const attr = (attrs: string, name: string): string | undefined => {
  const m = attrs.match(new RegExp(`\\b${name}\\s*=\\s*["']([^"']+)["']`, 'i'))
  return m ? m[1] : undefined
}

export function parseGpx(text: string): Parsed {
  const out: Fix[] = []
  const re = /<(?:\w+:)?trkpt\b([^>]*?)(?:\/>|>([\s\S]*?)<\/(?:\w+:)?trkpt>)/gi
  let m: RegExpExecArray | null
  let noTime = 0
  while ((m = re.exec(text))) {
    const lat = Number(attr(m[1], 'lat'))
    const lon = Number(attr(m[1], 'lon'))
    const body = m[2] ?? ''
    const time = tag(body, 'time')
    if (!time) { noTime++; continue }
    const ele = tag(body, 'ele')
    const speed = tag(body, 'speed')
    out.push({ t: Date.parse(time) / 1000, lat, lon, alt: ele ? Number(ele) : undefined, v: speed ? Number(speed) : undefined })
  }
  if (!out.length && noTime) throw new ParseError('GPX: the track has no timestamps, so lap times cannot be measured. Export the GPX with time from your app.')
  if (!out.length) throw new ParseError('GPX: no track points found.')
  const creator = text.match(/<gpx\b[^>]*creator\s*=\s*["']([^"']+)["']/i)?.[1]
  // GPX speed (Garmin TrackPointExtension and GPX 1.0) is m/s by definition.
  return finalize(out, 'GPX', { speedUnit: 1, device: creator })
}

export function parseTcx(text: string): Parsed {
  const out: Fix[] = []
  const re = /<(?:\w+:)?Trackpoint\b[^>]*>([\s\S]*?)<\/(?:\w+:)?Trackpoint>/gi
  let m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    const b = m[1]
    const lat = tag(b, 'LatitudeDegrees')
    const lon = tag(b, 'LongitudeDegrees')
    const time = tag(b, 'Time')
    if (!lat || !lon || !time) continue
    const alt = tag(b, 'AltitudeMeters')
    const speed = tag(b, 'Speed')
    out.push({ t: Date.parse(time) / 1000, lat: Number(lat), lon: Number(lon), alt: alt ? Number(alt) : undefined, v: speed ? Number(speed) : undefined })
  }
  if (!out.length) throw new ParseError('TCX: no track points with position and time found.')
  const device = tag(text, 'Name')
  return finalize(out, 'TCX', { speedUnit: 1, device })
}

export function parseKml(text: string): Parsed {
  const whens = [...text.matchAll(/<when>([^<]+)<\/when>/gi)].map((m) => Date.parse(m[1].trim()) / 1000)
  const coords = [...text.matchAll(/<gx:coord>([^<]+)<\/gx:coord>/gi)].map((m) => m[1].trim().split(/\s+/).map(Number))
  if (!whens.length || whens.length !== coords.length) {
    throw new ParseError('KML: this file has no timestamps (a plain line, not a gx:Track). Lap times need time; export GPX or CSV instead.')
  }
  const out: Fix[] = whens.map((t, i) => ({ t, lon: coords[i][0], lat: coords[i][1], alt: coords[i][2] }))
  return finalize(out, 'KML (gx:Track)')
}

// ---------- NMEA 0183 ----------

const nmeaDeg = (v: string, hemi: string): number => {
  if (!v) return NaN
  const dot = v.indexOf('.')
  const degLen = (dot === -1 ? v.length : dot) - 2
  const deg = Number(v.slice(0, degLen))
  const min = Number(v.slice(degLen))
  const d = deg + min / 60
  return hemi === 'S' || hemi === 'W' ? -d : d
}
const nmeaChecksumOk = (line: string): boolean => {
  const star = line.lastIndexOf('*')
  if (star === -1) return true // some loggers omit it
  let x = 0
  for (let i = line.indexOf('$') + 1; i < star; i++) x ^= line.charCodeAt(i)
  return x === parseInt(line.slice(star + 1, star + 3), 16)
}

export function parseNmea(text: string): Parsed {
  const out: Fix[] = []
  const gga = new Map<string, { alt?: number; sats?: number; dop?: number; lat: number; lon: number }>()
  let date = ''
  let dayOffset = 0
  let lastSec = -1
  let bad = 0
  const lines = text.split(/\r?\n/)
  const rmcSeen = lines.some((l) => /^\$..RMC,/.test(l.trim()))
  for (const rawLine of lines) {
    const line = rawLine.trim()
    const i = line.indexOf('$')
    if (i === -1) continue
    const s = line.slice(i)
    if (!nmeaChecksumOk(s)) { bad++; continue }
    const f = s.split('*')[0].split(',')
    const type = f[0].slice(3)
    if (type === 'GGA') {
      const lat = nmeaDeg(f[2], f[3])
      const lon = nmeaDeg(f[4], f[5])
      if (f[6] === '0') continue
      gga.set(f[1], { lat, lon, sats: Number(f[7]), dop: Number(f[8]), alt: Number(f[9]) })
      if (!rmcSeen) {
        const hh = f[1]
        let sec = Number(hh.slice(0, 2)) * 3600 + Number(hh.slice(2, 4)) * 60 + Number(hh.slice(4))
        if (lastSec >= 0 && sec + 43200 < lastSec) dayOffset += 86400
        lastSec = sec
        sec += dayOffset
        out.push({ t: sec, lat, lon, alt: Number(f[9]), sats: Number(f[7]), dop: Number(f[8]) })
      }
    } else if (type === 'RMC') {
      if (f[2] !== 'A') continue // void fix
      const hh = f[1]
      if (f[9]) date = f[9]
      let sec = Number(hh.slice(0, 2)) * 3600 + Number(hh.slice(2, 4)) * 60 + Number(hh.slice(4))
      if (lastSec >= 0 && sec + 43200 < lastSec) dayOffset += 86400
      lastSec = sec
      sec += dayOffset
      const knots = Number(f[7])
      const g = gga.get(hh)
      out.push({ t: sec, lat: nmeaDeg(f[3], f[4]), lon: nmeaDeg(f[5], f[6]), v: Number.isFinite(knots) && f[7] !== '' ? knots : undefined, alt: g?.alt, sats: g?.sats, dop: g?.dop })
    }
  }
  if (!out.length) throw new ParseError('NMEA: no valid RMC or GGA sentences with a GPS fix found.')
  let startTime: Date | undefined
  if (date.length === 6) {
    const d = Date.UTC(2000 + Number(date.slice(4, 6)), Number(date.slice(2, 4)) - 1, Number(date.slice(0, 2)))
    startTime = new Date(d + out[0].t * 1000)
  }
  const notes = bad ? [`${bad} NMEA lines failed their checksum and were skipped.`] : []
  return finalize(out, 'NMEA 0183', { speedUnit: UNIT.knots, startTime, notes })
}

// ---------- VBOX .vbo ----------

export function parseVbo(text: string): Parsed {
  const lines = text.split(/\r?\n/)
  let section = ''
  let cols: string[] = []
  const rows: string[][] = []
  const header: string[] = []
  let created = ''
  for (const raw of lines) {
    const line = raw.trim()
    if (!line) continue
    if (/^file created on/i.test(line)) created = line
    const sec = line.match(/^\[(.+)\]$/)
    if (sec) { section = sec[1].toLowerCase(); continue }
    if (section === 'header') header.push(line.toLowerCase())
    else if (section === 'column names') cols = cols.concat(line.split(/\s+/).map((c) => c.toLowerCase()))
    else if (section === 'data') rows.push(line.split(/\s+/))
  }
  if (!cols.length || !rows.length) throw new ParseError('VBO: missing [column names] or [data] section.')
  const ci = (names: string[]) => cols.findIndex((c) => names.includes(c))
  const iTime = ci(['time'])
  const iLat = ci(['lat', 'latitude'])
  const iLon = ci(['long', 'lon', 'longitude'])
  const iVel = ci(['velocity', 'speed', 'velocity_kmh', 'velocity-kmh'])
  const iAlt = ci(['height', 'altitude'])
  const iSats = ci(['sats', 'satellites'])
  if (iTime < 0 || iLat < 0 || iLon < 0) throw new ParseError('VBO: time, lat or long column not found.')
  // Velocity unit: km/h by default; the [header] may say "velocity mph" or "velocity knots".
  const velHeader = header.find((h) => h.startsWith('velocity') || h.startsWith('speed'))
  const speedUnit = unitFromText(velHeader) ?? UNIT.kmh
  let dayOffset = 0
  let lastSec = -1
  const out: Fix[] = []
  for (const r of rows) {
    const tm = r[iTime]
    if (!tm) continue
    // time is hhmmss.ss UTC
    const p = tm.padStart(9, '0')
    let sec = Number(p.slice(0, 2)) * 3600 + Number(p.slice(2, 4)) * 60 + Number(p.slice(4))
    if (lastSec >= 0 && sec + 43200 < lastSec) dayOffset += 86400
    lastSec = sec
    sec += dayOffset
    // lat and long are in minutes; long is positive west in VBO files.
    const lat = Number(r[iLat]) / 60
    const lon = -Number(r[iLon]) / 60
    out.push({ t: sec, lat, lon, v: iVel >= 0 ? Number(r[iVel]) : undefined, alt: iAlt >= 0 ? Number(r[iAlt]) : undefined, sats: iSats >= 0 ? Number(r[iSats]) : undefined })
  }
  return finalize(out, 'VBOX .vbo', { speedUnit, device: /racechrono/i.test(created + header.join(' ')) ? 'RaceChrono' : undefined })
}

// ---------- CSV family: RaceChrono, AiM, and any time / lat / lon export ----------

const norm = (h: string) => h.toLowerCase().replace(/^﻿/, '').replace(/["']/g, '').replace(/[\[(].*?[\])]/g, '').replace(/[_-]+/g, ' ').replace(/\s+/g, ' ').trim()
const IS_LAT = /^(gps |gnss )?(lat|latitude)( deg| degrees)?$/
const IS_LON = /^(gps |gnss )?(lon|long|lng|longitude)( deg| degrees)?$/
const IS_TIME = [/^timestamp$/, /^utc time$/, /^time$/, /^time s$/, /^session time$/, /^elapsed time$/, /^seconds$/, /^t$/, /^date time$/, /^datetime$/, /^utc$/]
const IS_SPEED = /^(gps |gnss )?(speed|velocity|ground speed|groundspeed)( kph| kmh| km h| mph| m s| ms| knots)?$/
const IS_ALT = /^(gps |gnss )?(alt|altitude|height|elevation)( m| ft)?$/

function splitCsvLine(line: string, d: string): string[] {
  if (!line.includes('"')) return line.split(d)
  const out: string[] = []
  let cur = ''
  let q = false
  for (const ch of line) {
    if (ch === '"') q = !q
    else if (ch === d && !q) { out.push(cur); cur = '' } else cur += ch
  }
  out.push(cur)
  return out
}

export function parseCsv(text: string): Parsed {
  const lines = text.split(/\r?\n/)
  const sample = lines.slice(0, 80).join('\n')

  let format = 'CSV'
  if (/racechrono/i.test(sample)) format = 'RaceChrono CSV'
  else if (/"?format"?[;,\t]"?aim csv file/i.test(sample)) format = 'AiM Race Studio CSV'
  else if (/racebox/i.test(sample)) format = 'RaceBox CSV'

  // Header row: the first line, within the first 200, with both a latitude and a longitude column. The delimiter
  // is the one that yields such a row; semicolon and tab first, because semicolon files use decimal commas.
  let hi = -1
  let head: string[] = []
  let delim = ','
  for (const d of [';', '\t', ',']) {
    for (let i = 0; i < Math.min(lines.length, 200); i++) {
      const cells = splitCsvLine(lines[i], d).map(norm)
      if (cells.some((c) => IS_LAT.test(c)) && cells.some((c) => IS_LON.test(c))) { hi = i; head = splitCsvLine(lines[i], d); delim = d; break }
    }
    if (hi >= 0) break
  }
  if (hi < 0) throw new ParseError('CSV: no latitude and longitude columns found. The export needs GPS position columns (for AiM: include GPS Latitude and GPS Longitude).')
  const decimalComma = delim === ';'
  const names = head.map(norm)
  const find = (re: RegExp) => names.findIndex((n) => re.test(n))
  const iLat = find(IS_LAT)
  const iLon = find(IS_LON)
  let iTime = -1
  for (const re of IS_TIME) { iTime = find(re); if (iTime >= 0) break }
  if (iTime < 0) iTime = names.findIndex((n) => n.includes('time'))
  if (iTime < 0) throw new ParseError('CSV: no time column found. Lap times need a time column.')
  const iSpeed = find(IS_SPEED)
  const iAlt = find(IS_ALT)

  // Units: in the header cell ("Speed [km/h]", "GPS Speed (mph)") or on a units row right after it (AiM, RaceChrono).
  let speedUnit = iSpeed >= 0 ? unitFromText(head[iSpeed].match(/[\[(](.*?)[\])]/)?.[1] ?? norm(head[iSpeed]).split(' ').pop()) : undefined
  const num = (s: string | undefined) => {
    if (s === undefined) return NaN
    const v = s.trim().replace(/^"|"$/g, '')
    if (v === '') return NaN
    return Number(decimalComma ? v.replace(',', '.') : v)
  }
  const out: Fix[] = []
  for (let i = hi + 1; i < lines.length; i++) {
    if (!lines[i].trim()) continue
    const c = splitCsvLine(lines[i], delim)
    const lat = num(c[iLat])
    const lon = num(c[iLon])
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
      // A units or source row (AiM, RaceChrono v2 and v3) sits right under the header.
      if (iSpeed >= 0 && speedUnit === undefined && i < hi + 4) speedUnit = unitFromText(c[iSpeed])
      continue
    }
    const tcell = c[iTime] ?? ''
    const t = parseTimeCell(decimalComma && /^\d+,\d+$/.test(tcell.trim()) ? tcell.replace(',', '.') : tcell)
    out.push({ t, lat, lon, v: iSpeed >= 0 ? num(c[iSpeed]) : undefined, alt: iAlt >= 0 ? num(c[iAlt]) : undefined })
  }
  return finalize(out, format, { speedUnit })
}

// ---------- dispatch ----------

export type InputFile = { name: string; size: number; slice(start?: number, end?: number): Blob; arrayBuffer(): Promise<ArrayBuffer>; text(): Promise<string> }

/** Detects the format from the extension and the first bytes, then parses. Throws ParseError with a rider facing message. */
export async function parseFile(file: InputFile): Promise<Parsed> {
  const name = file.name.toLowerCase()
  const headBuf = new Uint8Array(await file.slice(0, 64).arrayBuffer())
  const ascii = String.fromCharCode(...headBuf)
  if (ascii.slice(4, 8) === 'ftyp' || /\.(mp4|mov|lrv|360)$/.test(name)) return parseGoPro(file)
  if (ascii.slice(8, 12) === '.FIT' || name.endsWith('.fit')) return parseFit(await file.arrayBuffer())
  if (name.endsWith('.xrk') || name.endsWith('.xrz') || name.endsWith('.drk')) {
    throw new ParseError('AiM .xrk files are a closed binary format. Open the session in Race Studio and export it as CSV, then upload the CSV.')
  }
  if (file.size > 200 * 1024 * 1024) throw new ParseError('This text file is larger than 200 MB. Export one session at a time.')
  const text = await file.text()
  return parseText(text, name)
}

export function parseText(text: string, name = ''): Parsed {
  const head = text.slice(0, 4000)
  if (/<gpx[\s>]/i.test(head)) return parseGpx(text)
  if (/<TrainingCenterDatabase/i.test(head)) return parseTcx(text)
  if (/<kml[\s>]/i.test(head)) return parseKml(text)
  if (/^\s*\[(header|column names)\]/im.test(head) || name.endsWith('.vbo')) return parseVbo(text)
  if (/^\s*\$G[PNLAB][A-Z]{3},/m.test(head)) return parseNmea(text)
  return parseCsv(text)
}
