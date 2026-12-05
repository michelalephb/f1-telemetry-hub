"""Average long run telemetry Reel (Michel, 5 Dec 2026: "post stuff animated like this", after the Abu Dhabi FP2
verdict got Norris's long run wrong).

Each driver's longest run on one set of tyres (pit laps out, laps more than 3% over the run's quicker laps out),
every lap's car data put on a common lap distance grid and averaged: one average speed trace and one average time
trace per driver. The Reel draws the traces across the lap with a cursor, the time gap to the fastest average lap
building underneath, and stops at the fastest and slowest points of the lap to show every driver's speed and gap
there. It ends on the average lap of each driver.

Data comes from FastF1 (official live timing archive) in GitHub Actions; the renderer takes a plain dict, so the
same code renders locally from the AVGTEL_JSON line of a run log.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from . import preview as P
from .render import FPS, Reel

log = logging.getLogger(__name__)

GRID = 800                       # points on the lap distance grid
MIN_LAPS = 6                     # a run is 6+ timed laps on one set
TRAFFIC = 1.03                   # laps more than 3% over the run's 20th percentile: traffic or cool down
TYRE = {"SOFT": ("S", "#FF3333"), "MEDIUM": ("M", "#FFF200"), "HARD": ("H", "#F2F4F7"),
        "INTERMEDIATE": ("I", "#39B54A"), "WET": ("W", "#00AEEF")}


# ---------------------------------------------------------------- data (Actions)

def data_ff1(year: int, event: str, fp: str = "FP2", n_drivers: int = 7) -> dict:
    """Average long run lap of the drivers with the quickest long runs (by average lap), at most n_drivers."""
    import os
    import fastf1
    from .reels_tel import TEAM_SHORT
    os.makedirs(".ff1_cache", exist_ok=True)
    fastf1.Cache.enable_cache(".ff1_cache")
    ss = fastf1.get_session(year, event, fp.upper())
    if event.split()[0].lower() not in str(ss.event["EventName"]).lower():
        raise RuntimeError(f"FastF1 matched {ss.event['EventName']} for {event}")
    ss.load(laps=True, telemetry=True, weather=False, messages=False)
    L = ss.laps
    L = L[L["LapTime"].notna()].copy()
    if "Deleted" in L.columns:
        L = L[~L["Deleted"].fillna(False).astype(bool)]
    L["t"] = L["LapTime"].dt.total_seconds()
    res = ss.results
    team = {r["Abbreviation"]: str(r["TeamName"]) for _, r in res.iterrows()}
    col = {r["Abbreviation"]: "#" + str(r.get("TeamColor") or "888888").lstrip("#") for _, r in res.iterrows()}

    runs = []
    for c, g in L.groupby("Driver"):
        if c not in team:
            continue
        best = None
        for (_, cp), h in g.groupby(["Stint", "Compound"]):
            h = h[h["PitOutTime"].isna() & h["PitInTime"].isna()]
            if len(h) < MIN_LAPS:
                continue
            v = h["t"].to_numpy(float)
            k = h[v <= np.percentile(v, 20) * TRAFFIC]
            if len(k) < MIN_LAPS:
                continue
            if best is None or len(k) > len(best[1]) or (len(k) == len(best[1]) and k["t"].mean() < best[1]["t"].mean()):
                best = (str(cp).upper(), k)
        if best:
            runs.append((c, *best))
    runs.sort(key=lambda r: float(r[2]["t"].mean()))

    f = np.linspace(0, 1, GRID)
    out = []
    for c, cp, k in runs:
        if len(out) >= n_drivers:
            break
        sp, tt, ln, nos = [], [], [], []
        for _, lap in k.iterlaps():
            try:
                cd = lap.get_car_data().add_distance()
            except Exception as e:                      # a lap without car data is left out, not guessed
                log.warning("%s lap %s: no car data (%s)", c, lap["LapNumber"], e)
                continue
            d = cd["Distance"].to_numpy(float)
            s = cd["Speed"].to_numpy(float)
            t = cd["Time"].dt.total_seconds().to_numpy(float)
            if len(d) < 100 or d[-1] < 1000:
                continue
            t = t - t[0]
            t = t * float(lap["t"]) / t[-1]                 # the trace ends on the official lap time
            fr = d / d[-1]
            sp.append(np.interp(f, fr, s))
            tt.append(np.interp(f, fr, t))
            ln.append(d[-1])
            nos.append(int(lap["LapNumber"]))
        if len(sp) < MIN_LAPS:
            continue
        laps_s = [float(x[-1]) for x in tt]
        out.append({"code": c, "team": TEAM_SHORT.get(team[c], team[c]), "color": col.get(c), "compound": cp,
                    "n": len(sp), "lap_numbers": nos, "laps": [round(x, 3) for x in laps_s],
                    "mean_s": round(float(np.mean(laps_s)), 3), "median_s": round(float(np.median(laps_s)), 3),
                    "len_m": round(float(np.mean(ln)), 1),
                    "speed": [round(float(x), 1) for x in np.mean(sp, axis=0)],
                    "time": [round(float(x), 4) for x in np.mean(tt, axis=0)]})
    out.sort(key=lambda r: r["mean_s"])

    corners = []
    try:
        ci = ss.get_circuit_info()
        fl = ss.laps.pick_fastest()
        ref_len = float(fl.get_car_data().add_distance()["Distance"].max())
        for r in ci.corners.itertuples():
            let = r.Letter if isinstance(r.Letter, str) else ""
            corners.append({"n": f"T{int(r.Number)}{let}", "f": round(float(r.Distance) / ref_len, 4)})
    except Exception as e:
        log.warning("corners not available: %s", e)
    return {"drivers": out, "corners": corners, "session": fp.upper(), "source": "FastF1"}


MAX_SHIFT = 0.05                 # a lap window is never more than 5% of a lap off the line


def _shift(s: np.ndarray, ref: np.ndarray) -> int:
    """Grid samples to move a lap's speed trace so it lines up with the reference trace (circular cross
    correlation). OpenF1 lap start times can be a few tenths off the line, and at 300 km/h a few tenths are
    tens of metres: unaligned, the gap at a slow corner swings by half a second (Abu Dhabi 2026 FP2, RUS)."""
    a, b = s - s.mean(), ref - ref.mean()
    cc = np.fft.irfft(np.fft.rfft(b) * np.conj(np.fft.rfft(a)), n=len(a))
    m = int(MAX_SHIFT * len(a))
    cand = np.r_[np.arange(0, m + 1), np.arange(len(a) - m, len(a))]
    k = int(cand[np.argmax(cc[cand])])
    return k - len(a) if k > len(a) // 2 else k


def _aligned(f: np.ndarray, t: np.ndarray, s: np.ndarray, lap_s: float, k: int) -> tuple[np.ndarray, np.ndarray]:
    """Speed and time from the line, after moving the lap window by k grid samples. The part of the lap outside
    the window comes from the same window one lap over (consecutive laps of a run are alike)."""
    dlt = k / len(f)
    w = np.concatenate([f - 1, f, f + 1])
    tp = np.interp(f - dlt, w, np.concatenate([t - lap_s, t, t + lap_s]))
    sp = np.interp(f - dlt, w, np.concatenate([s, s, s]))
    tp = tp - tp[0]
    return sp, tp * lap_s / max(tp[-1], 1e-6)


def _average(c: str, laps: list[tuple[int, float, np.ndarray, np.ndarray]], ref: np.ndarray | None = None) -> dict | None:
    """laps: (lap number, lap time, seconds from lap start, speed). Each lap on the lap distance grid, lined up
    with the reference speed trace (ref, on the same grid) when there is one, then averaged."""
    f = np.linspace(0, 1, GRID)
    sp, tt, ln, nos, ks = [], [], [], [], []
    for no, lap_s, t, s in laps:
        if len(t) < 100:
            continue
        d = np.concatenate([[0.0], np.cumsum(np.diff(t) * (s[1:] + s[:-1]) / 2 / 3.6)])
        if d[-1] < 1000:
            continue
        t = (t - t[0]) * lap_s / max(t[-1] - t[0], 1e-6)      # the trace ends on the official lap time
        fr = d / d[-1]
        sg, tg = np.interp(f, fr, s), np.interp(f, fr, t)
        k = _shift(sg, ref) if ref is not None else 0
        if k:
            sg, tg = _aligned(f, tg, sg, lap_s, k)
        sp.append(sg)
        tt.append(tg)
        ln.append(d[-1])
        nos.append(no)
        ks.append(k)
    if ks:
        log.info("avgtel %s: lap windows moved by %s m", c, [round(k / GRID * float(np.mean(ln))) for k in ks])
    if len(sp) < MIN_LAPS:
        return None
    laps_s = [float(x[-1]) for x in tt]
    return {"code": c, "n": len(sp), "lap_numbers": nos, "laps": [round(x, 3) for x in laps_s],
            "mean_s": round(float(np.mean(laps_s)), 3), "median_s": round(float(np.median(laps_s)), 3),
            "len_m": round(float(np.mean(ln)), 1),
            "speed": [round(float(x), 1) for x in np.mean(sp, axis=0)],
            "time": [round(float(x), 4) for x in np.mean(tt, axis=0)]}


def ref_speed(p) -> np.ndarray | None:
    """Speed of the reference lap (last year's fastest race lap here, timed from the line) on the lap grid."""
    if not len(getattr(p, "dist", [])):
        return None
    return np.interp(np.linspace(0, 1, GRID), np.asarray(p.dist) / p.dist[-1], np.asarray(p.speed, float))


def corner_fracs(p) -> list[dict]:
    """Corner markers as fractions of the reference lap (last year's fastest race lap here, same layout)."""
    out = []
    if not getattr(p, "corners", None) or not len(p.x):
        return out
    for n, let, cx, cy in p.corners:
        i = int(np.argmin(np.hypot(p.x - cx, p.y - cy)))
        out.append({"n": f"T{n}{let}", "f": round(float(p.dist[i] / p.dist[-1]), 4)})
    return sorted(out, key=lambda c: c["f"])


def data_openf1(oc, year: int, ck: int, sess: str, n_drivers: int = 7, ref: np.ndarray | None = None) -> dict:
    """Same output as data_ff1, from OpenF1 laps, stints and car data (FastF1's archive now wants an F1 account)."""
    import pandas as pd
    from .reels_tel import TEAM_SHORT, _codes, _session, deleted_laps
    sk = _session(oc, year, ck, sess)
    if not sk:
        raise RuntimeError(f"no {sess}")
    dr = oc.frame("drivers", session_key=sk)
    team = {r["name_acronym"]: str(r.get("team_name") or "") for _, r in dr.iterrows()}
    codes, cols = _codes(oc, sk)
    laps = oc.frame("laps", session_key=sk)
    laps = laps[laps["lap_duration"].notna()].copy()
    gone = deleted_laps(oc.get("race_control", session_key=sk))
    if gone:
        laps = laps[[(int(n), round(float(t) * 1000)) not in gone for n, t in zip(laps["driver_number"], laps["lap_duration"])]]
    laps["code"] = laps["driver_number"].map(lambda n: codes.get(int(n)))
    st = oc.frame("stints", session_key=sk)
    best: dict[str, tuple] = {}
    for _, r in st.dropna(subset=["lap_start", "lap_end"]).iterrows():
        c = codes.get(int(r["driver_number"]))
        if not team.get(c):
            continue
        mine = laps[(laps["code"] == c) & (laps["lap_number"] > r["lap_start"]) & (laps["lap_number"] < r["lap_end"])]
        mine = mine[~mine["is_pit_out_lap"].fillna(False).astype(bool)]
        v = mine["lap_duration"].to_numpy(float)
        if len(v) < MIN_LAPS:
            continue
        k = mine[v <= np.percentile(v, 20) * TRAFFIC]
        if len(k) < MIN_LAPS:
            continue
        cur = best.get(c)
        if cur is None or len(k) > len(cur[1]) or (len(k) == len(cur[1]) and k["lap_duration"].mean() < cur[1]["lap_duration"].mean()):
            best[c] = (str(r.get("compound") or "").upper(), k)
    ranked = sorted(best.items(), key=lambda kv: float(kv[1][1]["lap_duration"].mean()))
    out = []
    for c, (cp, k) in ranked:
        if len(out) >= n_drivers:
            break
        k = k.sort_values("lap_number")
        t0 = pd.Timestamp(k.iloc[0]["date_start"])
        t1 = pd.Timestamp(k.iloc[-1]["date_start"]) + pd.Timedelta(seconds=float(k.iloc[-1]["lap_duration"]) + 1)
        car = oc.frame("car_data", [f"date>={(t0 - pd.Timedelta(seconds=1)).isoformat()}", f"date<={t1.isoformat()}"],
                       session_key=sk, driver_number=int(k.iloc[0]["driver_number"]))
        if not len(car):
            continue
        ct = pd.to_datetime(car["date"], format="ISO8601", utc=True)
        sp = car["speed"].to_numpy(float)
        L = []
        for _, lap in k.iterrows():
            a = pd.Timestamp(lap["date_start"])
            if a.tzinfo is None:
                a = a.tz_localize("UTC")
            dur = float(lap["lap_duration"])
            rel = (ct - a).dt.total_seconds().to_numpy()
            m = (rel >= 0) & (rel <= dur)
            L.append((int(lap["lap_number"]), dur, rel[m], sp[m]))
        avg = _average(c, L, ref)
        if avg:
            out.append(avg | {"team": TEAM_SHORT.get(team[c], team[c]), "color": cols.get(c), "compound": cp})
    out.sort(key=lambda r: r["mean_s"])
    return {"drivers": out, "corners": [], "session": sess, "source": "OpenF1"}


# ---------------------------------------------------------------- analysis (plain dicts)

def _corner_at(corners: list[dict], f: float, after: bool = False) -> str | None:
    if not corners:
        return None
    if after:
        nxt = [c for c in corners if c["f"] > f]
        return (nxt[0] if nxt else corners[0])["n"]
    return min(corners, key=lambda c: abs(c["f"] - f))["n"]


def points(D: dict, k_fast: int = 3, k_slow: int = 3) -> list[dict]:
    """Stops of the cursor: the ends of the fastest straights and the slowest corners of the reference (fastest
    average) lap, in lap order. Each stop has every driver's speed there (max or min within 2% of the lap)
    and time gap to the reference."""
    from scipy.signal import find_peaks
    R = D["drivers"]
    s0 = np.array(R[0]["speed"])
    n = len(s0)
    dist = max(3, int(0.03 * n))
    hi, ph = find_peaks(s0, prominence=40, distance=dist)
    lo, pl = find_peaks(-s0, prominence=40, distance=dist)
    hi = sorted(hi, key=lambda i: -s0[i])[:k_fast]
    lo = sorted(lo, key=lambda i: s0[i])[:k_slow]
    w = max(2, int(0.02 * n))
    T0 = np.array(R[0]["time"])
    out = []
    for i, kind in sorted([(int(i), "fast") for i in hi] + [(int(i), "slow") for i in lo]):
        f = i / (n - 1)
        a, b = max(0, i - w), min(n, i + w + 1)
        rows = []
        for r in R:
            s = np.array(r["speed"][a:b])
            v = float(s.max() if kind == "fast" else s.min())
            rows.append({"code": r["code"], "speed": v, "gap": float(r["time"][i] - T0[i])})
        rows.sort(key=lambda x: -x["speed"])
        name = (f"before {_corner_at(D.get('corners', []), f, after=True)}" if kind == "fast"
                else _corner_at(D.get("corners", []), f)) or f"{f * R[0]['len_m'] / 1000:.1f} km"
        out.append({"i": i, "f": f, "kind": kind, "name": name, "rows": rows})
    return out


def biggest_gain(D: dict, pts: list[dict]) -> dict | None:
    """Where the fastest average lap gains most on the second: the stretch between two stops (or start and
    finish) with the largest change in the gap."""
    R = D["drivers"]
    if len(R) < 2:
        return None
    g = np.array(R[1]["time"]) - np.array(R[0]["time"])
    edges = [0] + [p["i"] for p in pts] + [len(g) - 1]
    names = ["the line"] + [p["name"] for p in pts] + ["the line"]
    segs = [(float(g[edges[k + 1]] - g[edges[k]]), names[k], names[k + 1]) for k in range(len(edges) - 1)]
    d, a, b = max(segs, key=lambda s: s[0])
    return {"gain": d, "from": a, "to": b, "over": R[1]["code"], "ref": R[0]["code"]}


# ---------------------------------------------------------------- render

def _clock(s: float) -> str:
    return f"{int(s // 60)}:{s % 60:06.3f}"


def _lighten(c: str, a: float) -> str:
    from matplotlib.colors import to_hex, to_rgb
    r = np.array(to_rgb(c))
    return to_hex(r + (1 - r) * a)


def colors(R: list[dict]) -> list[str]:
    """Team colour; a second driver of the same team gets a lighter shade so the two traces read apart."""
    seen, out = set(), []
    for r in R:
        c = r.get("color") or P.TEXT
        out.append(_lighten(c, 0.5) if r["team"] in seen else c)
        seen.add(r["team"])
    return out


def reel(p, D: dict, out: Path, hook: list[str], sub: str, src: str,
         sweep_s: float = 11.0, stop_s: float = 1.1, end_s: float = 4.0) -> Path:
    from .reels_tel import _card, _foot, _hook
    P.set_event(p)
    R = D["drivers"]
    n = len(R)
    N = len(R[0]["speed"])
    L_m = R[0]["len_m"]
    x = np.linspace(0, L_m, N)
    S_ = [np.array(r["speed"], float) for r in R]
    G_ = [np.array(r["time"], float) - np.array(R[0]["time"], float) for r in R]
    C_ = colors(R)
    pts = points(D)

    c = _card(p)
    _hook(c, hook, sub, y0=0.818)
    # legend: driver codes in their trace colours
    xs = np.linspace(0.10, 0.90, n) if n > 1 else [0.5]
    for k, r in enumerate(R):
        c.text(xs[k], 0.702, r["code"], 17, color=C_[k], weight=700)

    axS = c.fig.add_axes([0.10, 0.497, 0.84, 0.178])
    axD = c.fig.add_axes([0.10, 0.356, 0.84, 0.112])
    for ax in (axS, axD):
        ax.set_facecolor("none")
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.set_xlim(0, L_m)
        ax.grid(axis="y", color="#232D3F", lw=0.8)
        ax.tick_params(axis="y", colors=P.MUTED, labelsize=10, length=0)
        for cn in D.get("corners", []):
            ax.axvline(cn["f"] * L_m, color="#232D3F", lw=0.8, zorder=0)
    lo_s = min(s.min() for s in S_)
    hi_s = max(s.max() for s in S_)
    axS.set_ylim(lo_s - 15, hi_s + 15)
    axS.set_xticks([])
    axS.text(0.0, 1.02, "AVERAGE SPEED, KM/H", transform=axS.transAxes, fontsize=11, color=P.MUTED,
             family=P.FONT, weight=600, ha="left", va="bottom")
    gmin = min(float(g.min()) for g in G_)
    gmax = max(float(g.max()) for g in G_)
    pad = 0.08 * max(0.2, gmax - gmin)
    axD.set_ylim(gmin - pad, gmax + pad)
    axD.axhline(0, color=C_[0], lw=1.0, alpha=0.6)
    axD.text(0.0, 1.03, f"TIME GAP TO {R[0]['code']} OVER THE LAP, S", transform=axD.transAxes, fontsize=11,
             color=P.MUTED, family=P.FONT, weight=600, ha="left", va="bottom")
    cs = D.get("corners", [])
    shown, last = [], -1.0
    for cn in cs:                                       # no label closer than 3% of the lap to the one before
        if cn["f"] - last >= 0.03:
            shown.append(cn)
            last = cn["f"]
    axD.set_xticks([cn["f"] * L_m for cn in shown])
    axD.set_xticklabels([cn["n"] for cn in shown], fontsize=9, color=P.MUTED, family=P.FONT)
    axD.tick_params(axis="x", length=0, pad=4)

    lS = [axS.plot([], [], color=C_[i], lw=2.6 if i == 0 else 1.8, zorder=20 - i, solid_capstyle="round")[0]
          for i in range(n)]
    lD = [axD.plot([], [], color=C_[i], lw=2.0, zorder=20 - i, ls=(0, (4, 2)) if i else "-")[0] for i in range(n)]
    curS = axS.axvline(0, color=P.TEXT, lw=0.9, alpha=0.55, zorder=30)
    curD = axD.axvline(0, color=P.TEXT, lw=0.9, alpha=0.55, zorder=30)
    tags = []
    for q in pts:
        y = float(S_[0][q["i"]])
        tags.append((axS.plot([x[q["i"]]], [y], "o", ms=6, color=P.GOLD, zorder=40, visible=False)[0],
                     axS.text(x[q["i"]], y + (10 if q["kind"] == "fast" else -12), q["name"].upper(), fontsize=9,
                              color=P.GOLD, family=P.FONT, weight=700, ha="center",
                              va="bottom" if q["kind"] == "fast" else "top", visible=False, zorder=40)))

    # board: one title line, one row per driver
    title = c.text(0.5, 0.322, "", 16, color=P.CYAN, weight=600, track=True)
    y0, dy = 0.298, 0.0155
    cols_x = (0.12, 0.40, 0.66, 0.90)
    rows = [[c.text(cols_x[0], y0 - k * dy, "", 16, weight=700, ha="left"),
             c.text(cols_x[1], y0 - k * dy, "", 15, color=P.MUTED, weight=400, ha="left"),
             c.text(cols_x[2], y0 - k * dy, "", 16, weight=400, ha="right"),
             c.text(cols_x[3], y0 - k * dy, "", 16, weight=400, ha="right")] for k in range(n)]
    _foot(c, src)
    cidx = {r["code"]: k for k, r in enumerate(R)}

    def board_point(q):
        kind = "TOP SPEED" if q["kind"] == "fast" else "SLOWEST POINT"
        title.set_text(P.tracked(f"{q['name']}  ·  {kind}".upper()))
        title.set_color(P.CYAN)
        for k, rr in enumerate(q["rows"]):
            i = cidx[rr["code"]]
            a, b, s, g = rows[k]
            a.set_text(rr["code"]), a.set_color(C_[i])
            b.set_text("")
            s.set_text(f"{rr['speed']:.0f} km/h"), s.set_color(P.TEXT)
            g.set_text("ref" if i == 0 else f"{rr['gap']:+.3f} s")
            g.set_color(P.GOLD if i == 0 else P.TEXT)

    def board_final():
        r2 = R[1] if n > 1 else None
        gap2 = (r2["mean_s"] - R[0]["mean_s"]) if r2 else 0.0
        title.set_text(P.tracked(f"Best race pace: {R[0]['code']}, {gap2:.2f} s a lap clear".upper()) if r2 and gap2 >= 0.1
                       else P.tracked(f"Race pace: {R[0]['code']} and {r2['code']} within {gap2:.2f} s a lap".upper()) if r2
                       else "")
        title.set_color(P.GOLD)
        for k, r in enumerate(R):
            a, b, s, g = rows[k]
            a.set_text(r["code"]), a.set_color(C_[k])
            b.set_text(f"{TYRE.get(r['compound'], ('?',))[0]}  {r['n']} laps")
            s.set_text(_clock(r["mean_s"])), s.set_color(P.TEXT)
            g.set_text("avg lap" if k == 0 else f"+{r['mean_s'] - R[0]['mean_s']:.3f} s")
            g.set_color(P.GOLD if k == 0 else P.TEXT)

    title.set_text(P.tracked("AVERAGE LAP OF EACH LONG RUN"))
    r_ = Reel(out)
    r_.add(c.fig, int(0.9 * FPS))
    frames = int(sweep_s * FPS)
    nxt = 0
    for k in range(frames):
        j = min(N, max(2, int(round((k + 1) / frames * (N - 1))) + 1))
        for i in range(n):
            lS[i].set_data(x[:j], S_[i][:j])
            lD[i].set_data(x[:j], G_[i][:j])
        curS.set_xdata([x[j - 1]] * 2), curD.set_xdata([x[j - 1]] * 2)
        hold = 1
        while nxt < len(pts) and pts[nxt]["i"] <= j - 1:
            tags[nxt][0].set_visible(True), tags[nxt][1].set_visible(True)
            board_point(pts[nxt])
            hold = int(stop_s * FPS)
            nxt += 1
        r_.add(c.fig, hold)
    curS.set_visible(False), curD.set_visible(False)
    board_final()
    r_.add(c.fig, int(end_s * FPS))
    import matplotlib.pyplot as plt
    plt.close(c.fig)
    return r_.close()
