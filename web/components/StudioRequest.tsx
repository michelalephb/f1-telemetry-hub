'use client'

import { useState } from 'react'
import { sendFeedback } from '@/lib/api'

const SOURCES = ['GPS lap timer', 'Data logger', 'Racing sim', 'Timing sheets only', 'Not sure yet']

/** Request form of the Studio page. A request is stored with the site feedback (never shown publicly), marked [studio]. */
export default function StudioRequest() {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [series, setSeries] = useState('')
  const [source, setSource] = useState(SOURCES[0])
  const [message, setMessage] = useState('')
  const [trap, setTrap] = useState('')           // hidden field: bots fill it, people do not
  const [state, setState] = useState<'idle' | 'sending' | 'sent' | 'error'>('idle')
  const [err, setErr] = useState('')

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (trap) { setState('sent'); return }
    if (!email.includes('@')) { setErr('Please give an email address so we can send the sample.'); setState('error'); return }
    setState('sending')
    const text = `[studio] ${name.trim()} | ${series.trim()} | data: ${source} | ${message.trim()}`
    try {
      await sendFeedback(text.slice(0, 2000), email.trim().slice(0, 200), window.location.href.slice(0, 500))
      setState('sent')
    } catch (x) {
      setErr(x instanceof Error ? x.message : 'Could not send'); setState('error')
    }
  }

  if (state === 'sent') {
    return <p role="status" className="rounded-xl border border-cyan/40 bg-card p-5 text-ink">Thank you. Your request is in. We will write back with what we need for your sample.</p>
  }
  const field = 'min-h-11 rounded-lg border border-line bg-bg px-3 text-base text-ink'
  return (
    <form onSubmit={submit} className="flex flex-col gap-4 rounded-xl border border-line bg-card p-5 text-sm">
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1">
          <span className="text-mute">Your name</span>
          <input required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" className={field} />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-mute">Email</span>
          <input required type="email" maxLength={200} value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" className={field} />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-mute">Club, league or team</span>
          <input required maxLength={120} value={series} onChange={(e) => setSeries(e.target.value)} className={field} />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-mute">Where your lap data comes from</span>
          <select value={source} onChange={(e) => setSource(e.target.value)} className={field}>
            {SOURCES.map((s) => <option key={s}>{s}</option>)}
          </select>
        </label>
      </div>
      <label className="flex flex-col gap-1">
        <span className="text-mute">What would you like to show? (optional)</span>
        <textarea maxLength={1500} rows={3} value={message} onChange={(e) => setMessage(e.target.value)} className="rounded-lg border border-line bg-bg p-3 text-base text-ink" />
      </label>
      <input type="text" tabIndex={-1} autoComplete="off" value={trap} onChange={(e) => setTrap(e.target.value)} aria-hidden="true" className="hidden" />
      {state === 'error' && <p role="alert" className="text-loss">{err}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={state === 'sending'}
          className="flex min-h-11 items-center justify-center rounded-lg bg-cyan px-5 font-semibold text-bg disabled:opacity-60">
          {state === 'sending' ? 'Sending…' : 'Request a sample Reel'}
        </button>
        <span className="text-xs text-mute">No files yet. We reply by email and tell you what to send.</span>
      </div>
    </form>
  )
}
