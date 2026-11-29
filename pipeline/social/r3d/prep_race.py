"""Race scenes for the 3D Reels (Lusail 2026). Track line from a replay's reference lap; cars, passes, trace, stints.
Usage: prep_race.py <scratch dir>"""
import json
import sys
from pathlib import Path

import numpy as np

S = Path(sys.argv[1])
OUT = S / "r3d"
rep = json.load(open(S / "replay2.json"))
ref = rep["ref"]
rx, ry = np.array(ref["x"], float), np.array(ref["y"], float)
arc = np.concatenate([[0], np.cumsum(np.hypot(np.diff(rx), np.diff(ry)))])
scale = float(ref["dist"][-1]) / arc[-1]
N = 1000
g = np.linspace(0, arc[-1], N)
cx, cy = np.interp(g, arc, rx) * scale, np.interp(g, arc, ry) * scale
mx, my = (cx.max() + cx.min()) / 2, (cy.max() + cy.min()) / 2
track = {"x": (cx - mx).round(1).tolist(), "y": (cy - my).round(1).tolist(), "len_m": float(ref["dist"][-1])}


def tf(v, m):
    return [None if q is None else round(q * scale - m, 1) for q in v]


def replay_scene(src, name):
    D = json.load(open(S / src))["D"]
    cars = {c: {"color": v["color"], "x": tf(v["x"], mx), "y": tf(v["y"], my)} for c, v in D["cars"].items()}
    out = track | {"t": D["t"], "cars": cars, "order": sorted(D["order"], key=lambda o: o["t"]), "pits": D["pits"],
                   "laps": D["laps"], "lap_from": D["lap_from"], "n_laps": D["n_laps"], "clock0": D["clock0"]}
    json.dump(out, open(OUT / name, "w"))
    print(name, len(D["t"]), "steps", len(cars), "cars")


replay_scene("replay2.json", "scene_r_lead.json")
replay_scene("replay11b.json", "scene_r_start.json")
P = json.load(open(S / "passes.json"))
json.dump(track | {"passes": P["passes"], "laps": 57}, open(OUT / "scene_r_passes.json", "w"))
RR = json.load(open(S / "racerows.json"))
json.dump(track | {"trace": RR["trace"], "tyre": RR["tyre"], "n": int(RR["n"])}, open(OUT / "scene_r_rows.json", "w"))
fr = np.array([p["frac"] for p in P["passes"]])
h, e = np.histogram(fr * track["len_m"], bins=np.arange(0, track["len_m"] + 150, 150))
k = int(np.argmax(h))
print("passes", len(fr), "hot spot", h[k], "between", e[k], e[k + 1], "m")
