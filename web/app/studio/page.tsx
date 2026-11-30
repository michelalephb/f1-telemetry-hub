import type { Metadata } from 'next'
import LoopVideo from '@/components/LoopVideo'
import StudioRequest from '@/components/StudioRequest'

export const metadata: Metadata = {
  title: 'Studio: your laps as 3D Reels',
  description: 'Send lap files from your kart, club or sim race. Get vertical 3D videos in your colours, ready to post.',
}

const BASE = process.env.NEXT_PUBLIC_BASE_PATH ?? ''
const clip = (name: string) => ({ src: `${BASE}/studio/${name}.mp4`, poster: `${BASE}/studio/${name}.jpg` })

const FORMATS = [
  { file: 'brakes', name: 'Who brakes latest', line: 'Every big stop on the lap. One lane per driver, the brake point in metres before the apex.' },
  { file: 'classes', name: 'Corner classes', line: 'Slow, medium and fast corners, sorted from the data. Who is quickest in each kind.' },
  { file: 'duel', name: 'The duel', line: 'Two drivers, one corner at a time. Who wins it and by how much.' },
  { file: 'sectors', name: 'The ideal lap', line: 'The best sector of anyone, added up. The lap nobody drove, against the best real one.' },
]
const COLUMNS = [
  ['t_s', 'Time since the start of the lap', 'seconds', 'Needed'],
  ['x_m, y_m', 'Position on the circuit (or latitude and longitude)', 'metres', 'Needed'],
  ['speed_kph', 'Speed. Worked out from the positions when missing', 'km/h', 'Optional'],
  ['brake', 'Brake on or off. Without it the brake point comes from the speed trace', '0 or 1', 'Optional'],
]
const STEPS = [
  ['Send the laps', 'One file per driver from your lap timer, logger or sim. One lap or the whole session: the fastest lap is found for you.'],
  ['We find the story', 'The corners, their class, every brake point and every sector come out of your data. Each number is checked and carries its unit.'],
  ['Post the Reels', 'You get mp4 files, 1080 by 1920, 30 frames a second, with your name, your event and your colours. No watermark of ours unless you want it.'],
]
const WHO = ['Karting clubs and leagues', 'Track day organisers', 'Sim racing leagues', 'Driver coaches', 'Young drivers and their sponsors']

export default function Studio() {
  return (
    <div className="flex flex-col gap-14 pb-6">
      <section className="grid items-center gap-8 md:grid-cols-[1.25fr_1fr]">
        <div>
          <p className="text-xs uppercase tracking-widest text-cyan">Studio</p>
          <h1 className="mt-2 font-head text-4xl font-bold leading-tight sm:text-5xl">Your laps, as 3D Reels.</h1>
          <p className="mt-4 max-w-xl text-base text-mute">
            Send the lap files from your kart, club or sim race. We find the story in the data and send back vertical
            videos in your colours, ready to post.
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <a href="#request" className="flex min-h-11 items-center rounded-lg bg-cyan px-5 text-sm font-semibold text-bg">Request a sample Reel</a>
            <a href="#formats" className="flex min-h-11 items-center rounded-lg border border-line px-5 text-sm text-ink hover:border-ink/60">See the four formats</a>
          </div>
          <p className="mt-5 max-w-xl text-xs text-mute">
            The clips on this page show a made up kart league and laps from a model. Your Reels are built from your data only.
          </p>
        </div>
        <div className="mx-auto w-full max-w-[300px]">
          <LoopVideo {...clip('brakes')} label="Sample Reel: who brakes latest, four drivers at three corners" />
        </div>
      </section>

      <section id="formats" className="scroll-mt-6">
        <h2 className="font-head text-2xl font-bold">Four formats from the same lap files</h2>
        <p className="mt-2 max-w-2xl text-sm text-mute">Every Reel answers one question and ends on one line a fan can repeat.</p>
        <ul className="mt-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
          {FORMATS.map((f) => (
            <li key={f.file} className="flex flex-col gap-3 rounded-xl border border-line bg-card p-3">
              <LoopVideo {...clip(f.file)} label={`Sample Reel: ${f.name}`} />
              <div className="px-1 pb-1">
                <h3 className="font-head text-base font-bold">{f.name}</h3>
                <p className="mt-1 text-sm text-mute">{f.line}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section className="grid gap-8 lg:grid-cols-2">
        <div className="min-w-0">
          <h2 className="font-head text-2xl font-bold">How it works</h2>
          <ol className="mt-5 flex flex-col gap-4">
            {STEPS.map(([title, text], k) => (
              <li key={title} className="flex gap-4 rounded-xl border border-line bg-card p-4">
                <span className="num flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-cyan/50 text-sm font-bold text-cyan">{k + 1}</span>
                <div>
                  <h3 className="font-head text-base font-bold">{title}</h3>
                  <p className="mt-1 text-sm text-mute">{text}</p>
                </div>
              </li>
            ))}
          </ol>
        </div>
        <div className="min-w-0">
          <h2 className="font-head text-2xl font-bold">What you send</h2>
          <p className="mt-2 text-sm text-mute">A CSV file per driver. Most lap timers, data loggers and racing sims export one.</p>
          <div className="mt-4 overflow-x-auto rounded-xl border border-line bg-card">
            <table className="w-full min-w-[420px] text-left text-sm">
              <thead className="text-xs uppercase tracking-widest text-mute">
                <tr><th className="px-4 py-3 font-medium">Column</th><th className="px-4 py-3 font-medium">What it is</th><th className="px-4 py-3 font-medium">Unit</th><th className="px-4 py-3 font-medium" /></tr>
              </thead>
              <tbody>
                {COLUMNS.map(([col, what, unit, need]) => (
                  <tr key={col} className="border-t border-line">
                    <td className="num px-4 py-3 text-cyan">{col}</td>
                    <td className="px-4 py-3 text-ink">{what}</td>
                    <td className="px-4 py-3 text-mute">{unit}</td>
                    <td className={`px-4 py-3 text-xs ${need === 'Needed' ? 'text-ink' : 'text-mute'}`}>{need}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h2 className="mt-8 font-head text-2xl font-bold">Who it is for</h2>
          <ul className="mt-4 flex flex-wrap gap-2">
            {WHO.map((w) => <li key={w} className="rounded-full border border-line px-3 py-1.5 text-sm text-ink">{w}</li>)}
          </ul>
        </div>
      </section>

      <section id="request" className="scroll-mt-6">
        <h2 className="font-head text-2xl font-bold">Request a sample Reel</h2>
        <p className="mt-2 max-w-2xl text-sm text-mute">
          Tell us who you are and what data you have. The first Reel from your own laps is the sample.
        </p>
        <div className="mt-5 max-w-3xl"><StudioRequest /></div>
        <p className="mt-4 max-w-3xl text-xs text-mute">
          Studio works with your own data. It does not sell or license Formula 1 timing data, and the videos carry your name, not ours.
        </p>
      </section>
    </div>
  )
}
