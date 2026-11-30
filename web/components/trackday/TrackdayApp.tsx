'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { parseFile } from '@/lib/trackday/parse'
import { buildSession, fmtLap, gateAt, toUnit, type Session, type SpeedUnit } from '@/lib/trackday/analyze'
import { sampleSession } from '@/lib/trackday/sample'
import { cornersCsv, download, lapsCsv, shareCard } from '@/lib/trackday/export'
import { SUPPORTED_FORMATS, type Parsed } from '@/lib/trackday/types'
import { VENUES, detect, gateFromStart, nameCorners, trackDefinition, type Detection, type Layout, type Venue } from '@/lib/trackday/tracks'
import { SpeedTrace, TrackMap } from './charts'

type Loaded = { name: string; parsed: Parsed }
type Chosen = { venue: Venue | null; layout: Layout | null; confirmed: boolean; byUser: boolean }

/** pick: null follows detection; 'none' means not a listed track; 'venue/layout' is the rider's choice ('venue/' when only the venue is known). */
function resolveTrack(det: Detection | null, pick: string | null): Chosen {
  if (pick === null) return { venue: det?.venue ?? null, layout: det?.layout ?? null, confirmed: !!det?.layout && !det.ambiguous, byUser: false }
  if (pick === 'none') return { venue: null, layout: null, confirmed: false, byUser: true }
  const [v, l] = pick.split('/')
  const venue = VENUES.find((x) => x.id === v) ?? null
  const layout = venue?.layouts.find((x) => x.id === l) ?? null
  return { venue, layout, confirmed: !!layout, byUser: true }
}

const ACCEPT = Array.from(new Set(SUPPORTED_FORMATS.flatMap((f) => f.ext))).join(',')

function track(event: string, props: Record<string, string | number> = {}) {
  // Same hook as the rest of the site (Google Analytics through window.gtag when present). No file content is sent.
  const w = globalThis as unknown as { gtag?: (...a: unknown[]) => void }
  try { w.gtag?.('event', event, props) } catch { /* analytics is optional */ }
}

export default function TrackdayApp() {
  const [me, setMe] = useState<Loaded | null>(null)
  const [friend, setFriend] = useState<Loaded | null>(null)
  const [gateIdx, setGateIdx] = useState<number | null>(null)
  const [unit, setUnit] = useState<SpeedUnit>('mph')
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [cmp, setCmp] = useState<string>('auto')
  const [hover, setHover] = useState<number | null>(null)
  const [pick, setPick] = useState<string | null>(null)

  const load = useCallback(async (file: File, who: 'me' | 'friend') => {
    setError(null)
    setBusy(`Reading ${file.name}`)
    const t0 = performance.now()
    try {
      const parsed = await parseFile(file)
      if (who === 'me') { setMe({ name: file.name, parsed }); setGateIdx(null); setPick(null); setFriend(null); setCmp('auto') } else { setFriend({ name: file.name, parsed }); setCmp('friend') }
      track('trackday_file', { format: parsed.format, fixes: parsed.fixes.length, ms: Math.round(performance.now() - t0), who })
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
      track('trackday_error', { ext: file.name.split('.').pop() ?? '', msg: (e instanceof Error ? e.message : '').slice(0, 90) })
    } finally {
      setBusy(null)
    }
  }, [])

  const base = useMemo<Session | null>(() => (me ? buildSession(me.parsed) : null), [me])
  const det = useMemo<Detection | null>(() => (base ? detect(base) : null), [base])
  const chosen = useMemo(() => resolveTrack(det, pick), [det, pick])
  useEffect(() => { if (det) track('trackday_detect', { venue: det.venue?.id ?? 'none', layout: det.layout?.id ?? 'none', confidence: det.confidence }) }, [det])

  const session = useMemo<Session | null>(() => {
    if (!me || !base) return null
    let s = base
    // A start line moved by hand wins; otherwise the official line of a confirmed layout, when one is stored.
    if (gateIdx !== null) s = buildSession(me.parsed, { origin: base.origin, gate: gateAt(base.points, gateIdx) })
    else if (chosen.confirmed && chosen.layout?.start) s = buildSession(me.parsed, { origin: base.origin, gate: gateFromStart(chosen.layout.start) })
    if (chosen.confirmed && chosen.layout?.turns?.length) s = { ...s, corners: nameCorners(s.corners, chosen.layout.turns, s.origin) }
    return s
  }, [me, base, gateIdx, chosen])

  const friendSession = useMemo<Session | null>(() => {
    if (!friend || !session) return null
    return buildSession(friend.parsed, { origin: session.origin, gate: session.gate, corners: session.corners })
  }, [friend, session])

  if (!me || !session) {
    return (
      <div className="space-y-8">
        <Intro />
        <Upload onFile={(f) => load(f, 'me')} onSample={() => { setMe({ name: 'Sample session', parsed: sampleSession() }); setGateIdx(null); setPick(null); setFriend(null); track('trackday_sample') }} busy={busy} error={error} />
        <Formats />
      </div>
    )
  }

  const s = session
  const best = s.best >= 0 ? s.laps[s.best] : null
  // What the speed trace compares the best lap with: the friend's best, a chosen lap, or the second best lap.
  const ranked = s.laps.map((l, i) => ({ l, i })).filter((x) => x.l.valid).sort((a, b) => a.l.time - b.l.time)
  let other: { trace: Session['laps'][number]['trace']; label: string } | null = null
  if (cmp === 'friend' && friendSession && friendSession.best >= 0) other = { trace: friendSession.laps[friendSession.best].trace, label: 'Friend' }
  else if (cmp.startsWith('lap:')) { const l = s.laps[Number(cmp.slice(4))]; if (l) other = { trace: l.trace, label: `Lap ${l.n}` } }
  else if (ranked[1]) other = { trace: ranked[1].l.trace, label: `Lap ${ranked[1].l.n}` }
  const bl = s.best >= 0 ? s.cornerLaps[s.best] : undefined
  const u = unit === 'mph' ? 'mph' : 'km/h'
  const official = chosen.confirmed && !!chosen.layout?.turns?.length && s.corners.some((c) => !/^C\d+$/.test(c.name))
  const cardTitle = chosen.confirmed && chosen.venue && chosen.layout ? `${chosen.venue.short} ${chosen.layout.name}` : me.name.replace(/\.\w+$/, '')

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="font-mono text-xs uppercase tracking-[0.16em] text-[#C9A96E]">Track day debrief</p>
          <h1 className="mt-1 font-head text-2xl font-bold sm:text-3xl">{me.name}</h1>
          <p className="mt-1 text-sm text-mute">
            {s.source.format}{s.source.device ? ` · ${s.source.device}` : ''} · {s.quality.rateHz >= 2 ? Math.round(s.quality.rateHz) : s.quality.rateHz.toFixed(1)} Hz
            {s.source.startTime ? ` · ${s.source.startTime.toLocaleString()}` : ''} · {s.laps.length} laps, {s.laps.filter((l) => l.valid).length} timed
          </p>
          {det && <TrackChip det={det} chosen={chosen} pick={pick} lineMoved={gateIdx !== null} onPick={(v) => { setPick(v); track('trackday_pick_track', { pick: v ?? 'auto' }) }} />}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Speed unit" className="flex rounded-lg border border-line p-0.5 text-sm">
            {(['mph', 'kmh'] as const).map((x) => (
              <button key={x} type="button" onClick={() => setUnit(x)} aria-pressed={unit === x}
                className={`min-h-10 rounded-md px-3 ${unit === x ? 'bg-cyan text-bg' : 'text-mute hover:text-ink'}`}>{x === 'mph' ? 'mph' : 'km/h'}</button>
            ))}
          </div>
          <FileButton label={friend ? 'Change friend’s file' : 'Compare with a friend'} onFile={(f) => load(f, 'friend')} />
          <button type="button" onClick={() => { setMe(null); setFriend(null); setError(null) }} className="min-h-11 rounded-lg border border-line px-4 text-sm text-ink hover:border-ink/60">New file</button>
        </div>
      </div>
      {busy && <p role="status" className="text-sm text-mute">{busy}…</p>}
      {error && <p role="alert" className="rounded-lg border border-loss/50 bg-loss/10 p-3 text-sm">{error}</p>}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Kpi label="Best lap" value={fmtLap(best?.time)} sub={best ? `Lap ${best.n}` : 'No timed lap'} />
        <Kpi label="Ideal lap" value={fmtLap(s.ideal)} sub="Best of each corner" />
        <Kpi label="Gap to ideal" value={best && s.ideal !== null ? (best.time - s.ideal).toFixed(3) : 'n/a'} unit="s" accent />
        <Kpi label="Top speed" value={String(Math.round(toUnit(s.topSpeed, unit)))} unit={u} />
        <Kpi label="Data quality" value={`${s.quality.score}`} unit="/100" sub={s.quality.label} />
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
        <section className="rounded-xl border border-line bg-card p-4">
          <h2 className="mb-3 text-xs uppercase tracking-wider text-mute">Best lap, coloured by speed</h2>
          <TrackMap s={s} hover={hover} unit={unit} onPick={(i) => { setGateIdx(i); track('trackday_move_line') }} />
          {gateIdx !== null && <button type="button" className="mt-2 text-xs text-cyan underline" onClick={() => setGateIdx(null)}>Put the start line back where it was found</button>}
        </section>
        <section className="rounded-xl border border-line bg-card p-4">
          <h2 className="text-xs uppercase tracking-wider text-mute">Debrief</h2>
          <p className="mt-1 font-head text-xl font-bold">Next session, in order of payoff</p>
          {s.debrief.length ? (
            <ol className="mt-4 space-y-4">
              {s.debrief.map((d) => (
                <li key={d.corner} className="flex gap-3">
                  <span className="w-9 shrink-0 font-mono text-sm font-bold text-[#C9A96E]">{s.corners[d.corner].name}</span>
                  <div>
                    <p className="text-sm leading-relaxed">{d.text}</p>
                    <p className="mt-0.5 font-mono text-xs text-cyan">up to {d.loss.toFixed(2)} s</p>
                  </div>
                </li>
              ))}
            </ol>
          ) : <p className="mt-4 text-sm text-mute">{s.best < 0 ? 'No timed laps yet, so no debrief. Check the start line on the map.' : 'Your best lap is already within 0.03 s of your best in every corner. Consistent day.'}</p>}
          <p className="mt-4 text-xs text-mute">Compared with your own best in each corner today. {official ? 'Corners carry the official turn numbers of this layout.' : 'Corners are numbered from your start line, not the official turn numbers.'} Brake points are estimated from GPS speed.</p>
          <div className="mt-5 flex flex-wrap gap-2 border-t border-line pt-4">
            <button type="button" onClick={async () => { download(`${me.name.replace(/\.\w+$/, '')}_debrief.png`, await shareCard(s, unit, cardTitle)); track('trackday_export', { kind: 'png' }) }}
              className="min-h-11 rounded-lg bg-cyan px-4 text-sm font-semibold text-bg">Export share card</button>
            <button type="button" onClick={() => { download('laps.csv', lapsCsv(s, unit)); track('trackday_export', { kind: 'laps_csv' }) }} className="min-h-11 rounded-lg border border-line px-4 text-sm hover:border-ink/60">Laps CSV</button>
            <button type="button" onClick={() => { download('corners.csv', cornersCsv(s, unit)); track('trackday_export', { kind: 'corners_csv' }) }} className="min-h-11 rounded-lg border border-line px-4 text-sm hover:border-ink/60">Corners CSV</button>
          </div>
        </section>
      </div>

      {best && (
        <section className="rounded-xl border border-line bg-card p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-xs uppercase tracking-wider text-mute">Speed, best lap (lap {best.n}){other ? ` against ${other.label.toLowerCase() === 'friend' ? 'your friend’s best' : other.label.toLowerCase()}` : ''}</h2>
            <label className="flex items-center gap-2 text-sm text-mute">Compare with
              <select value={cmp} onChange={(e) => setCmp(e.target.value)} className="min-h-10 rounded-lg border border-line bg-bg px-2 text-ink">
                <option value="auto">Second best lap</option>
                {friendSession && friendSession.best >= 0 && <option value="friend">Friend, best lap {fmtLap(friendSession.laps[friendSession.best].time)}</option>}
                {s.laps.map((l, i) => i !== s.best && <option key={i} value={`lap:${i}`}>Lap {l.n}, {fmtLap(l.time)}{l.valid ? '' : ' (slow)'}</option>)}
              </select>
            </label>
          </div>
          <SpeedTrace a={best.trace} b={other?.trace ?? null} s={s} unit={unit} labelA="You" labelB={other?.label ?? ''} hover={hover} onHover={setHover} />
        </section>
      )}

      {friend && friendSession && <FriendPanel s={s} f={friendSession} unit={unit} name={friend.name} />}

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-line bg-card p-4">
          <h2 className="mb-3 text-xs uppercase tracking-wider text-mute">Corners on your best lap</h2>
          {s.corners.length ? (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-xs text-mute"><th className="py-1 pr-3 font-normal">Corner</th><th className="pr-3 font-normal">Lost</th><th className="pr-3 font-normal">Apex</th><th className="pr-3 font-normal">Brake to apex</th><th className="font-normal">Best on</th></tr></thead>
                <tbody>
                  {s.corners.map((c, i) => {
                    const loss = bl ? bl[i].time - s.bestSeg[i].time : 0
                    return (
                      <tr key={c.n} className="border-t border-line">
                        <td className="py-1.5 pr-3 font-mono">{c.name}</td>
                        <td className={`pr-3 num ${loss >= 0.05 ? 'text-[#C9A96E]' : ''}`}>{loss.toFixed(2)} s</td>
                        <td className="pr-3 num">{bl ? `${Math.round(toUnit(bl[i].minV, unit))} ${u}` : ''}</td>
                        <td className="pr-3 num">{bl?.[i].brakeDist != null ? `${Math.round(bl[i].brakeDist as number)} m` : 'no braking'}</td>
                        <td className="num text-mute">lap {s.laps[s.bestSeg[i].lap]?.n}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          ) : <p className="text-sm text-mute">No corners found yet.</p>}
        </section>
        <section className="rounded-xl border border-line bg-card p-4">
          <h2 className="mb-3 text-xs uppercase tracking-wider text-mute">Laps</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs text-mute"><th className="py-1 pr-3 font-normal">Lap</th><th className="pr-3 font-normal">Time</th><th className="pr-3 font-normal">To best</th><th className="font-normal">Note</th></tr></thead>
              <tbody>
                {s.laps.map((l, i) => (
                  <tr key={l.n} className={`border-t border-line ${i === s.best ? 'text-cyan' : l.valid ? '' : 'text-mute'}`}>
                    <td className="py-1.5 pr-3 num">{l.n}</td>
                    <td className="pr-3 num">{fmtLap(l.time)}</td>
                    <td className="pr-3 num">{best && l.valid ? (i === s.best ? 'best' : `+${(l.time - best.time).toFixed(3)}`) : ''}</td>
                    <td className="text-xs">{l.valid ? <button type="button" className="text-mute underline hover:text-ink" onClick={() => setCmp(`lap:${i}`)}>compare</button> : l.why}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <section className="rounded-xl border border-line bg-card p-4 text-sm">
        <h2 className="mb-2 text-xs uppercase tracking-wider text-mute">About this file</h2>
        <ul className="list-disc space-y-1 pl-5 text-mute">
          {s.quality.reasons.map((r) => <li key={r}>{r}</li>)}
          {s.notes.map((n) => <li key={n}>{n}</li>)}
          <li>Your file was read in this browser. Nothing was uploaded.</li>
        </ul>
        {det && s.best >= 0 && (
          <button type="button" className="mt-3 text-xs text-cyan underline"
            onClick={() => { download(`trackdef_${chosen.venue?.id ?? 'unknown'}_${chosen.layout?.id ?? 'layout'}.json`, JSON.stringify(trackDefinition(s, { ...det, venue: chosen.venue, layout: chosen.layout }), null, 2), 'application/json'); track('trackday_export', { kind: 'trackdef' }) }}>
            Export this circuit&apos;s start line and corners (helps us add your track)
          </button>
        )}
      </section>
    </div>
  )
}

function TrackChip({ det, chosen, pick, lineMoved, onPick }: { det: Detection; chosen: Chosen; pick: string | null; lineMoved: boolean; onPick: (v: string | null) => void }) {
  const label = chosen.venue ? `${chosen.venue.name}${chosen.layout && chosen.confirmed ? `, ${chosen.layout.name}` : ''}` : 'Track not recognised'
  const status = chosen.byUser ? 'Chosen' : chosen.confirmed ? 'Detected' : chosen.venue ? 'Detected venue' : null
  const needsPick = !chosen.byUser && chosen.venue && !chosen.confirmed
  const value = pick ?? (needsPick ? '' : det.venue ? `${det.venue.id}/${det.layout?.id ?? ''}` : 'none')
  const missing = chosen.confirmed && chosen.layout && (!chosen.layout.start || !chosen.layout.turns?.length)
  return (
    <div className="mt-3 max-w-2xl rounded-lg border border-line bg-card px-3 py-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        {status && <span className={`rounded px-1.5 py-0.5 font-mono text-[11px] uppercase tracking-wider ${chosen.confirmed ? 'bg-cyan/15 text-cyan' : 'bg-[#C9A96E]/15 text-[#C9A96E]'}`}>{status}</span>}
        <span className="font-semibold">{label}</span>
        <label className="ml-auto flex items-center gap-2 text-xs text-mute">{needsPick ? 'Confirm layout' : 'Wrong?'}
          <select aria-label="Track and layout" value={value} onChange={(e) => onPick(e.target.value)} className="min-h-9 max-w-[14rem] rounded-md border border-line bg-bg px-2 text-ink">
            {needsPick && <option value="" disabled>Choose a layout</option>}
            {VENUES.map((v) => (
              <optgroup key={v.id} label={v.name}>
                <option value={`${v.id}/`}>{v.short}, layout not listed</option>
                {v.layouts.map((l) => <option key={l.id} value={`${v.id}/${l.id}`}>{v.short}, {l.name}</option>)}
              </optgroup>
            ))}
            <option value="none">Another track</option>
          </select>
        </label>
        {pick !== null && <button type="button" className="text-xs text-mute underline" onClick={() => onPick(null)}>use detection</button>}
      </div>
      {!chosen.byUser && <p className="mt-1 text-xs text-mute">{det.reason}{needsPick && det.fits.length > 1 ? ` Possible: ${det.fits.map((f) => f.layout.name).join(', ')}.` : ''}</p>}
      {chosen.confirmed && chosen.layout?.note && <p className="mt-1 text-xs text-mute">{chosen.layout.note}</p>}
      {chosen.venue?.note && !chosen.confirmed && <p className="mt-1 text-xs text-mute">{chosen.venue.note}</p>}
      {missing && !lineMoved && <p className="mt-1 text-xs text-mute">Official start line and turn numbers for this layout are not entered yet, so laps are timed on the automatic line.</p>}
    </div>
  )
}

function FriendPanel({ s, f, unit, name }: { s: Session; f: Session; unit: SpeedUnit; name: string }) {
  const a = s.best >= 0 ? s.cornerLaps[s.best] : undefined
  const b = f.best >= 0 ? f.cornerLaps[f.best] : undefined
  const u = unit === 'mph' ? 'mph' : 'km/h'
  if (!a || !b) return <section className="rounded-xl border border-line bg-card p-4 text-sm text-mute">No timed lap in {name} on your start line. Both files must be from the same circuit and layout.</section>
  const da = s.laps[s.best].time
  const db = f.laps[f.best].time
  return (
    <section className="rounded-xl border border-line bg-card p-4">
      <h2 className="text-xs uppercase tracking-wider text-mute">You against your friend, corner by corner</h2>
      <p className="mt-1 font-head text-xl font-bold">{db < da ? `Your friend is ${(da - db).toFixed(3)} s quicker` : `You are ${(db - da).toFixed(3)} s quicker`} over the best laps</p>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs text-mute"><th className="py-1 pr-3 font-normal">Corner</th><th className="pr-3 font-normal">Time difference</th><th className="pr-3 font-normal">Apex, you / friend</th><th className="font-normal">Brake to apex, you / friend</th></tr></thead>
          <tbody>
            {s.corners.map((c, i) => {
              const d = a[i].time - b[i].time
              return (
                <tr key={c.n} className="border-t border-line">
                  <td className="py-1.5 pr-3 font-mono">{c.name}</td>
                  <td className={`pr-3 num ${Math.abs(d) >= 0.05 ? (d > 0 ? 'text-[#C9A96E]' : 'text-cyan') : ''}`}>{d > 0 ? `friend +${d.toFixed(2)} s` : `you +${(-d).toFixed(2)} s`}</td>
                  <td className="pr-3 num">{Math.round(toUnit(a[i].minV, unit))} / {Math.round(toUnit(b[i].minV, unit))} {u}</td>
                  <td className="num">{a[i].brakeDist != null ? `${Math.round(a[i].brakeDist as number)} m` : 'no braking'} / {b[i].brakeDist != null ? `${Math.round(b[i].brakeDist as number)} m` : 'no braking'}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-mute">Your friend&apos;s laps are timed on your start line and split at your corners, so both sides are measured the same way.</p>
    </section>
  )
}

function Kpi({ label, value, unit, sub, accent }: { label: string; value: string; unit?: string; sub?: string; accent?: boolean }) {
  return (
    <div className="rounded-xl border border-line bg-card px-4 py-3">
      <p className="text-[11px] uppercase tracking-wider text-mute">{label}</p>
      <p className={`mt-1 font-mono text-2xl font-bold ${accent ? 'text-cyan' : ''}`}>{value}{unit && <span className="ml-1 text-sm text-cyan">{unit}</span>}</p>
      {sub && <p className="text-xs text-mute">{sub}</p>}
    </div>
  )
}

function FileButton({ label, onFile }: { label: string; onFile: (f: File) => void }) {
  const ref = useRef<HTMLInputElement>(null)
  return (
    <>
      <button type="button" onClick={() => ref.current?.click()} className="min-h-11 rounded-lg border border-line px-4 text-sm text-ink hover:border-cyan/60">{label}</button>
      <input ref={ref} type="file" accept={ACCEPT} className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = '' }} />
    </>
  )
}

function Intro() {
  return (
    <section className="max-w-3xl">
      <p className="font-mono text-xs uppercase tracking-[0.16em] text-[#C9A96E]">Track day analysis · early access</p>
      <h1 className="mt-2 font-head text-4xl font-bold leading-tight sm:text-5xl">Your laps, read like a <span className="text-cyan">race engineer</span> would.</h1>
      <p className="mt-4 text-lg text-mute">Drop the file from your logger, phone app or GoPro. Get every lap, your ideal lap, where you lose time in each corner, and three things to change next session.</p>
    </section>
  )
}

function Upload({ onFile, onSample, busy, error }: { onFile: (f: File) => void; onSample: () => void; busy: string | null; error: string | null }) {
  const [over, setOver] = useState(false)
  const ref = useRef<HTMLInputElement>(null)
  return (
    <section>
      <div
        onDragOver={(e) => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files?.[0]; if (f) onFile(f) }}
        className={`flex flex-col items-center justify-center gap-4 rounded-2xl border-2 border-dashed px-6 py-12 text-center ${over ? 'border-cyan bg-cyan/5' : 'border-line bg-card'}`}>
        <p className="font-head text-xl font-bold">Drop your session file here</p>
        <p className="max-w-md text-sm text-mute">RaceChrono, AiM, VBOX, Garmin, GoPro, GPX, NMEA or any CSV with time, latitude and longitude. Read on your device; nothing is uploaded.</p>
        <div className="flex flex-wrap justify-center gap-3">
          <button type="button" onClick={() => ref.current?.click()} className="min-h-11 rounded-lg bg-cyan px-5 font-semibold text-bg">Choose a file</button>
          <button type="button" onClick={onSample} className="min-h-11 rounded-lg border border-line px-5 text-ink hover:border-ink/60">Try sample data</button>
        </div>
        <input ref={ref} type="file" accept={ACCEPT} className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = '' }} />
        {busy && <p role="status" className="text-sm text-mute">{busy}…</p>}
        {error && <p role="alert" className="max-w-xl rounded-lg border border-loss/50 bg-loss/10 p-3 text-left text-sm">{error}</p>}
      </div>
    </section>
  )
}

function Formats() {
  return (
    <section>
      <h2 className="font-head text-lg font-bold">Files it reads</h2>
      <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {SUPPORTED_FORMATS.map((f) => (
          <div key={f.name} className="rounded-xl border border-line bg-card p-4">
            <p className="font-semibold">{f.name} <span className="font-mono text-xs text-mute">{f.ext.join(' ')}</span></p>
            <p className="mt-1 text-sm text-mute">{f.from}</p>
          </div>
        ))}
      </div>
      <p className="mt-4 text-sm text-mute">AiM .xrk files: open the session in Race Studio and export CSV. Garmin watches: set recording to every second. Best results come from a 10 Hz or faster GPS.</p>
    </section>
  )
}
