'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { fmtLap, MINI, N, sessionFromCsv, type Lap, type Parsed, type Session } from '@/lib/trackday'
import { CARD, COL, drawCard, gap, gapColor, losses, reason, units, type Units } from '@/lib/trackdayCard'

const DEMO = `${process.env.NEXT_PUBLIC_BASE_PATH ?? ''}/trackday/demo_session.csv`
const median = (a: number[]) => [...a].sort((p, q) => p - q)[Math.floor(a.length / 2)]

function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null)
  const [w, setW] = useState(0)
  useEffect(() => {
    if (!ref.current) return
    const ro = new ResizeObserver(([e]) => setW(Math.floor(e.contentRect.width)))
    ro.observe(ref.current)
    return () => ro.disconnect()
  }, [])
  return [ref, w]
}

// ---------------------------------------------------------------- stacked traces on one distance axis
type Panel = { key: string; label: string; unit: string; h: number; a: number[] | null; b: number[]; zero?: boolean; digits: number; words?: [string, string] } // words: below zero, above zero

function Traces({ s, A, B, U, cursor, setCursor }: { s: Session; A: Lap; B: Lap; U: Units; cursor: number | null; setCursor: (i: number | null) => void }) {
  const [ref, w] = useWidth<HTMLDivElement>()
  const d = useMemo(() => gap(A, B), [A, B])
  const panels: Panel[] = [
    { key: 'gap', label: `Gap to best lap (up: lap ${B.n} loses)`, unit: 's', h: 110, a: null, b: d, zero: true, digits: 3, words: ['ahead', 'behind'] },
    { key: 'speed', label: 'Speed', unit: U.vu, h: 190, a: A.v.map(U.v), b: B.v.map(U.v), digits: 0 },
    { key: 'g', label: 'Braking and drive', unit: 'g', h: 110, a: A.g, b: B.g, zero: true, digits: 2, words: ['brake', 'drive'] },
    { key: 'lean', label: 'Lean angle, estimated', unit: 'deg', h: 110, a: A.lean, b: B.lean, digits: 0 },
  ]
  const ml = 46, mr = 10, vgap = 26, iw = Math.max(10, w - ml - mr)
  const X = (i: number) => ml + (i / N) * iw
  let y = 18
  const laid = panels.map((p) => { const top = y; y += p.h + vgap; return { ...p, top } })
  const H = y
  const move = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    setCursor(Math.max(0, Math.min(N - 1, Math.round(((e.clientX - r.left - ml) / iw) * N))))
  }
  const ticks = [0.25, 0.5, 0.75].map((f) => ({ i: f * N, t: `${Math.round(U.d(s.len * f)).toLocaleString('en-US')} ${U.du}` }))
  return (
    <div ref={ref} className="w-full">
      {w > 0 && (
        <svg width={w} height={H} onPointerMove={move} onPointerDown={move} onPointerLeave={() => setCursor(null)} className="touch-pan-y select-none" role="img"
          aria-label={`Gap, speed, braking and lean of lap ${A.n} and lap ${B.n} against distance`}>
          {laid.map((p) => {
            const all = [...(p.a ?? []), ...p.b]
            let lo = Math.min(...all), hi = Math.max(...all)
            if (p.zero) { const m = Math.max(Math.abs(lo), Math.abs(hi), 0.05); lo = p.key === 'gap' ? Math.min(lo, -0.05) : -m; hi = p.key === 'gap' ? Math.max(hi, 0.05) : m }
            const Y = (v: number) => p.top + p.h - ((v - lo) / (hi - lo || 1)) * p.h
            const path = (arr: number[]) => arr.map((v, i) => `${i ? 'L' : 'M'}${X(i).toFixed(1)},${Y(v).toFixed(1)}`).join('')
            const ci = cursor ?? -1
            // no minus signs: a value below zero is named instead (braking, ahead)
            const say = (v: number, dg: number) => `${Math.abs(v).toFixed(dg)}${p.words ? ` ${Math.abs(v) < 0.5 * 10 ** -dg ? '' : v < 0 ? p.words[0] : p.words[1]}` : ''}`.trim()
            return (
              <g key={p.key}>
                <rect x={ml} y={p.top} width={iw} height={p.h} fill={COL.card} stroke={COL.line} rx={6} />
                {p.key === 'speed' && s.corners.map((c) => (
                  <g key={c.n}>
                    <line x1={X(c.i)} x2={X(c.i)} y1={p.top} y2={p.top + p.h} stroke={COL.line} strokeDasharray="3 4" />
                    <text x={X(c.i) + 3} y={p.top + 12} fontSize={10} fill={COL.mute}>T{c.n}</text>
                  </g>
                ))}
                {p.zero && <line x1={ml} x2={ml + iw} y1={Y(0)} y2={Y(0)} stroke={COL.line} />}
                <path d={path(p.b)} fill="none" stroke={COL.b} strokeWidth={1.6} />
                {p.a && <path d={path(p.a)} fill="none" stroke={COL.a} strokeWidth={1.8} />}
                <text x={ml} y={p.top - 6} fontSize={10} letterSpacing={1.2} fill={COL.mute}>{p.label.toUpperCase()}, {p.unit.toUpperCase()}</text>
                <text x={ml - 6} y={p.top + 10} textAnchor="end" fontSize={10} fill={COL.mute} className="num">{Math.abs(hi).toFixed(p.digits > 1 ? 2 : 0)}</text>
                {p.key === 'gap'
                  ? <text x={ml - 6} y={Y(0) + 3} textAnchor="end" fontSize={10} fill={COL.mute} className="num">0</text>
                  : <text x={ml - 6} y={p.top + p.h} textAnchor="end" fontSize={10} fill={COL.mute} className="num">{Math.abs(lo).toFixed(p.digits > 1 ? 2 : 0)}</text>}
                {p.key === 'g' && p.words && <text x={ml + 6} y={p.top + p.h - 6} fontSize={9} fill={COL.mute}>{p.words[0]}</text>}
                {p.key === 'g' && p.words && <text x={ml + 6} y={p.top + 12} fontSize={9} fill={COL.mute}>{p.words[1]}</text>}
                {ci >= 0 && (
                  <text x={ml + iw} y={p.top - 6} textAnchor="end" fontSize={11} className="num">
                    {p.a && <tspan fill={COL.a}>{say(p.a[ci], p.digits)}  </tspan>}
                    <tspan fill={COL.b}>{say(p.b[ci], p.digits)}</tspan>
                    <tspan fill={COL.mute}> {p.unit}</tspan>
                  </text>
                )}
              </g>
            )
          })}
          {ticks.map((t) => <text key={t.i} x={X(t.i)} y={H - 4} textAnchor="middle" fontSize={10} fill={COL.mute} className="num">{t.t}</text>)}
          {cursor !== null && <line x1={X(cursor)} x2={X(cursor)} y1={12} y2={H - 18} stroke={COL.ink} strokeOpacity={0.7} />}
        </svg>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- the map
function TrackMap({ s, A, B, mode, cursor }: { s: Session; A: Lap; B: Lap; mode: 'gap' | 'speed'; cursor: number | null }) {
  const d = useMemo(() => gap(A, B), [A, B])
  const xs = s.line.x, ys = s.line.y
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys)
  const pad = 0.12 * Math.max(x1 - x0, y1 - y0), W = x1 - x0 + 2 * pad, Hh = y1 - y0 + 2 * pad
  const px = (i: number) => xs[((i % N) + N) % N] - x0 + pad, py = (i: number) => y1 - ys[((i % N) + N) % N] + pad
  const sw = Math.max(W, Hh) / 60, step = 10
  const lo = Math.min(...A.v), hi = Math.max(...A.v)
  const speedCol = (v: number) => { const k = (v - lo) / (hi - lo || 1); return `hsl(${220 - 220 * k} 85% ${50 + 8 * k}%)` } // blue (slow) to red (fast)
  const segs = []
  for (let i = 0; i < N; i += step) {
    const col = mode === 'gap' ? gapColor(((d[Math.min(N, i + step)] - d[i]) / step) * (N / 100)) : speedCol(A.v[i])
    let p = `M${px(i).toFixed(1)},${py(i).toFixed(1)}`
    for (let j = 1; j <= step; j++) p += `L${px(i + j).toFixed(1)},${py(i + j).toFixed(1)}`
    segs.push(<path key={i} d={p} fill="none" stroke={col} strokeWidth={sw} strokeLinecap="round" />)
  }
  const cx = W / 2, cy = Hh / 2
  return (
    <svg viewBox={`0 0 ${W.toFixed(0)} ${Hh.toFixed(0)}`} className="w-full" role="img" aria-label={mode === 'gap' ? `Track map: where lap ${B.n} loses and gains against lap ${A.n}` : 'Track map coloured by speed'}>
      <path d={Array.from({ length: N + 1 }, (_, i) => `${i ? 'L' : 'M'}${px(i).toFixed(1)},${py(i).toFixed(1)}`).join('')} fill="none" stroke="#1B2230" strokeWidth={sw * 2.2} strokeLinejoin="round" />
      {segs}
      {s.corners.map((c) => { const ax = px(c.i), ay = py(c.i), dl = Math.hypot(ax - cx, ay - cy) || 1
        return <text key={c.n} x={ax + ((ax - cx) / dl) * sw * 4} y={ay + ((ay - cy) / dl) * sw * 4 + sw} textAnchor="middle" fontSize={sw * 2.6} fill={COL.mute}>T{c.n}</text> })}
      <circle cx={px(0)} cy={py(0)} r={sw * 0.9} fill={COL.ink} />
      {cursor !== null && <circle cx={px(cursor)} cy={py(cursor)} r={sw * 1.5} fill={COL.ink} stroke={COL.bg} strokeWidth={sw * 0.4} />}
    </svg>
  )
}

// ---------------------------------------------------------------- the tool
export default function TrackdayLab() {
  const [data, setData] = useState<{ parsed: Parsed; session: Session; name: string } | null>(null)
  const [err, setErr] = useState('')
  const [bi, setBi] = useState(0)
  const [cursor, setCursor] = useState<number | null>(null)
  const [imperial, setImperial] = useState(false)
  const [mode, setMode] = useState<'gap' | 'speed'>('gap')
  const [rider, setRider] = useState('@yourhandle')
  const [track, setTrack] = useState('Demo Raceway')
  const [drag, setDrag] = useState(false)
  const card = useRef<HTMLCanvasElement>(null)

  const load = useCallback((text: string, name: string) => {
    try {
      const r = sessionFromCsv(text)
      const t = r.session.laps.map((l) => l.time).sort((p, q) => p - q)
      let pick = r.session.laps.findIndex((l) => l.time === t[Math.floor(0.75 * (t.length - 1))]) // one of the slower laps: there is something to find in it
      if (pick === r.session.best) pick = r.session.laps.findIndex((_, i) => i !== r.session.best)
      setData({ ...r, name }); setBi(Math.max(0, pick)); setErr(''); setCursor(null)
    } catch (e) { setErr(e instanceof Error ? e.message : 'This file could not be read.') }
  }, [])
  useEffect(() => {
    setImperial(typeof navigator !== 'undefined' && navigator.language === 'en-US')
    fetch(DEMO).then((r) => r.text()).then((t) => load(t, 'demo')).catch(() => setErr('The demo session could not be loaded.'))
  }, [load])
  const open = (f: File | undefined) => {
    if (!f) return
    if (f.size > 60e6) { setErr('This file is over 60 MB. Export one session at a time.'); return }
    f.text().then((t) => { load(t, f.name); setTrack(f.name.replace(/\.[a-z0-9]+$/i, '').replace(/[_-]+/g, ' ').slice(0, 40)) })
  }

  const U = useMemo(() => units(imperial), [imperial])
  const s = data?.session
  const A = s ? s.laps[s.best] : null, B = s ? s.laps[Math.min(bi, s.laps.length - 1)] : null
  useEffect(() => {
    if (!s || !card.current) return
    const paint = () => card.current && drawCard(card.current, s, s.best, Math.min(bi, s.laps.length - 1), U, rider.trim(), track.trim())
    paint()
    document.fonts?.ready.then(paint) // again once the web fonts are in
  }, [s, bi, U, rider, track])
  const save = () => card.current?.toBlob((b) => {
    if (!b) return
    const a = document.createElement('a')
    a.href = URL.createObjectURL(b); a.download = `${(track.trim() || 'track day').replace(/\s+/g, '_').toLowerCase()}_lap_card.png`; a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 2000)
  }, 'image/png')

  const pill = (on: boolean) => `min-h-11 rounded-lg border px-3 text-sm ${on ? 'border-cyan/60 bg-cyan/10 text-ink' : 'border-line text-mute hover:text-ink'}`
  const L = s && B ? losses(s, s.best, Math.min(bi, s.laps.length - 1)) : []
  const worst = L[0]

  return (
    <div className="flex flex-col gap-5">
      <div onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); open(e.dataTransfer.files[0]) }}
        className={`flex flex-col gap-3 rounded-xl border border-dashed p-4 sm:flex-row sm:items-center ${drag ? 'border-cyan bg-cyan/5' : 'border-line bg-card'}`}>
        <div className="min-w-0 flex-1">
          <p className="text-sm text-ink">{data?.name === 'demo' ? 'Showing the demo session: a made up rider on a made up circuit.' : data ? `Showing ${data.name}` : 'Loading the demo session…'}</p>
          <p className="mt-1 text-xs text-mute">Drop your own session here (.csv or .vbo). It is read on your device and never uploaded.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <label className="flex min-h-11 cursor-pointer items-center rounded-lg bg-cyan px-4 text-sm font-semibold text-bg">
            Open my file
            <input type="file" accept=".csv,.vbo,.txt,text/csv" className="sr-only" onChange={(e) => open(e.target.files?.[0])} />
          </label>
          <button type="button" onClick={() => setImperial(!imperial)} className={pill(false)} aria-label="Switch units">{imperial ? 'mph · ft' : 'km/h · m'}</button>
        </div>
      </div>
      {err && <p role="alert" className="rounded-lg border border-loss/50 bg-card p-3 text-sm text-loss">{err}</p>}

      {s && A && B && (
        <>
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            {[
              ['Best lap', fmtLap(A.time), `lap ${A.n} of ${s.laps.length}`],
              ['Ideal lap', fmtLap(s.mini.ideal), `${(A.time - s.mini.ideal).toFixed(3)} s quicker`],
              ['Top speed', U.v(s.top).toFixed(0), U.vu],
              ['Max lean, estimated', s.maxLean.toFixed(0), 'deg'],
              ['Lap length', Math.round(U.d(s.len)).toLocaleString('en-US'), `${U.du}, ${s.note}`],
            ].map(([k, v, sub]) => (
              <div key={k} className="rounded-xl border border-line bg-card p-3">
                <dt className="text-[11px] uppercase tracking-widest text-mute">{k}</dt>
                <dd className="num mt-1 text-2xl font-bold text-ink">{v}</dd>
                <dd className="text-xs text-mute">{sub}</dd>
              </div>
            ))}
          </dl>

          <div>
            <p className="text-xs uppercase tracking-widest text-mute">Compare a lap with your best</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {s.laps.map((l, i) => (
                <button key={l.n} type="button" disabled={i === s.best} onClick={() => setBi(i)}
                  className={`num min-h-11 rounded-lg border px-3 text-sm ${i === s.best ? 'border-cyan/70 text-cyan' : i === bi ? 'border-[#F5B83D] bg-[#F5B83D]/10 text-ink' : 'border-line text-mute hover:text-ink'}`}>
                  L{l.n} {fmtLap(l.time)}{i === s.best ? ' best' : ''}
                </button>
              ))}
            </div>
          </div>

          {worst && worst.lost > 0.005 && (
            <p className="rounded-xl border border-line bg-card p-4 text-base text-ink">
              Lap {B.n} is <span className="num font-bold text-[#F5B83D]">{(B.time - A.time).toFixed(3)} s</span> off your best. The biggest piece is{' '}
              <span className="font-bold">Turn {worst.n}</span>: <span className="num font-bold text-loss">{worst.lost.toFixed(2)} s</span>, {reason(worst, U)}.
            </p>
          )}

          <div className="grid gap-5 lg:grid-cols-[1.6fr_1fr]">
            <div className="min-w-0 rounded-xl border border-line bg-bg p-3">
              <div className="mb-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
                <span className="flex items-center gap-1.5 text-ink"><i className="inline-block h-0.5 w-5 bg-cyan" />Lap {A.n}, best</span>
                <span className="flex items-center gap-1.5 text-ink"><i className="inline-block h-0.5 w-5 bg-[#F5B83D]" />Lap {B.n}</span>
                <span className="text-mute">Move over the chart to read every point</span>
              </div>
              <Traces s={s} A={A} B={B} U={U} cursor={cursor} setCursor={setCursor} />
            </div>
            <div className="min-w-0 rounded-xl border border-line bg-bg p-3">
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <button type="button" onClick={() => setMode('gap')} className={pill(mode === 'gap')}>Time lost and gained</button>
                <button type="button" onClick={() => setMode('speed')} className={pill(mode === 'speed')}>Speed</button>
              </div>
              <TrackMap s={s} A={A} B={B} mode={mode} cursor={cursor} />
              <p className="mt-2 text-xs text-mute">
                {mode === 'gap' ? <>Red: lap {B.n} loses time to your best. Green: it gains.</> : <>Blue is slow, red is fast, on your best lap.</>} The white dot is the start line.
              </p>
              <ol className="mt-3 flex flex-col gap-2 border-t border-line pt-3">
                {L.filter((l) => l.lost > 0.005).slice(0, 3).map((l) => (
                  <li key={l.n} className="flex items-baseline gap-3 text-sm">
                    <span className="w-8 font-bold text-ink">T{l.n}</span>
                    <span className="num w-16 text-loss">{l.lost.toFixed(2)} s</span>
                    <span className="text-mute">{reason(l, U)}</span>
                  </li>
                ))}
              </ol>
            </div>
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <div className="min-w-0">
              <h3 className="font-head text-lg font-bold">Corner by corner</h3>
              <div className="mt-2 overflow-x-auto rounded-xl border border-line bg-card">
                <table className="w-full min-w-[520px] text-right text-sm">
                  <thead className="text-[11px] uppercase tracking-widest text-mute">
                    <tr><th className="px-3 py-2 text-left font-medium">Turn</th><th className="px-3 py-2 font-medium">Brake point, {U.du} before apex</th><th className="px-3 py-2 font-medium">Apex speed, {U.vu}</th><th className="px-3 py-2 font-medium">Lean, deg</th><th className="px-3 py-2 font-medium">Lap {B.n} lost, s</th></tr>
                  </thead>
                  <tbody className="num">
                    {s.corners.map((c, k) => { const ra = s.rows[s.best][k], rb = s.rows[Math.min(bi, s.laps.length - 1)][k], lost = rb.time - ra.time
                      const two = (a: string, b: string) => <><span className="text-cyan">{a}</span> <span className="text-mute">/</span> <span className="text-[#F5B83D]">{b}</span></>
                      return (
                        <tr key={c.n} className="border-t border-line">
                          <td className="px-3 py-2 text-left font-bold text-ink">T{c.n}</td>
                          <td className="px-3 py-2">{two(ra.brake_m === null ? 'no stop' : U.d(ra.brake_m).toFixed(0), rb.brake_m === null ? 'no stop' : U.d(rb.brake_m).toFixed(0))}</td>
                          <td className="px-3 py-2">{two(U.v(ra.vmin).toFixed(1), U.v(rb.vmin).toFixed(1))}</td>
                          <td className="px-3 py-2">{two(ra.lean.toFixed(0), rb.lean.toFixed(0))}</td>
                          <td className={`px-3 py-2 font-bold ${lost > 0.005 ? 'text-loss' : lost < -0.005 ? 'text-gain' : 'text-mute'}`}>{lost > 0.005 ? `${lost.toFixed(2)} lost` : lost < -0.005 ? `${Math.abs(lost).toFixed(2)} gained` : 'level'}</td>
                        </tr>
                      ) })}
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-xs text-mute">Best lap in cyan, lap {B.n} in amber. Lean is worked out from speed and the radius of your line, so it reads a few degrees under what the bike shows.</p>
            </div>
            <div className="min-w-0">
              <h3 className="font-head text-lg font-bold">Mini sectors</h3>
              <div className="mt-2 overflow-x-auto rounded-xl border border-line bg-card p-3">
                <div className="flex min-w-[420px] flex-col gap-1">
                  {s.laps.map((l, i) => { const med = Array.from({ length: MINI }, (_, m) => median(s.mini.times.map((t) => t[m])))
                    return (
                      <div key={l.n} className="flex items-center gap-2">
                        <span className={`num w-24 shrink-0 text-xs ${i === s.best ? 'text-cyan' : 'text-mute'}`}>L{l.n} {fmtLap(l.time)}</span>
                        <div className="flex flex-1 gap-0.5">
                          {s.mini.times[i].map((t, m) => <i key={m} title={`${t.toFixed(3)} s`} className="h-5 flex-1 rounded-sm" style={{ background: t <= s.mini.best[m] + 1e-9 ? COL.purple : t <= med[m] ? '#00E676' : '#FFEA00', opacity: t <= s.mini.best[m] + 1e-9 ? 1 : 0.75 }} />)}
                        </div>
                      </div>
                    ) })}
                </div>
              </div>
              <p className="mt-2 text-xs text-mute">
                {MINI} equal pieces of the lap. Purple: your best of the session. Green: quicker than your usual. Yellow: slower.
                The purple pieces added up are your ideal lap, <span className="num text-ink">{fmtLap(s.mini.ideal)}</span>.
              </p>
            </div>
          </div>

          <div id="card" className="grid scroll-mt-6 items-start gap-5 rounded-xl border border-cyan/30 bg-card p-4 md:grid-cols-[minmax(0,340px)_1fr]">
            <canvas ref={card} width={CARD.w} height={CARD.h} className="w-full rounded-lg border border-line" aria-label="Preview of the share card" />
            <div className="min-w-0">
              <p className="text-xs uppercase tracking-widest text-cyan">Instagram ready</p>
              <h3 className="mt-1 font-head text-xl font-bold">Your lap as a card, 1080 by 1350</h3>
              <p className="mt-2 text-sm text-mute">The same session, laid out to post: best lap, ideal lap, the map of where the time went, the gap curve and the speed trace.</p>
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <label className="flex flex-col gap-1 text-sm"><span className="text-mute">Your name or handle</span>
                  <input value={rider} maxLength={30} onChange={(e) => setRider(e.target.value)} className="min-h-11 rounded-lg border border-line bg-bg px-3 text-base text-ink" /></label>
                <label className="flex flex-col gap-1 text-sm"><span className="text-mute">Track and day</span>
                  <input value={track} maxLength={40} onChange={(e) => setTrack(e.target.value)} className="min-h-11 rounded-lg border border-line bg-bg px-3 text-base text-ink" /></label>
              </div>
              <button type="button" onClick={save} className="mt-4 flex min-h-11 items-center rounded-lg bg-cyan px-5 text-sm font-semibold text-bg">Download the card (PNG)</button>
              <p className="mt-3 text-xs text-mute">Free cards carry a small Telemetry Hub mark. A pass removes it and adds the story size.</p>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
