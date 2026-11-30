import type { Metadata } from 'next'
import EarlyAccess from '@/components/EarlyAccess'
import TrackdayLab from '@/components/TrackdayLab'

export const metadata: Metadata = {
  title: 'Track day telemetry: Formula 1 style plots from your own laps',
  description: 'Drop the file from your lap timer. Get gap curves, speed traces, brake points, mini sectors and Instagram ready cards of your own laps.',
}

const POINTS = [
  ['The same analysis, your data', 'Gap to your best lap, speed, braking, lean, mini sectors and the ideal lap. The plots Formula 1 analysts publish every weekend, made from your own session.'],
  ['Instagram ready', 'One click turns a session into a 1080 by 1350 card with your name on it. Made to be posted, not screenshotted.'],
  ['Nothing to install, nothing uploaded', 'It runs in your browser, on your phone in the paddock. Your file is read on your device and never leaves it.'],
]
const TIMERS = [
  ['RaceBox Mini, Mini S, Micro', 'CSV or VBO export'],
  ['AiM Solo 2, Solo 2 DL', 'CSV export from Race Studio 3'],
  ['RaceChrono', 'CSV or VBO export'],
  ['TrackAddict, Harry’s LapTimer', 'VBO export'],
  ['Anything else', 'Any CSV with time, latitude and longitude'],
]
const PLANS = [
  { name: 'Free', price: '$0', per: '', lines: ['Every plot on screen', 'Every lap of a session', 'One share card per session, with our mark'], cta: 'Try it now', href: '#tool', strong: false },
  { name: 'Track day pass', price: '$5', per: 'per track day', lines: ['Every session of the day', 'Unlimited share cards, no mark', 'Story size, 1080 by 1920', 'Corner report as a PDF for your notes'], cta: 'Get early access', href: '#early', strong: true },
  { name: 'Season pass', price: '$49', per: 'per year', lines: ['Everything in the day pass, all season', 'Compare with a friend’s lap', 'Your sessions kept, track by track'], cta: 'Get early access', href: '#early', strong: false },
]

export default function Trackday() {
  return (
    <div className="flex flex-col gap-14 pb-6">
      <section>
        <p className="text-xs uppercase tracking-widest text-cyan">For track day riders and club racers</p>
        <h1 className="mt-2 max-w-3xl font-head text-4xl font-bold leading-tight sm:text-5xl">Formula 1 style telemetry for your track day.</h1>
        <p className="mt-4 max-w-2xl text-base text-mute">
          Drop the file from your lap timer. Get the analysis a Formula 1 lap gets: gap curves, speed traces, brake points,
          mini sectors and your ideal lap. Then post it: every session comes out as Instagram ready content.
        </p>
        <div className="mt-6 flex flex-wrap gap-3">
          <a href="#tool" className="flex min-h-11 items-center rounded-lg bg-cyan px-5 text-sm font-semibold text-bg">Try it with the demo session</a>
          <a href="#prices" className="flex min-h-11 items-center rounded-lg border border-line px-5 text-sm text-ink hover:border-ink/60">See the prices</a>
        </div>
        <ul className="mt-8 grid gap-4 md:grid-cols-3">
          {POINTS.map(([title, text]) => (
            <li key={title} className="rounded-xl border border-line bg-card p-4">
              <h2 className="font-head text-base font-bold">{title}</h2>
              <p className="mt-1 text-sm text-mute">{text}</p>
            </li>
          ))}
        </ul>
      </section>

      <section id="tool" className="scroll-mt-6">
        <h2 className="font-head text-2xl font-bold">Your session, decoded</h2>
        <p className="mb-5 mt-2 max-w-2xl text-sm text-mute">This is the tool, not a picture of it. It opens on a demo session; open your own file and every chart below becomes yours.</p>
        <TrackdayLab />
      </section>

      <section className="grid gap-8 lg:grid-cols-2">
        <div className="min-w-0">
          <h2 className="font-head text-2xl font-bold">Works with the timer you already own</h2>
          <ul className="mt-4 divide-y divide-line rounded-xl border border-line bg-card">
            {TIMERS.map(([who, how]) => (
              <li key={who} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-4 py-3 text-sm">
                <span className="font-medium text-ink">{who}</span><span className="text-mute">{how}</span>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-mute">No lap column needed: the tool finds your laps itself. If a file does not load, send it to us and we add its format.</p>
        </div>
        <div className="min-w-0">
          <h2 className="font-head text-2xl font-bold">What you can read in a minute</h2>
          <ul className="mt-4 flex flex-col gap-3 text-sm text-mute">
            <li className="rounded-xl border border-line bg-card p-4"><span className="font-medium text-ink">Where the time went.</span> Each lap against your best, corner by corner, in seconds.</li>
            <li className="rounded-xl border border-line bg-card p-4"><span className="font-medium text-ink">Why.</span> Brake point, apex speed and exit speed side by side, so you know what to change next session.</li>
            <li className="rounded-xl border border-line bg-card p-4"><span className="font-medium text-ink">What is possible.</span> Your ideal lap: your own best pieces of the track, added up.</li>
          </ul>
        </div>
      </section>

      <section id="prices" className="scroll-mt-6">
        <h2 className="font-head text-2xl font-bold">Prices</h2>
        <p className="mt-2 max-w-2xl text-sm text-mute">A track day costs a few hundred dollars. Reading it properly costs five.</p>
        <ul className="mt-5 grid gap-4 md:grid-cols-3">
          {PLANS.map((p) => (
            <li key={p.name} className={`flex flex-col rounded-xl border bg-card p-5 ${p.strong ? 'border-cyan/60' : 'border-line'}`}>
              <h3 className="font-head text-lg font-bold">{p.name}</h3>
              <p className="mt-2"><span className="num text-4xl font-bold text-ink">{p.price}</span> <span className="text-sm text-mute">{p.per}</span></p>
              <ul className="mt-4 flex flex-1 flex-col gap-2 text-sm text-mute">
                {p.lines.map((l) => <li key={l} className="flex gap-2"><span aria-hidden="true" className="text-cyan">+</span>{l}</li>)}
              </ul>
              <a href={p.href} className={`mt-5 flex min-h-11 items-center justify-center rounded-lg px-4 text-sm font-semibold ${p.strong ? 'bg-cyan text-bg' : 'border border-line text-ink hover:border-ink/60'}`}>{p.cta}</a>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs text-mute">Launch prices. The passes open soon: the list below gets them first.</p>
      </section>

      <section id="early" className="scroll-mt-6">
        <h2 className="font-head text-2xl font-bold">Get early access</h2>
        <p className="mt-2 max-w-2xl text-sm text-mute">Tell us what you ride and which timer you use, so your file works on day one.</p>
        <div className="mt-5 max-w-3xl"><EarlyAccess /></div>
      </section>
    </div>
  )
}
