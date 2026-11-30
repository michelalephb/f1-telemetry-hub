'use client'

// Lap against lap, laid out like the F1 compare page (components/CompareView.tsx): two pickers, a verdict,
// corner chips that zoom everything to one corner, a track map with both riders, stacked traces against
// distance and side by side corner cards. GPS has no throttle, brake or gear, so the lower panels are
// longitudinal g (braking below zero) and an estimated lean angle, both derived in lib/trackday/channels.ts.
// Kept separate from the F1 component on purpose so the live F1 page cannot be affected.

import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { cornerOnLap, fmtLap, interp, toUnit, type Corner, type Session, type SpeedUnit } from '@/lib/trackday/analyze'
import { channelsUsable, lapChannels, type Channels } from '@/lib/trackday/channels'

const CA = '#00E5FF'
const CB = '#A855F7'
const WIN_BEFORE = 250
const WIN_AFTER = 150

type Rider = { id: 'me' | 'friend'; label: string; s: Session }
type Pick = { rider: 'me' | 'friend'; lap: number }
type Side = { code: string; color: string; rider: Rider; lapIdx: number; ch: Channels; time: number }

function defaults(me: Session, friend: Session | null): [Pick, Pick] | null {
  const ranked = me.laps.map((l, i) => ({ l, i })).filter((x) => x.l.valid).sort((a, b) => a.l.time - b.l.time)
  if (!ranked.length) return null
  const a: Pick = { rider: 'me', lap: ranked[0].i }
  if (friend && friend.best >= 0) return [a, { rider: 'friend', lap: friend.best }]
  if (ranked[1]) return [a, { rider: 'me', lap: ranked[1].i }]
  const other = me.laps.findIndex((_, i) => i !== a.lap)
  return other >= 0 ? [a, { rider: 'me', lap: other }] : null
}

export default function LapCompare({ me, friend, unit, focusLap }: { me: Session; friend: Session | null; unit: SpeedUnit; focusLap?: { lap: number; k: number } | null }) {
  const riders = useMemo<Rider[]>(() => [{ id: 'me', label: 'You', s: me }, ...(friend ? [{ id: 'friend' as const, label: 'Friend', s: friend }] : [])], [me, friend])
  const init = useMemo(() => defaults(me, friend), [me, friend])
  const [pa, setPa] = useState<Pick | null>(init?.[0] ?? null)
  const [pb, setPb] = useState<Pick | null>(init?.[1] ?? null)
  const [corner, setCorner] = useState<number | null>(null)
  const [hoverD, setHoverD] = useState<number | null>(null)
  useEffect(() => { setPa(init?.[0] ?? null); setPb(init?.[1] ?? null); setCorner(null) }, [init])
  // "compare" in the laps table: that lap of yours against your best.
  useEffect(() => { if (focusLap) { setPa({ rider: 'me', lap: Math.max(0, me.best) }); setPb({ rider: 'me', lap: focusLap.lap }) } }, [focusLap, me.best])

  const side = (p: Pick | null, color: string): Side | null => {
    if (!p) return null
    const rider = riders.find((r) => r.id === p.rider)
    const lap = rider?.s.laps[p.lap]
    if (!rider || !lap) return null
    return { code: `${rider.label} L${lap.n}`, color, rider, lapIdx: p.lap, ch: lapChannels(lap.trace), time: lap.time }
  }
  const a = useMemo(() => side(pa, CA), [pa, riders]) // eslint-disable-line react-hooks/exhaustive-deps
  const b = useMemo(() => side(pb, CB), [pb, riders]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!a || !b) return <p className="text-sm text-mute">Two laps are needed to compare. This file has fewer than two complete laps.</p>

  const L = a.ch.L
  const corners = me.corners
  const sel = corner === null ? null : corners[corner] ?? null
  const apexM = sel ? sel.apex * L : 0
  const range: [number, number] = sel ? [Math.max(0, apexM - WIN_BEFORE), Math.min(L, apexM + WIN_AFTER)] : [0, L]
  const showG = channelsUsable(a.rider.s.quality.rateHz) && channelsUsable(b.rider.s.quality.rateHz)

  // Gap on A's distance grid: B's time at the same fraction of its own lap, minus A's. Above 0: A ahead.
  const gap = a.ch.s.map((d, i) => interp((d / L) * b.ch.L, b.ch.s, b.ch.t) - a.ch.t[i])
  const final = b.time - a.time
  const ahead = final > 0 ? a : b
  const winT = (sd: Side) => { const f0 = range[0] / L, f1 = range[1] / L; return interp(f1 * sd.ch.L, sd.ch.s, sd.ch.t) - interp(f0 * sd.ch.L, sd.ch.s, sd.ch.t) }

  return (
    <div className="flex flex-col gap-4">
      {/* pickers */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {([[a, pa, setPa, 'A'], [b, pb, setPb, 'B']] as const).map(([sd, p, set, k]) => (
          <div key={k} className="rounded-xl border bg-card p-3" style={{ borderColor: sd.color }}>
            <div className="text-xs uppercase tracking-widest" style={{ color: sd.color }}>Lap {k}</div>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <select aria-label={`Rider ${k}`} value={p!.rider} className="min-h-11 rounded-lg border border-line bg-bg px-2 font-head text-lg font-bold"
                onChange={(e) => { const r = riders.find((x) => x.id === e.target.value)!; set({ rider: r.id, lap: Math.max(0, r.s.best) }) }}>
                {riders.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
              </select>
              <select aria-label={`Lap ${k}`} value={p!.lap} className="num min-h-11 rounded-lg border border-line bg-bg px-2 text-sm"
                onChange={(e) => set({ rider: p!.rider, lap: Number(e.target.value) })}>
                {sd.rider.s.laps.map((l, i) => <option key={i} value={i}>L{l.n} · {fmtLap(l.time)}{i === sd.rider.s.best ? ' · best' : l.valid ? '' : ' · slow'}</option>)}
              </select>
            </div>
          </div>
        ))}
      </div>

      {/* verdict */}
      <div className="rounded-xl border border-line bg-card px-4 py-3 text-sm">
        <span className="font-semibold" style={{ color: ahead.color }}>{ahead.code}</span> is{' '}
        <span className="num font-semibold">{Math.abs(final).toFixed(3)} s</span> faster over the lap ({a.code} {fmtLap(a.time)} vs {b.code} {fmtLap(b.time)}).
        {sel && <CornerVerdict a={a} b={b} c={sel} ta={winT(a)} tb={winT(b)} unit={unit} />}
      </div>

      {/* corner chips */}
      <div className="flex flex-wrap gap-2" role="group" aria-label="Zoom to corner">
        <Chip on={corner === null} onClick={() => setCorner(null)}>Full lap</Chip>
        {corners.map((c, i) => <Chip key={c.n} on={corner === i} onClick={() => setCorner(i)}>{c.name}</Chip>)}
      </div>

      <div className="flex flex-wrap gap-4">
        <section className="min-w-0 flex-[1_1_300px] rounded-xl border border-line bg-card p-3">
          <TrackMap a={a} b={b} corners={corners} range={range} hoverD={hoverD} sel={corner} />
          {sel && <CornerCards a={a} b={b} c={sel} ta={winT(a)} tb={winT(b)} unit={unit} />}
        </section>
        <section className="min-w-0 flex-[999_1_520px] rounded-xl border border-line bg-card p-3">
          <Traces a={a} b={b} gap={gap} corners={corners} range={range} zoomApex={sel ? apexM : null} hoverD={hoverD} setHoverD={setHoverD} unit={unit} showG={showG} />
        </section>
      </div>
      <p className="text-xs text-mute">
        Laps are lined up by fraction of the lap, so a slightly longer line does not shift the corners. Gap above zero means {a.code} is ahead at that point.
        {showG ? ' Longitudinal g and lean angle are estimated from GPS speed and path; lean assumes the rider in line with the bike.' : ' Braking and lean charts need a 5 Hz or faster logger.'}
        {sel ? ` Corner view runs from ${WIN_BEFORE} m before to ${WIN_AFTER} m after the apex.` : ''}
      </p>
    </div>
  )
}

function Chip({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-pressed={on} onClick={onClick}
      className={`num min-h-11 min-w-11 rounded-lg border px-3 text-sm ${on ? 'border-ink bg-ink font-bold text-bg' : 'border-line text-ink/80 hover:border-mute'}`}>
      {children}
    </button>
  )
}

const spd = (ms: number | null | undefined, u: SpeedUnit) => (ms == null || !Number.isFinite(ms) ? '—' : `${Math.round(toUnit(ms, u))}`)

function CornerVerdict({ a, b, c, ta, tb, unit }: { a: Side; b: Side; c: Corner; ta: number; tb: number; unit: SpeedUnit }) {
  const d = tb - ta
  const w = d > 0 ? a : b
  const ma = cornerOnLap(a.rider.s.laps[a.lapIdx].trace, c)
  const mb = cornerOnLap(b.rider.s.laps[b.lapIdx].trace, c)
  const dv = toUnit(ma.minV, unit) - toUnit(mb.minV, unit)
  return (
    <span>
      {' '}Through {c.name}: <span className="font-semibold" style={{ color: w.color }}>{w.code}</span> gains <span className="num font-semibold">{Math.abs(d).toFixed(3)} s</span>
      {Number.isFinite(dv) && Math.abs(dv) >= 1 && <>, with <span className="num">{Math.abs(dv).toFixed(0)} {unit === 'mph' ? 'mph' : 'km/h'}</span> more minimum speed for {dv > 0 ? a.code : b.code}</>}.
    </span>
  )
}

function CornerCards({ a, b, c, ta, tb, unit }: { a: Side; b: Side; c: Corner; ta: number; tb: number; unit: SpeedUnit }) {
  const ma = cornerOnLap(a.rider.s.laps[a.lapIdx].trace, c)
  const mb = cornerOnLap(b.rider.s.laps[b.lapIdx].trace, c)
  const u = unit === 'mph' ? ' mph' : ' km/h'
  const m = (v: number | null) => (v == null ? 'no braking' : `${Math.round(v)} m`)
  const rows: [string, string, string][] = [
    ['Brake to apex', m(ma.brakeDist), m(mb.brakeDist)],
    ['Speed at brakes', ma.brakeV == null ? '—' : spd(ma.brakeV, unit) + u, mb.brakeV == null ? '—' : spd(mb.brakeV, unit) + u],
    ['Avg braking', ma.decelG == null ? '—' : `${ma.decelG.toFixed(2)} g`, mb.decelG == null ? '—' : `${mb.decelG.toFixed(2)} g`],
    ['Min speed', spd(ma.minV, unit) + u, spd(mb.minV, unit) + u],
    ['Apex to exit', `${ma.exitTime.toFixed(2)} s`, `${mb.exitTime.toFixed(2)} s`],
    ['Window time', `${ta.toFixed(3)} s`, `${tb.toFixed(3)} s`],
  ]
  return (
    <table className="mt-3 w-full text-sm">
      <thead>
        <tr className="text-left text-xs uppercase tracking-wider text-mute">
          <th className="py-1 font-medium">{c.name}</th>
          <th className="py-1 font-medium" style={{ color: a.color }}>{a.code}</th>
          <th className="py-1 font-medium" style={{ color: b.color }}>{b.code}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([k, va, vb]) => (
          <tr key={k} className="border-t border-line/60">
            <td className="py-1.5 text-mute">{k}</td>
            <td className="num py-1.5">{va}</td>
            <td className="num py-1.5">{vb}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// ---------------------------------------------------------------- track map

function TrackMap({ a, b, corners, range, hoverD, sel }: { a: Side; b: Side; corners: Corner[]; range: [number, number]; hoverD: number | null; sel: number | null }) {
  const t = a.ch
  const box = useMemo(() => {
    const x0 = Math.min(...t.x), x1 = Math.max(...t.x), y0 = Math.min(...t.y), y1 = Math.max(...t.y)
    const pad = 0.06 * Math.max(x1 - x0, y1 - y0)
    return { x0: x0 - pad, y0: y0 - pad, w: x1 - x0 + 2 * pad, h: y1 - y0 + 2 * pad }
  }, [t])
  const P = (x: number, y: number) => `${(x - box.x0).toFixed(1)},${(box.h - (y - box.y0)).toFixed(1)}`
  const path = t.x.map((x, i) => P(x, t.y[i])).join(' ')
  const zoomed = range[1] - range[0] < t.L * 0.5
  const win = t.x.map((x, i) => [x, t.y[i], t.s[i]] as const).filter(([, , d]) => d >= range[0] && d <= range[1]).map(([x, y]) => P(x, y)).join(' ')
  const sw = box.w / 70
  const dot = (sd: Side) => {
    if (hoverD == null) return null
    const f = hoverD / t.L
    const x = interp(f * sd.ch.L, sd.ch.s, sd.ch.x), y = interp(f * sd.ch.L, sd.ch.s, sd.ch.y)
    return <circle cx={x - box.x0} cy={box.h - (y - box.y0)} r={sw * 0.9} fill={sd.color} stroke="#0B0E14" strokeWidth={sw / 4} />
  }
  return (
    <svg viewBox={`0 0 ${box.w.toFixed(0)} ${box.h.toFixed(0)}`} className="h-auto w-full" role="img" aria-label="Track map with both laps">
      <polyline points={path} fill="none" stroke="#2A3445" strokeWidth={sw} strokeLinejoin="round" strokeLinecap="round" />
      {zoomed && <polyline points={win} fill="none" stroke="#00E5FF" strokeWidth={sw} strokeLinecap="round" strokeOpacity="0.8" />}
      {corners.map((c, i) => (
        <text key={c.n} x={c.x - box.x0} y={box.h - (c.y - box.y0)} dy={-sw * 1.3}
          fill={i === sel ? '#FFFFFF' : '#93A0B4'} fontSize={sw * (i === sel ? 2.2 : 1.6)} fontWeight={i === sel ? 700 : 400}
          textAnchor="middle" fontFamily="JetBrains Mono">{c.name}</text>
      ))}
      {dot(b)}{dot(a)}
    </svg>
  )
}

// ---------------------------------------------------------------- stacked traces

type Panel = { key: string; title: string; unit: string; h: number; lo: number; hi: number; ticks: number[]; fmt?: (v: number) => string }
const TITLE_H = 18, GAP = 10, CORNER_H = 34, PL = 58, PR = 10

function niceStep(span: number, n = 4): number {
  const raw = span / Math.max(1, n)
  const p = 10 ** Math.floor(Math.log10(raw || 1))
  const m = raw / p
  return (m >= 5 ? 5 : m >= 2 ? 2 : 1) * p * (m > 5 ? 2 : 1)
}
function niceTicks(lo: number, hi: number, n = 4): number[] {
  const st = niceStep(hi - lo, n), out: number[] = []
  for (let v = Math.ceil(lo / st) * st; v <= hi + 1e-9; v += st) out.push(Math.round(v / st) * st)
  return out
}

function useWidth(ref: React.RefObject<HTMLDivElement | null>, fallback = 720) {
  const [w, setW] = useState(fallback)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const ro = new ResizeObserver(() => setW(Math.max(300, Math.round(el.clientWidth))))
    ro.observe(el)
    setW(Math.max(300, Math.round(el.clientWidth)))
    return () => ro.disconnect()
  }, [ref])
  return w
}

function Traces({ a, b, gap, corners, range, zoomApex, hoverD, setHoverD, unit, showG }: {
  a: Side; b: Side; gap: number[]; corners: Corner[]; range: [number, number]; zoomApex: number | null
  hoverD: number | null; setHoverD: (d: number | null) => void; unit: SpeedUnit; showG: boolean
}) {
  const wrap = useRef<HTMLDivElement>(null)
  const svg = useRef<SVGSVGElement>(null)
  const W = useWidth(wrap)
  const uid = useId().replace(/:/g, '')
  const [x0, x1] = range
  const L = a.ch.L
  const X = (d: number) => PL + ((d - x0) / (x1 - x0 || 1)) * (W - PL - PR)
  const inR = (d: number) => d >= x0 && d <= x1
  const idx = a.ch.s.map((d, i) => [d, i] as const).filter(([d]) => inR(d)).map(([, i]) => i)
  // Every channel of B read at A's grid points (same fraction of each lap).
  const atB = (ys: number[]) => a.ch.s.map((d) => interp((d / L) * b.ch.L, b.ch.s, ys))
  const bV = useMemo(() => atB(b.ch.v), [a, b]) // eslint-disable-line react-hooks/exhaustive-deps
  const bAx = useMemo(() => atB(b.ch.ax), [a, b]) // eslint-disable-line react-hooks/exhaustive-deps
  const bLean = useMemo(() => atB(b.ch.lean), [a, b]) // eslint-disable-line react-hooks/exhaustive-deps
  const su = unit === 'mph' ? 'mph' : 'km/h'
  const cv = (ms: number) => toUnit(ms, unit)

  const dv = idx.map((i) => gap[i])
  const dLo = Math.min(0, ...dv), dHi = Math.max(0, ...dv)
  const dPad = Math.max(0.02, (dHi - dLo) * 0.12)
  const sAll = idx.flatMap((i) => [cv(a.ch.v[i]), cv(bV[i])])
  const sLo = Math.max(0, Math.min(...sAll) - 8), sHi = Math.max(...sAll) + 8
  const panels: Panel[] = [
    { key: 'gap', title: `Gap · above 0: ${a.code} ahead`, unit: 's', h: 84, lo: dLo - dPad, hi: dHi + dPad, ticks: niceTicks(dLo - dPad, dHi + dPad, 3), fmt: (v) => `${v > 0 ? '+' : ''}${Math.abs(v) < 1 ? v.toFixed(2) : v.toFixed(1)}` },
    { key: 'speed', title: 'Speed', unit: su, h: 190, lo: sLo, hi: sHi, ticks: niceTicks(sLo, sHi, 5) },
    ...(showG ? [
      { key: 'ax', title: 'Braking and drive', unit: 'g, below 0 is braking', h: 90, lo: -1.4, hi: 1.0, ticks: [-1, -0.5, 0, 0.5], fmt: (v: number) => v.toFixed(1) },
      { key: 'lean', title: 'Lean, estimated', unit: '°', h: 80, lo: 0, hi: 62, ticks: [0, 20, 40, 60] },
    ] : []),
  ]
  const tops: number[] = []
  let acc = CORNER_H
  for (const p of panels) { tops.push(acc + TITLE_H); acc += TITLE_H + p.h + GAP }
  const H = acc + 22
  const Yf = (p: Panel, top: number) => (v: number) => top + (1 - (Math.max(p.lo, Math.min(p.hi, v)) - p.lo) / (p.hi - p.lo || 1)) * p.h
  const line = (ys: number[], p: Panel, top: number) => {
    const Y = Yf(p, top)
    return idx.map((i, k) => `${k ? 'L' : 'M'}${X(a.ch.s[i]).toFixed(1)} ${Y(ys[i]).toFixed(1)}`).join(' ')
  }

  const shown = corners.map((c) => ({ c, d: c.apex * L })).filter((x) => x.d >= x0 && x.d <= x1)
  const labelRow: number[] = []
  const lastX = [-1e9, -1e9]
  for (const x of shown) { const px = X(x.d); const row = px - lastX[0] >= 30 ? 0 : px - lastX[1] >= 30 ? 1 : 0; lastX[row] = px; labelRow.push(row) }

  const pG = panels[0], topG = tops[0], YG = Yf(pG, topG)
  const pts = idx.map((i) => [X(a.ch.s[i]), YG(gap[i])] as const)
  const gapLine = pts.map(([x, y], k) => `${k ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`).join(' ')
  const zeroY = YG(0)
  const area = pts.length ? `${gapLine} L${pts[pts.length - 1][0].toFixed(1)} ${zeroY.toFixed(1)} L${pts[0][0].toFixed(1)} ${zeroY.toFixed(1)} Z` : ''

  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = svg.current?.getBoundingClientRect()
    if (!r) return
    const sx = ((e.clientX - r.left) / r.width) * W
    if (sx < PL || sx > W - PR) return setHoverD(null)
    setHoverD(x0 + ((sx - PL) / (W - PL - PR)) * (x1 - x0))
  }
  const at = (ys: number[]) => (hoverD == null ? NaN : interp(hoverD, a.ch.s, ys))
  const xTicks = zoomApex !== null
    ? niceTicks(x0 - zoomApex, x1 - zoomApex, W < 500 ? 4 : 8).map((v) => ({ at: zoomApex + v, label: v > 0 ? `+${v}` : `${v}` }))
    : niceTicks(x0, x1, W < 500 ? 4 : 8).map((v) => ({ at: v, label: v >= 1000 ? `${(v / 1000).toFixed(1)}k` : `${v}` }))

  return (
    <div ref={wrap}>
      <div className="mb-2 flex flex-wrap items-center gap-x-5 gap-y-1 text-sm">
        {[a, b].map((s) => (
          <span key={s.color} className="flex items-center gap-2">
            <span className="inline-block h-[3px] w-5 rounded" style={{ background: s.color }} />
            <span className="font-semibold">{s.code}</span>
            <span className="num text-mute">{fmtLap(s.time)}</span>
          </span>
        ))}
      </div>
      <div className="num mb-1 flex min-h-6 flex-wrap gap-x-4 text-sm">
        {hoverD == null ? <span className="text-mute">Move across the charts to read values and see both riders on the map</span> : (
          <>
            <span className="text-mute">{hoverD.toFixed(0)} m</span>
            <span style={{ color: a.color }}>{a.code} {Math.round(cv(at(a.ch.v)))} {su}{showG ? ` · ${at(a.ch.ax).toFixed(2)} g · ${Math.abs(at(a.ch.lean)).toFixed(0)}°` : ''}</span>
            <span style={{ color: b.color }}>{b.code} {Math.round(cv(at(bV)))} {su}{showG ? ` · ${at(bAx).toFixed(2)} g · ${Math.abs(at(bLean)).toFixed(0)}°` : ''}</span>
            <span>gap {at(gap) >= 0 ? a.code : b.code} +{Math.abs(at(gap)).toFixed(3)} s</span>
          </>
        )}
      </div>
      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="h-auto w-full touch-none select-none"
        onPointerMove={onMove} onPointerDown={onMove} onPointerLeave={() => setHoverD(null)} role="img" aria-label="Gap, speed, braking and lean against distance">
        {shown.map((x, i) => (
          <g key={x.c.n}>
            <line x1={X(x.d)} x2={X(x.d)} y1={CORNER_H - 4} y2={H - 22} stroke="#FFFFFF" strokeOpacity="0.06" />
            <text x={X(x.d)} y={labelRow[i] ? 26 : 12} fill="#93A0B4" fontSize="11" textAnchor="middle" fontFamily="JetBrains Mono">{x.c.name}</text>
          </g>
        ))}
        {panels.map((p, k) => {
          const top = tops[k], Y = Yf(p, top)
          return (
            <g key={p.key}>
              <text x={PL} y={top - 5} fill="#C8D0DC" fontSize="11.5" fontWeight="600" fontFamily="Inter">
                {p.title}{p.unit && <tspan fill="#93A0B4" fontWeight="400">{`  ${p.unit}`}</tspan>}
              </text>
              <rect x={PL} y={top} width={W - PL - PR} height={p.h} fill="#0F131B" rx="3" />
              {p.ticks.map((v) => (
                <g key={v}>
                  <line x1={PL} x2={W - PR} y1={Y(v)} y2={Y(v)} stroke={(p.key === 'gap' || p.key === 'ax') && v === 0 ? '#3A4558' : '#1C2533'} />
                  <text x={PL - 6} y={Y(v) + 3.5} fill="#93A0B4" fontSize="10" textAnchor="end" fontFamily="JetBrains Mono">{p.fmt ? p.fmt(v) : v}</text>
                </g>
              ))}
              {p.key === 'gap' && (
                <>
                  <clipPath id={`above${uid}`}><rect x={PL} y={top} width={W - PL - PR} height={Math.max(0, zeroY - top)} /></clipPath>
                  <clipPath id={`below${uid}`}><rect x={PL} y={zeroY} width={W - PL - PR} height={Math.max(0, top + p.h - zeroY)} /></clipPath>
                  <path d={area} fill={a.color} fillOpacity="0.22" clipPath={`url(#above${uid})`} />
                  <path d={area} fill={b.color} fillOpacity="0.22" clipPath={`url(#below${uid})`} />
                  <line x1={PL} x2={W - PR} y1={zeroY} y2={zeroY} stroke="#3A4558" />
                  <path d={gapLine} fill="none" stroke="#E8ECF2" strokeWidth="1.8" strokeLinejoin="round" />
                </>
              )}
              {p.key === 'speed' && <>
                <path d={line(bV.map(cv), p, top)} fill="none" stroke={b.color} strokeWidth="2" strokeLinejoin="round" />
                <path d={line(a.ch.v.map(cv), p, top)} fill="none" stroke={a.color} strokeWidth="2" strokeLinejoin="round" />
              </>}
              {p.key === 'ax' && <>
                <path d={line(bAx, p, top)} fill="none" stroke={b.color} strokeWidth="1.6" strokeLinejoin="round" />
                <path d={line(a.ch.ax, p, top)} fill="none" stroke={a.color} strokeWidth="1.6" strokeLinejoin="round" />
              </>}
              {p.key === 'lean' && <>
                <path d={line(bLean.map(Math.abs), p, top)} fill="none" stroke={b.color} strokeWidth="1.6" strokeLinejoin="round" />
                <path d={line(a.ch.lean.map(Math.abs), p, top)} fill="none" stroke={a.color} strokeWidth="1.6" strokeLinejoin="round" />
              </>}
            </g>
          )
        })}
        {xTicks.filter((t) => X(t.at) > PL + 14 && X(t.at) < W - PR - 10).map((t) => <text key={t.at} x={X(t.at)} y={H - 6} fill="#93A0B4" fontSize="10" textAnchor="middle" fontFamily="JetBrains Mono">{t.label}</text>)}
        <text x={PL - 6} y={H - 6} fill="#93A0B4" fontSize="10" textAnchor="end" fontFamily="Inter">{zoomApex !== null ? 'to apex, m' : 'm'}</text>
        {hoverD != null && <line x1={X(hoverD)} x2={X(hoverD)} y1={CORNER_H} y2={H - 20} stroke="#00E5FF" strokeWidth="1" />}
      </svg>
    </div>
  )
}
