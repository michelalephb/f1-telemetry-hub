"""3D gap Reel data (Albano style, Michel 5 Dec 2026): two qualifying laps, v23 method.
python gap3d_prep.py laps.json A B out_scene.json
- stale samples after an OpenF1 dropout removed (v23: a later sample gaining faster than 70 km/h per s drops every
  sample from the dropout to that jump; otherwise one at a time until no step exceeds 70 km/h per s up or 200 down)
- each car's distance from its own speed, pinned to the official sector ends (HAD distances 1198.5, 3531.0, 5231.9 m)
- gap read only where both are flat out (throttle 99% or more over 200 m or longer, both with data), straight ramp
  between, pinned to the official sector splits; ends on the official gap
"""
import json, sys
import numpy as np

PIN = np.array([0.0, 1198.5, 3531.0, 5231.9])
N = 1200                      # points along the lap for the scene
MINI = 22


def clean(L):
    t, v = np.array(L["t"], float), np.array(L["speed"], float)
    keep = np.ones(len(t), bool)
    gaps = np.where(np.diff(t) >= 0.8)[0] + 1
    for i in gaps:
        # look ahead for an impossible gain after the hole
        jump = None
        for j in range(i, min(i + 8, len(t) - 1)):
            if (v[j + 1] - v[j]) / max(t[j + 1] - t[j], 1e-3) > 70:
                jump = j
                break
        if jump is not None:
            keep[i:jump + 1] = False
    # then one at a time until every step is physical
    while True:
        idx = np.where(keep)[0]
        dv = np.diff(v[idx]) / np.maximum(np.diff(t[idx]), 1e-3)
        bad = [k for k in np.where((dv > 70) | (dv < -200))[0]
               if any(0 <= t[idx[k + 1]] - t[g] <= 1.5 for g in gaps)]     # only right after a dropout (v23 rule 1)
        if not len(bad):
            break
        keep[idx[bad[0] + 1]] = False
    out = {k: (np.asarray(L[k], float)[keep] if isinstance(L[k], list) and len(L[k]) == len(t) else L[k]) for k in L}
    out["removed"] = int((~keep).sum())
    out["holes"] = [(float(t[i - 1]), float(t[i])) for i in gaps]
    return out


def pinned(L):
    t, v = L["t"], L["speed"] / 3.6
    tt = np.concatenate([[0.0], t, [L["lap_s"]]])
    vv = np.concatenate([[v[0]], v, [v[-1]]])
    s = np.concatenate([[0.0], np.cumsum(np.diff(tt) * (vv[1:] + vv[:-1]) / 2)])
    te = np.concatenate([[0.0], np.cumsum(L["sectors"])])            # official sector end times
    se = np.interp(te, tt, s)
    d = np.interp(s, se, PIN)                                        # piecewise stretch onto the pinned distances
    return tt, d, vv * 3.6


def flat_mask(L, grid):
    t, d, _ = L["_tt"], L["_d"], None
    thr = np.interp(grid, L["_d"][1:-1], L["throttle"])
    ok = thr >= 99
    # data present: no sample hole of 0.8 s or more around this distance
    tgrid = np.interp(grid, L["_d"], L["_tt"])
    samp = L["t"]
    nxt = np.searchsorted(samp, tgrid)
    prev_t = samp[np.clip(nxt - 1, 0, len(samp) - 1)]
    next_t = samp[np.clip(nxt, 0, len(samp) - 1)]
    ok &= (next_t - prev_t) < 0.8
    return ok


def runs(mask, grid, min_m=200):
    out, i = [], 0
    while i < len(mask):
        if mask[i]:
            j = i
            while j + 1 < len(mask) and mask[j + 1]:
                j += 1
            if grid[j] - grid[i] >= min_m:
                out.append((i, j))
            i = j + 1
        else:
            i += 1
    return out


def main(path, a, b, out):
    laps = {L["code"]: L for L in json.load(open(path))}
    A, B = clean(laps[a]), clean(laps[b])
    for L in (A, B):
        L["_tt"], L["_d"], L["_v"] = pinned(L)
    lap_m = PIN[-1]
    grid = np.linspace(0, lap_m, N)
    ta = np.interp(grid, A["_d"], A["_tt"])
    tb = np.interp(grid, B["_d"], B["_tt"])
    raw = tb - ta                                                    # positive: A ahead
    both = flat_mask(A, grid) & flat_mask(B, grid)
    keep = np.zeros(N, bool)
    for i, j in runs(both, grid):
        keep[i:j + 1] = True
    # official anchors: sector ends
    ce_a = np.concatenate([[0.0], np.cumsum(A["sectors"])])
    ce_b = np.concatenate([[0.0], np.cumsum(B["sectors"])])
    anc_i = [int(np.argmin(abs(grid - p))) for p in PIN]
    keep[anc_i] = True
    gap = raw.copy()
    for k, i in enumerate(anc_i):
        gap[i] = ce_b[k] - ce_a[k]
    idx = np.where(keep)[0]
    gap = np.interp(np.arange(N), idx, gap[idx])
    # the gap inside a sector is pinned to its official ends: remove the drift linearly
    for k in range(3):
        i0, i1 = anc_i[k], anc_i[k + 1]
        seg = np.arange(i0, i1 + 1)
        want0, want1 = ce_b[k] - ce_a[k], ce_b[k + 1] - ce_a[k + 1]
        g0, g1 = gap[i0], gap[i1]
        gap[seg] += np.interp(seg, [i0, i1], [want0 - g0, want1 - g1])
    gap[0] = 0.0
    # mini sectors by distance: who gains
    edges = np.linspace(0, N - 1, MINI + 1).round().astype(int)
    mini = []
    for k in range(MINI):
        g = gap[edges[k + 1]] - gap[edges[k]]
        mini.append({"i0": int(edges[k]), "i1": int(edges[k + 1]), "win": a if g > 0 else b, "gain": round(abs(float(g)), 3)})
    # speeds on the grid
    va = np.interp(grid, A["_d"], A["_v"])
    vb = np.interp(grid, B["_d"], B["_v"])
    # track: A's x, y on the grid (decimetres to metres), smoothed lightly
    xa = np.interp(grid, A["_d"][1:-1], A["x"]) / 10
    ya = np.interp(grid, A["_d"][1:-1], A["y"]) / 10
    k = 5
    ker = np.ones(2 * k + 1) / (2 * k + 1)
    xa = np.convolve(np.pad(xa, k, mode="wrap"), ker, "valid")
    ya = np.convolve(np.pad(ya, k, mode="wrap"), ker, "valid")
    # straights: flat runs of A of 500 m or more, top speed of each car there
    fa = np.interp(grid, A["_d"][1:-1], A["throttle"]) >= 99
    tops = []
    for i, j in runs(fa, grid, 500):
        ia, ib = i + int(np.argmax(va[i:j + 1])), i + int(np.argmax(vb[i:j + 1]))
        tops.append({"i": int(max(ia, ib)), "i0": int(i), "i1": int(j), "len_m": round(float(grid[j] - grid[i])),
                     "a": int(round(va[i:j + 1].max())), "b": int(round(vb[i:j + 1].max()))})
    tops = sorted(sorted(tops, key=lambda s: -s["len_m"])[:3], key=lambda s: s["i"])
    off = float(B["official"] - A["official"])
    res = {"a": a, "b": b, "color_a": A["color"], "color_b": B["color"],
           "lap_a": float(A["official"]), "lap_b": float(B["official"]), "gap_final": round(off, 3),
           "x": [round(float(v), 2) for v in xa], "y": [round(float(v), 2) for v in ya], "len_m": float(lap_m),
           "gap": [round(float(v), 4) for v in gap], "va": [round(float(v), 1) for v in va], "vb": [round(float(v), 1) for v in vb],
           "ta": [round(float(v), 3) for v in ta], "tb": [round(float(v), 3) for v in tb],
           "mini": mini, "tops": tops, "sector_i": anc_i, "both_flat": [bool(v) for v in keep],
           "removed": {a: A["removed"], b: B["removed"]}, "holes": {a: A["holes"], b: B["holes"]}}
    json.dump(res, open(out, "w"))
    print(f"{a} {A['official']:.3f} vs {b} {B['official']:.3f}: gap {off:.3f} s; removed {a} {A['removed']}, {b} {B['removed']}")
    print("sector gaps:", [round(float(ce_b[k + 1] - ce_a[k + 1] - (ce_b[k] - ce_a[k])), 3) for k in range(3)])
    print("max gap", round(float(gap.max()), 3), "at", round(float(grid[gap.argmax()])), "m; min", round(float(gap.min()), 3), "at", round(float(grid[gap.argmin()])), "m")
    print("tops:", tops)
    print("mini wins:", {c: sum(1 for m in mini if m["win"] == c) for c in (a, b)})
    print("holes:", {a: A["holes"], b: B["holes"]})


if __name__ == "__main__":
    main(*sys.argv[1:5])
