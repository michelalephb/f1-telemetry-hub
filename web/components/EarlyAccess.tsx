'use client'

import { useState } from 'react'
import { sendFeedback } from '@/lib/api'

const TIMERS = ['RaceBox', 'AiM Solo 2 or Solo 2 DL', 'RaceChrono', 'TrackAddict or Harry’s LapTimer', 'Another one', 'None yet']
const PLANS = ['Free', 'Track day pass', 'Season pass', 'Not sure yet']

/** Early access list of the track day tool. A request is stored with the site feedback (never shown publicly), marked [trackday]. */
export default function EarlyAccess() {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [ride, setRide] = useState('')
  const [track, setTrack] = useState('')
  const [timer, setTimer] = useState(TIMERS[0])
  const [plan, setPlan] = useState(PLANS[1])
  const [trap, setTrap] = useState('')           // hidden field: bots fill it, people do not
  const [state, setState] = useState<'idle' | 'sending' | 'sent' | 'error'>('idle')
  const [err, setErr] = useState('')

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (trap) { setState('sent'); return }
    if (!email.includes('@')) { setErr('Please give an email address so we can write to you.'); setState('error'); return }
    setState('sending')
    const text = `[trackday] ${name.trim()} | rides: ${ride.trim()} | track: ${track.trim()} | timer: ${timer} | plan: ${plan}`
    try {
      await sendFeedback(text.slice(0, 2000), email.trim().slice(0, 200), window.location.href.slice(0, 500))
      setState('sent')
    } catch (x) {
      setErr(x instanceof Error ? x.message : 'Could not send'); setState('error')
    }
  }

  if (state === 'sent') {
    return <p role="status" className="rounded-xl border border-cyan/40 bg-card p-5 text-ink">You are on the list. We will write when the passes open.</p>
  }
  const field = 'min-h-11 rounded-lg border border-line bg-bg px-3 text-base text-ink'
  return (
    <form onSubmit={submit} className="flex flex-col gap-4 rounded-xl border border-line bg-card p-5 text-sm">
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1"><span className="text-mute">Your name</span>
          <input required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" className={field} /></label>
        <label className="flex flex-col gap-1"><span className="text-mute">Email</span>
          <input required type="email" maxLength={200} value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" className={field} /></label>
        <label className="flex flex-col gap-1"><span className="text-mute">What you ride or drive</span>
          <input maxLength={80} value={ride} onChange={(e) => setRide(e.target.value)} className={field} /></label>
        <label className="flex flex-col gap-1"><span className="text-mute">Your home track</span>
          <input maxLength={80} value={track} onChange={(e) => setTrack(e.target.value)} className={field} /></label>
        <label className="flex flex-col gap-1"><span className="text-mute">Your lap timer</span>
          <select value={timer} onChange={(e) => setTimer(e.target.value)} className={field}>{TIMERS.map((s) => <option key={s}>{s}</option>)}</select></label>
        <label className="flex flex-col gap-1"><span className="text-mute">The plan you would pick</span>
          <select value={plan} onChange={(e) => setPlan(e.target.value)} className={field}>{PLANS.map((s) => <option key={s}>{s}</option>)}</select></label>
      </div>
      <input type="text" tabIndex={-1} autoComplete="off" value={trap} onChange={(e) => setTrap(e.target.value)} aria-hidden="true" className="hidden" />
      {state === 'error' && <p role="alert" className="text-loss">{err}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={state === 'sending'} className="flex min-h-11 items-center justify-center rounded-lg bg-cyan px-5 font-semibold text-bg disabled:opacity-60">
          {state === 'sending' ? 'Sending…' : 'Join the early access list'}
        </button>
        <span className="text-xs text-mute">No payment now. One email when the passes open.</span>
      </div>
    </form>
  )
}
