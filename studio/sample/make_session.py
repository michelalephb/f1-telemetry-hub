"""Demo session for the track day plot tool: one rider, one made up circuit, a whole 12 minute session.

No real rider, circuit or logger file: the circuit is the sample kart layout drawn 3.4 times larger (about 3.2 km)
and the laps come from a point mass model of a 600 class bike. The rider leaves the pits half way round, does
eight laps that get quicker (one is spoiled), then rolls in. Written like a 10 Hz GPS lap timer would log it:
time, latitude, longitude, speed, with no lap column, so the tool has to find the laps itself.
Usage: python studio/sample/make_session.py [out csv]      (default: web/public/trackday/demo_session.csv)
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_sample import circuit, wobble  # noqa: E402

G = 9.81
SCALE = 3.4                      # the kart layout, drawn as a club circuit
HZ = 10
EARTH = 6371000.0
PACE = [0.972, 0.984, 0.990, 0.962, 0.996, 1.000, 0.994, 0.999]   # grip the rider dares to use, lap by lap (lap 4: traffic)


def profile(x, y, length, pace, rng, brake=9.0, mu=1.12, power=6.0, top_kph=240.0):
    """Speed (m/s) along one lap of the line: corner limit, then drive forward and brake backward."""
    n = len(x)
    ds = length / n
    s = np.linspace(0, 1, n, endpoint=False)
    side = wobble(rng, n, 0.8) * np.sin(np.pi * s) ** 2          # a line of his own; laps join on the same spot
    dx, dy = np.gradient(np.r_[x[-1], x, x[0]])[1:-1], np.gradient(np.r_[y[-1], y, y[0]])[1:-1]
    h = np.hypot(dx, dy)
    x, y = x - dy / h * side, y + dx / h * side
    dx, dy = np.gradient(np.r_[x[-1], x, x[0]])[1:-1], np.gradient(np.r_[y[-1], y, y[0]])[1:-1]
    ddx, ddy = np.gradient(np.r_[dx[-1], dx, dx[0]])[1:-1], np.gradient(np.r_[dy[-1], dy, dy[0]])[1:-1]
    kap = np.abs(dx * ddy - dy * ddx) / np.maximum(1e-9, np.hypot(dx, dy) ** 3)
    w = 40
    kap = np.convolve(np.r_[kap[-w:], kap, kap[:w]], np.ones(2 * w + 1) / (2 * w + 1), "valid")
    grip = mu * pace * (1 + wobble(rng, n, 0.025))               # braver in some corners than in others
    top = top_kph / 3.6
    vlim = np.minimum(top, np.sqrt(grip * G / np.maximum(kap, 1e-5)))
    brk = brake * pace * (1 + wobble(rng, n, 0.07))
    v = vlim.copy()
    for _ in range(3):
        for i in range(n):
            j = (i + 1) % n
            v[j] = min(vlim[j], np.sqrt(v[i] ** 2 + 2 * power * max(0.0, 1 - (v[i] / top) ** 2) * ds))
        for i in range(n - 1, -1, -1):
            j = (i + 1) % n
            v[i] = min(v[i], np.sqrt(v[j] ** 2 + 2 * brk[i] * ds))
    return x, y, v


def main(out: Path):
    out.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(11)
    x0, y0, length = circuit()
    x0, y0, length = x0 * SCALE, y0 * SCALE, length * SCALE
    n = len(x0)
    ds = length / n
    laps = [profile(x0, y0, length, 0.86, rng)] + [profile(x0, y0, length, p, rng) for p in PACE] + [profile(x0, y0, length, 0.80, rng)]
    cut0, cut1 = int(0.55 * n), int(0.40 * n)                    # out of the pits half way round; in after 40% of the last lap
    parts = [tuple(a[cut0:] for a in laps[0])] + laps[1:-1] + [tuple(a[:cut1] for a in laps[-1])]
    ramp = int(150 / ds)
    for a, b in zip(parts[:-1], parts[1:]):                      # no speed step where two laps join
        k = b[2][0] / a[2][-1]
        a[2][-ramp:] *= 1 + (k - 1) * np.linspace(0, 1, ramp)
    x, y, v = (np.concatenate([p[i] for p in parts]) for i in range(3))
    seg = np.hypot(np.diff(x), np.diff(y))
    t = np.concatenate([[0], np.cumsum(seg / ((v[:-1] + v[1:]) / 2))])
    marks = np.cumsum([len(p[0]) for p in parts])[:-1]           # sample index of every pass of the model's line
    truth = np.diff(t[marks])                                    # the eight lap times at the model's own line
    tt = np.arange(0, t[-1], 1 / HZ)
    noise = np.zeros((len(tt), 2))                               # GPS error drifts, it does not jump
    for k in range(1, len(tt)):
        noise[k] = 0.95 * noise[k - 1] + rng.normal(0, 0.09, 2)
    xs, ys = np.interp(tt, t, x) + noise[:, 0], np.interp(tt, t, y) + noise[:, 1]
    vs = np.interp(tt, t, v) * 3.6 + rng.normal(0, 0.15, len(tt))
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["time_s", "latitude", "longitude", "speed_kph"])
        for k in range(len(tt)):                                 # placed at 0 N 0 E: nowhere real
            w.writerow([f"{tt[k]:.2f}", f"{np.degrees(ys[k] / EARTH):.7f}", f"{np.degrees(xs[k] / EARTH):.7f}", f"{vs[k]:.2f}"])
    meta = {"length_m": round(length, 1), "hz": HZ, "laps_s": [round(float(q), 3) for q in truth], "top_kph": round(float(v.max() * 3.6), 1),
            "note": "Made up circuit and rider. Lap times at the model's line; the tool places its own line, so its laps differ a little."}
    json.dump(meta, open(out.with_suffix(".meta.json"), "w"), indent=1)
    print(f"{out}: {len(tt)} samples, {t[-1] / 60:.1f} min, circuit {length:.0f} m, top {v.max() * 3.6:.0f} km/h")
    print("laps:", " ".join(f"{int(q // 60)}:{q % 60:06.3f}" for q in truth))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "web" / "public" / "trackday" / "demo_session.csv")
