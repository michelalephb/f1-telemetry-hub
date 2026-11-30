# Track day analysis: phase 0

Riders drop a GPS file on f1telemetryhub.com/trackday and get laps, the ideal lap, corners, brake points, time lost
per corner, a three point debrief, a friend comparison and a share card. Phase 0 is open: no account, no payment,
and the file is read in the browser. Nothing is uploaded and there is no new backend to run.

## Where the code is

| Path | What |
| --- | --- |
| `web/app/trackday/` | the route (static, exported with the rest of the site) |
| `web/components/trackday/` | the page: upload, map, speed trace, tables, friend comparison |
| `web/lib/trackday/parse.ts` | format detection and the text readers: GPX, TCX, KML, NMEA, VBO, CSV (RaceChrono, AiM, generic) |
| `web/lib/trackday/fit.ts` | Garmin FIT reader |
| `web/lib/trackday/gopro.ts` | GoPro MP4: reads the GPMF track (GPS5 and GPS9) with Blob slices; the video never loads into memory |
| `web/lib/trackday/clean.ts` | shared cleaning: time base, GPS jumps, speed unit detection against the positions |
| `web/lib/trackday/analyze.ts` | start line, laps, corners, brake points, ideal lap, debrief, data quality, lap compare |
| `web/lib/trackday/sample.ts` | synthetic sample session (made up circuit and rider) for "Try sample data" and tests |
| `web/tests/trackday.test.ts` | every format written from one synthetic session must give the same laps |
| `docs/trackday/phase1/` | proposals for paying customers: schema with row level security, Stripe checkout and webhook functions. Not applied, not deployed. |

The `lib/trackday` modules have no DOM or Next imports, so a phase 1 server ingest (a Supabase edge function in Deno)
can run the same parsers and analysis on an uploaded file.

## Run the tests

```
cd web && node --test --experimental-strip-types tests/trackday.test.ts
```

Two tests also read real files when they are present on the machine (GoPro GPMF samples from the gopro-telemetry
project and a FIT file from the Garmin FIT SDK). They are not committed here; without them those checks are skipped.

## Known limits

- AiM `.xrk` is a closed binary format: riders export CSV from Race Studio. The page says so.
- Corners are numbered from the rider's start line, not the official turn numbers. A track database (start line and
  turn names per circuit) is the fix, planned with phase 1.
- Brake points come from GPS speed, not a brake channel, and are labelled as estimates.
- One file per rider. Several sessions of one day, and progress across days, need accounts (phase 1).
- Parsing runs on the main thread; files over about 100 MB of text may pause the page for a few seconds. A Web
  Worker is the fix if riders hit it.

## Track detection

`web/lib/trackday/tracks.ts`, tests in `web/tests/tracks.test.ts`.

1. Venue: median GPS position of the session, nearest venue within its radius (3 km).
2. Layout: best lap length within 6% of a stored layout, filtered by direction when the layout name states one (13CW, Chuckwalla CW and CCW). More than one fit, or a layout at the venue with no verified length, means the rider confirms the layout. Nothing is guessed silently.
3. Official data: a confirmed layout with a stored start line re-times the laps on that line; stored turn points rename corners to the official turn numbers (nearest within 60 m).

Data policy: every venue and layout carries a source. Venue coordinates and layout lengths come from each circuit's Wikipedia infobox (checked 30 Nov 2026). Start lines and turn points are empty for every track today: no open source publishes them. They are captured from a real rider file with the "Export this circuit's start line and corners" link on the page (`trackDefinition()`), corrected against the official circuit map, then entered with a source.

Known gaps: Buttonwillow 13CW length conflict (Wikipedia 3.000 mi, SCCA 2.68 mi); 13CCW and The Circuit lengths unverified; Thunderhill East bypass not entered; Sonoma Long and WTCC are 0.6% apart, so the rider always picks there.
