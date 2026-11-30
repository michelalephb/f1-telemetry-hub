// Garmin FIT reader, just enough for track work: record messages (position, speed, altitude, time) and the
// device from file_id. Follows the FIT protocol: definition messages, normal and compressed timestamp headers,
// developer fields skipped by size, both byte orders.

import { ParseError, type Fix, type Parsed } from './types.ts'
import { finalize } from './clean.ts'

const FIT_EPOCH = 631065600 // 1989-12-31T00:00:00Z in Unix seconds
const SEMI = 180 / 2 ** 31

type FieldDef = { num: number; size: number; base: number }
type Def = { global: number; little: boolean; fields: FieldDef[]; devSize: number }

const MANUFACTURER: Record<number, string> = { 1: 'Garmin', 2: 'Garmin', 15: 'Garmin', 13: 'Dynastream', 23: 'Suunto', 32: 'Wahoo', 255: 'Development', 294: 'Coros', 265: 'Strava', 289: 'Hammerhead' }

export function parseFit(buf: ArrayBuffer): Parsed {
  const dv = new DataView(buf)
  if (buf.byteLength < 14) throw new ParseError('FIT: file too short.')
  const hsize = dv.getUint8(0)
  const dataSize = dv.getUint32(4, true)
  const sig = String.fromCharCode(dv.getUint8(8), dv.getUint8(9), dv.getUint8(10), dv.getUint8(11))
  if (sig !== '.FIT') throw new ParseError('FIT: missing .FIT signature.')
  const end = Math.min(buf.byteLength, hsize + dataSize)
  const defs = new Map<number, Def>()
  const out: Fix[] = []
  let p = hsize
  let lastTs = 0
  let device: string | undefined

  const read = (off: number, size: number, base: number, little: boolean): number | undefined => {
    const t = base & 0x1f
    switch (t) {
      case 0x00: case 0x02: case 0x0a: case 0x0d: { const v = dv.getUint8(off); return v === 0xff ? undefined : v } // enum, uint8, uint8z, byte
      case 0x01: { const v = dv.getInt8(off); return v === 0x7f ? undefined : v }
      case 0x03: { const v = dv.getInt16(off, little); return v === 0x7fff ? undefined : v }
      case 0x04: case 0x0b: { const v = dv.getUint16(off, little); return v === 0xffff || (t === 0x0b && v === 0) ? undefined : v }
      case 0x05: { const v = dv.getInt32(off, little); return v === 0x7fffffff ? undefined : v }
      case 0x06: case 0x0c: { const v = dv.getUint32(off, little); return v === 0xffffffff || (t === 0x0c && v === 0) ? undefined : v }
      case 0x08: { const v = dv.getFloat32(off, little); return Number.isFinite(v) ? v : undefined }
      default: return size === 1 ? dv.getUint8(off) : undefined
    }
  }

  while (p < end) {
    const h = dv.getUint8(p)
    p += 1
    if (h & 0x80) {
      // Compressed timestamp header: a data message whose timestamp is the low 5 bits.
      const local = (h >> 5) & 0x03
      const offset = h & 0x1f
      let ts = (lastTs & ~0x1f) + offset
      if (offset < (lastTs & 0x1f)) ts += 0x20
      lastTs = ts
      const def = defs.get(local)
      if (!def) throw new ParseError('FIT: data before its definition (corrupt file).')
      p = readData(def, p, ts)
    } else if (h & 0x40) {
      const local = h & 0x0f
      const dev = (h & 0x20) !== 0
      const little = dv.getUint8(p + 1) === 0
      const global = dv.getUint16(p + 2, little)
      const n = dv.getUint8(p + 4)
      p += 5
      const fields: FieldDef[] = []
      for (let i = 0; i < n; i++) { fields.push({ num: dv.getUint8(p), size: dv.getUint8(p + 1), base: dv.getUint8(p + 2) }); p += 3 }
      let devSize = 0
      if (dev) {
        const m = dv.getUint8(p)
        p += 1
        for (let i = 0; i < m; i++) { devSize += dv.getUint8(p + 1); p += 3 }
      }
      defs.set(local, { global, little, fields, devSize })
    } else {
      const def = defs.get(h & 0x0f)
      if (!def) throw new ParseError('FIT: data before its definition (corrupt file).')
      p = readData(def, p, undefined)
    }
  }

  function readData(def: Def, start: number, compressedTs: number | undefined): number {
    let off = start
    const v: Record<number, number | undefined> = {}
    for (const f of def.fields) {
      if (off + f.size > buf.byteLength) throw new ParseError('FIT: file ends inside a record (truncated upload?).')
      v[f.num] = read(off, f.size, f.base, def.little)
      off += f.size
    }
    off += def.devSize
    if (v[253] !== undefined) lastTs = v[253] as number
    const ts = v[253] ?? compressedTs
    if (def.global === 0 && v[1] !== undefined) device = MANUFACTURER[v[1] as number] ?? `manufacturer ${v[1]}`
    if (def.global === 20 && ts !== undefined && v[0] !== undefined && v[1] !== undefined) {
      const speed = v[73] !== undefined ? (v[73] as number) / 1000 : v[6] !== undefined ? (v[6] as number) / 1000 : undefined
      const alt = v[78] !== undefined ? (v[78] as number) / 5 - 500 : v[2] !== undefined ? (v[2] as number) / 5 - 500 : undefined
      out.push({ t: ts + FIT_EPOCH, lat: (v[0] as number) * SEMI, lon: (v[1] as number) * SEMI, v: speed, alt })
    }
    return off
  }

  if (!out.length) throw new ParseError('FIT: no GPS records in this file (indoor activity, or GPS was off).')
  const notes: string[] = []
  const gaps = out.slice(1).filter((f, i) => f.t - out[i].t > 1.5).length
  if (gaps > out.length * 0.2) notes.push('This FIT file was recorded in smart recording mode (irregular gaps). Set the device to 1 second recording for track days.')
  return finalize(out, 'Garmin FIT', { speedUnit: 1, device, notes })
}
