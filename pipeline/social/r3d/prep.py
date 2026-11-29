"""Scene data for the 3D Reels: the fastest lap's line (metres, centred), and per driver on that line: speed, time,
throttle, brake. Mini sector winners and apex / top speed callouts (raw car_data readings within 120 m).
Usage: prep.py laps.json out.json CODE [CODE ...]   (codes pick and order the drivers; first = reference line)"""
import json
import sys

import numpy as np

sys.path.insert(0, "/home/claude/f1-telemetry-hub")
from pipeline.social.reels_tel import _along  # noqa: E402

laps = {l["code"]: l for l in json.load(open(sys.argv[1]))}
codes = sys.argv[3:] or list(laps)
L = [{k: np.array(v, float) if isinstance(v, list) else v for k, v in laps[c].items()} for c in codes]
ref = L[0]
tf = np.linspace(0, ref["t"][-1], 2400)
rx, ry = np.interp(tf, ref["t"], ref["x"]), np.interp(tf, ref["t"], ref["y"])
s_ref = np.concatenate([[0], np.cumsum(np.hypot(np.diff(rx), np.diff(ry)))])
scale = float(ref["dist"][-1]) / s_ref[-1]                      # location units -> metres
N = 1000
g = np.linspace(0, s_ref[-1], N)
cx, cy = np.interp(g, s_ref, rx) * scale, np.interp(g, s_ref, ry) * scale
mx, my = (cx.max() + cx.min()) / 2, (cy.max() + cy.min()) / 2
cx, cy = cx - mx, cy - my
used, cols = set(), []
for l in L:                                                      # teammates: the second one goes champagne
    cc = (l.get("color") or "#C9A96E").lower()
    cols.append("#C9A96E" if cc in used else cc)
    used.add(cc)
drv, raw = [], []
for l, c in zip(L, cols):
    s_, _ = _along(rx, ry, l["x"], l["y"], l["t"] / l["t"][-1])
    u, keep = np.unique(s_, return_index=True)
    sm = lambda a, k=5: np.convolve(np.pad(a, k // 2, mode="edge"), np.ones(k) / k, mode="valid")
    d = {"code": l["code"], "color": c, "lap_s": float(l.get("official") or l["lap_s"]),
         "t": np.interp(g, u, l["t"][keep]).round(3).tolist(),
         "speed": sm(np.interp(g, u, l["speed"][keep])).round(1).tolist(),
         "throttle": np.interp(g, u, l["throttle"][keep]).round(0).tolist(),
         "brake": (np.interp(g, u, (l["brake"][keep] > 0).astype(float)) > 0.5).astype(int).tolist()}
    drv.append(d)
    raw.append((s_ * scale, l["speed"]))
n_sec = 25
edges = np.linspace(0, N - 1, n_sec + 1).astype(int)
T = [np.array(d["t"]) for d in drv]
best = [int(np.argmin([t[b] - t[a] for t in T])) for a, b in zip(edges[:-1], edges[1:])]
won = [best.count(k) for k in range(len(drv))]
v0 = np.array(drv[0]["speed"])
m_per = s_ref[-1] * scale / N
win = int(120 / m_per)


def readings(i, fn):
    d0 = g[i] * scale
    out = []
    for s_, sp in raw:
        dd = np.abs(s_ - d0)
        dd = np.minimum(dd, s_ref[-1] * scale - dd)                   # the lap wraps at the line
        m = dd <= 120
        out.append(int(round(float(fn(sp[m])))) if m.any() else None)
    return out


calls = []
vv = np.concatenate([v0[-win:], v0, v0[:win]])                      # wrap for the main straight
for i in range(N):
    seg = vv[i:i + 2 * win + 1]
    if v0[i] == seg.min() and seg.max() - v0[i] > 45:
        calls.append({"i": i, "kind": "APEX", "vals": readings(i, np.min)})
apx = [c["i"] for c in calls]
for a, b in zip(apx, apx[1:] + [apx[0] + N]):                      # the top of each straight between two apexes
    idx = np.arange(a, b) % N
    i = int(idx[np.argmax(v0[idx])])
    if v0[i] > 250:
        calls.append({"i": i, "kind": "TOP SPEED", "vals": readings(i, np.max)})
calls.sort(key=lambda c: c["i"])
ded = []
for c in calls:
    if not ded or (c["i"] - ded[-1]["i"]) * m_per > 250:
        ded.append(c)
out = {"x": cx.round(1).tolist(), "y": cy.round(1).tolist(), "len_m": float(s_ref[-1] * scale), "drivers": drv,
       "sector_edges": edges.tolist(), "sector_best": best, "won": won, "calls": ded}
json.dump(out, open(sys.argv[2], "w"))
print(codes, "won", won, "len", round(out["len_m"]))
for c in ded:
    print(c["kind"], c["i"], round(c["i"] * m_per), "m", dict(zip(codes, c["vals"])))
