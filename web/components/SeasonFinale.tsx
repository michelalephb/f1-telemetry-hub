'use client'

import { useEffect, useState } from 'react'

// Off season banner (Michel, 7 Dec 2026): closes the 2026 season with the final top 5 of both
// championships, champions marked in gold, and counts down to the 2027 opener with a progress bar.
// Standings are the final ones after the Abu Dhabi GP and Norris's post race 5 s penalty (Red Bull
// takes P3 from McLaren by one point). Source: grandepremio.com and planetf1.com, 6 Dec 2026.
// 2027 opener: Bahrain GP, Sakhir, Sunday 14 March 2027 (F1 calendar published 16 Sep 2026).
// The 15:00 UTC start is an assumption (Bahrain's usual 18:00 local start); update when F1 confirms.
// The banner hides itself once the 2027 race has started.
const SEASON_END = Date.UTC(2026, 11, 6, 15, 0, 0)   // Abu Dhabi GP 2026, chequered flag (approx.)
const OPENER = Date.UTC(2027, 2, 14, 15, 0, 0)       // Bahrain GP 2027, lights out (assumed time)

type Row = { pos: number; name: string; sub: string; pts: number; color: string }

const DRIVERS: Row[] = [
  { pos: 1, name: 'Kimi Antonelli', sub: 'Mercedes', pts: 442, color: '#27F4D2' },
  { pos: 2, name: 'Max Verstappen', sub: 'Red Bull', pts: 341, color: '#3671C6' },
  { pos: 3, name: 'George Russell', sub: 'Mercedes', pts: 294, color: '#27F4D2' },
  { pos: 4, name: 'Lando Norris', sub: 'McLaren', pts: 284, color: '#FF8000' },
  { pos: 5, name: 'Lewis Hamilton', sub: 'Ferrari', pts: 283, color: '#E8002D' },
]

const TEAMS: Row[] = [
  { pos: 1, name: 'Mercedes', sub: 'Antonelli · Russell', pts: 736, color: '#27F4D2' },
  { pos: 2, name: 'Ferrari', sub: 'Hamilton · Leclerc', pts: 545, color: '#E8002D' },
  { pos: 3, name: 'Red Bull', sub: 'Verstappen · Hadjar', pts: 485, color: '#3671C6' },
  { pos: 4, name: 'McLaren', sub: 'Norris · Piastri', pts: 484, color: '#FF8000' },
  { pos: 5, name: 'Racing Bulls', sub: 'Lawson · Lindblad', pts: 116, color: '#6692FF' },
]

const GOLD = '#D4AF37'
const pad = (n: number) => String(n).padStart(2, '0')

function Table({ title, rows }: { title: string; rows: Row[] }) {
  return (
    <div className="flex flex-col gap-2 rounded-2xl border border-line bg-card p-4 sm:p-5">
      <h2 className="mb-1 font-head text-lg font-bold sm:text-xl">{title}</h2>
      <ol className="flex flex-col gap-2">
        {rows.map((r) => {
          const champ = r.pos === 1
          return (
            <li key={r.pos}
              className="flex items-center gap-3 rounded-[10px] bg-[#0F131B] px-4 py-2.5"
              style={champ ? { border: `1px solid rgba(212,175,55,0.45)` } : undefined}>
              <span className="w-4 font-mono text-sm font-bold" style={{ color: champ ? GOLD : '#93A0B4' }}>{r.pos}</span>
              <span aria-hidden="true" className="w-1 shrink-0 rounded-sm" style={{ height: champ ? 34 : 28, background: r.color }} />
              <div className="flex min-w-0 flex-1 flex-col items-start">
                {champ && <span className="font-mono text-[9px] font-bold tracking-[0.14em]" style={{ color: GOLD }}>CHAMPION</span>}
                <span className={`truncate ${champ ? 'font-head text-base font-semibold' : 'text-[15px] font-semibold'}`}>{r.name}</span>
                <span className="text-xs text-mute">{r.sub}</span>
              </div>
              <span className="num font-bold" style={champ ? { color: GOLD, fontSize: 18 } : { fontSize: 17 }}>{r.pts}</span>
            </li>
          )
        })}
      </ol>
    </div>
  )
}

export default function SeasonFinale() {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])
  if (now >= OPENER) return null

  const left = Math.floor((OPENER - now) / 1000)
  const units = [
    { v: String(Math.floor(left / 86400)), l: 'DAYS' },
    { v: pad(Math.floor((left % 86400) / 3600)), l: 'HRS' },
    { v: pad(Math.floor((left % 3600) / 60)), l: 'MIN' },
    { v: pad(left % 60), l: 'SEC' },
  ]
  const pct = Math.min(100, Math.max(0, Math.round(((now - SEASON_END) / (OPENER - SEASON_END)) * 100)))

  return (
    <section aria-labelledby="season-close" className="flex flex-col gap-6">
      <div aria-hidden="true" className="h-2.5 rounded-sm opacity-85"
        style={{ background: 'repeating-conic-gradient(#E8ECF2 0 25%, #0B0E14 0 50%) 0 0 / 10px 10px' }} />
      <div className="flex flex-col gap-3">
        <span className="self-start rounded bg-cyan px-2.5 py-1.5 font-mono text-xs tracking-[0.14em] text-bg">SEASON 2026 · CLOSED</span>
        <h1 id="season-close" className="font-head text-4xl font-bold leading-none sm:text-5xl lg:text-6xl">That&apos;s a wrap on 2026.</h1>
        <p className="max-w-2xl text-base text-mute sm:text-[17px]">
          Final championship standings after the Abu Dhabi Grand Prix, Yas Marina, 6 December 2026. Thanks for riding along all season.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 md:gap-6">
        <Table title="Drivers' Championship" rows={DRIVERS} />
        <Table title="Constructors' Championship" rows={TEAMS} />
      </div>

      <div className="flex flex-col gap-5 rounded-2xl border border-line bg-card p-4 sm:p-7">
        <div className="flex flex-wrap items-center justify-between gap-5">
          <div className="flex min-w-0 flex-col gap-1.5">
            <span className="font-mono text-xs tracking-[0.14em] text-cyan">2027 LIGHTS OUT IN</span>
            <span className="font-head text-xl font-bold sm:text-[22px]">Bahrain Grand Prix · Sakhir</span>
            <span className="text-sm text-mute">Sunday 14 March 2027 · Testing 24 to 27 Feb</span>
          </div>
          <div className="grid w-full max-w-[420px] grid-cols-4 gap-1.5 sm:w-auto sm:flex-1 sm:gap-3" aria-live="off">
            {units.map((u, i) => (
              <div key={u.l} className={`flex min-w-0 flex-col items-center rounded-[10px] border bg-bg px-1 py-3 ${i === 3 ? 'border-cyan' : 'border-line'}`}>
                <span className={`num text-[clamp(24px,7vw,36px)] font-bold leading-tight ${i === 3 ? 'text-cyan' : ''}`}>{u.v}</span>
                <span className="text-[11px] tracking-[0.14em] text-mute">{u.l}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="flex flex-col gap-2">
          <div className="h-2 overflow-hidden rounded bg-line" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="Off season progress">
            <div className="h-full rounded bg-cyan" style={{ width: `${pct}%` }} />
          </div>
          <div className="flex flex-wrap justify-between gap-x-3 gap-y-1 font-mono text-xs text-mute">
            <span>Abu Dhabi · 6 Dec</span>
            <span className="text-cyan">Off season {pct}% done</span>
            <span>Sakhir · 14 Mar</span>
          </div>
        </div>
      </div>
    </section>
  )
}
