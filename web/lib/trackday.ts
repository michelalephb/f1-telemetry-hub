// Track day telemetry: a rider's own logger file in, the numbers behind the plots out.
// Everything runs in the browser: the file is read on the device and never uploaded.
// No imports: this module is also run by the node tests.

export const G = 9.80665
export const N = 600 // points on a lap
export const MINI = 20 // mini sectors

export type Sample = { t: number; x: number; y: number; v: number } // seconds, metres, metres, km/h
export type Parsed = { samples: Sample[]; lap: number[] | null; speedFrom: 'file' | 'gps'; speedUnit: string; columns: string[] }
export type RawLap = { n: number; t: number[]; x: number[]; y: number[]; v: number[] }
export type Lap = {
  n: number // lap number in the session, from 1
  time: number // seconds
  len: number // metres
  t: number[] // N + 1 lap times along the lap, seconds
  v: number[] // N speeds, km/h
  x: number[]
  y: number[]
  g: number[] // N, braking and drive in g (negative = braking)
  lean: number[] // N, degrees, estimated from speed and the radius of the line
}
export type Corner = { n: number; i: number; prev: number; z0: number; z1: number; vmin: number } // prev: apex of the corner before (may be below 0)
export type CornerRow = { n: number; brake_m: number | null; vmin: number; vexit: number; time: number; lean: number }
export type Session = {
  laps: Lap[]
  best: number // index into laps
  len: number
  line: { x: number[]; y: number[] } // mean line of the session
  corners: Corner[]
  rows: CornerRow[][] // per lap, per corner
  mini: { times: number[][]; best: number[]; ideal: number } // seconds per lap per mini sector
  top: number // km/h
  maxLean: number
  note: string
}

// ---------------------------------------------------------------- small helpers
const median = (a: number[]) => { const s = [...a].sort((p, q) => p - q); return s.length ? s[Math.floor(s.length / 2)] : NaN }
const lerp = (a: number, b: number, f: number) => a + (b - a) * f
export function smooth(a: number[], k: number, wrap = false): number[] {
  const n = a.length
  return a.map((_, i) => {
    let s = 0, c = 0
    for (let j = -k; j <= k; j++) {
      const q = wrap ? ((i + j) % n + n) % n : i + j
      if (q >= 0 && q < n) { s += a[q]; c++ }
    }
    return s / c
  })
}
/** Value of a (given on the grid 0..a.length-1) at fractional index i; the grid wraps when wrap is set. */
function at(a: number[], i: number, wrap = false): number {
  const n = a.length
  if (wrap) i = ((i % n) + n) % n
  const k = Math.max(0, Math.min(n - 1, Math.floor(i))), f = i - k
  const q = wrap ? (k + 1) % n : Math.min(n - 1, k + 1)
  return lerp(a[k], a[q], f)
}
export const fmtLap = (s: number) => `${Math.floor(s / 60)}:${(s % 60).toFixed(3).padStart(6, '0')}`

// ---------------------------------------------------------------- reading a logger file
const key = (s: string) => s.toLowerCase().replace(/[(\[].*?[)\]]/g, '').replace(/[^a-z0-9]/g, '')
const IS = {
  time: (k: string) => /^(time|times|timestamp|utc|utctime|elapsedtime|sessiontime|t|ts|gpstime)$/.test(k),
  lat: (k: string) => /^(gps)?(lat|latitude)(deg|degrees)?$/.test(k),
  lon: (k: string) => /^(gps)?(lon|lng|long|longitude)(deg|degrees)?$/.test(k),
  x: (k: string) => /^(x|xm|posx)$/.test(k),
  y: (k: string) => /^(y|ym|posy)$/.test(k),
  speed: (k: string) => /^(gps)?(speed|velocity|spd)(gps)?(kph|kmh|mph|ms|mps)?$/.test(k),
  lap: (k: string) => /^(lap|lapnumber|lapno|lapnum|laps)$/.test(k),
}
function toSeconds(c: string): number {
  c = c.trim().replace(/^"|"$/g, '')
  if (c === '') return NaN
  if (/^-?\d+(\.\d+)?$/.test(c)) { const v = Number(c); return v > 1e11 ? v / 1000 : v } // epoch milliseconds
  const m = c.match(/^(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)$/) // H:MM:SS.s or MM:SS.s
  if (m) return Number(m[1] ?? 0) * 3600 + Number(m[2]) * 60 + Number(m[3])
  const d = Date.parse(c)
  return Number.isNaN(d) ? NaN : d / 1000
}

const cell = (c: string | undefined) => (c ?? '').trim().replace(/^"|"$/g, '')

/** Common end of every reader: positions in metres, one clean time base, speed in km/h whatever the file used. */
function finish(rows: { t: number; a: number; b: number; v: number; lap: number }[], geo: boolean, hasSpeed: boolean, hasLap: boolean, columns: string[]): Parsed {
  if (rows.length < 200) throw new Error(`Only ${rows.length} usable rows. A session needs at least 200 samples with time and position.`)
  const t0 = rows[0].t
  let xs: number[], ys: number[]
  if (geo) { // degrees to flat metres around the middle of the session
    const lat0 = rows.reduce((s, r) => s + r.a, 0) / rows.length, lon0 = rows.reduce((s, r) => s + r.b, 0) / rows.length
    const R = 6371000, rad = Math.PI / 180
    xs = rows.map((r) => (r.b - lon0) * rad * R * Math.cos(lat0 * rad)); ys = rows.map((r) => (r.a - lat0) * rad * R)
  } else { xs = rows.map((r) => r.b); ys = rows.map((r) => r.a) }
  const ts = rows.map((r) => r.t - t0)
  const gps = smooth(ts.map((_, i) => { // speed from the positions, m/s
    const p = Math.max(0, i - 1), q = Math.min(ts.length - 1, i + 1)
    return Math.hypot(xs[q] - xs[p], ys[q] - ys[p]) / Math.max(1e-6, ts[q] - ts[p])
  }), 2)
  // the unit of the speed column is read from the data itself: its ratio to the speed the positions give
  let speedFrom: 'file' | 'gps' = 'gps', speedUnit = 'from positions', f = 0
  if (hasSpeed) {
    const r = median(rows.map((q, i) => (gps[i] > 8 && Number.isFinite(q.v) ? q.v / gps[i] : NaN)).filter(Number.isFinite))
    if (r > 0.85 && r < 1.18) { f = 3.6; speedUnit = 'm/s' } else if (r > 3.1 && r < 4.2) { f = 1; speedUnit = 'km/h' } else if (r > 1.9 && r < 2.6) { f = 1.609344; speedUnit = 'mph' }
    if (f) speedFrom = 'file'
  }
  const samples = rows.map((r, i) => ({ t: ts[i], x: xs[i], y: ys[i], v: f && Number.isFinite(r.v) ? r.v * f : gps[i] * 3.6 }))
  const lap = hasLap && rows.some((r) => Number.isFinite(r.lap)) ? rows.map((r) => r.lap) : null
  return { samples, lap, speedFrom, speedUnit, columns }
}

/** Reads a CSV from a lap timer or phone app: time and position are needed, speed and a lap column are used when present. */
export function parseCsv(text: string): Parsed {
  const lines = text.split(/\r?\n/)
  let head = -1, sep = ','
  for (let i = 0; i < Math.min(60, lines.length) && head < 0; i++) {
    for (const s of [',', ';', '\t']) {
      const k = lines[i].split(s).map((c) => key(cell(c)))
      if (k.some(IS.time) && ((k.some(IS.lat) && k.some(IS.lon)) || (k.some(IS.x) && k.some(IS.y)))) { head = i; sep = s; break }
    }
  }
  if (head < 0) throw new Error('No header row with time and position found. The file needs columns for time, latitude and longitude.')
  const names = lines[head].split(sep).map(cell)
  const k = names.map(key)
  const col = (f: (k: string) => boolean) => k.findIndex(f)
  const ct = col(IS.time), clat = col(IS.lat), clon = col(IS.lon), cx = col(IS.x), cy = col(IS.y), cv = col(IS.speed), cl = col(IS.lap)
  const geo = clat >= 0 && clon >= 0
  const rows: { t: number; a: number; b: number; v: number; lap: number }[] = []
  for (let i = head + 1; i < lines.length; i++) {
    if (!lines[i]) continue
    const c = lines[i].split(sep).map(cell)
    const ca = c[geo ? clat : cy] ?? '', cb = c[geo ? clon : cx] ?? ''
    const t = toSeconds(c[ct] ?? ''), a = Number(ca), b = Number(cb)
    if (ca === '' || cb === '' || !Number.isFinite(t) || !Number.isFinite(a) || !Number.isFinite(b)) continue // unit rows, gaps
    if (geo && a === 0 && b === 0) continue // no fix
    if (rows.length && t <= rows[rows.length - 1].t) continue
    rows.push({ t, a, b, v: cv >= 0 && c[cv] !== '' ? Number(c[cv]) : NaN, lap: cl >= 0 && c[cl] !== '' ? Number(c[cl]) : NaN })
  }
  return finish(rows, geo, cv >= 0, cl >= 0, names)
}

/** Reads a Racelogic .vbo file (RaceBox, RaceChrono, TrackAddict and Harry's LapTimer export it): time as HHMMSS.SS,
 *  latitude and longitude in minutes with west positive, velocity in km/h. Written from the published file structure. */
export function parseVbo(text: string): Parsed {
  const lines = text.split(/\r?\n/)
  const ic = lines.findIndex((l) => l.trim().toLowerCase() === '[column names]'), id = lines.findIndex((l) => l.trim().toLowerCase() === '[data]')
  if (ic < 0 || id < 0) throw new Error('This .vbo file has no [column names] and [data] sections.')
  const names = lines[ic + 1].trim().split(/\s+/)
  const ct = names.indexOf('time'), clat = names.indexOf('lat'), clon = names.indexOf('long'), cv = names.indexOf('velocity')
  if (ct < 0 || clat < 0 || clon < 0) throw new Error('This .vbo file has no time, lat and long columns.')
  const rows: { t: number; a: number; b: number; v: number; lap: number }[] = []
  let day = 0
  for (let i = id + 1; i < lines.length; i++) {
    const c = lines[i].trim().split(/\s+/)
    if (c.length < names.length) continue
    const hms = Number(c[ct]), a = Number(c[clat]) / 60, b = -Number(c[clon]) / 60
    if (!Number.isFinite(hms) || !Number.isFinite(a) || !Number.isFinite(b) || (a === 0 && b === 0)) continue
    let t = Math.floor(hms / 10000) * 3600 + (Math.floor(hms / 100) % 100) * 60 + (hms % 100) + day
    if (rows.length && t < rows[rows.length - 1].t - 43200) { day += 86400; t += 86400 } // past midnight UTC
    if (rows.length && t <= rows[rows.length - 1].t) continue
    rows.push({ t, a, b, v: cv >= 0 ? Number(c[cv]) : NaN, lap: NaN })
  }
  return finish(rows, true, cv >= 0, false, names)
}

/** Any supported file: .vbo by its sections, everything else as CSV. */
export const parseFile = (text: string): Parsed => (/^\[column names\]\s*$/im.test(text) ? parseVbo(text) : parseCsv(text))

// ---------------------------------------------------------------- finding the laps
/** Splits a session into laps: by the file's lap column, or at a line the tool places itself on the fastest straight. */
export function splitLaps(S: Sample[], lapCol: number[] | null = null): { laps: RawLap[]; how: string } {
  const out: RawLap[] = []
  if (lapCol) {
    let a = 0
    for (let i = 1; i <= S.length; i++) {
      if (i === S.length || lapCol[i] !== lapCol[a]) {
        if (i - a > 50 && Number.isFinite(lapCol[a])) {
          const j = Math.min(S.length - 1, i) // the first sample of the next lap closes this one
          const seg = S.slice(a, j + 1)
          out.push({ n: out.length + 1, t: seg.map((s) => s.t - seg[0].t), x: seg.map((s) => s.x), y: seg.map((s) => s.y), v: seg.map((s) => s.v) })
        }
        a = i
      }
    }
    return { laps: out, how: 'laps from the file' }
  }
  const v = smooth(S.map((s) => s.v), 5)
  let i0 = 0
  for (let i = 10; i < S.length - 10; i++) if (v[i] > v[i0]) i0 = i
  let lo = i0 // back down the straight to the exit of the corner before it
  while (lo > 10 && v[lo - 1] <= v[lo] + 0.3) lo--
  let run = 0
  const dist: number[] = [0]
  for (let i = lo + 1; i <= i0; i++) { run += Math.hypot(S[i].x - S[i - 1].x, S[i].y - S[i - 1].y); dist.push(run) }
  let im = lo
  while (im < i0 && dist[im - lo] < run * 0.5) im++ // the line: half way down that straight
  const k = 4, a = Math.max(0, im - k), b = Math.min(S.length - 1, im + k)
  const hl = Math.hypot(S[b].x - S[a].x, S[b].y - S[a].y) || 1
  const hx = (S[b].x - S[a].x) / hl, hy = (S[b].y - S[a].y) / hl, px = S[im].x, py = S[im].y
  const along = (s: Sample) => (s.x - px) * hx + (s.y - py) * hy, across = (s: Sample) => -(s.x - px) * hy + (s.y - py) * hx
  const cross: { i: number; f: number }[] = []
  for (let i = 0; i < S.length - 1; i++) {
    const s0 = along(S[i]), s1 = along(S[i + 1])
    if (s0 < 0 && s1 >= 0 && Math.abs(across(S[i])) < 30) {
      const d = Math.hypot(S[i + 1].x - S[i].x, S[i + 1].y - S[i].y) || 1
      if (((S[i + 1].x - S[i].x) * hx + (S[i + 1].y - S[i].y) * hy) / d > 0.5) cross.push({ i, f: -s0 / (s1 - s0) })
    }
  }
  for (let c = 0; c < cross.length - 1; c++) {
    const p = cross[c], q = cross[c + 1]
    const edge = (e: { i: number; f: number }): Sample => ({ t: lerp(S[e.i].t, S[e.i + 1].t, e.f), x: lerp(S[e.i].x, S[e.i + 1].x, e.f), y: lerp(S[e.i].y, S[e.i + 1].y, e.f), v: lerp(S[e.i].v, S[e.i + 1].v, e.f) })
    const seg = [edge(p), ...S.slice(p.i + 1, q.i + 1), edge(q)]
    out.push({ n: c + 1, t: seg.map((s) => s.t - seg[0].t), x: seg.map((s) => s.x), y: seg.map((s) => s.y), v: seg.map((s) => s.v) })
  }
  return { laps: out, how: 'line placed on the fastest straight' }
}

function resample(r: RawLap): { len: number; t: number[]; v: number[]; x: number[]; y: number[] } {
  const d = [0]
  for (let i = 1; i < r.t.length; i++) d.push(d[i - 1] + Math.hypot(r.x[i] - r.x[i - 1], r.y[i] - r.y[i - 1]))
  const len = d[d.length - 1]
  const t: number[] = [], v: number[] = [], x: number[] = [], y: number[] = []
  let j = 0
  for (let k = 0; k <= N; k++) {
    const g = (len * k) / N
    while (j < d.length - 2 && d[j + 1] < g) j++
    const f = d[j + 1] > d[j] ? Math.min(1, Math.max(0, (g - d[j]) / (d[j + 1] - d[j]))) : 0
    t.push(lerp(r.t[j], r.t[j + 1], f))
    if (k < N) { v.push(lerp(r.v[j], r.v[j + 1], f)); x.push(lerp(r.x[j], r.x[j + 1], f)); y.push(lerp(r.y[j], r.y[j + 1], f)) }
  }
  return { len, t, v, x, y }
}

/** Speed minima that stand out by at least `drop` km/h from the speed on both sides (the lap wraps). */
export function findCorners(v: number[], drop: number, gap: number): number[] {
  const n = v.length, found: { i: number; p: number }[] = []
  for (let i = 0; i < n; i++) {
    if (!(v[i] <= v[(i - 1 + n) % n] && v[i] < v[(i + 1) % n])) continue
    let l = v[i], r = v[i]
    for (let s = 1; s < n; s++) { const q = v[(i - s + n) % n]; if (q < v[i]) break; if (q > l) l = q }
    for (let s = 1; s < n; s++) { const q = v[(i + s) % n]; if (q < v[i]) break; if (q > r) r = q }
    const p = Math.min(l, r) - v[i]
    if (p >= drop) found.push({ i, p })
  }
  found.sort((a, b) => b.p - a.p)
  const keep: number[] = []
  for (const c of found) if (keep.every((q) => Math.min(Math.abs(q - c.i), n - Math.abs(q - c.i)) >= gap)) keep.push(c.i)
  return keep.sort((a, b) => a - b)
}

// ---------------------------------------------------------------- the session
/** Laps on one distance grid, the corners of the best lap, brake points, lean, mini sectors and the ideal lap. */
export function analyse(raw: RawLap[], how = ''): Session {
  const all = raw.filter((r) => r.t.length > 30).map((r) => ({ r, s: resample(r) }))
  if (!all.length) throw new Error('No complete lap found. The session needs at least two passes of the same line.')
  const fast = Math.min(...all.map((a) => a.s.t[N])), mid = median(all.map((a) => a.s.len))
  // a lap counts when it is within 30% of the best and as long as the others (pit laps and cut laps are left out)
  const ok = all.filter((a) => a.s.t[N] <= fast * 1.3 && Math.abs(a.s.len - mid) < 0.04 * mid)
  if (!ok.length) throw new Error('No clean lap found in this session.')
  const len = median(ok.map((a) => a.s.len)), step = len / N
  // the line of the session: the mean of every clean lap (GPS error averages out), then its curvature
  const lx = smooth(ok[0].s.x.map((_, i) => ok.reduce((s, a) => s + a.s.x[i], 0) / ok.length), 3, true)
  const ly = smooth(ok[0].s.y.map((_, i) => ok.reduce((s, a) => s + a.s.y[i], 0) / ok.length), 3, true)
  const head = lx.map((_, i) => Math.atan2(ly[(i + 2) % N] - ly[(i - 2 + N) % N], lx[(i + 2) % N] - lx[(i - 2 + N) % N]))
  const kap = smooth(head.map((_, i) => {
    let d = head[(i + 2) % N] - head[(i - 2 + N) % N]
    while (d > Math.PI) d -= 2 * Math.PI
    while (d < -Math.PI) d += 2 * Math.PI
    return Math.abs(d) / (4 * step)
  }), 3, true)
  const laps: Lap[] = ok.map(({ r, s }) => {
    const v = smooth(s.v, 1, true)
    const g = smooth(v.map((_, i) => {
      const p = Math.max(0, i - 2), q = Math.min(N - 1, i + 2)
      return (v[q] - v[p]) / 3.6 / Math.max(1e-6, s.t[q] - s.t[p]) / G
    }), 2)
    const lean = v.map((q, i) => Math.min(64, (Math.atan(((q / 3.6) ** 2 * kap[i]) / G) * 180) / Math.PI))
    return { n: r.n, time: s.t[N], len: s.len, t: s.t, v, x: s.x, y: s.y, g, lean }
  })
  const best = laps.reduce((b, l, i) => (l.time < laps[b].time ? i : b), 0)
  const B = laps[best], top = Math.max(...laps.map((l) => Math.max(...l.v)))
  const vs = smooth(B.v, 4, true)
  const apex = findCorners(vs, Math.max(0.08 * top, 8), Math.round(0.025 * N)).map((i) => {
    let p = i, q = i // a long corner holds its lowest speed for a while: the apex is the middle of that stretch
    while (i - p < N / 10 && vs[((p - 1) % N + N) % N] <= vs[i] + 1) p--
    while (q - i < N / 10 && vs[(q + 1) % N] <= vs[i] + 1) q++
    return (Math.round((p + q) / 2) + N) % N
  }).sort((x, y) => x - y)
  const corners: Corner[] = apex.map((a, k) => {
    const prev = apex[(k - 1 + apex.length) % apex.length] - (k === 0 ? N : 0), next = apex[(k + 1) % apex.length] + (k === apex.length - 1 ? N : 0)
    return { n: k + 1, i: a, prev, z0: Math.max(a - 0.046 * N, (prev + a) / 2), z1: Math.min(a + 0.028 * N, (a + next) / 2), vmin: vs[a] }
  })
  const tAt = (l: Lap, i: number) => { const w = Math.floor(i / N); return at(l.t, i - w * N) + w * l.time }
  const rows = laps.map((l) => corners.map((c): CornerRow => {
    let lo = c.i, vmin = Infinity, lean = 0
    for (let i = Math.round(c.i - 0.015 * N); i <= Math.round(c.i + 0.015 * N); i++) { const q = ((i % N) + N) % N; if (l.v[q] < vmin) { vmin = l.v[q]; lo = i } }
    for (let i = Math.ceil(c.z0); i <= Math.floor(c.z1); i++) lean = Math.max(lean, l.lean[((i % N) + N) % N])
    // brake point: from the top speed since the corner before, the first point where the bike slows at 0.25 g or more
    const from = Math.ceil(c.prev)
    let pk = from
    for (let i = from; i <= lo; i++) if (l.v[((i % N) + N) % N] > l.v[((pk % N) + N) % N]) pk = i
    let bp: number | null = null
    for (let i = pk; i <= lo; i++) {
      const g1 = l.g[((i % N) + N) % N]
      if (g1 < -0.25) { // between two grid points: where the line through them reaches 0.25 g
        const g0 = l.g[(((i - 1) % N) + N) % N]
        bp = i > pk && g0 > -0.25 ? i - (-0.25 - g1) / (g0 - g1) : i
        break
      }
    }
    const big = l.v[((pk % N) + N) % N] - vmin > 0.06 * top
    return { n: c.n, brake_m: bp !== null && big ? (c.i - bp) * step : null, vmin, vexit: l.v[(Math.round(c.i + 0.0185 * N) + N) % N], time: tAt(l, c.z1) - tAt(l, c.z0), lean }
  }))
  const times = laps.map((l) => Array.from({ length: MINI }, (_, s) => l.t[Math.round(((s + 1) * N) / MINI)] - l.t[Math.round((s * N) / MINI)]))
  const bests = Array.from({ length: MINI }, (_, s) => Math.min(...times.map((t) => t[s])))
  return { laps, best, len, line: { x: lx, y: ly }, corners, rows, mini: { times, best: bests, ideal: bests.reduce((a, b) => a + b, 0) }, top,
    maxLean: Math.max(...rows.flat().map((r) => r.lean)), note: how }
}

/** Time lap b loses to lap a along the lap (seconds, N + 1 points): above zero, a is ahead. */
export const delta = (a: Lap, b: Lap): number[] => a.t.map((t, i) => b.t[i] - t)

/** One call for the page: text of a file in, the whole session out. */
export function sessionFromCsv(text: string): { parsed: Parsed; session: Session } {
  const parsed = parseFile(text)
  const { laps, how } = splitLaps(parsed.samples, parsed.lap)
  return { parsed, session: analyse(laps, how) }
}
