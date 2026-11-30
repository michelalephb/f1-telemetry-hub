# Studio: lap files in, 3D Reels out

The engine behind the Studio service: a client sends lap files of any circuit (karts, club racing, track days,
sim racing) and gets vertical 3D videos in his own colours. It is the 3D Reel renderer of the Instagram page,
made independent of Formula 1 data: nothing here reads OpenF1, Supabase or the rest of the pipeline.

```
studio/
  jobs/<job>/job.json      who the client is, his colours, his drivers and their lap files
  jobs/<job>/laps/*.csv    one CSV per driver: t_s, x_m, y_m (or lat, lon), and speed_kph, brake when the logger has them
  prep.py                  finds corners, classes, brake points, sectors: writes one scene.json
  render/studio.html, .js  the four templates (Three.js): brakes, classes, duel, sectors
  render/render.js         steps the page frame by frame in headless Chromium, pipes the frames to ffmpeg
  sample/make_sample.py    a made up kart league on a made up circuit, to test and to show
.github/workflows/studio.yml   runs a job on GitHub and keeps the mp4 files as an artifact
```

## Run a job

On GitHub: Actions, "studio", Run workflow, job = the folder name under `studio/jobs` (default `sample`).
The videos come back as the artifact `studio-<job>`, kept 30 days. A push that touches `studio/` renders the sample.

On a computer:

```
pip install numpy scipy
cd studio/render && npm ci && npx playwright install chromium && cd ../..
python studio/sample/make_sample.py                   # only for the sample job
python studio/prep.py studio/jobs/sample studio/out/sample
node studio/render/render.js studio/out/sample/scene.json studio/out/sample
```

`--only brakes,duel` renders some templates; `--stills 40,200` writes PNG frames instead of a video (for checks).
A 15 second Reel renders in one to two minutes on a GitHub runner without a graphics card (the four sample Reels: about 6 minutes).

## A new client

1. Make `studio/jobs/<client>_<event>/` with the lap files in `laps/`.
2. Write `job.json`:

```json
{
  "client": "Northgate Kart League", "event": "Round 6, Final", "track": "Harbour Loop",
  "accent": "#00E5FF", "source": "Laps: club timing, 20 Hz GPS",
  "templates": ["brakes", "classes", "duel", "sectors"], "duel": ["KOS", "LIN"],
  "drivers": [{"code": "KOS", "name": "Kostas", "color": "#FF9F1C", "file": "laps/kos.csv"}]
}
```

Optional keys: `length_m` (official lap length), `sectors_m` (two split points in metres from the line; thirds
of the lap otherwise), `slow_under` and `fast_over` (class limits as a share of the top speed, 0.55 and 0.72),
`stops` (how many braking zones, 4), `texts` (overrule any hook, sub line or verdict).
3. Run the job, read the printed summary against the client's own timing sheet, then watch every video once.

## What the numbers are

- Corners: speed minima of the field's mean speed trace. Class: minimum speed against the top speed of the lap.
- Time through a corner: from halfway to the corner before (at most 4.6% of the lap) to halfway to the next
  (at most 2.8%). Zones do not overlap.
- Brake point: where the stop that sheds the most speed before the apex begins, in whole metres before the
  apex. A 20 Hz logger resolves about one metre: equal metres show as LEVEL.
- Laps are lined up by share of the lap distance, so every file must run from the line to the line.
- One lap per driver for now. Next: the median of every clean lap of a session, as the race Reels of the page do.

House rules carried over from the page: every number has a unit, no minus signs on screen, the driver's colour
for data, the client's accent for labels and units, champagne for marks.

## What this does not do yet

Take payments, accept uploads from the website (requests arrive through the site form; files come by email),
render team logos, or read logger formats other than CSV.
