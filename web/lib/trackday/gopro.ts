// GoPro GPS from the MP4 itself. GoPro cameras store telemetry as GPMF (KLV) samples in a metadata track
// (handler "meta", sample format "gpmd"). We read only the small boxes and the GPMF samples with Blob.slice,
// so a 4 GB video is never loaded into memory and never leaves the device.
// GPS5: lat, lon, alt, 2D speed, 3D speed (HERO5 to HERO10, some HERO11). GPS9 (HERO11 and later): the same plus
// days since 2000, seconds, DOP and fix per sample.

import { ParseError, type Fix, type Parsed } from './types.ts'
import { finalize } from './clean.ts'

type Blobish = { size: number; slice(start?: number, end?: number): Blob }

const fourcc = (b: Uint8Array, o: number) => String.fromCharCode(b[o], b[o + 1], b[o + 2], b[o + 3])

// ---------- GPMF (KLV) ----------

const TYPE_SIZE: Record<string, number> = { b: 1, B: 1, c: 1, d: 8, f: 4, F: 4, G: 16, j: 8, J: 8, l: 4, L: 4, q: 4, Q: 8, s: 2, S: 2, U: 16 }

function readNum(dv: DataView, o: number, t: string): number {
  switch (t) {
    case 'b': return dv.getInt8(o)
    case 'B': return dv.getUint8(o)
    case 's': return dv.getInt16(o)
    case 'S': return dv.getUint16(o)
    case 'l': return dv.getInt32(o)
    case 'L': return dv.getUint32(o)
    case 'f': return dv.getFloat32(o)
    case 'd': return dv.getFloat64(o)
    case 'j': return Number(dv.getBigInt64(o))
    case 'J': return Number(dv.getBigUint64(o))
    case 'q': return dv.getInt32(o) / 65536
    case 'Q': return Number(dv.getBigInt64(o)) / 4294967296
    default: return NaN
  }
}

/** GPSU "yymmddhhmmss.sss" (UTC) to Unix seconds. */
function gpsu(s: string): number {
  const m = s.match(/^(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2}(?:\.\d+)?)/)
  if (!m) return NaN
  return Date.UTC(2000 + Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5])) / 1000 + Number(m[6])
}

type Payload = { start: number; rows: number[][]; kind: 'GPS5' | 'GPS9'; fix: number; dop?: number; device?: string }

/** Walks one GPMF payload (one or more DEVC) and returns the GPS streams in it. */
export function readGpmf(bytes: Uint8Array): Payload[] {
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  const found: Payload[] = []
  let device: string | undefined

  const walk = (off: number, end: number) => {
    // State that applies to the stream being walked: values that precede GPS5/GPS9 in the same STRM.
    let scal: number[] = [1]
    let types = ''
    let fix = 3
    let dop: number | undefined
    let start = NaN
    while (off + 8 <= end) {
      const key = fourcc(bytes, off)
      const t = String.fromCharCode(bytes[off + 4])
      const ss = bytes[off + 5]
      const rep = dv.getUint16(off + 6)
      const size = ss * rep
      const body = off + 8
      if (body + size > end) break
      if (bytes[off + 4] === 0) {
        walk(body, body + size)
      } else if (key === 'DVNM') {
        device = new TextDecoder().decode(bytes.subarray(body, body + size)).replace(/\0+$/, '')
      } else if (key === 'SCAL') {
        scal = []
        for (let i = 0; i < rep; i++) scal.push(readNum(dv, body + i * ss, t))
      } else if (key === 'TYPE') {
        types = new TextDecoder().decode(bytes.subarray(body, body + size)).replace(/\0+$/, '')
      } else if (key === 'GPSF') {
        fix = readNum(dv, body, t)
      } else if (key === 'GPSP') {
        dop = readNum(dv, body, t) / 100
      } else if (key === 'GPSU') {
        start = gpsu(new TextDecoder().decode(bytes.subarray(body, body + 16)))
      } else if (key === 'GPS5') {
        const rows: number[][] = []
        for (let i = 0; i < rep; i++) {
          const r: number[] = []
          for (let k = 0; k < 5; k++) r.push(dv.getInt32(body + i * ss + k * 4) / (scal[k] ?? scal[0]))
          rows.push(r)
        }
        found.push({ start, rows, kind: 'GPS5', fix, dop, device })
      } else if (key === 'GPS9') {
        // Complex type: TYPE gives one letter per value, e.g. "lllllllSS".
        const tt = types || 'lllllllSS'
        const rows: number[][] = []
        for (let i = 0; i < rep; i++) {
          let o = body + i * ss
          const r: number[] = []
          for (let k = 0; k < tt.length; k++) {
            const v = readNum(dv, o, tt[k])
            r.push(v / (scal[k] ?? 1))
            o += TYPE_SIZE[tt[k]] ?? 4
          }
          rows.push(r)
        }
        found.push({ start, rows, kind: 'GPS9', fix, dop, device })
      }
      off = body + ((size + 3) & ~3)
    }
  }
  walk(0, bytes.length)
  return found
}

/** GPS payloads to fixes. GPS9 carries a time per sample; GPS5 rows are spread evenly between payload start times. */
export function payloadsToParsed(payloads: Payload[], format: string): Parsed {
  const out: Fix[] = []
  // HERO11 and later write GPS5 and GPS9 side by side: take GPS9 when present, never both.
  const hasGps9 = payloads.some((p) => p.kind === 'GPS9' && p.rows.length)
  const usable = payloads.filter((p) => p.rows.length && (p.kind === 'GPS9') === hasGps9)
  if (!usable.length) throw new ParseError('GoPro: this video has no GPS data. Turn GPS on in the camera settings (HERO12 has no GPS).')
  let noLock = 0
  usable.forEach((p, i) => {
    if (p.kind === 'GPS9') {
      for (const r of p.rows) {
        // lat, lon, alt, speed2d, speed3d, days since 2000, seconds of day, DOP, fix
        if (r[8] !== undefined && r[8] < 2) { noLock++; continue }
        const t = Date.UTC(2000, 0, 1) / 1000 + r[5] * 86400 + r[6]
        out.push({ t, lat: r[0], lon: r[1], alt: r[2], v: r[3], dop: r[7] })
      }
      return
    }
    if (p.fix < 2) { noLock += p.rows.length; return }
    const next = usable[i + 1]?.start
    const prev = usable[i - 1]?.start
    let dur = Number.isFinite(next) && Number.isFinite(p.start) ? next - p.start : Number.isFinite(prev) && Number.isFinite(p.start) ? p.start - prev : 1.001
    if (!(dur > 0 && dur < 5)) dur = 1.001
    const t0 = Number.isFinite(p.start) ? p.start : i * 1.001
    p.rows.forEach((r, k) => out.push({ t: t0 + (k * dur) / p.rows.length, lat: r[0], lon: r[1], alt: r[2], v: r[3], dop: p.dop }))
  })
  const notes: string[] = []
  if (noLock) notes.push(`${noLock} GPS samples recorded before the camera had a GPS lock were skipped.`)
  const kind = usable.some((p) => p.kind === 'GPS9') ? 'GPS9' : 'GPS5'
  const device = usable.find((p) => p.device)?.device
  return finalize(out, `${format} (${kind})`, { speedUnit: 1, device: device ? `GoPro ${device}` : 'GoPro', notes })
}

// ---------- MP4 container ----------

async function bytesOf(file: Blobish, start: number, end: number): Promise<Uint8Array> {
  return new Uint8Array(await file.slice(start, end).arrayBuffer())
}

type Box = { type: string; start: number; size: number; header: number }

function boxesIn(b: Uint8Array, start: number, end: number): Box[] {
  const dv = new DataView(b.buffer, b.byteOffset, b.byteLength)
  const out: Box[] = []
  let o = start
  while (o + 8 <= end) {
    let size = dv.getUint32(o)
    const type = fourcc(b, o + 4)
    let header = 8
    if (size === 1) { size = Number(dv.getBigUint64(o + 8)); header = 16 } else if (size === 0) size = end - o
    if (size < header) break
    out.push({ type, start: o, size, header })
    o += size
  }
  return out
}

export async function parseGoPro(file: Blobish): Promise<Parsed> {
  // Top level boxes: read 16 byte headers only, until moov is found.
  let off = 0
  let moov: Uint8Array | undefined
  while (off + 8 <= file.size) {
    const h = await bytesOf(file, off, Math.min(file.size, off + 16))
    const dv = new DataView(h.buffer)
    let size = dv.getUint32(0)
    const type = fourcc(h, 4)
    if (size === 1) size = Number(dv.getBigUint64(8))
    else if (size === 0) size = file.size - off
    if (size < 8) break
    if (type === 'moov') {
      if (size > 64 * 1024 * 1024) throw new ParseError('GoPro: the MP4 index is unusually large; export a GPX from GoPro Quik instead.')
      moov = await bytesOf(file, off, off + size)
      break
    }
    off += size
  }
  if (!moov) throw new ParseError('MP4: no movie index (moov) found. Is the video complete? Very long recordings are split by the camera into several files; upload each one.')

  const dv = new DataView(moov.buffer)
  const trak = boxesIn(moov, 8, moov.length).filter((b) => b.type === 'trak')
  for (const t of trak) {
    const find = (parent: Box, path: string[]): Box | undefined => {
      let cur: Box | undefined = parent
      for (const name of path) {
        if (!cur) return undefined
        cur = boxesIn(moov!, cur.start + cur.header, cur.start + cur.size).find((b) => b.type === name)
      }
      return cur
    }
    const stbl = find(t, ['mdia', 'minf', 'stbl'])
    const stsd = stbl && find(stbl, ['stsd'])
    if (!stbl || !stsd) continue
    const format = fourcc(moov, stsd.start + stsd.header + 12)
    if (format !== 'gpmd') continue

    const stsz = find(stbl, ['stsz'])
    const stco = find(stbl, ['stco']) ?? find(stbl, ['co64'])
    const stsc = find(stbl, ['stsc'])
    if (!stsz || !stco || !stsc) continue
    const p = (b: Box) => b.start + b.header
    const fixedSize = dv.getUint32(p(stsz) + 4)
    const count = dv.getUint32(p(stsz) + 8)
    const sizes = Array.from({ length: count }, (_, i) => (fixedSize || dv.getUint32(p(stsz) + 12 + i * 4)))
    const nChunks = dv.getUint32(p(stco) + 4)
    const chunkOff = Array.from({ length: nChunks }, (_, i) => stco.type === 'co64' ? Number(dv.getBigUint64(p(stco) + 8 + i * 8)) : dv.getUint32(p(stco) + 8 + i * 4))
    const nRuns = dv.getUint32(p(stsc) + 4)
    const runs = Array.from({ length: nRuns }, (_, i) => ({ first: dv.getUint32(p(stsc) + 8 + i * 12), per: dv.getUint32(p(stsc) + 12 + i * 12) }))
    // File offset of every sample.
    const offsets: number[] = []
    let s = 0
    for (let c = 0; c < nChunks && s < count; c++) {
      let per = runs[0]?.per ?? 1
      for (const r of runs) if (r.first - 1 <= c) per = r.per
      let o = chunkOff[c]
      for (let k = 0; k < per && s < count; k++) { offsets.push(o); o += sizes[s]; s++ }
    }
    const payloads: Payload[] = []
    for (let i = 0; i < offsets.length; i += 64) {
      const batch = await Promise.all(offsets.slice(i, i + 64).map((o, k) => bytesOf(file, o, o + sizes[i + k])))
      for (const b of batch) payloads.push(...readGpmf(b))
    }
    return payloadsToParsed(payloads, 'GoPro MP4')
  }
  throw new ParseError('MP4: no GoPro telemetry track found. Only GoPro cameras with GPS store it (HERO5 Black and later, not HERO12).')
}
