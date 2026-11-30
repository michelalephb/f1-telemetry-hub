"""Corner dissection scene for the 3D Reels: Turn 1 and Turn 6, Lusail 2026 race (round 22).
Michel, 30 Nov 2026: "latest braker, apex speed and exit speed, to show late braking does not necessarily mean better".

Data: Supabase corner_metrics of 2026_22_R (the site's own table, pipeline/process.py), queried 30 Nov 2026.
Clean laps: accurate, no pit in or out lap, no lap 1, no laps 11 to 13 (VSC), lap time within 107% of the driver's
median, not deleted. Per driver and corner, medians of: brake point (metres before the apex, only onsets between 40 m
and 350 m before it), minimum speed, exit speed (100 m after the apex), top speed before braking, and the time through
the corner window (250 m before the apex to 150 m after). Drivers with fewer than 20 clean laps are left out, and so
is COL, whose corner data is misaligned (his minimum speed sits 40 m after the T1 apex and 45 m before the T6 apex).
Corner numbers and apex distances: Supabase corners table (16 corners, official numbering).
Track line: ANT's fastest race lap (lap 37, 1:25.407), from the LAPDNA_JSON line of a lap_dna_r dry run.

Usage: prep_dissect.py <lapdna.json> <out scene json>"""
import json
import sys

import numpy as np

TRACK_M = 5384.3                     # sessions.track_length_m of 2026_22_R
# corner: apex_m; rows: code, team colour, brake m before apex, apex km/h, exit km/h, entry km/h, window s, laps, brake laps
CORNERS = {
    1: {"apex_m": 773, "rows": [
        ("LEC", "#ED1131", 174.2, 143.0, 194.4, 319, 7.138, 48, 46),
        ("HAM", "#ED1131", 177.6, 144.0, 193.4, 317, 7.122, 48, 47),
        ("PIA", "#F47600", 178.9, 142.0, 191.2, 318, 7.170, 51, 51),
        ("HAD", "#4781D7", 181.1, 143.0, 191.8, 330, 7.086, 50, 50),
        ("VER", "#4781D7", 182.4, 140.0, 194.4, 319, 7.155, 51, 51),
        ("NOR", "#F47600", 184.1, 138.0, 190.4, 323, 7.185, 51, 50),
        ("ANT", "#00D7B6", 189.7, 144.0, 193.1, 321, 7.128, 51, 49),
        ("RUS", "#00D7B6", 194.8, 145.0, 192.0, 321, 7.193, 51, 50),
    ]},
    6: {"apex_m": 2166, "rows": [
        ("HUL", "#F50537", 102.5, 89.0, 170.0, 217, 9.322, 48, 40),
        ("HAM", "#ED1131", 103.5, 93.5, 169.7, 221, 9.173, 48, 44),
        ("NOR", "#F47600", 108.5, 86.0, 177.3, 218, 9.281, 50, 49),
        ("PIA", "#F47600", 108.7, 89.0, 177.7, 220, 9.193, 50, 50),
        ("RUS", "#00D7B6", 109.8, 93.0, 175.3, 222, 9.197, 50, 50),
        ("HAD", "#4781D7", 109.9, 90.0, 171.4, 224, 9.148, 50, 48),
        ("VER", "#4781D7", 110.8, 89.0, 178.0, 225, 9.113, 50, 50),
        ("ANT", "#00D7B6", 114.4, 91.5, 176.3, 222, 9.180, 50, 49),
    ]},
}
# the full field (20 drivers with 20 or more clean laps), for "latest" and "quickest": checked against the rows above
FIELD = {1: {"latest": "LEC", "quickest": "HAD"}, 6: {"latest": "HUL", "quickest": "VER"}}
KEYS = ("code", "color", "brake", "apex", "exit", "entry", "t", "n", "nb")

lap = json.load(open(sys.argv[1]))
rx, ry, dist = (np.array(lap[k], float) for k in ("x", "y", "dist"))
arc = np.concatenate([[0], np.cumsum(np.hypot(np.diff(rx), np.diff(ry)))])
scale = float(dist[-1]) / arc[-1]
N = 1000
g = np.linspace(0, arc[-1], N)
cx, cy = np.interp(g, arc, rx) * scale, np.interp(g, arc, ry) * scale
mx, my = (cx.max() + cx.min()) / 2, (cy.max() + cy.min()) / 2
out = {"x": (cx - mx).round(1).tolist(), "y": (cy - my).round(1).tolist(), "len_m": float(dist[-1]), "corners": []}
for n, c in CORNERS.items():
    rows = [dict(zip(KEYS, r)) for r in c["rows"]]
    late = max(rows, key=lambda r: -r["brake"])
    quick = min(rows, key=lambda r: r["t"])
    assert late["code"] == FIELD[n]["latest"] and quick["code"] == FIELD[n]["quickest"], n
    i = c["apex_m"] / TRACK_M * N              # apex index on the 1000 point line (fraction of the lap)
    out["corners"].append({"n": n, "i": round(i, 1), "late": late, "quick": quick,
                           "d_brake": round(quick["brake"] - late["brake"], 1), "d_t": round(late["t"] - quick["t"], 3),
                           "d_exit": round(quick["exit"] - late["exit"], 1), "d_entry": quick["entry"] - late["entry"]})
    print(f"T{n}: latest {late['code']} {late['brake']} m, quickest {quick['code']} {quick['t']} s; "
          f"{quick['code']} brakes {quick['brake'] - late['brake']:.1f} m earlier, {late['t'] - quick['t']:.3f} s quicker, "
          f"exit {quick['exit'] - late['exit']:+.1f} km/h, entry {quick['entry'] - late['entry']:+d} km/h")
json.dump(out, open(sys.argv[2], "w"))
