"""Sample job for the Studio: a fictional kart league on a made up circuit.

No real series, driver or timing data: the circuit is drawn from control points and the laps come from a
simple point mass model (grip, brakes and power differ a little per driver), sampled like a 20 Hz GPS logger.
Usage: python studio/sample/make_sample.py [job dir]      (default: studio/jobs/sample)
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

G = 9.81
def _arc(cx, cy, r, a0, a1, k):
    """k points inside an arc (degrees), ends left out: the straights supply them."""
    return [(cx + r * np.cos(np.radians(a)), cy + r * np.sin(np.radians(a))) for a in np.linspace(a0, a1, k + 2)[1:-1]]


CONTROL = (  # metres, a closed kart circuit of about 1.1 km: two hairpins, a chicane, two fast curves
    [(0, 0), (60, 0), (130, 0), (196, 0)]
    + _arc(196, 11.5, 11.5, -90, 90, 5) + [(196, 23), (172, 23), (150, 23)]          # Turn 1, hairpin
    + _arc(150, 41, 18, 270, 180, 3) + [(132, 41), (132, 60)]                        # Turn 2
    + _arc(177, 60, 45, 180, 90, 4) + [(177, 105), (200, 105), (220, 105)]           # Turn 3, fast
    + _arc(220, 119, 14, -90, 90, 5) + [(220, 133), (190, 133), (155, 133), (125, 133)]   # Turn 4, hairpin
    + [(104, 136), (90, 146), (78, 158), (60, 163), (25, 164), (-12, 164)]           # chicane
    + _arc(-12, 129, 35, 90, 180, 3) + [(-47, 129), (-47, 95), (-47, 55), (-47, 22)]   # Turn 7, fast
    + _arc(-25, 22, 22, 180, 270, 3) + [(-25, 0)]                                    # last corner
)
DRIVERS = [  # code, name, colour, brakes (m/s2), grip in slow corners (g), grip in fast corners (g), power (m/s2), top (km/h)
    ("RIV", "Rivera", "#FF4D5A", 15.0, 1.76, 1.82, 4.45, 112),
    ("KOS", "Kostas", "#FF9F1C", 12.2, 1.90, 1.80, 4.40, 112),
    ("LIN", "Lindqvist", "#52E252", 12.6, 1.75, 1.98, 4.40, 112),
    ("ODA", "Oda", "#6692FF", 12.4, 1.77, 1.82, 4.62, 113),
]


def circuit(n=6000):
    """Closed centripetal Catmull-Rom spline through CONTROL, resampled every lap/n metres."""
    p = np.array(CONTROL, float)
    k = len(p)
    out = []
    for i in range(k):
        p0, p1, p2, p3 = p[(i - 1) % k], p[i], p[(i + 1) % k], p[(i + 2) % k]
        t0 = 0.0
        t1 = t0 + np.hypot(*(p1 - p0)) ** 0.5
        t2 = t1 + np.hypot(*(p2 - p1)) ** 0.5
        t3 = t2 + np.hypot(*(p3 - p2)) ** 0.5
        t = np.linspace(t1, t2, 60, endpoint=False)[:, None]
        a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
        a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
        a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
        b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
        b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
        out.append((t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2)
    q = np.vstack(out)
    q = np.vstack([q, q[:1]])
    d = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
    g = np.linspace(0, d[-1], n, endpoint=False)
    return np.interp(g, d, q[:, 0]), np.interp(g, d, q[:, 1]), d[-1]


def wobble(rng, n, amp, waves=(3, 5, 8)):
    """A smooth periodic variation along the lap: no driver is equally good everywhere."""
    s = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return amp * sum(np.sin(w * s + rng.uniform(0, 2 * np.pi)) for w in waves) / len(waves)


def lap(x, y, length, brake, mu_slow, mu_fast, power, top_kph, rng):
    n = len(x)
    ds = length / n
    side = wobble(rng, n, 0.5)                                  # a line of his own, half a metre either way
    dx, dy = np.gradient(np.r_[x[-1], x, x[0]])[1:-1], np.gradient(np.r_[y[-1], y, y[0]])[1:-1]
    h = np.hypot(dx, dy)
    x, y = x - dy / h * side, y + dx / h * side
    dx, dy = np.gradient(np.r_[x[-1], x, x[0]])[1:-1], np.gradient(np.r_[y[-1], y, y[0]])[1:-1]
    ddx, ddy = np.gradient(np.r_[dx[-1], dx, dx[0]])[1:-1], np.gradient(np.r_[dy[-1], dy, dy[0]])[1:-1]
    kap = np.abs(dx * ddy - dy * ddx) / np.maximum(1e-9, np.hypot(dx, dy) ** 3)
    w = 40
    kap = np.convolve(np.r_[kap[-w:], kap, kap[:w]], np.ones(2 * w + 1) / (2 * w + 1), "valid")
    radius = 1 / np.maximum(kap, 1e-4)
    mu = (mu_slow + (mu_fast - mu_slow) * np.clip((radius - 16) / 14, 0, 1)) * (1 + wobble(rng, n, 0.02))
    top = top_kph / 3.6
    vlim = np.minimum(top, np.sqrt(mu * G * radius))
    brk = brake * (1 + wobble(rng, n, 0.05))
    v = vlim.copy()
    for _ in range(3):                                          # three passes: the lap closes on itself
        for i in range(n):
            j = (i + 1) % n
            a = power * max(0.0, 1 - (v[i] / top) ** 2)
            v[j] = min(vlim[j], np.sqrt(v[i] ** 2 + 2 * a * ds))
        for i in range(n - 1, -1, -1):
            j = (i + 1) % n
            v[i] = min(v[i], np.sqrt(v[j] ** 2 + 2 * brk[i] * ds))
    seg = np.hypot(np.diff(np.r_[x, x[0]]), np.diff(np.r_[y, y[0]]))
    vm = (v + np.roll(v, -1)) / 2
    t = np.concatenate([[0], np.cumsum(seg / vm)])
    acc = (np.roll(v, -1) ** 2 - v ** 2) / (2 * seg)
    xs, ys, vs, ac = np.r_[x, x[0]], np.r_[y, y[0]], np.r_[v, v[0]], np.r_[acc, acc[0]]
    tt = np.arange(0, t[-1], 0.05)
    tt = np.r_[tt, t[-1]]                                       # the last sample is the line
    row = lambda q: np.interp(tt, t, q)
    a = row(ac)
    return {"t_s": tt, "x_m": row(xs), "y_m": row(ys), "speed_kph": row(vs) * 3.6,
            "throttle_pct": np.clip(a / power, 0, 1) * 100, "brake": (a < -2.5).astype(int)}


def main(out: Path):
    (out / "laps").mkdir(parents=True, exist_ok=True)
    x, y, length = circuit()
    rng = np.random.default_rng(6)
    drivers = []
    for code, name, color, *par in DRIVERS:
        d = lap(x, y, length, *par, rng)
        f = out / "laps" / f"{code.lower()}.csv"
        with open(f, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["t_s", "x_m", "y_m", "speed_kph", "throttle_pct", "brake"])
            for k in range(len(d["t_s"])):
                w.writerow([f"{d['t_s'][k]:.3f}", f"{d['x_m'][k]:.2f}", f"{d['y_m'][k]:.2f}", f"{d['speed_kph'][k]:.1f}",
                            f"{d['throttle_pct'][k]:.0f}", int(d["brake"][k])])
        drivers.append({"code": code, "name": name, "color": color, "file": f"laps/{f.name}"})
        print(code, f"{d['t_s'][-1]:.3f} s", len(d["t_s"]), "samples")
    job = {"client": "Northgate Kart League", "event": "Round 6, Final", "track": "Harbour Loop", "accent": "#00E5FF",
           "source": "Sample: a fictional league and laps from a model, not real timing",
           "templates": ["brakes", "classes", "duel", "sectors"], "duel": ["KOS", "LIN"], "drivers": drivers}
    json.dump(job, open(out / "job.json", "w"), indent=2)
    print("circuit", round(length, 1), "m ->", out)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "jobs" / "sample")
