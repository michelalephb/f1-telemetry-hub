# 3D Reels prototype (Three.js), 29 Nov 2026

Five test formats rendered for Michel from Qatar 2026 qualifying data. Not wired into the instagram workflow yet.

- `prep.py laps.json scene.json CODES...`: scene data from a `STRENGTH_LAPS_JSON` / `BOARD_LAPS_JSON` log line.
- `scene.html` + `scene.js`: one page, modes `landscape` (speed wall), `chase`, `sectors`, `lines`, `duel`.
- `render.js cfg.json outdir`: Playwright renders transparent frames (serve this folder on 127.0.0.1:8765 first, `npm install three@0.170.0`).
- `chrome.py`: house chrome PNG (header, hook, footer) from our Card; `comp.sh` overlays frames on it with ffmpeg.
