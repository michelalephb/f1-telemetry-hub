"""Where the lap is won: zones of a gap3d_prep result. Flat out runs (both cars, 200 m or more) and the corner
complexes between them; gain = gap change across the zone. Corner names from the session's corner markers.
python zones.py had_ant.json corners.json"""
import json, sys
import numpy as np
sys.path.insert(0, ".")
from gap3d_prep import runs

d = json.load(open(sys.argv[1])); C = json.load(open(sys.argv[2]))
g = np.array(d["gap"]); n = len(g); L = d["len_m"]; grid = np.linspace(0, L, n)
va, vb = np.array(d["va"]), np.array(d["vb"])


def name(i0, i1, flat):
    a, b = grid[i0], grid[i1]
    inside = [c["n"] for c in C if a - 40 <= c["m"] <= b + 40]
    nxt = next((c["n"] for c in C if c["m"] > b - 40), None)
    if flat:
        if i1 >= n - 2:
            return "RUN TO THE LINE"
        return f"RUN TO T{nxt}" if nxt else "START STRAIGHT"
    if not inside:
        return f"INTO T{nxt}" if nxt else "TO THE LINE"
    if i1 >= n - 2:
        return f"T{inside[0]} TO THE LINE"
    return f"T{inside[0]}" if len(inside) == 1 else f"T{inside[0]} TO T{inside[-1]}"


flat = np.zeros(n, bool)
for i, j in runs(np.array(d["both_flat"], bool), grid):
    flat[i:j + 1] = True
Z, i = [], 0
while i < n - 1:
    j = i
    while j + 1 < n and flat[j + 1] == flat[i]:
        j += 1
    Z.append({"i0": i, "i1": j, "flat": bool(flat[i])})
    i = j + 1 if j > i else i + 1
# merge zones shorter than 60 m into the one before
M = []
for z in Z:
    if M and (grid[z["i1"]] - grid[z["i0"]] < 60):
        M[-1]["i1"] = z["i1"]
    else:
        M.append(dict(z))
for k in range(1, len(M)):
    M[k]["i0"] = M[k - 1]["i1"]                              # contiguous: the zones add up to the final gap
for z in M:
    gain = float(g[z["i1"]] - g[z["i0"]])
    z.update({"gain": round(abs(gain), 3), "win": d["a"] if gain > 0 else d["b"], "name": name(z["i0"], z["i1"], z["flat"]),
              "m0": round(float(grid[z["i0"]])), "m1": round(float(grid[z["i1"]]))})
d["zones"] = M
# key moments: the three biggest swings, plus the other driver's biggest if he has one of 0.03 s or more
ranked = sorted(range(len(M)), key=lambda k: -M[k]["gain"])
key = ranked[:3]
for w in (d["a"], d["b"]):
    if not any(M[k]["win"] == w for k in key):
        best = next((k for k in ranked if M[k]["win"] == w and M[k]["gain"] >= 0.03), None)
        if best is not None:
            key.append(best)
d["key"] = sorted(key)
json.dump(d, open(sys.argv[1], "w"))
for z in M:
    print(f'{z["m0"]:5d} {z["m1"]:5d} {"FLAT" if z["flat"] else "CORN"} {z["name"]:18s} {z["win"]} {z["gain"]:.3f}')
print("sum", round(sum((1 if z["win"] == d["a"] else -1) * z["gain"] for z in M), 3), "final", d["gap_final"])
