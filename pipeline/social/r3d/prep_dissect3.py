"""Corner dissection v04: the SAME three drivers in Turn 1 and Turn 6, Lusail 2026 race (round 22).
Michel, 30 Nov 2026 on v03: three drivers, the same in both corners, traces filling the track, a close camera.

Trio: ANT (P1, Mercedes), PIA (P3, McLaren), VER (P4, Red Bull): three teams from the top 4 finishers. In both
corners the latest braker of the three (PIA) is the slowest of the three through the corner.
Data: Supabase corner_metrics of 2026_22_R, queried 30 Nov 2026, same clean laps and method as prep_dissect.py
(accurate, no pit in or out, no lap 1, no laps 11 to 13, within 107% of the driver's median, not deleted; brake
onsets 40 m to 350 m before the apex; exit speed 100 m after the apex; corner time 250 m before to 150 m after).
Values: median, and the standard error of the mean (sd / sqrt n) in brackets in the comments.

Usage: prep_dissect3.py <lapdna.json> <out scene json>"""
import json
import sys

import numpy as np

TRACK_M = 5384.3
DRIVERS = [("ANT", "#00D7B6"), ("PIA", "#F47600"), ("VER", "#4781D7")]       # lane order, left to right
KEYS = ("brake", "se_b", "apex", "se_a", "exit", "se_e", "entry", "se_v", "t", "se_t", "n", "nb")
CORNERS = {
    1: {"apex_m": 773, "rows": {
        "ANT": (189.7, 2.6, 144.0, 1.0, 193.1, 0.6, 321, 1.8, 7.128, 0.020, 51, 49),
        "PIA": (178.9, 1.4, 142.0, 0.3, 191.2, 0.5, 318, 0.6, 7.170, 0.011, 51, 51),
        "VER": (182.4, 1.8, 140.0, 0.6, 194.4, 0.7, 319, 1.0, 7.155, 0.015, 51, 51)}},
    6: {"apex_m": 2166, "rows": {
        "ANT": (114.4, 1.4, 91.5, 0.2, 176.3, 0.6, 222, 0.4, 9.180, 0.018, 50, 49),
        "PIA": (108.7, 1.0, 89.0, 0.2, 177.7, 0.4, 220, 0.3, 9.193, 0.011, 50, 50),
        "VER": (110.8, 0.9, 89.0, 0.3, 178.0, 0.7, 225, 0.4, 9.113, 0.016, 50, 50)}},
}

lap = json.load(open(sys.argv[1]))
rx, ry, dist = (np.array(lap[k], float) for k in ("x", "y", "dist"))
arc = np.concatenate([[0], np.cumsum(np.hypot(np.diff(rx), np.diff(ry)))])
scale = float(dist[-1]) / arc[-1]
N = 1000
g = np.linspace(0, arc[-1], N)
cx, cy = np.interp(g, arc, rx) * scale, np.interp(g, arc, ry) * scale
mx, my = (cx.max() + cx.min()) / 2, (cy.max() + cy.min()) / 2
out = {"x": (cx - mx).round(1).tolist(), "y": (cy - my).round(1).tolist(), "len_m": float(dist[-1]),
       "drivers": [{"code": c, "color": col} for c, col in DRIVERS], "corners": []}
for n, c in CORNERS.items():
    rows = [{"code": code, "color": col} | dict(zip(KEYS, c["rows"][code])) for code, col in DRIVERS]
    late = min(rows, key=lambda r: r["brake"])
    quick = min(rows, key=lambda r: r["t"])
    slow = max(rows, key=lambda r: r["t"])
    assert late["code"] != quick["code"], n
    out["corners"].append({"n": n, "i": round(c["apex_m"] / TRACK_M * N, 1), "rows": rows, "late": late["code"],
                           "quick": quick["code"], "slow": slow["code"],
                           "d_t": round(late["t"] - quick["t"], 3), "d_brake": round(quick["brake"] - late["brake"], 1)})
    print(f"T{n}: latest {late['code']} {late['brake']} m, quickest {quick['code']} {quick['t']} s, slowest {slow['code']}; "
          f"{quick['code']} brakes {quick['brake'] - late['brake']:.1f} m earlier and is {late['t'] - quick['t']:.3f} s quicker")
json.dump(out, open(sys.argv[2], "w"))
