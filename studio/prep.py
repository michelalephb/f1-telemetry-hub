"""Studio prep: lap files of any circuit in, one scene file for the 3D templates out.

A job is a folder with job.json (client, event, track, accent colour, drivers with code, colour and lap file) and
one CSV per driver: t_s, x_m, y_m (or lat, lon) and, when the logger has them, speed_kph and brake. One lap per file, from the
line to the line; a file with a "lap" column may hold several laps and the fastest complete one is used.

Everything the templates show is worked out here: the corners (speed minima of the field), their class (slow,
medium, fast against the top speed of the lap), who is quickest through each, where each driver brakes, three
sectors and the ideal lap. Every number in the scene carries its unit on screen and none is negative.

Usage: python studio/prep.py <job dir> <out dir>
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks

N = 1000                 # points on the lap
REF_LEN = 5400.0         # the templates were tuned on a 5.4 km lap; windows scale with the lap length
CLASSES = ("SLOW", "MEDIUM", "FAST")


def _cols(rows: list[dict], *names: str) -> np.ndarray | None:
    for n in names:
        if n in rows[0] and rows[0][n] not in ("", None):
            return np.array([float(r[n]) for r in rows])
    return None


def read_lap(path: Path) -> dict:
    """One lap of one driver, as logged. Speed is derived from the positions when the file has none."""
    rows = list(csv.DictReader(open(path)))
    if len(rows) < 50:
        raise ValueError(f"{path.name}: {len(rows)} samples, a lap needs at least 50")
    if "lap" in rows[0]:                                         # several laps: the fastest complete one
        laps: dict[str, list[dict]] = {}
        for r in rows:
            laps.setdefault(r["lap"], []).append(r)
        full = [v for v in laps.values() if len(v) >= 50]
        span = sorted(float(v[-1].get("t_s", v[-1].get("t"))) - float(v[0].get("t_s", v[0].get("t"))) for v in full)
        med = span[len(span) // 2]
        ok = [v for v in full if (float(v[-1].get("t_s", v[-1].get("t"))) - float(v[0].get("t_s", v[0].get("t")))) > 0.9 * med]
        rows = min(ok, key=lambda v: float(v[-1].get("t_s", v[-1].get("t"))) - float(v[0].get("t_s", v[0].get("t"))))
    t, x, y = _cols(rows, "t_s", "t", "time"), _cols(rows, "x_m", "x"), _cols(rows, "y_m", "y")
    lat, lon = _cols(rows, "lat", "latitude"), _cols(rows, "lon", "lng", "longitude")
    if (x is None or y is None) and lat is not None and lon is not None:     # GPS degrees: flat metres around the lap
        x = np.radians(lon - lon.mean()) * 6371000.0 * np.cos(np.radians(lat.mean()))
        y = np.radians(lat - lat.mean()) * 6371000.0
    if t is None or x is None or y is None:
        raise ValueError(f"{path.name}: needs the columns t_s and x_m, y_m (or lat, lon)")
    t = t - t[0]
    d = np.concatenate([[0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
    v = _cols(rows, "speed_kph", "speed")
    if v is None:
        v = np.gradient(d, t) * 3.6
        v = np.convolve(np.r_[v[:3][::-1], v, v[-3:][::-1]], np.ones(7) / 7, "valid")
    brake = _cols(rows, "brake")
    g = np.linspace(0, d[-1], N + 1)                             # N + 1: the last point is the line again
    out = {"len": float(d[-1]), "lap_s": float(t[-1]), "x": np.interp(g, d, x)[:N], "y": np.interp(g, d, y)[:N],
           "t": np.interp(g, d, t), "v": np.interp(g, d, v)[:N]}
    out["brake"] = None if brake is None else (np.interp(g, d, brake)[:N] > 0.5)
    return out


def t_at(lap: dict, i: float) -> float:
    """Lap time at index i (a fraction of the lap times N); i may run before the line or past it."""
    k = np.floor(i / N)
    return float(np.interp(i - k * N, np.arange(N + 1), lap["t"]) + k * lap["lap_s"])


def brake_index(lap: dict, apex: int, look: int) -> float | None:
    """Index where the driver starts braking for this apex: the stop that sheds the most speed before it.
    Uses the brake channel when the file has one, else the fall from the speed peak."""
    idx = np.arange(apex - look, apex + 1)
    v = lap["v"][idx % N]
    if lap["brake"] is None:
        k = int(np.argmax(v))
        drop = np.flatnonzero(v[k:] < 0.985 * v[k])
        return float(idx[k + drop[0]]) if len(drop) and v[k] - v.min() > 0.05 * v[k] else None
    b = lap["brake"][idx % N].copy()
    for j in range(1, len(b) - 1):                               # a one sample gap does not end a stop
        if b[j - 1] and b[j + 1]:
            b[j] = True
    best, j = None, 0
    while j < len(b):
        if b[j]:
            e = j
            while e + 1 < len(b) and b[e + 1]:
                e += 1
            shed = v[j] - v[e]
            if best is None or shed > best[0]:
                best = (shed, j)
            j = e + 1
        else:
            j += 1
    return float(idx[best[1]]) if best and best[0] > 0.03 * v.max() else None


def fmt_lap(ms: float) -> str:
    return f"{int(ms // 60000)}:{ms % 60000 / 1000:06.3f}" if ms >= 60000 else f"{ms / 1000:.3f} s"


def build(job_dir: Path) -> dict:
    job = json.load(open(job_dir / "job.json"))
    D = job["drivers"]
    if len(D) < 2:
        raise ValueError("a job needs at least two drivers")
    laps = {d["code"]: read_lap(job_dir / d["file"]) for d in D}
    color = {d["code"]: d["color"] for d in D}
    order = sorted(laps, key=lambda c: laps[c]["lap_s"])
    ref = laps[order[0]]
    L = float(job.get("length_m") or ref["len"])
    m_per = L / N
    vis = N / REF_LEN                                            # index steps per metre of the 5.4 km reference lap

    # corners: speed minima of the field, the lap tiled so a corner on the line is found too
    vm = np.mean([laps[c]["v"] for c in order], axis=0)
    w = max(2, N // 200)
    vs = np.convolve(np.r_[vm[-w:], vm, vm[:w]], np.ones(2 * w + 1) / (2 * w + 1), "valid")
    top = float(vs.max())
    pk, _ = find_peaks(-np.tile(vs, 3), prominence=max(float(job.get("corner_drop", 0.06)) * top, 4.0), distance=int(0.02 * N))
    apex = sorted(int(p - N) for p in pk if N <= p < 2 * N)
    if not apex:
        raise ValueError("no corner found: is this one lap, from the line to the line?")
    slow_u, fast_o = float(job.get("slow_under", 0.55)), float(job.get("fast_over", 0.72))
    cap_b, cap_a, look = 250 * vis, 150 * vis, int(0.09 * N)
    corners = []
    for k, a in enumerate(apex):
        prev_a = apex[k - 1] - (N if k == 0 else 0)
        next_a = apex[(k + 1) % len(apex)] + (N if k == len(apex) - 1 else 0)
        z0, z1 = max(a - cap_b, (prev_a + a) / 2), min(a + cap_a, (a + next_a) / 2)
        vmin = float(vs[a])
        entry = float(vs[np.arange(int(max(a - look, (prev_a + a) / 2)), a + 1) % N].max())
        cls = "SLOW" if vmin < slow_u * top else "FAST" if vmin >= fast_o * top else "MEDIUM"
        rows = []
        for c in order:
            lp = laps[c]
            own = np.arange(a - int(0.012 * N), a + int(0.012 * N) + 1) % N
            bi = brake_index(lp, a, int(a - max(a - look, (prev_a + a) / 2)))
            rows.append({"code": c, "color": color[c], "time_s": round(t_at(lp, z1) - t_at(lp, z0), 3),
                         "vmin": round(float(lp["v"][own].min()), 1),
                         "exit": round(float(lp["v"][int(a + 100 * vis) % N]), 1),
                         "brake_m": None if bi is None else int(round((a - bi) * m_per)),   # whole metres: a 20 Hz logger resolves about 1 m
                         "brake_di": None if bi is None else round(a - bi, 2)})
        by_t = sorted(rows, key=lambda r: r["time_s"])
        corners.append({"n": k + 1, "i": a, "cls": cls, "vmin": round(vmin), "entry": round(entry),
                        "win": by_t[0]["code"], "color": by_t[0]["color"], "by": round(by_t[1]["time_s"] - by_t[0]["time_s"], 3),
                        "level": by_t[1]["time_s"] - by_t[0]["time_s"] < 0.005, "rows": rows})

    classes = {}
    for kl in CLASSES:
        cs = [c for c in corners if c["cls"] == kl]
        if not cs:
            continue
        tot = sorted(((c0, round(sum(r["time_s"] for c in cs for r in c["rows"] if r["code"] == c0), 3)) for c0 in order), key=lambda q: q[1])
        classes[kl] = {"corners": [c["n"] for c in cs], "order": [list(q) for q in tot], "by": round(tot[1][1] - tot[0][1], 3)}

    # the big stops: where the field loses most speed, every driver with a brake point
    drop = float(job.get("stop_drop", 0.2)) * top
    big = [c for c in corners if c["entry"] - c["vmin"] >= drop and all(r["brake_m"] is not None for r in c["rows"])]
    big = sorted(sorted(big, key=lambda c: c["vmin"] - c["entry"])[: int(job.get("stops", 4))], key=lambda c: c["i"])
    stops = []
    for c in big:
        rows = sorted(({"code": r["code"], "color": r["color"], "m": r["brake_m"], "di": r["brake_di"]} for r in c["rows"]), key=lambda r: r["di"])
        stops.append({"n": c["n"], "i": c["i"], "entry": c["entry"], "rows": rows, "level": rows[0]["m"] == rows[1]["m"]})

    # duel: the two named drivers, or the two quickest laps; each corner goes to whoever is quicker through it
    a_code, b_code = job.get("duel") or order[:2]
    duel_rows = []
    for c in corners:
        ta = next(r["time_s"] for r in c["rows"] if r["code"] == a_code)
        tb = next(r["time_s"] for r in c["rows"] if r["code"] == b_code)
        win = a_code if ta <= tb else b_code
        duel_rows.append({"n": c["n"], "i": c["i"], "cls": c["cls"], "win": win, "color": color[win], "gap": round(abs(tb - ta), 3)})
    real = [r for r in duel_rows if r["gap"] >= 0.005]           # under 5 thousandths is level, nobody's corner
    wins = {a_code: sum(r["win"] == a_code for r in real), b_code: sum(r["win"] == b_code for r in real)}
    lap_gap = abs(laps[a_code]["lap_s"] - laps[b_code]["lap_s"])
    lap_win = a_code if laps[a_code]["lap_s"] <= laps[b_code]["lap_s"] else b_code

    # three sectors: the job's split points (metres from the line) or thirds of the lap
    cut = job.get("sectors_m")
    bounds = [0] + ([int(round(m / m_per)) for m in cut] if cut else [N // 3, 2 * N // 3]) + [N]
    sectors = [[], [], []]
    for c in order:                                              # each driver's three sectors add up to his lap, to the ms
        lap_ms = round(laps[c]["lap_s"] * 1000)
        s1 = round((t_at(laps[c], bounds[1]) - t_at(laps[c], bounds[0])) * 1000)
        s2 = round((t_at(laps[c], bounds[2]) - t_at(laps[c], bounds[1])) * 1000)
        for k, ms in enumerate((s1, s2, lap_ms - s1 - s2)):
            sectors[k].append({"code": c, "color": color[c], "ms": ms})
    sectors = [sorted(rows, key=lambda r: r["ms"]) for rows in sectors]
    ideal = sum(s[0]["ms"] for s in sectors)
    best = {"code": order[0], "color": color[order[0]], "ms": round(ref["lap_s"] * 1000)}

    # verdict lines, from the numbers above
    late = {}
    for s in stops:
        late[s["rows"][0]["code"]] = late.get(s["rows"][0]["code"], 0) + 1
    king = max(late, key=late.get) if late else None
    big_d = max(duel_rows, key=lambda r: r["gap"])
    name = {d["code"]: d.get("name", d["code"]) for d in D}
    texts = {
        "brakes": {"hook": ["Who brakes", "latest?"], "sub": f"{len(stops)} big stops, {len(order)} drivers, brake point before the apex",
                   "verdict": (f"{len(stops)} big stops. Latest on the brakes: <b style=\"color:{color[king]}\">{name[king]}</b>, "
                               + ("every time" if late[king] == len(stops) else f"{late[king]} of {len(stops)}")) if king else ""},
        "classes": {"hook": ["Slow, medium, fast.", "Who owns which corners?"],
                    "sub": f"{len(corners)} corners in {len(classes)} classes, time through each corner"},
        "duel": {"hook": [f"{name[a_code]} against {name[b_code]}", "corner by corner"],
                 "sub": f"Fastest laps, {fmt_lap(laps[a_code]['lap_s'] * 1000)} against {fmt_lap(laps[b_code]['lap_s'] * 1000)}",
                 "verdict": (f"<b style=\"color:{color[a_code]}\">{name[a_code]}</b> takes {wins[a_code]} of {len(duel_rows)} corners, "
                             f"<b style=\"color:{color[b_code]}\">{name[b_code]}</b> takes {wins[b_code]}"
                             + (f", {len(duel_rows) - len(real)} level" if len(real) < len(duel_rows) else "")),
                 "note": f"Biggest swing: Turn {big_d['n']}, {big_d['gap']:.2f} s to {name[big_d['win']]}. Over the lap: {name[lap_win]} by {lap_gap:.3f} s"},
        "sectors": {"hook": ["The lap", "nobody drove"], "sub": "Best sector of anyone, added up",
                    "verdict": f"Best real lap: <b style=\"color:{best['color']}\">{name[best['code']]}</b> {fmt_lap(best['ms'])}"},
    }
    for k, v in (job.get("texts") or {}).items():                # a job may overrule any line
        texts.setdefault(k, {}).update(v)

    cx, cy = (ref["x"].max() + ref["x"].min()) / 2, (ref["y"].max() + ref["y"].min()) / 2
    return {"job": {k: job.get(k, "") for k in ("client", "event", "track", "accent", "source")},
            "len_m": round(L, 1), "x": (ref["x"] - cx).round(2).tolist(), "y": (ref["y"] - cy).round(2).tolist(),
            "ref_t": ref["t"][:N].round(3).tolist(), "ref_lap_s": round(ref["lap_s"], 3), "top": round(top),
            "drivers": [{"code": c, "name": name[c], "color": color[c], "lap_ms": round(laps[c]["lap_s"] * 1000)} for c in order],
            "corners": corners, "classes": classes, "stops": stops,
            "duel": {"a": a_code, "b": b_code, "rows": duel_rows, "wins": wins},
            "sectors": {"bounds": bounds, "rows": sectors, "ideal_ms": ideal, "ideal": fmt_lap(ideal), "best": best | {"lap": fmt_lap(best["ms"])}},
            "texts": texts, "templates": job.get("templates") or ["brakes", "classes", "duel", "sectors"]}


def main(job_dir: str, out_dir: str) -> None:
    scene = build(Path(job_dir))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    json.dump(scene, open(out / "scene.json", "w"), separators=(",", ":"))
    print(f"{scene['job']['track']}: {scene['len_m']} m, {len(scene['corners'])} corners, top {scene['top']} km/h")
    for c in scene["corners"]:
        print(f"  T{c['n']} {c['cls']:<6} {c['vmin']} km/h  quickest {c['win']} by {c['by']:.3f} s  brake "
              + " ".join(f"{r['code']} {r['brake_m']}" for r in c["rows"]))
    for kl, v in scene["classes"].items():
        print(f"  {kl}: {v['order'][0][0]} by {v['by']:.3f} s over {v['order'][1][0]} (T{', T'.join(map(str, v['corners']))})")
    print("  stops:", ", ".join(f"T{s['n']} {s['rows'][0]['code']} {s['rows'][0]['m']} m" for s in scene["stops"]))
    print("  ideal", scene["sectors"]["ideal"], "best", scene["sectors"]["best"]["lap"], scene["sectors"]["best"]["code"])
    for k, v in scene["texts"].items():
        print(f"  {k}: {v.get('verdict', '')} {v.get('note', '')}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
