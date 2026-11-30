"""Race analysis scenes for the 3D Reels, Lusail 2026 (round 22). Data: Supabase corner_metrics and laps of 2026_22_R
(the site's own tables), queried 29 Nov 2026. Clean laps: accurate, no pit in or out lap, no lap 1, no laps 11 to 13
(VSC), lap time within 107% of the driver's median. Corner zone: 250 m before the apex to 150 m after.
Per driver and corner: n, median zone time (ms), median min speed, median exit speed (100 m after the apex),
median entry speed, median brake point (m before the apex, negative), its standard error, n brake.
Usage: prep_race2.py <scratch dir>"""
import json
import sys
from pathlib import Path

import numpy as np

S = Path(sys.argv[1])
OUT = S / "r3d"
TEAM = {"ANT": "Mercedes", "RUS": "Mercedes", "NOR": "McLaren", "PIA": "McLaren", "VER": "Red Bull", "HAD": "Red Bull",
        "LEC": "Ferrari", "HAM": "Ferrari"}
COL = {"Mercedes": "#00D7B6", "McLaren": "#F47600", "Red Bull": "#4781D7", "Ferrari": "#ED1131"}
RAW = {
    "ANT": "1,51,7128,144.0,193.1,321,-189.7,2.6,49;2,51,7619,156.0,212.5,220,-121.8,1.3,51;3,51,6700,220.0,271.4,235,-167.4,8.3,7;4,50,6316,191.0,205.3,288,-139.4,1.7,50;5,50,6956,196.0,204.3,202,,,0;6,50,9180,91.5,176.3,222,-113.6,2.4,50;7,50,7924,131.5,187.8,241,-140.1,1.3,50;8,50,7740,187.5,239.2,205,,,0;9,50,6451,230.0,228.2,240,,,0;10,51,7640,136.0,195.0,235,-123.6,4.6,50;11,51,6005,229.0,286.3,261,-129.2,13.9,11;12,51,5142,269.0,268.1,289,,,0;13,51,5416,256.0,257.0,275,,,0;14,51,5725,239.0,248.9,258,-81.1,7.5,2;15,51,5847,228.0,249.7,257,-93.3,2.0,30;16,51,7198,145.0,195.8,275,-138.1,1.2,51",
    "RUS": "1,51,7193,145.0,192.0,321,-194.2,3.8,51;2,51,7551,159.0,210.9,220,-123.0,1.9,51;3,51,6661,217.0,270.6,233,,,0;4,51,6407,187.0,203.0,288,-136.2,2.5,51;5,51,7073,195.0,203.9,200,-32.9,,1;6,50,9197,93.0,175.3,222,-109.8,1.0,50;7,50,7990,133.0,187.2,241,-141.4,1.3,50;8,50,7759,188.0,236.4,205,,,0;9,50,6500,227.0,228.2,238,,,0;10,50,7725,135.0,193.4,232,-125.2,4.3,49;11,50,6036,215.0,287.9,260,-77.3,12.7,4;12,51,5147,268.0,267.4,290,,,0;13,51,5429,255.0,256.0,275,,,0;14,51,5790,235.0,246.3,258,-107.9,,1;15,51,5905,225.0,248.2,254,-101.3,2.9,25;16,51,7226,146.0,193.3,274,-136.5,3.4,51",
    "NOR": "1,51,7185,138.0,190.4,323,-184.0,3.8,51;2,50,7607,156.0,210.8,215,-119.2,1.1,50;3,50,6692,217.0,266.2,234,,,0;4,50,6502,182.0,201.1,281,-132.3,1.4,50;5,50,7168,184.0,197.9,197,,,0;6,50,9281,86.0,177.3,218,-108.3,2.2,50;7,51,8002,126.0,188.8,237,-137.2,4.4,51;8,51,7759,189.0,238.2,205,,,0;9,51,6497,228.0,223.7,239,,,0;10,51,7728,131.0,199.5,232,-129.1,1.2,51;11,51,5832,232.0,294.0,263,,,0;12,51,5061,270.0,268.0,297,,,0;13,51,5406,255.0,256.5,277,,,0;14,51,5803,232.0,242.3,258,-90.5,3.2,8;15,51,5940,226.0,246.6,250,-102.4,4.8,8;16,51,7275,140.0,191.1,270,-132.4,3.3,51",
    "PIA": "1,51,7170,142.0,191.2,318,-178.9,1.4,51;2,51,7590,157.0,213.9,215,-117.4,0.9,51;3,50,6662,219.0,267.5,235,,,0;4,50,6503,183.0,200.3,282,-135.3,1.4,50;5,50,7169,185.0,200.3,199,,,0;6,50,9193,89.0,177.7,220,-108.7,1.0,50;7,51,7966,128.0,190.9,236,-134.5,1.1,50;8,51,7694,191.0,241.0,209,,,0;9,51,6471,224.0,223.6,244,-118.9,,1;10,51,7712,133.0,199.6,230,-126.3,1.5,51;11,51,5892,232.0,289.0,262,,,0;12,51,5136,267.0,266.9,291,-90.5,,1;13,51,5422,255.0,255.9,272,,,0;14,51,5835,231.0,239.1,258,,,0;15,51,5958,227.0,247.1,248,-97.7,,1;16,51,7242,142.0,194.7,269,-128.5,1.4,51",
    "VER": "1,51,7155,140.0,194.4,319,-182.4,1.8,51;2,51,7548,155.0,212.8,218,-116.2,2.2,49;3,50,6676,219.0,264.3,235,,,0;4,50,6554,180.0,198.3,281,-135.4,2.0,50;5,50,7177,183.0,204.2,195,,,0;6,50,9113,89.0,178.0,225,-110.8,0.9,50;7,51,7986,128.0,189.5,237,-137.2,2.3,50;8,51,7716,190.0,242.0,208,,,0;9,51,6448,228.0,226.8,246,,,0;10,51,7745,131.0,200.6,234,-124.8,2.7,51;11,51,5903,232.0,286.2,261,,,0;12,51,5154,267.0,266.7,288,,,0;13,51,5448,254.0,255.0,273,,,0;14,51,5835,231.0,240.6,257,-83.2,5.6,3;15,51,5997,218.0,246.6,251,-101.0,2.2,35;16,51,7209,140.0,191.8,273,-135.7,2.5,51",
    "HAD": "1,50,7086,143.0,191.8,330,-181.1,1.7,50;2,50,7567,155.0,208.8,218,-118.6,1.4,50;3,50,6711,215.0,266.3,231,,,0;4,50,6541,183.0,199.7,284,-136.6,1.2,50;5,50,7188,185.5,202.5,198,,,0;6,50,9148,90.0,171.4,224,-109.2,2.9,50;7,50,8004,127.0,184.4,237,-137.8,2.9,50;8,50,7753,183.0,243.0,204,,,0;9,50,6445,229.5,229.3,245,-82.4,,1;10,50,7778,129.0,194.6,234,-122.7,1.3,50;11,50,5999,229.5,283.0,259,,,0;12,50,5182,267.0,266.1,286,-111.0,,1;13,50,5443,255.0,255.6,272,,,0;14,50,5828,231.5,240.8,258,-94.3,1.5,21;15,50,5980,223.0,246.7,251,-101.2,1.5,28;16,49,7205,141.0,190.5,276,-131.3,1.7,49",
    "LEC": "1,48,7138,143.0,194.4,319,-174.1,4.1,47;2,48,7547,159.0,207.8,218,-118.7,1.2,48;3,48,6684,214.0,266.3,230,-172.2,5.6,7;4,48,6414,188.0,202.3,282,-128.2,1.9,48;5,48,6994,194.0,204.5,200,-16.8,5.2,3;6,48,9202,92.0,170.3,221,-111.5,4.4,48;7,48,8041,132.0,187.0,226,-125.0,2.8,48;8,48,7744,187.0,236.2,202,,,0;9,48,6503,227.0,224.2,237,,,0;10,48,7740,132.5,195.3,235,-121.8,4.1,48;11,48,5993,230.0,284.0,260,5.3,1.2,3;12,48,5193,265.5,265.0,287,-220.6,,1;13,48,5473,253.0,253.8,272,-138.0,,1;14,48,5717,241.5,252.6,256,-71.8,4.8,8;15,47,5774,230.0,248.0,261,-101.3,2.4,31;16,47,7212,145.0,192.7,268,-133.3,2.8,47",
    "HAM": "1,48,7122,144.0,193.4,317,-177.6,2.2,47;2,48,7575,158.0,207.3,218,-114.6,1.3,48;3,48,6738,212.0,264.8,230,-160.4,6.3,6;4,48,6444,185.0,203.0,279,-123.2,1.9,48;5,48,7052,191.5,202.9,200,-24.1,5.3,2;6,48,9173,93.5,169.7,221,-102.7,3.9,48;7,48,8042,133.0,185.3,225,-126.1,2.3,48;8,48,7766,185.5,234.0,202,,,0;9,48,6552,228.0,223.3,235,,,0;10,48,7723,134.0,196.2,235,-126.1,1.5,48;11,48,5965,230.0,288.0,259,-18.4,2.4,2;12,48,5147,266.0,265.8,290,,,0;13,48,5469,253.0,253.9,273,,,0;14,48,5752,236.0,250.7,257,,,0;15,48,5907,222.0,243.7,260,-107.6,1.2,47;16,48,7252,146.0,193.2,264,-128.1,1.5,48",
}
# last stint, laps 39 to 57, both Mercedes on hards fitted on laps 35 and 36: corner, n, zone ms, min speed, exit speed, se ms
LAST = {
    "ANT": "1,19,7026,148.0,197.0,18;2,19,7406,161.0,214.6,23;3,19,6583,221.0,273.7,14;4,19,6215,197.0,210.9,26;5,19,6782,203.0,211.4,33;6,19,9108,91.0,179.7,20;7,19,7841,134.0,189.9,16;8,19,7667,191.0,240.4,18;9,19,6403,234.0,231.1,14;10,19,7583,136.0,199.4,13;11,19,5900,233.0,287.8,8;12,19,5128,270.0,268.1,5;13,19,5402,257.0,258.0,4;14,19,5655,246.0,254.0,8;15,19,5749,234.0,252.7,14;16,19,7071,148.0,199.7,11",
    "RUS": "1,19,7191,146.0,193.3,10;2,19,7504,161.0,210.8,14;3,19,6607,217.0,272.7,7;4,19,6358,189.0,204.8,14;5,19,7021,196.0,203.9,22;6,19,9204,91.0,175.0,15;7,19,7980,133.0,186.3,12;8,19,7764,186.0,238.7,10;9,19,6517,226.0,225.1,10;10,19,7779,135.0,195.4,17;11,19,5976,219.0,288.6,13;12,19,5127,269.0,268.3,8;13,19,5414,256.0,256.4,6;14,19,5744,236.0,248.7,13;15,19,5867,225.0,248.2,11;16,19,7211,146.0,193.4,11",
}
APEX = [773, 1083, 1286, 1718, 1842, 2166, 2576, 2762, 2916, 3133, 3427, 3733, 3934, 4158, 4490, 4933]
TRACK_M = 5384.8
RACE_MED_MIN = [138, 152, 214, 178, 182, 90, 128, 185, 224, 131, 229, 263, 250, 228, 218, 139]   # all cars, all laps
# best sectors of the race (laps table): driver, ms
SECT = [[("ANT", 31185), ("RUS", 31478), ("LEC", 31526)], [("NOR", 28923), ("ANT", 28947), ("VER", 29083)],
        [("ANT", 25077), ("LEC", 25270), ("VER", 25281)]]
BEST_LAP = ("ANT", 85407, 37, 31243, 28947)       # code, lap ms, lap number, its sector 1 and 2 (ms)


def f(v):
    return None if v == "" else float(v)


D = {c: {int(r.split(",")[0]): [f(q) for q in r.split(",")[1:]] for r in s.split(";")} for c, s in RAW.items()}
L = {c: {int(r.split(",")[0]): [f(q) for q in r.split(",")[1:]] for r in s.split(";")} for c, s in LAST.items()}
track = json.load(open(OUT / "scene_r_passes.json"))
base = {"x": track["x"], "y": track["y"], "len_m": track["len_m"]}
N = len(base["x"])
cls = lambda v: "SLOW" if v < 145 else "MEDIUM" if v < 200 else "FAST"
corners = []
for k, a in enumerate(APEX):
    n = k + 1
    rows = sorted(((D[c][n][1], c) for c in D))
    w, code = rows[0]
    nxt = next((t, c) for t, c in rows if TEAM[c] != TEAM[code])       # the best car of another team
    corners.append({"n": n, "i": round(a / TRACK_M * N), "cls": cls(RACE_MED_MIN[k]), "vmin": RACE_MED_MIN[k],
                    "win": code, "team": TEAM[code], "color": COL[TEAM[code]], "margin": round((nxt[0] - w) / 1000, 3),
                    "next": nxt[1], "zone_s": round(w / 1000, 3)})
print("CORNERS")
for c in corners:
    print(f"  T{c['n']:<2} {c['cls']:<6} {c['vmin']:>3} km/h  {c['win']} ({c['team']}) by {c['margin']:.3f} s over {c['next']}")
tot = {}
for kl in ("SLOW", "MEDIUM", "FAST"):
    ns = [c["n"] for c in corners if c["cls"] == kl]
    t = {tm: sum(min(D[c][n][1] for c in D if TEAM[c] == tm) for n in ns) / 1000 for tm in COL}
    order = sorted(t, key=t.get)
    tot[kl] = {"corners": ns, "order": [[tm, round(t[tm], 3)] for tm in order], "by": round(t[order[1]] - t[order[0]], 3),
               "wins": {tm: sum(1 for c in corners if c["cls"] == kl and c["team"] == tm) for tm in COL}}
    print(kl, ns, [(tm, round(t[tm], 3)) for tm in order], "margin", tot[kl]["by"], tot[kl]["wins"])
json.dump(base | {"corners": corners, "classes": tot, "colors": COL}, open(OUT / "scene_x_classes.json", "w"))

# braking: the six big stops (entry to minimum speed drop over 80 km/h), each team's later braker
stops = []
print("BRAKING")
for n in (1, 4, 6, 7, 10, 16):
    rows = sorted(((-D[c][n][5], D[c][n][6], c) for c in D if D[c][n][5] is not None and D[c][n][7] >= 20))
    per_team = {}
    for m, se, c in rows:
        per_team.setdefault(TEAM[c], (m, se, c))
    four = sorted(per_team.values())
    stops.append({"n": n, "i": corners[n - 1]["i"], "entry": round(float(np.median([D[c][n][4] for c in D]))),
                  "rows": [{"code": c, "team": TEAM[c], "color": COL[TEAM[c]], "m": round(m), "se": se} for m, se, c in four],
                  "all": [[c, m, se] for m, se, c in rows]})
    print(f"  T{n}: entry {stops[-1]['entry']} km/h", [(c, m, se) for m, se, c in rows])
json.dump(base | {"stops": stops, "corners": corners}, open(OUT / "scene_x_brakes.json", "w"))

# Turn 6 dissected: team averages of the two drivers' medians
t6 = {}
for tm in COL:
    cs = [c for c in D if TEAM[c] == tm]
    t6[tm] = {"brake": round(float(np.mean([-D[c][6][5] for c in cs]))), "apex": round(float(np.mean([D[c][6][2] for c in cs]))),
              "exit": round(float(np.mean([D[c][6][3] for c in cs]))), "zone": round(float(np.mean([D[c][6][1] for c in cs])) / 1000, 2)}
print("T6", t6)
json.dump(base | {"i": corners[5]["i"], "teams": [{"team": tm, "color": COL[tm]} | t6[tm] for tm in COL]}, open(OUT / "scene_x_t6.json", "w"))

# Russell against Antonelli, last stint
loss = []
print("RUS vs ANT, laps 39 to 57")
for k in range(16):
    n = k + 1
    d = (L["RUS"][n][1] - L["ANT"][n][1]) / 1000
    se = (L["RUS"][n][4] ** 2 + L["ANT"][n][4] ** 2) ** 0.5 / 1000
    loss.append({"n": n, "i": corners[k]["i"], "cls": corners[k]["cls"], "loss": round(d, 2), "se": round(se, 3),
                 "v_rus": L["RUS"][n][2], "v_ant": L["ANT"][n][2]})
    print(f"  T{n:<2} {corners[k]['cls']:<6} {d:+.3f} s (se {se:.3f})  min speed RUS {L['RUS'][n][2]:.0f} ANT {L['ANT'][n][2]:.0f}")
for kl in ("SLOW", "MEDIUM", "FAST"):
    v = [x["loss"] for x in loss if x["cls"] == kl]
    print("  ", kl, "mean per corner", round(float(np.mean(v)), 3))
json.dump(base | {"loss": loss}, open(OUT / "scene_x_rus.json", "w"))

# sectors: lines placed from the fastest lap's own sector times on its telemetry
ref = json.load(open(S / "passes.json"))["ref"]
t, dist = np.array(ref["t"], float), np.array(ref["dist"], float)
t = t * (BEST_LAP[1] / 1000) / t[-1]
b1 = float(np.interp(BEST_LAP[3] / 1000, t, dist) / dist[-1])
b2 = float(np.interp((BEST_LAP[3] + BEST_LAP[4]) / 1000, t, dist) / dist[-1])
ideal = sum(s[0][1] for s in SECT)
print("SECTORS lines at", round(b1 * TRACK_M), round(b2 * TRACK_M), "m; ideal", ideal, "best", BEST_LAP[1])
json.dump(base | {"bounds": [0, round(b1 * N), round(b2 * N), N], "ref_t": np.interp(np.linspace(0, dist[-1], N), dist, t).round(3).tolist(),
                  "sectors": [[{"code": c, "team": TEAM[c], "color": COL[TEAM[c]], "ms": ms} for c, ms in s] for s in SECT],
                  "ideal_ms": ideal, "best": {"code": BEST_LAP[0], "ms": BEST_LAP[1], "lap": BEST_LAP[2]}},
          open(OUT / "scene_x_sectors.json", "w"))
