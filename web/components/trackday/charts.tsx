'use client'

import { useMemo } from 'react'
import { compareLaps, interp, toUnit, type LapTrace, type Session, type SpeedUnit } from '@/lib/trackday/analyze'

const YOU = '#00E5FF'
const OTHER = '#E8ECF2'
const MARK = '#C9A96E'

/** Speed colour scale for the map: slow corners warm, straights cool. */
function speedColor(f: number): string {
  const stops = [[239, 68, 68], [245, 158, 11], [201, 169, 110], [0, 229, 255], [168, 85, 247]]
  const x = Math.max(0, Math.min(0.9999, f)) * (stops.length - 1)
  const i = Math.floor(x)
  const k = x - i
  const c = stops[i].map((a, j) => Math.round(a + k * (stops[i + 1][j] - a)))
  return `rgb(${c[0]},${c[1]},${c[2]})`
}

/** Best lap drawn from GPS, coloured by speed, corners marked with the time lost there. Click to move the start line. */
export function TrackMap({ s, hover, onPick, unit }: { s: Session; hover: number | null; onPick?: (pointIndex: number) => void; unit: SpeedUnit }) {
  const tr = s.best >= 0 ? s.laps[s.best].trace : null
  const xs = tr ? tr.x : s.points.map((p) => p.x)
  const ys = tr ? tr.y : s.points.map((p) => p.y)
  const vs = tr ? tr.v : s.points.map((p) => p.v)
  const box = useMemo(() => {
    const minX = Math.min(...xs)
    const maxX = Math.max(...xs)
    const minY = Math.min(...ys)
    const maxY = Math.max(...ys)
    const span = Math.max(maxX - minX, maxY - minY)
    const pad = span * 0.06
    const right = span * 0.06
    return { minX: minX - pad, minY: minY - pad, w: maxX - minX + pad + right, h: maxY - minY + 2 * pad }
  }, [xs, ys])
  const vmin = Math.min(...vs)
  const vmax = Math.max(...vs)
  const segs = useMemo(() => {
    const out: { d: string; c: string }[] = []
    const step = Math.max(1, Math.floor(xs.length / 400))
    for (let i = 0; i + step < xs.length; i += step) {
      const j = Math.min(xs.length - 1, i + step)
      out.push({ d: `M${xs[i].toFixed(1)} ${(-ys[i]).toFixed(1)}L${xs[j].toFixed(1)} ${(-ys[j]).toFixed(1)}`, c: speedColor((vs[i] - vmin) / (vmax - vmin || 1)) })
    }
    return out
  }, [xs, ys, vs, vmin, vmax])
  const sw = Math.max(box.w, box.h) / 110
  const bl = s.best >= 0 ? s.cornerLaps[s.best] : undefined
  const hoverPt = hover !== null && tr ? { x: interp(hover * tr.s[tr.s.length - 1], tr.s, tr.x), y: interp(hover * tr.s[tr.s.length - 1], tr.s, tr.y) } : null

  const click = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!onPick) return
    const svg = e.currentTarget
    const pt = svg.createSVGPoint()
    pt.x = e.clientX
    pt.y = e.clientY
    const m = svg.getScreenCTM()
    if (!m) return
    const p = pt.matrixTransform(m.inverse())
    let k = 0
    let d = Infinity
    s.points.forEach((q, i) => { const dd = (q.x - p.x) ** 2 + (-q.y - p.y) ** 2; if (dd < d) { d = dd; k = i } })
    onPick(k)
  }
  return (
    <figure className="m-0">
      <svg viewBox={`${box.minX} ${-box.minY - box.h} ${box.w} ${box.h}`} className={`h-auto w-full ${onPick ? 'cursor-crosshair' : ''}`} role="img"
        aria-label="Track map of the best lap, coloured by speed" onClick={click}>
        <path d={xs.map((x, i) => `${i ? 'L' : 'M'}${x.toFixed(1)} ${(-ys[i]).toFixed(1)}`).join('')} fill="none" stroke="#232D3F" strokeWidth={sw * 2.4} strokeLinejoin="round" />
        {segs.map((q, i) => <path key={i} d={q.d} stroke={q.c} strokeWidth={sw} strokeLinecap="round" fill="none" />)}
        {tr && <StartLine tr={tr} sw={sw} />}
        {s.corners.map((c, i) => {
          const loss = bl ? bl[i].time - s.bestSeg[i].time : 0
          const big = loss >= 0.05
          // Labels on the right half point inwards so they never run off the map.
          const inward = c.x > box.minX + box.w * 0.62
          return (
            <g key={c.n}>
              <circle cx={c.x} cy={-c.y} r={sw * (big ? 2.4 : 1.6)} fill={big ? MARK : '#5D6573'} fillOpacity={0.9} />
              <text x={inward ? c.x - sw * 3 : c.x + sw * 3} y={-c.y + sw * 1.2} textAnchor={inward ? 'end' : 'start'} fontSize={sw * 3.4} fill={big ? MARK : '#93A0B4'} stroke="#141923" strokeWidth={sw * 0.9} paintOrder="stroke" fontFamily="JetBrains Mono, monospace" fontWeight={700}>
                {c.name}{big ? ` ${loss.toFixed(2)}s` : ''}
              </text>
            </g>
          )
        })}
        {hoverPt && <circle cx={hoverPt.x} cy={-hoverPt.y} r={sw * 2} fill={YOU} stroke="#0B0E14" strokeWidth={sw / 2} />}
      </svg>
      <figcaption className="mt-2 flex flex-wrap items-center gap-3 text-xs text-mute">
        <span className="flex items-center gap-1.5"><span className="inline-block h-2 w-10 rounded" style={{ background: 'linear-gradient(90deg,#EF4444,#F59E0B,#C9A96E,#00E5FF,#A855F7)' }} />
          {Math.round(toUnit(vmin, unit))} to {Math.round(toUnit(vmax, unit))} {unit === 'mph' ? 'mph' : 'km/h'}</span>
        <span>Gold: corners where your best lap lost 0.05 s or more.</span>
        {onPick && <span>Click the track to move the start line.</span>}
      </figcaption>
    </figure>
  )
}

function StartLine({ tr, sw }: { tr: LapTrace; sw: number }) {
  const x = tr.x[0]
  const y = tr.y[0]
  const hx = tr.x[Math.min(5, tr.x.length - 1)] - x
  const hy = tr.y[Math.min(5, tr.y.length - 1)] - y
  const d = Math.hypot(hx, hy) || 1
  const nx = (-hy / d) * sw * 4
  const ny = (hx / d) * sw * 4
  return <line x1={x - nx} y1={-(y - ny)} x2={x + nx} y2={-(y + ny)} stroke="#E8ECF2" strokeWidth={sw * 0.8} />
}

/** Speed of two laps against lap distance, with corner marks and the running time difference underneath. */
export function SpeedTrace({ a, b, s, unit, labelA, labelB, hover, onHover }: {
  a: LapTrace; b: LapTrace | null; s: Session; unit: SpeedUnit; labelA: string; labelB: string; hover: number | null; onHover: (f: number | null) => void
}) {
  const W = 1000
  const H = 260
  const DH = 90
  const cmp = useMemo(() => (b ? compareLaps(a, b, 600) : compareLaps(a, a, 600)), [a, b])
  const all = b ? [...cmp.va, ...cmp.vb] : cmp.va
  const vmax = Math.max(...all) * 1.05
  const vmin = Math.max(0, Math.min(...all) * 0.85)
  const X = (f: number) => f * W
  const Y = (v: number) => 10 + (1 - (v - vmin) / (vmax - vmin)) * (H - 30)
  const line = (vs: number[]) => vs.map((v, i) => `${i ? 'L' : 'M'}${X(cmp.f[i]).toFixed(1)} ${Y(v).toFixed(1)}`).join('')
  const dmax = Math.max(0.1, ...cmp.delta.map(Math.abs))
  const DY = (d: number) => DH / 2 - (d / dmax) * (DH / 2 - 6)
  const L = a.s[a.s.length - 1]
  const ticks = useMemo(() => {
    const st = L > 3000 ? 500 : 250
    return Array.from({ length: Math.floor(L / st) + 1 }, (_, i) => i * st)
  }, [L])
  const gridV = useMemo(() => {
    const step = unit === 'mph' ? 25 : 40
    const top = toUnit(vmax, unit)
    const bot = toUnit(vmin, unit)
    const out: number[] = []
    for (let v = Math.ceil(bot / step) * step; v < top; v += step) out.push(v)
    return out
  }, [vmax, vmin, unit])
  const move = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    onHover(Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)))
  }
  const hi = hover === null ? null : Math.round(hover * 600)
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H + DH + 24}`} className="h-auto w-full touch-none" role="img" aria-label={`Speed trace, ${labelA}${b ? ` against ${labelB}` : ''}`}
        onMouseMove={move} onMouseLeave={() => onHover(null)} onTouchMove={(e) => { const t = e.touches[0]; const r = e.currentTarget.getBoundingClientRect(); onHover(Math.max(0, Math.min(1, (t.clientX - r.left) / r.width))) }}>
        {gridV.map((v) => {
          const ms = unit === 'mph' ? v * 0.44704 : v / 3.6
          return <g key={v}><line x1={0} x2={W} y1={Y(ms)} y2={Y(ms)} stroke="#232D3F" /><text x={W - 4} y={Y(ms) - 4} textAnchor="end" fontSize={11} fill="#93A0B4" stroke="#141923" strokeWidth={4} paintOrder="stroke" fontFamily="JetBrains Mono, monospace">{v} {unit === 'mph' ? 'mph' : 'km/h'}</text></g>
        })}
        {s.corners.map((c) => <g key={c.n}><line x1={X(c.apex)} x2={X(c.apex)} y1={8} y2={H - 20} stroke="#232D3F" strokeDasharray="3 4" /><text x={X(c.apex) + 3} y={H - 6} fontSize={11} fill="#93A0B4" fontFamily="JetBrains Mono, monospace">{c.name}</text></g>)}
        {b && <path d={line(cmp.vb)} fill="none" stroke={OTHER} strokeOpacity={0.55} strokeWidth={2} />}
        <path d={line(cmp.va)} fill="none" stroke={YOU} strokeWidth={2.4} />
        {b && (
          <g transform={`translate(0 ${H + 10})`}>
            <rect x={0} y={0} width={W} height={DH} fill="#141923" />
            <line x1={0} x2={W} y1={DY(0)} y2={DY(0)} stroke="#232D3F" />
            <path d={cmp.delta.map((d, i) => `${i ? 'L' : 'M'}${X(cmp.f[i]).toFixed(1)} ${DY(d).toFixed(1)}`).join('')} fill="none" stroke={MARK} strokeWidth={2} />
            <text x={6} y={14} fontSize={11} fill="#93A0B4">{labelA} ahead</text>
            <text x={6} y={DH - 5} fontSize={11} fill="#93A0B4">{labelB} ahead</text>
            <text x={W - 6} y={14} textAnchor="end" fontSize={11} fill={MARK} stroke="#141923" strokeWidth={4} paintOrder="stroke" fontFamily="JetBrains Mono, monospace">gap at the line {Math.abs(cmp.delta[cmp.delta.length - 1]).toFixed(3)} s</text>
          </g>
        )}
        {ticks.map((m) => <text key={m} x={X(m / L)} y={H + DH + 22} fontSize={11} fill="#93A0B4" fontFamily="JetBrains Mono, monospace" textAnchor={m === 0 ? 'start' : 'middle'}>{m} m</text>)}
        {hi !== null && (
          <g>
            <line x1={X(cmp.f[hi])} x2={X(cmp.f[hi])} y1={0} y2={H + DH + 10} stroke="#E8ECF2" strokeOpacity={0.4} />
            <rect x={Math.min(W - 190, X(cmp.f[hi]) + 6)} y={12} width={184} height={b ? 58 : 24} rx={6} fill="#0B0E14" stroke="#232D3F" />
            <text x={Math.min(W - 190, X(cmp.f[hi]) + 6) + 10} y={29} fontSize={12} fill={YOU} fontFamily="JetBrains Mono, monospace">{labelA} {Math.round(toUnit(cmp.va[hi], unit))}</text>
            {b && <text x={Math.min(W - 190, X(cmp.f[hi]) + 6) + 10} y={46} fontSize={12} fill={OTHER} fontFamily="JetBrains Mono, monospace">{labelB} {Math.round(toUnit(cmp.vb[hi], unit))}</text>}
            {b && <text x={Math.min(W - 190, X(cmp.f[hi]) + 6) + 10} y={63} fontSize={12} fill={MARK} fontFamily="JetBrains Mono, monospace">gap {Math.abs(cmp.delta[hi]).toFixed(2)} s</text>}
          </g>
        )}
      </svg>
      <div className="mt-1 flex flex-wrap gap-4 text-xs text-mute">
        <span className="flex items-center gap-1.5"><span className="inline-block h-0.5 w-5" style={{ background: YOU }} />{labelA}</span>
        {b && <span className="flex items-center gap-1.5"><span className="inline-block h-0.5 w-5 opacity-60" style={{ background: OTHER }} />{labelB}</span>}
        {b && <span className="flex items-center gap-1.5"><span className="inline-block h-0.5 w-5" style={{ background: MARK }} />Running gap</span>}
      </div>
    </div>
  )
}
