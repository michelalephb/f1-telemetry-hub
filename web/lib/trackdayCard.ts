// The share card of the track day tool: one 1080 x 1350 image (Instagram portrait) drawn on a canvas from the
// rider's own session: best lap, ideal lap, the map of where time went, the speed trace and the gap curve.
import { delta, fmtLap, N, smooth, type Lap, type Session } from './trackday'

export const CARD = { w: 1080, h: 1350 }
export type Units = { imperial: boolean; v: (kph: number) => number; vu: string; d: (m: number) => number; du: string }
export const units = (imperial: boolean): Units => imperial
  ? { imperial, v: (k) => k / 1.609344, vu: 'mph', d: (m) => m * 3.28084, du: 'ft' }
  : { imperial, v: (k) => k, vu: 'km/h', d: (m) => m, du: 'm' }

export const COL = { bg: '#0B0E14', card: '#141923', line: '#232D3F', ink: '#E8ECF2', mute: '#93A0B4', a: '#00E5FF', b: '#F5B83D', gain: '#10B981', loss: '#EF4444', purple: '#A855F7' }

/** The gap curve as it is drawn: GPS error makes the raw curve jitter by a few thousandths, so it is smoothed over about 2% of the lap. */
export const gap = (a: Lap, b: Lap): number[] => { const d = delta(a, b), m = smooth(d, 6); m[0] = d[0]; m[N] = d[N]; return m }

/** Colour of a stretch of track from the change of the gap across it (seconds lost by lap b per 1% of the lap). */
export function gapColor(slope: number): string {
  const k = Math.min(1, Math.abs(slope) / 0.02)
  if (k < 0.12) return '#4A5568'
  const to = slope > 0 ? [239, 68, 68] : [16, 185, 129], from = [74, 85, 104], f = 0.35 + 0.65 * k
  return `rgb(${from.map((q, i) => Math.round(q + (to[i] - q) * f)).join(',')})`
}
/** The corners where lap b gives away the most time to lap a, biggest first. */
export function losses(s: Session, a: number, b: number) {
  return s.corners.map((c, k) => ({ n: c.n, lost: s.rows[b][k].time - s.rows[a][k].time, ra: s.rows[a][k], rb: s.rows[b][k] })).sort((p, q) => q.lost - p.lost)
}
/** One plain sentence on why the time went, from the three numbers a rider can act on. */
export function reason(l: ReturnType<typeof losses>[number], U: Units): string {
  const { ra, rb } = l
  const brake = ra.brake_m !== null && rb.brake_m !== null ? rb.brake_m - ra.brake_m : 0, apex = ra.vmin - rb.vmin, exit = ra.vexit - rb.vexit
  const score = [brake / 3, apex / 1, exit / 1], top = Math.max(...score)
  if (top < 1) return 'spread through the corner'
  if (score[0] === top) return `on the brakes ${Math.round(U.d(brake))} ${U.du} earlier`
  if (score[1] === top) return `${U.v(apex).toFixed(1)} ${U.vu} slower at the apex`
  return `${U.v(exit).toFixed(1)} ${U.vu} slower on the exit`
}

export function drawCard(cv: HTMLCanvasElement, s: Session, ai: number, bi: number, U: Units, rider: string, track: string, mark = true): void {
  const { w, h } = CARD
  cv.width = w; cv.height = h
  const c = cv.getContext('2d')
  if (!c) return
  const A = s.laps[ai], B = s.laps[bi], d = gap(A, B)
  const head = '"Space Grotesk", Inter, sans-serif', body = 'Inter, system-ui, sans-serif', mono = '"JetBrains Mono", ui-monospace, monospace'
  const text = (t: string, x: number, y: number, font: string, fill: string, align: CanvasTextAlign = 'left', space = 0) => {
    c.font = font; c.fillStyle = fill; c.textAlign = align; c.textBaseline = 'alphabetic'
    if ('letterSpacing' in c) (c as CanvasRenderingContext2D & { letterSpacing: string }).letterSpacing = `${space}px`
    c.fillText(t, x, y)
  }
  const kick = (t: string, x: number, y: number, fill = COL.a, align: CanvasTextAlign = 'left') => text(t.toUpperCase(), x, y, `600 22px ${body}`, fill, align, 4)
  c.fillStyle = COL.bg; c.fillRect(0, 0, w, h)
  const M = 64

  // header: where and who
  kick(track || 'My track day', M, 96)
  if (rider) text(rider, w - M, 96, `500 26px ${body}`, COL.mute, 'right')
  // the lap
  kick('Best lap', M, 168, COL.mute)
  text(fmtLap(A.time), M - 4, 290, `700 132px ${head}`, COL.ink, 'left', -2)
  const stat = (label: string, value: string, unit: string, x: number, y: number) => {
    kick(label, x, y, COL.mute)
    text(value, x, y + 50, `700 44px ${head}`, COL.ink)
    const vw = c.measureText(value).width
    if (unit) text(unit.toUpperCase(), x + vw + 10, y + 50, `600 18px ${body}`, COL.a, 'left', 3)
  }
  const sx = 700
  stat('Ideal lap', fmtLap(s.mini.ideal), '', sx, 168)
  stat('Top speed', U.v(s.top).toFixed(0), U.vu, sx, 262)
  stat('Max lean, estimated', s.maxLean.toFixed(0), 'deg', sx, 356)
  text(`${(A.time - s.mini.ideal).toFixed(3)} s left on the table`, M, 340, `400 26px ${body}`, COL.mute)

  // the map: where lap b lost and gained against the best lap
  const mx = M, my = 420, mw = 470, mh = 400
  const xs = s.line.x, ys = s.line.y
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys)
  const k = Math.min((mw - 40) / (x1 - x0), (mh - 40) / (y1 - y0))
  const px = (i: number) => mx + mw / 2 + (xs[i % N] - (x0 + x1) / 2) * k, py = (i: number) => my + mh / 2 - (ys[i % N] - (y0 + y1) / 2) * k
  c.lineCap = 'round'; c.lineJoin = 'round'
  c.strokeStyle = '#1B2230'; c.lineWidth = 22; c.beginPath()
  for (let i = 0; i <= N; i++) i ? c.lineTo(px(i), py(i)) : c.moveTo(px(i), py(i))
  c.stroke()
  const step = 10
  for (let i = 0; i < N; i += step) {
    c.strokeStyle = gapColor(((d[Math.min(N, i + step)] - d[i]) / step) * (N / 100)); c.lineWidth = 11; c.beginPath(); c.moveTo(px(i), py(i))
    for (let j = 1; j <= step; j++) c.lineTo(px(i + j), py(i + j))
    c.stroke()
  }
  const cxm = mx + mw / 2, cym = my + mh / 2
  for (const q of s.corners) { // corner numbers, pushed outwards from the middle of the map
    const ax = px(q.i), ay = py(q.i), dl = Math.hypot(ax - cxm, ay - cym) || 1
    text(`T${q.n}`, ax + ((ax - cxm) / dl) * 34, ay + ((ay - cym) / dl) * 34 + 8, `600 22px ${body}`, COL.mute, 'center')
  }
  // where the time went
  const L = losses(s, ai, bi).filter((l) => l.lost > 0.005).slice(0, 3)
  const tx = 580
  kick(`Lap ${B.n} against the best`, tx, 452, COL.mute)
  text(`${Math.abs(B.time - A.time).toFixed(3)} s`, tx, 520, `700 60px ${head}`, COL.b)
  L.forEach((l, i) => {
    const y = 590 + i * 84
    text(`T${l.n}`, tx, y, `700 34px ${head}`, COL.ink)
    text(`${l.lost.toFixed(2)} s`, tx + 78, y, `500 34px ${mono}`, COL.loss)
    text(reason(l, U), tx, y + 34, `400 23px ${body}`, COL.mute)
  })
  if (!L.length) text('Nothing between these two laps', tx, 590, `400 26px ${body}`, COL.mute)

  // gap curve and speed trace on one distance axis
  const gx = M, gw = w - 2 * M, X = (i: number) => gx + (i / N) * gw
  const panel = (y: number, ph: number, label: string) => { c.fillStyle = COL.card; c.strokeStyle = COL.line; c.lineWidth = 2; c.beginPath(); c.roundRect(gx - 16, y - 14, gw + 32, ph + 28, 18); c.fill(); c.stroke(); kick(label, gx, y + 16, COL.mute) }
  const dy = 876, dh = 120
  panel(dy, dh, `Gap, s (up: lap ${B.n} loses)`)
  const dlo = Math.min(-0.03, ...d), dhi = Math.max(0.03, ...d), Yd = (v: number) => dy + dh - 10 - ((v - dlo) / (dhi - dlo)) * (dh - 44)
  c.strokeStyle = COL.line; c.lineWidth = 2; c.beginPath(); c.moveTo(gx, Yd(0)); c.lineTo(gx + gw, Yd(0)); c.stroke()
  c.strokeStyle = COL.b; c.lineWidth = 4; c.beginPath(); d.forEach((v, i) => (i ? c.lineTo(X(i), Yd(v)) : c.moveTo(X(i), Yd(v)))); c.stroke()
  const sy = 1046, sh = 190
  panel(sy, sh, `Speed, ${U.vu}`)
  const lo = Math.min(...A.v, ...B.v), hi = Math.max(...A.v, ...B.v), Ys = (v: number) => sy + sh - 30 - ((v - lo) / (hi - lo)) * (sh - 66)
  for (const [lap, col, lw] of [[B, COL.b, 3], [A, COL.a, 4]] as [Lap, string, number][]) {
    c.strokeStyle = col; c.lineWidth = lw; c.beginPath(); lap.v.forEach((v, i) => (i ? c.lineTo(X(i), Ys(v)) : c.moveTo(X(i), Ys(v)))); c.stroke()
  }
  for (const q of s.corners) text(`T${q.n}`, X(q.i), sy + sh + 4, `600 18px ${body}`, COL.mute, 'center')
  // legend and mark
  const fy = 1304
  c.fillStyle = COL.a; c.fillRect(M, fy - 16, 34, 6); text(`Lap ${A.n}  ${fmtLap(A.time)}`, M + 46, fy - 4, `500 24px ${mono}`, COL.ink)
  c.fillStyle = COL.b; c.fillRect(M + 330, fy - 16, 34, 6); text(`Lap ${B.n}  ${fmtLap(B.time)}`, M + 376, fy - 4, `500 24px ${mono}`, COL.ink)
  if (mark) text('TELEMETRY HUB', w - M, fy - 4, `600 20px ${body}`, COL.mute, 'right', 4)
}
