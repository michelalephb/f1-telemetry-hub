// Exports: the lap and corner tables as CSV, and a share card (PNG) drawn on a canvas in the browser.

import { fmtLap, toUnit, type Session, type SpeedUnit } from './analyze.ts'

export function lapsCsv(s: Session, unit: SpeedUnit): string {
  const u = unit === 'mph' ? 'mph' : 'kmh'
  const head = ['lap', 'time_s', 'time', 'valid', 'note', 'distance_m', `top_speed_${u}`, ...s.corners.map((c) => `${c.name}_s`)]
  const rows = s.laps.map((l, i) => [
    l.n, l.time.toFixed(3), fmtLap(l.time), l.valid ? 'yes' : 'no', l.why ?? '', l.dist.toFixed(0), Math.round(toUnit(Math.max(...l.trace.v), unit)),
    ...s.corners.map((_, ci) => s.cornerLaps[i]?.[ci].time.toFixed(3) ?? ''),
  ])
  return [head, ...rows].map((r) => r.join(',')).join('\n')
}

export function cornersCsv(s: Session, unit: SpeedUnit): string {
  const u = unit === 'mph' ? 'mph' : 'kmh'
  const bl = s.best >= 0 ? s.cornerLaps[s.best] : undefined
  const head = ['corner', 'best_lap_time_s', 'best_of_session_s', 'lost_s', `apex_speed_${u}`, 'brake_to_apex_m', 'peak_decel_g']
  const rows = s.corners.map((c, i) => [
    c.name, bl?.[i].time.toFixed(3) ?? '', s.bestSeg[i].time.toFixed(3), bl ? (bl[i].time - s.bestSeg[i].time).toFixed(3) : '',
    bl ? Math.round(toUnit(bl[i].minV, unit)) : '', bl?.[i].brakeDist?.toFixed(0) ?? '', bl?.[i].decelG?.toFixed(2) ?? '',
  ])
  return [head, ...rows].map((r) => r.join(',')).join('\n')
}

/** 1080 x 1350 share card: best lap, ideal lap, the track map and the top three fixes. Returns a PNG blob. */
export async function shareCard(s: Session, unit: SpeedUnit, title: string): Promise<Blob> {
  const W = 1080
  const H = 1350
  const c = document.createElement('canvas')
  c.width = W
  c.height = H
  const g = c.getContext('2d') as CanvasRenderingContext2D
  try { await document.fonts.ready } catch { /* fonts are optional */ }
  g.fillStyle = '#0B0E14'
  g.fillRect(0, 0, W, H)
  const font = (w: number, px: number, fam = 'Inter') => `${w} ${px}px ${fam}, system-ui, sans-serif`
  g.fillStyle = '#C9A96E'
  g.font = font(500, 22, 'JetBrains Mono')
  g.fillText('TRACK DAY DEBRIEF', 72, 96)
  g.fillStyle = '#E8ECF2'
  g.font = font(700, 54, 'Space Grotesk')
  g.fillText(title.slice(0, 32), 72, 162)
  const best = s.best >= 0 ? s.laps[s.best].time : null
  const tiles: [string, string][] = [
    ['BEST LAP', fmtLap(best)],
    ['IDEAL LAP', fmtLap(s.ideal)],
    ['GAP', best !== null && s.ideal !== null ? `${(best - s.ideal).toFixed(3)} s` : 'n/a'],
    ['TOP SPEED', `${Math.round(toUnit(s.topSpeed, unit))} ${unit === 'mph' ? 'mph' : 'km/h'}`],
  ]
  tiles.forEach(([k, v], i) => {
    const x = 72 + i * 236
    g.fillStyle = '#141923'
    g.fillRect(x, 210, 220, 120)
    g.fillStyle = '#93A0B4'
    g.font = font(500, 18)
    g.fillText(k, x + 20, 248)
    g.fillStyle = i === 2 ? '#00E5FF' : '#E8ECF2'
    g.font = font(700, 34, 'JetBrains Mono')
    g.fillText(v, x + 20, 300)
  })
  // Track map
  if (s.best >= 0) {
    const tr = s.laps[s.best].trace
    const minX = Math.min(...tr.x)
    const maxX = Math.max(...tr.x)
    const minY = Math.min(...tr.y)
    const maxY = Math.max(...tr.y)
    const k = Math.min(936 / (maxX - minX), 520 / (maxY - minY))
    const ox = 72 + (936 - (maxX - minX) * k) / 2
    const oy = 380 + (520 - (maxY - minY) * k) / 2
    const P = (x: number, y: number): [number, number] => [ox + (x - minX) * k, oy + (maxY - y) * k]
    g.lineJoin = 'round'
    g.lineCap = 'round'
    g.strokeStyle = '#232D3F'
    g.lineWidth = 22
    g.beginPath()
    tr.x.forEach((x, i) => { const [a, b] = P(x, tr.y[i]); if (i) g.lineTo(a, b); else g.moveTo(a, b) })
    g.stroke()
    g.strokeStyle = '#00E5FF'
    g.lineWidth = 6
    g.stroke()
    s.debrief.forEach((d) => {
      const cn = s.corners[d.corner]
      const [a, b] = P(cn.x, cn.y)
      g.fillStyle = '#C9A96E'
      g.beginPath()
      g.arc(a, b, 14, 0, Math.PI * 2)
      g.fill()
      g.font = font(700, 26, 'JetBrains Mono')
      g.fillText(`${cn.name} ${d.loss.toFixed(2)}s`, a + 22, b + 9)
    })
  }
  // Debrief
  g.fillStyle = '#93A0B4'
  g.font = font(500, 20)
  g.fillText('NEXT SESSION', 72, 960)
  let y = 1000
  for (const d of s.debrief) {
    g.fillStyle = '#C9A96E'
    g.font = font(700, 26, 'JetBrains Mono')
    g.fillText(s.corners[d.corner].name, 72, y)
    g.fillStyle = '#E8ECF2'
    g.font = font(400, 24)
    y = wrap(g, d.text, 160, y, 848, 32)
    g.fillStyle = '#00E5FF'
    g.font = font(500, 20, 'JetBrains Mono')
    g.fillText(`up to ${d.loss.toFixed(2)} s`, 160, y)
    y += 52
    if (y > 1250) break
  }
  g.fillStyle = '#93A0B4'
  g.font = font(500, 18)
  g.fillText('Analysed from my own GPS data · f1telemetryhub.com/trackday', 72, 1300)
  return await new Promise<Blob>((res, rej) => c.toBlob((b) => (b ? res(b) : rej(new Error('PNG export failed'))), 'image/png'))
}

function wrap(g: CanvasRenderingContext2D, text: string, x: number, y: number, maxW: number, lh: number): number {
  const words = text.split(' ')
  let line = ''
  for (const w of words) {
    const t = line ? `${line} ${w}` : w
    if (g.measureText(t).width > maxW && line) { g.fillText(line, x, y); y += lh; line = w } else line = t
  }
  if (line) { g.fillText(line, x, y); y += lh }
  return y
}

type SaveApi = { save(r: { filename: string; data: Blob }): Promise<unknown> }

/** Save a file. Inside a Claude hosted preview the frame cannot download by itself, so it asks the host. */
export async function download(name: string, data: Blob | string, type = 'text/csv'): Promise<void> {
  const blob = typeof data === 'string' ? new Blob([data], { type }) : data
  const host = (globalThis as unknown as { claude?: { use?: (n: string) => Promise<SaveApi | null> } }).claude
  if (host && typeof host.use === 'function') {
    try {
      const api = await host.use('downloads')
      if (api) { await api.save({ filename: name, data: blob }); return }
    } catch (e) {
      if ((e as { code?: string })?.code === 'declined') return
    }
  }
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}
