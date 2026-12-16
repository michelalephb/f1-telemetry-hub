"""Telemetry Reels (brief: claude/f1th_reels_build_prompt_20261117_v01.md). Original artwork from official timing
and OpenF1 telemetry only, in the house card style (flag header, logo footer, site, big numbers with units).

Kinds:
  pedal       inside one lap: moving dot on the map, throttle and brake bars, gear, speed, clock ending on the
              official lap time (shown at N x speed)
  braker      who brakes latest into the fastest braking zone; error bar = half the sample spacing; rows with
              samples more than 20 m apart are grey (low confidence); verdict computed from the numbers
  guess       anonymous speed trace of a notable lap, reveal at about 70 %
  teammates   season qualifying head to head per team, final classification only, running tally
  pointsrace  championship points race between the drivers fighting for P2, round by round
  ghost       two laps on one map, clock replay, the official times decide the verdict
  longruns    FP2 long run pace race (live template)

Data is gathered in GitHub Actions (OpenF1, Jolpica); renderers take plain dicts, so the same code renders
locally from a JSON dump for review.
"""
from __future__ import annotations

import json
import logging
import math
import re
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import preview as P
from .render import FPS, H_REEL, Reel, lap_time

log = logging.getLogger(__name__)

LOW_CONF_M = 20.0
SRC_TEL = "Telemetry: OpenF1. Times: official timing"
NOTICE = "Unofficial project, not associated with Formula 1 companies"
NICK = {"LAS VEGAS": "at the end of the Strip"}
COMP_COLOR = {"SOFT": "#FF3333", "MEDIUM": "#FFF200", "HARD": "#F2F4F7", "INTERMEDIATE": "#39B54A", "WET": "#00AEEF"}


# ---------------------------------------------------------------- data (Actions)

def _lap_tel(oc, sk: int, lap: pd.Series, rot: float) -> dict:
    t0 = pd.Timestamp(lap["date_start"])
    t1 = t0 + pd.Timedelta(seconds=float(lap["lap_duration"]))
    win = [f"date>={(t0 - pd.Timedelta(seconds=1)).isoformat()}", f"date<={(t1 + pd.Timedelta(seconds=1)).isoformat()}"]
    drv = int(lap["driver_number"])
    car = oc.frame("car_data", win, session_key=sk, driver_number=drv)
    loc = oc.frame("location", win, session_key=sk, driver_number=drv)
    ct = (pd.to_datetime(car["date"], format="ISO8601", utc=True) - t0).dt.total_seconds().to_numpy()
    lt = (pd.to_datetime(loc["date"], format="ISO8601", utc=True) - t0).dt.total_seconds().to_numpy()
    keep = (ct >= 0) & (ct <= float(lap["lap_duration"]))
    car, ct = car[keep], ct[keep]
    sp = car["speed"].to_numpy(float)
    dist = np.concatenate([[0.0], np.cumsum(np.diff(ct) * (sp[1:] + sp[:-1]) / 2 / 3.6)])
    x, y = np.interp(ct, lt, loc["x"].to_numpy(float)), np.interp(ct, lt, loc["y"].to_numpy(float))
    a = math.radians(rot)
    xr, yr = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    r = lambda v: [round(float(q), 2) for q in v]
    return {"t": r(ct), "dist": r(dist), "speed": r(sp), "throttle": r(car["throttle"]), "brake": r(car["brake"]),
            "gear": r(car["n_gear"]), "x": r(xr), "y": r(yr), "lap_s": float(lap["lap_duration"]), "lap": int(lap["lap_number"])}


def _session(oc, year: int, ck: int, name: str):
    s = oc.frame("sessions", year=year, circuit_key=ck, session_name=name)
    return int(s.iloc[0]["session_key"]) if len(s) else None


# Starting tyres where OpenF1's live stint record left the first stint as UNKNOWN (documented corrections).
# Yas Marina 2026: OpenF1 shows the first stint of most cars as UNKNOWN, laps 1 to 20, overlapping the next stint.
# Sources: formula1.com race report ("almost the whole field" on softs; Colapinto, Albon, Bottas and Perez on
# mediums), FDataAnalysis race pace chart (strategy column), GrandPrix.com race notes, all 6 Dec 2026.
FIRST_STINT = {(2026, "yas"): {"default": "SOFT", "MEDIUM": ("COL", "ALB", "BOT", "PER")}}


def tidy_stints(rows: list[dict], first: dict | None = None, codes: dict | None = None) -> list[dict]:
    """OpenF1 stints, sorted by driver and stint, with a stint that runs past the start of the next one cut back to
    the lap before it, and an UNKNOWN first stint filled from a documented FIRST_STINT entry."""
    out = sorted((dict(r) for r in rows), key=lambda r: (r["driver_number"], r.get("stint_number") or 0, r.get("lap_start") or 0))
    for a, b in zip(out, out[1:]):
        if (a["driver_number"] == b["driver_number"] and a.get("lap_end") is not None and b.get("lap_start") is not None
                and a["lap_end"] >= b["lap_start"]):
            a["lap_end"] = max(int(b["lap_start"]) - 1, int(a.get("lap_start") or 1))
    if first and codes:
        firsts = {}
        for r in out:
            firsts.setdefault(r["driver_number"], r)
        for r in firsts.values():
            if str(r.get("compound") or "UNKNOWN").upper() == "UNKNOWN":
                c_ = codes.get(int(r["driver_number"]))
                r["compound"] = next((k for k, v in first.items() if k != "default" and c_ in v), first["default"])
    return out


def race_stints(oc, sk, year: int, ck: int) -> list[dict]:
    rows = oc.get("stints", session_key=sk)
    first = None
    if any(str(r.get("compound") or "UNKNOWN").upper() == "UNKNOWN" for r in rows):
        try:
            se = oc.frame("sessions", year=year, circuit_key=ck, session_name="Race")
            where = " ".join(str(se.iloc[0].get(k, "")) for k in ("circuit_short_name", "location")).lower() if len(se) else ""
            first = next((v for (y_, key), v in FIRST_STINT.items() if y_ == year and key in where), None)
        except Exception as e:
            log.warning("stints: no session details for the first stint fix: %s", e)
    return tidy_stints(rows, first, _codes(oc, sk)[0] if first else None)


def _codes(oc, sk):
    d = oc.frame("drivers", session_key=sk)
    return ({int(r["driver_number"]): r["name_acronym"] for _, r in d.iterrows()},
            {r["name_acronym"]: "#" + str(r.get("team_colour") or "888888").lstrip("#") for _, r in d.iterrows()})


def _compound(oc, sk, drv: int, lap_no: int) -> str | None:
    st = oc.frame("stints", session_key=sk, driver_number=drv)
    for _, s in st.iterrows():
        if pd.notna(s["lap_start"]) and pd.notna(s["lap_end"]) and s["lap_start"] <= lap_no <= s["lap_end"]:
            return str(s["compound"]).upper()
    return None


def lap_of(oc, year: int, ck: int, session_name: str, rot: float, code: str | None = None, official_ms: float | None = None) -> dict:
    """Fastest lap of a session (or of one driver), with telemetry, compound and team colour."""
    sk = _session(oc, year, ck, session_name)
    laps = oc.frame("laps", session_key=sk)
    codes, cols = _codes(oc, sk)
    laps = laps[laps["lap_duration"].notna()].copy()
    laps["code"] = laps["driver_number"].map(lambda n: codes.get(int(n)))
    if code:
        laps = laps[laps["code"] == code]
    if official_ms:                                            # match the official time (within 5 ms)
        m = laps[(laps["lap_duration"] * 1000 - official_ms).abs() < 5]
        if len(m):
            laps = m
    lap = laps.sort_values("lap_duration").iloc[0]
    tel = _lap_tel(oc, sk, lap, rot)
    sec = [lap.get(f"duration_sector_{k}") for k in (1, 2, 3)]
    if all(v is not None and pd.notna(v) for v in sec):
        tel["sectors"] = [float(v) for v in sec]                # official sector splits from timing
    tel |= {"code": lap["code"], "color": cols.get(lap["code"]), "year": year, "session": session_name,
            "compound": _compound(oc, sk, int(lap["driver_number"]), int(lap["lap_number"]))}
    return tel


def _neutral_laps(rc: list[dict]) -> set[int]:
    """Laps under safety car, virtual safety car or red flag, plus the restart lap (race control messages)."""
    neutral, on, last = set(), None, None
    for r in sorted(rc, key=lambda r: r["date"]):
        msg, ln = (r.get("message") or "").upper(), r.get("lap_number")
        if ln is None:                          # some VSC messages carry no lap (Lusail 2026): use the last lap seen
            ln = last
        if ln is None:
            continue
        last = ln
        if "SAFETY CAR DEPLOYED" in msg or "RED FLAG" in msg:
            on = int(ln)
        elif on is not None and ("IN THIS LAP" in msg or "ENDING" in msg or "GREEN" in msg or "RESUME" in msg):
            neutral.update(range(on, int(ln) + 2))
            on = None
    return neutral


def race_incidents(rc: list[dict], codes: list[str]) -> list[dict]:
    """Incidents race control logged against the given drivers (e.g. HAM and LEC contact, lap 38, Michel 21 Nov).
    Only what race control wrote is used, so nothing is drawn from a TV report alone. One entry per lap."""
    import re
    seen, out = set(), []
    for r in sorted(rc, key=lambda r: r["date"]):
        msg, ln = (r.get("message") or "").upper(), r.get("lap_number")
        if ln is None or "INCIDENT" not in msg or "NO FURTHER" in msg or int(ln) in seen:
            continue
        who = [c for c in re.findall(r"\(([A-Z]{3})\)", msg) if c in codes]
        if who:
            seen.add(int(ln))
            out.append({"lap": int(ln), "who": sorted(set(who), key=who.index),
                        "what": "contact" if "COLLISION" in msg or "CONTACT" in msg else "incident"})
    return out


def _clean_race_laps(oc, sk: int, codes: dict, rc: list[dict]) -> pd.DataFrame:
    """Race laps that show pace: no lap 1, no pit in or out laps, no safety car, VSC or red flag laps, no laps over
    107% of the driver's median (traffic, incidents). Adds the driver code."""
    laps = oc.frame("laps", session_key=sk)
    neutral = _neutral_laps(rc)
    pit_in = {(int(r["driver_number"]), int(r["lap_number"])) for r in oc.get("pit", session_key=sk)}
    laps = laps[laps["lap_duration"].notna() & (laps["lap_number"] > 1)].copy()
    laps["code"] = laps["driver_number"].map(lambda n: codes.get(int(n)))
    laps = laps[~laps["is_pit_out_lap"].fillna(False).astype(bool) & ~laps["lap_number"].isin(neutral)]
    laps = laps[[(int(n), int(l)) not in pit_in for n, l in zip(laps["driver_number"], laps["lap_number"])]]
    med = laps.groupby("code")["lap_duration"].transform("median")
    return laps[laps["lap_duration"] <= med * 1.07]


def race_pace_data(oc, year: int, ck: int, teams: list[str]) -> dict:
    """Clean race laps per team (Michel, 21 Nov): no lap 1, no pit in or out laps, no safety car, VSC or red flag
    laps, no laps over 107% of the driver's median (traffic, incidents). Per team: lap times by lap, median clean
    lap, tyre wear (average slope of lap time within each stint, s per lap) and median speed trap."""
    from .gp_facts import DRIVERS
    sk = _session(oc, year, ck, "Race")
    codes, cols = _codes(oc, sk)
    stints = race_stints(oc, sk, year, ck)
    rc = oc.get("race_control", session_key=sk)
    laps = _clean_race_laps(oc, sk, codes, rc)
    out, n_laps = {}, int(oc.frame("laps", session_key=sk)["lap_number"].max())
    for team in teams:
        members = [c for c, v in DRIVERS.items() if v[1] == team]
        g = laps[laps["code"].isin(members)]
        if g.empty:
            continue
        slopes = []
        for s in stints:
            c = codes.get(int(s["driver_number"]))
            if c not in members:
                continue
            h = g[(g["code"] == c) & (g["lap_number"] >= s["lap_start"]) & (g["lap_number"] <= s["lap_end"])]
            if len(h) >= 6:
                slopes.append(float(np.polyfit(h["lap_number"], h["lap_duration"], 1)[0]))
        by_lap = g.groupby("lap_number")["lap_duration"].median()
        out[team] = {"color": "#" + DRIVERS[members[0]][2].lstrip("#"), "laps": by_lap.index.astype(int).tolist(),
                     "times": by_lap.values.astype(float).tolist(), "median": float(g["lap_duration"].median()),
                     "wear": float(np.median(slopes)) if slopes else float("nan"),
                     "trap": float(g["st_speed"].median()) if "st_speed" in g and g["st_speed"].notna().any() else float("nan"),
                     "drivers": members, "n": int(len(g))}
    return {"teams": out, "laps": n_laps, "events": race_incidents(rc, [d for v in out.values() for d in v["drivers"]])}


def pace_duel_shared(a: dict, b: dict) -> dict:
    """Head to head on the laps both drivers ran clean, so both medians carry the same fuel loads: each driver's
    median lap on those laps and how many of them each was quicker on."""
    ta, tb = dict(zip(a["laps"], a["times"])), dict(zip(b["laps"], b["times"]))
    both = sorted(set(ta) & set(tb))
    if not both:
        return {"n": 0, "laps": [], "med_a": float("nan"), "med_b": float("nan"), "wins_a": 0, "wins_b": 0}
    xa, xb = np.array([ta[l] for l in both]), np.array([tb[l] for l in both])
    return {"n": len(both), "laps": both, "med_a": float(np.median(xa)), "med_b": float(np.median(xb)),
            "wins_a": int((xa < xb).sum()), "wins_b": int((xb < xa).sum())}


def race_pace_duel_data(oc, year: int, ck: int, a: str, b: str) -> dict:
    """Two drivers' race pace (Michel, 29 Nov: Russell against Antonelli). Per driver: clean lap times by lap (same
    filter as race_pace_data), tyre stints and the laps on which the car entered the pits. 'gap': seconds between the
    two cars at the end of each lap (official line crossings), positive while `a` is ahead. 'shared': pace_duel_shared."""
    sk = _session(oc, year, ck, "Race")
    codes, cols = _codes(oc, sk)
    rc = oc.get("race_control", session_key=sk)
    clean = _clean_race_laps(oc, sk, codes, rc)
    laps = oc.frame("laps", session_key=sk)
    n = race_laps(laps)
    laps = laps[laps["date_start"].notna() & (laps["lap_number"] <= n)].copy()
    laps["code"] = laps["driver_number"].map(lambda q: codes.get(int(q)))
    laps["start"] = pd.to_datetime(laps["date_start"], format="ISO8601", utc=True)
    laps = laps.sort_values(["driver_number", "lap_number"])
    nxt = laps.groupby("driver_number")["start"].shift(-1)                 # end of lap L = start of lap L+1 (see race_rows)
    nxt = nxt.where(laps.groupby("driver_number")["lap_number"].shift(-1) == laps["lap_number"] + 1)
    laps["end"] = nxt.fillna(laps["start"] + pd.to_timedelta(laps["lap_duration"], unit="s"))
    ends = laps[laps["end"].notna() & laps["code"].isin([a, b])].pivot_table(index="lap_number", columns="code", values="end", aggfunc="first")
    if a not in ends or b not in ends:
        raise ValueError(f"no race laps for {a} or {b}")
    g = (ends[b] - ends[a]).dt.total_seconds().dropna()
    stints = {a: [], b: []}
    for s in sorted(race_stints(oc, sk, year, ck), key=lambda s: (s["driver_number"], s["stint_number"])):
        c_ = codes.get(int(s["driver_number"]))
        if c_ in stints and s.get("lap_start") is not None:
            stints[c_].append([str(s.get("compound") or "UNKNOWN").upper(), int(s["lap_start"]),
                               min(n, int(s["lap_end"] if s.get("lap_end") is not None else n))])
    pits = {a: set(), b: set()}
    for r in oc.get("pit", session_key=sk):
        c_ = codes.get(int(r["driver_number"]))
        if c_ in pits and r.get("lap_number") is not None:
            pits[c_].add(int(r["lap_number"]))
    out = {}
    for key, c_ in (("a", a), ("b", b)):
        h = clean[(clean["code"] == c_) & (clean["lap_number"] <= n)].sort_values("lap_number")
        sec = [[(round(float(r_[f"duration_sector_{k}"]), 3) if f"duration_sector_{k}" in h and pd.notna(r_[f"duration_sector_{k}"]) else None)
                for k in (1, 2, 3)] for _, r_ in h.iterrows()]
        out[key] = {"code": c_, "color": cols.get(c_), "laps": h["lap_number"].astype(int).tolist(),
                    "times": [round(float(v), 3) for v in h["lap_duration"]], "stints": stints[c_], "pits": sorted(pits[c_]),
                    "sec": sec}
    return out | {"laps": n, "gap": {"laps": [int(l) for l in g.index], "s": [round(float(v), 3) for v in g.values]},
                  "shared": pace_duel_shared(out["a"], out["b"])}


def pace_chapters(D: dict) -> list[dict]:
    """The duel split by stint (Michel, 29 Nov: did the gap change after Russell's stop?). Chapter k holds the laps on
    which both cars ran clean and both were on their k-th set of tyres. Per chapter: laps, compounds, median lap of
    each, median gap per lap (b minus a, > 0 when a is quicker), laps each was quicker on, median sector gaps."""
    A, B = D["a"], D["b"]

    def stint_of(d, lap):
        for k, (_, l0, l1) in enumerate(d["stints"]):
            if l0 <= lap <= l1:
                return k
        return None
    ia = {l: i for i, l in enumerate(A["laps"])}
    ib = {l: i for i, l in enumerate(B["laps"])}
    out = []
    for k in range(min(len(A["stints"]), len(B["stints"]))):
        ls = [l for l in A["laps"] if l in ib and stint_of(A, l) == k and stint_of(B, l) == k]
        if len(ls) < 4:
            continue
        ta = np.array([A["times"][ia[l]] for l in ls])
        tb = np.array([B["times"][ib[l]] for l in ls])
        d = tb - ta
        secs = []
        for j in range(3):
            v = [B["sec"][ib[l]][j] - A["sec"][ia[l]][j] for l in ls
                 if A.get("sec") and B.get("sec") and A["sec"][ia[l]][j] is not None and B["sec"][ib[l]][j] is not None]
            secs.append(round(float(np.median(v)), 3) if v else None)
        out.append({"stint": k + 1, "laps": ls, "first": ls[0], "last": ls[-1], "comp_a": A["stints"][k][0], "comp_b": B["stints"][k][0],
                    "med_a": float(np.median(ta)), "med_b": float(np.median(tb)), "gap": float(np.median(d)),
                    "a_quicker": int((d > 0).sum()), "b_quicker": int((d < 0).sum()), "sec": secs})
    return out


def pace_duel_gap(D: dict) -> tuple[list[int], list[float]]:
    """Gap readings that compare like with like: the end of a lap on which either car entered the pits is left out
    (one stop half done: Lusail 2026 lap 35 read ANT +30.3 s between RUS +0.6 s and ANT +8.7 s)."""
    skip = set(D["a"].get("pits", [])) | set(D["b"].get("pits", []))
    keep = [(l, g) for l, g in zip(D["gap"]["laps"], D["gap"]["s"]) if l not in skip]
    return [l for l, _ in keep], [g for _, g in keep]


def pace_duel_flips(D: dict) -> list[dict]:
    """Where the order between the two cars changed: {"lap0", "lap", "was", "by0", "now", "by", "pits"}. 'pits' is
    true when pit laps lie between the two readings (the order changed during the stops, not on track)."""
    a, b = D["a"]["code"], D["b"]["code"]
    laps, gs = pace_duel_gap(D)
    out = []
    for (l0, g0), (l1, g1) in zip(zip(laps, gs), zip(laps[1:], gs[1:])):
        if g0 * g1 < 0:
            out.append({"lap0": l0, "lap": l1, "was": a if g0 > 0 else b, "by0": abs(g0), "now": a if g1 > 0 else b,
                        "by": abs(g1), "pits": l1 - l0 > 1})
    return out


def official_race_gap(p, a: str, b: str) -> dict | None:
    """Official gap between two classified finishers on the lead lap: {"ahead": code, "gap": s, "won": the one
    ahead won the race}. From the checked
    session report (SESSION_NEWS), else Jolpica. None when either driver was lapped, retired or is not listed."""
    from .gp_facts import SESSION_NEWS
    rows = []
    for it in SESSION_NEWS.get(p.title, {}).get(p.season, {}).get("R", []):
        st = it.get("standings") or []
        if st and "laps" in str(st[0][1]):
            rows = [(r[0], 0.0 if i == 0 else (float(r[1].lstrip("+")) if re.fullmatch(r"\+\d+(\.\d+)?", str(r[1])) else None))
                    for i, r in enumerate(st)]
            break
    if not {a, b} <= {c for c, _ in rows}:
        try:
            from .. import jolpica
            res = jolpica._get(f"{p.season}/{p.round}/results.json?limit=100")["RaceTable"]["Races"][0]["Results"]
            rows = [(x["Driver"].get("code"), 0.0 if i == 0 else (float(x["Time"]["time"].lstrip("+").rstrip("s"))
                                                                  if re.fullmatch(r"\+\d+(\.\d+)?s?", x.get("Time", {}).get("time", "")) else None))
                    for i, x in enumerate(res)]
        except Exception as e:
            log.info("official race gap: no Jolpica result (%s)", type(e).__name__)
            return None
    t = dict(rows)
    if t.get(a) is None or t.get(b) is None:
        return None
    return {"ahead": a if t[a] < t[b] else b, "gap": round(abs(t[a] - t[b]), 3), "won": min(t[a], t[b]) == 0.0}


def pace_story(p, D: dict, CH: list[dict], out: Path, hook: list[str], sub: str, stop_note: dict | None = None,
               verdict: list[str] | None = None, per_lap: float = 0.26,
               src: str = "Official timing. Clean laps both drivers ran on the same tyre stint: no lap 1, pit or safety car laps") -> Path:
    """Head to head race pace told by stint (Michel, 29 Nov: Antonelli vs Russell, and did the gap change once the team
    tried to clear Russell's floor?). Top: every clean lap of both cars as dots, drawn lap by lap, 5 lap median lines,
    a hairline at each stop (stop_note labels one of them). Bottom: one row per stint that lands when that stint ends:
    'LEVEL' under 0.10 s, else who was quicker and by how much a lap, as a bar; the last row adds the sector split.
    Ends on the verdict lines. Teammates share a colour: the second turns champagne."""
    P.set_event(p)
    A, B, n = D["a"], D["b"], D["laps"]
    ca = A.get("color") or P.TEXT
    cb = B.get("color") or P.GOLD
    if cb.lower() == ca.lower():
        cb = P.GOLD if ca.lower() != P.GOLD.lower() else P.TEXT
    c = _card(p)
    _hook(c, hook, sub, y0=0.83)
    c.text(0.10, 0.718, A["code"], 18, color=ca, weight=600, ha="left", track=True)
    c.text(0.20, 0.718, B["code"], 18, color=cb, weight=600, ha="left", track=True)
    c.text(0.92, 0.718, "LAP TIME, CLEAN LAPS", 12, color=P.MUTED, weight=600, ha="right", track=True)
    ax = c.fig.add_axes([0.10, 0.47, 0.82, 0.235])
    allt = np.concatenate([np.array(A["times"], float), np.array(B["times"], float)])
    lo, hi = np.percentile(allt, 1) - 0.25, np.percentile(allt, 99) + 0.25
    ax.set_xlim(0.5, n + 0.5), ax.set_ylim(hi, lo)
    ax.axis("off")
    for gl in np.arange(np.ceil(lo * 2) / 2, hi, 0.5):
        ax.axhline(gl, color="#1A2130", lw=1, zorder=0)
        ax.text(0.0, gl, f"{int(gl // 60)}:{gl % 60:04.1f}", fontsize=11, color=P.MUTED, family=P.FONT, va="center", ha="right")
    ax.text(n, hi, f"LAP {n}", fontsize=11, color=P.MUTED, family=P.FONT, va="top", ha="right")
    stops = sorted(set(A.get("pits", [])) | set(B.get("pits", [])))
    for l in stops:
        ax.axvline(l + 0.5, color="#2A3446", lw=1.2, zorder=1)
    if stop_note:
        ax.axvline(stop_note["lap"] + 0.5, color=cb, lw=1.6, ls=(0, (4, 3)), alpha=0.9, zorder=1)
        ax.text(stop_note["lap"] + 0.9, hi - 0.04 * (hi - lo), stop_note["text"], fontsize=12, color=cb, family=P.FONT,
                weight=600, va="bottom", ha="left", zorder=6)
    sa = ax.scatter([], [], s=26, c=ca, edgecolors="none", zorder=4, alpha=0.75)
    sb = ax.scatter([], [], s=26, c=cb, edgecolors="none", zorder=3, alpha=0.75)

    def smooth(d, l0, l1, bw=1.6):
        """Gaussian kernel smooth of one stint's clean laps on a 0.05 lap grid: the line flows, no steps."""
        ls = np.array([l for l in d["laps"] if l0 <= l <= l1], float)
        ts = np.array([t for l, t in zip(d["laps"], d["times"]) if l0 <= l <= l1], float)
        if len(ls) < 3:
            return None
        x = np.arange(ls[0], ls[-1] + 1e-9, 0.05)
        w = np.exp(-0.5 * ((x[:, None] - ls[None, :]) / bw) ** 2)
        return x, (w * ts).sum(1) / w.sum(1)
    # one curve per driver per chapter (stints both shared), so the line breaks at the stops instead of ramping
    curves = []                                                  # (chapter index, xa, ya, xb, yb, line a, line b)
    for k, h in enumerate(CH):
        ga, gb = smooth(A, h["first"], h["last"]), smooth(B, h["first"], h["last"])
        if ga is None or gb is None:
            continue
        la_, = ax.plot([], [], color=ca, lw=3, zorder=5, solid_capstyle="round")
        lb_, = ax.plot([], [], color=cb, lw=3, zorder=5, solid_capstyle="round")
        curves.append((k, ga[0], ga[1], gb[0], gb[1], la_, lb_))
    fills = {}
    gap_lbl = {}
    last_k = len(CH) - 1
    # stint rows
    y_rows = [0.405, 0.335, 0.265]
    c.text(0.08, 0.442, "PACE GAP PER LAP, BY STINT", 13, color=P.MUTED, weight=600, ha="left", track=True)
    gmax = max(0.3, max(abs(h["gap"]) for h in CH))
    rows = []
    for k, h in enumerate(CH[:3]):
        y = y_rows[k]
        t1 = c.text(0.08, y + 0.012, f"STINT {h['stint']}", 16, color=P.TEXT, weight=600, ha="left", track=True)
        t2 = c.text(0.08, y - 0.012, f"LAPS {h['first']} TO {h['last']}, {h['comp_a'].lower()}s".upper(), 11, color=P.MUTED,
                    weight=600, ha="left", track=True)
        bar = plt.Rectangle((0.36, y - 0.010), 0.0, 0.020, transform=c.fig.transFigure, fc=ca if h["gap"] > 0 else cb)
        c.fig.add_artist(bar)
        val = c.text(0.92, y + 0.002, "", 20, color=P.TEXT, weight=300, ha="right")
        sec = c.text(0.36, y - 0.028, "", 13, color=P.TEXT, weight=600, ha="left", track=True)
        for t_ in (t1, t2):
            t_.set_visible(False)
        rows.append((h, t1, t2, bar, val, sec))
    vtxt = c.text(0.5, 0.207, "", 22, color=P.GOLD, weight=400)
    _foot(c, src)
    r_ = Reel(out)
    fpl = max(2, int(per_lap * FPS))                             # frames per lap: the lines grow every frame
    shown, bar_anim = set(), {}
    total = (n - 1) * fpl
    for f_ in range(total + 1):
        xf = 1 + f_ / fpl                                        # race position in laps, fractional
        for d, sc_ in ((A, sa), (B, sb)):
            pts = [(l, t) for l, t in zip(d["laps"], d["times"]) if l <= xf]
            sc_.set_offsets(np.array(pts) if pts else np.empty((0, 2)))
        for k, xa, ya, xb, yb, la_, lb_ in curves:
            ma, mb = xa <= xf, xb <= xf
            la_.set_data(xa[ma], ya[ma]), lb_.set_data(xb[mb], yb[mb])
            # shaded gap between the two lines, brighter in the last chapter (after the labelled stop)
            x0, x1 = max(xa[0], xb[0]), min(xa[-1], xb[-1], xf)
            if x1 > x0:
                xx = np.linspace(x0, x1, max(2, int((x1 - x0) * 20)))
                y_a, y_b = np.interp(xx, xa, ya), np.interp(xx, xb, yb)
                if k in fills:
                    fills[k].remove()
                hot = (k == last_k and stop_note is not None)
                fills[k] = ax.fill_between(xx, y_a, y_b, color=ca if np.median(y_b - y_a) > 0 else cb,
                                           alpha=0.30 if hot else 0.12, lw=0, zorder=2)
        for k, (h, t1, t2, bar, val, sec) in enumerate(rows):
            if k not in shown and xf >= h["last"]:
                shown.add(k)
                t1.set_visible(True), t2.set_visible(True)
                bar_anim[k] = 0
                if abs(h["gap"]) < 0.10:
                    val.set_text("LEVEL"), val.set_color(P.TEXT)
                    bar.set_facecolor(P.MUTED)
                else:
                    who = A["code"] if h["gap"] > 0 else B["code"]
                    val.set_text(f"{who} {abs(h['gap']):.2f} s"), val.set_color(ca if h["gap"] > 0 else cb)
                if k == len(rows) - 1 and all(v is not None for v in h["sec"]) and abs(h["gap"]) >= 0.10:
                    sgn = 1 if h["gap"] > 0 else -1
                    if all(sgn * v > 0 for v in h["sec"]):
                        sec.set_text("EVERY SECTOR:  " + "   ".join(f"S{j + 1} {abs(v):.2f}" for j, v in enumerate(h["sec"])))
                # gap label on the chart, between the two lines, mid chapter
                cv = [c_ for c_ in curves if c_[0] == k]
                if cv and abs(h["gap"]) >= 0.10:
                    _, xa, ya, xb, yb, _, _ = cv[0]
                    xm = 0.5 * (max(xa[0], xb[0]) + min(xa[-1], xb[-1]))
                    ym = 0.5 * (np.interp(xm, xa, ya) + np.interp(xm, xb, yb))
                    hot = (k == last_k and stop_note is not None)
                    gap_lbl[k] = ax.text(xm, ym, f"{abs(h['gap']):.2f} s a lap", fontsize=15 if hot else 12,
                                         color=P.TEXT, family=P.FONT, weight=600 if hot else 400,
                                         ha="center", va="center", zorder=7)
        for k, fr_ in list(bar_anim.items()):                    # bars ease in over 0.5 s
            h, bar = rows[k][0], rows[k][3]
            u = min(1.0, (fr_ + 1) / (0.5 * FPS))
            e = u * u * (3 - 2 * u)
            bar.set_width(max(0.004, 0.30 * abs(h["gap"]) / gmax * e) if abs(h["gap"]) >= 0.10 else 0.004)
            bar_anim[k] = fr_ + 1
            if u >= 1:
                del bar_anim[k]
        r_.add(c.fig)
    for _ in range(int(0.8 * FPS)):                              # let the last bar finish easing in
        for k, fr_ in list(bar_anim.items()):
            h, bar = rows[k][0], rows[k][3]
            u = min(1.0, (fr_ + 1) / (0.5 * FPS))
            e = u * u * (3 - 2 * u)
            bar.set_width(max(0.004, 0.30 * abs(h["gap"]) / gmax * e) if abs(h["gap"]) >= 0.10 else 0.004)
            bar_anim[k] = fr_ + 1
            if u >= 1:
                del bar_anim[k]
        r_.add(c.fig)
    for line in (verdict or []):
        vtxt.set_text(line)
        r_.add(c.fig, int(2.6 * FPS))
    if not verdict:
        r_.add(c.fig, int(2.5 * FPS))
    plt.close(c.fig)
    return r_.close()


def race_pace_duel(p, D: dict, out: Path, hook: list[str], sub: str,
                   src: str = "Lap times, gaps, tyres: official timing. Clean laps: no lap 1, pit, safety car or traffic laps") -> Path:
    """Two drivers' race pace (Michel, 29 Nov). Two charts draw themselves lap by lap: clean lap times (one dot per
    lap, 5 lap rolling median as the line) over each driver's tyre strip, then the gap between the two cars on track
    with a counter that lands on the official gap at the flag (it holds the last real reading, never a value between
    two laps). Two rows close it: median pace on the laps both ran clean and how many of those laps each was quicker
    on. Teammates share a colour: the second turns champagne."""
    P.set_event(p)
    A, B, n, S_ = D["a"], D["b"], D["laps"], D["shared"]
    ca = (A.get("color") or P.TEXT)
    cb = (B.get("color") or P.GOLD)
    if cb.lower() == ca.lower():
        cb = P.GOLD if ca.lower() != P.GOLD.lower() else P.TEXT
    col = {A["code"]: ca, B["code"]: cb}
    c = _card(p)
    _hook(c, hook, sub, y0=0.83)
    # ---- lap times
    ax = c.fig.add_axes([0.10, 0.552, 0.72, 0.118])
    allt = np.concatenate([np.array(A["times"], float), np.array(B["times"], float)])
    lo, hi = np.percentile(allt, 2) - 0.3, np.percentile(allt, 98) + 0.3
    ax.set_xlim(1, n), ax.set_ylim(hi, lo)                         # faster laps higher up
    ax.axis("off")
    step = 1.0 if hi - lo <= 5 else 2.0
    for gl in np.arange(np.ceil(lo), hi, step):
        ax.axhline(gl, color="#1A2130", lw=1, zorder=0)
        ax.text(0.5, gl, f"{int(gl // 60)}:{gl % 60:04.1f}" if gl >= 60 else f"{gl:.1f}", fontsize=11, color=P.MUTED, family=P.FONT, va="center", ha="right")
    c.text(0.10, 0.682, "LAP TIME, CLEAN LAPS (FASTER = HIGHER)", 12, color=P.MUTED, weight=600, ha="left", track=True)
    sm = {}
    for d in (A, B):
        x, y = np.array(d["laps"]), np.array(d["times"], float)
        sm[d["code"]] = (x, y, np.array([np.median(y[max(0, i - 2):i + 3]) for i in range(len(y))]))
    dots = {k: ax.plot([], [], "o", ms=4.5, color=col[k], alpha=0.40, zorder=2)[0] for k in sm}
    lines = {k: ax.plot([], [], color=col[k], lw=4, solid_capstyle="round", zorder=3)[0] for k in sm}
    tags = {k: ax.text(0, 0, "", fontsize=15, color=col[k], family=P.FONT, weight=700, va="center") for k in sm}
    # ---- tyre strips, one per driver, on the same lap axis
    tx = c.fig.add_axes([0.10, 0.508, 0.72, 0.030])
    tx.set_xlim(1, n), tx.set_ylim(0, 1)
    tx.axis("off")
    strips = []
    for d, y0 in ((A, 0.58), (B, 0.06)):
        c.text(0.092, 0.508 + 0.030 * (y0 + 0.18), d["code"], 11, color=col[d["code"]], weight=700, ha="right")
        for comp, l0, l1 in d["stints"]:
            x0, x1 = max(1.0, l0 - 0.5), min(float(n), l1 + 0.5)
            r = plt.Rectangle((x0, y0), 0, 0.36, fc=COMP_COLOR.get(comp, "#5D6573"), ec="none", alpha=0.92)
            tx.add_patch(r)
            lab = tx.text((x0 + x1) / 2, y0 + 0.18, comp[:1], fontsize=9, color="#0B0E14", family=P.FONT, weight=700,
                          ha="center", va="center", alpha=0)
            strips.append((r, x0, x1, lab))
    # ---- gap on track
    gl_, gs = (np.array(v, float) for v in pace_duel_gap(D))
    gax = c.fig.add_axes([0.10, 0.392, 0.72, 0.085])
    pad = max(2.0, 0.12 * (gs.max() - gs.min()))
    g_lo, g_hi = min(gs.min(), 0.0) - pad, max(gs.max(), 0.0) + pad
    gax.set_xlim(1, n), gax.set_ylim(g_lo, g_hi)                   # up = the first driver ahead
    gax.axis("off")
    gstep = 5 if max(abs(g_lo), abs(g_hi)) <= 16 else 10
    for gv in np.arange(np.ceil(g_lo / gstep) * gstep, g_hi, gstep):
        gax.axhline(gv, color="#3A4458" if gv == 0 else "#1A2130", lw=1.2 if gv == 0 else 1, zorder=0)
        gax.text(0.5, gv, f"{abs(gv):.0f} s", fontsize=11, color=P.MUTED, family=P.FONT, va="center", ha="right")
    gx = np.linspace(gl_[0], gl_[-1], 900)
    gy = np.interp(gx, gl_, gs)
    from matplotlib.transforms import Bbox, TransformedBbox
    garts = []                                                     # drawn whole once, revealed by a growing clip box
    for sign, cc in ((1, ca), (-1, cb)):
        part = np.where(gy * sign >= 0, gy, np.nan)
        garts += [gax.fill_between(gx, 0, part, color=cc, alpha=0.22, lw=0, zorder=1),
                  gax.plot(gx, part, color=cc, lw=3.5, solid_capstyle="round", zorder=3)[0]]

    def reveal(x1: float):
        bb = TransformedBbox(Bbox([[0.0, g_lo - 1], [x1, g_hi + 1]]), gax.transData)
        for art in garts:
            art.set_clip_box(bb)
    if gs.max() >= 1.0:                                            # which side of the zero line is whose
        c.text(0.832, 0.392 + 0.085 - 0.007, f"{A['code']} AHEAD", 10, color=ca, weight=600, ha="left")
    if gs.min() <= -1.0:
        c.text(0.832, 0.392 + 0.007, f"{B['code']} AHEAD", 10, color=cb, weight=600, ha="left")
    glabel = c.text(0.10, 0.489, "GAP ON TRACK, END OF EACH LAP", 12, color=P.MUTED, weight=600, ha="left", track=True)
    gcount = c.text(0.82, 0.489, "", 17, color=P.TEXT, weight=700, ha="right")
    # ---- closing rows
    qa = S_["med_a"] <= S_["med_b"]                                 # is the first driver the quicker one?
    d_med = abs(S_["med_a"] - S_["med_b"])
    quick, slow = (A, B) if qa else (B, A)
    rows = [("RACE PACE", f"median lap on the {S_['n']} laps both ran clean",
             {quick["code"]: (1.0, _clock(min(S_["med_a"], S_["med_b"]))), slow["code"]: (1 - d_med / 0.5, f"+{d_med:.2f} s")}, quick["code"]),
            ("LAPS QUICKER", f"head to head on those {S_['n']} laps",
             {A["code"]: (S_["wins_a"] / max(1, S_["n"]), str(S_["wins_a"])), B["code"]: (S_["wins_b"] / max(1, S_["n"]), str(S_["wins_b"]))},
             A["code"] if S_["wins_a"] > S_["wins_b"] else B["code"] if S_["wins_b"] > S_["wins_a"] else None)]
    y, bars = 0.352, []
    for k_, (title, subt, vals, best) in enumerate(rows):
        c.text(0.08, y, title, 17, color=P.TEXT, weight=700, ha="left", track=True)
        c.text(0.08, y - 0.016, subt, 12, color=P.MUTED, weight=400, ha="left")
        for j, d in enumerate((A, B)):
            k = d["code"]
            yy = y - 0.034 - j * 0.018
            c.text(0.08, yy, k, 13, color=col[k], weight=700, ha="left")
            frac, val = vals[k]
            r = plt.Rectangle((0.18, yy - 0.005), 0.0, 0.010, transform=c.fig.transFigure, fc=col[k], alpha=0.9)
            c.fig.add_artist(r)
            t_ = c.text(0.92, yy, "", 15, color=P.TEXT if k == best else P.MUTED, weight=700 if k == best else 300, ha="right")
            bars.append((r, min(1.0, max(0.05, frac)), t_, val, k_))
        y -= 0.034 + 2 * 0.018 + 0.012
    _foot(c, src)
    r_ = Reel(out)
    n1 = int(9 * FPS)
    for i in range(n1 + 1):
        xl = 1 + (n - 1) * i / n1
        for k, (x, yv, ys) in sm.items():
            m = x <= xl
            dots[k].set_data(x[m], yv[m])
            lines[k].set_data(x[m], ys[m])
        live = sorted((ys[x <= xl][-1], k) for k, (x, _, ys) in sm.items() if (x <= xl).any())
        prev = None
        for yv_, k in live:                    # keep end tags apart, at least 12% of the axis
            yv_ = yv_ if prev is None else max(yv_, prev + (hi - lo) * 0.12)
            prev = yv_
            xe = sm[k][0][sm[k][0] <= xl][-1]
            tags[k].set_position((xe + n * 0.012, yv_)), tags[k].set_text(k)
        for rect, x0, x1, lab in strips:
            rect.set_width(max(0.0, min(x1, xl + 0.5) - x0))
            lab.set_alpha(1.0 if xl >= (x0 + x1) / 2 + 1 else 0.0)
        reveal(min(xl, gl_[-1]) if xl >= gl_[0] else 0.0)
        if xl >= gl_[0]:
            gn = float(gs[gl_ <= xl + 1e-9][-1])           # the reading at the end of the last lap completed
            lead = A["code"] if gn >= 0 else B["code"]
            gcount.set_text(f"{lead} +{abs(gn):.1f} s"), gcount.set_color(col[lead])
        r_.add(c.fig)
    off = D.get("official")
    if off:                                        # the counter lands on the official gap at the flag
        glabel.set_text(P.tracked("GAP AT THE FLAG, OFFICIAL"))
        gcount.set_text(f"{off['ahead']} +{off['gap']:.3f} s"), gcount.set_color(col[off["ahead"]])
    n2 = int(3 * FPS)
    for i in range(n2 + 1):
        for rect, frac, t_, val, row in bars:
            e = _ease((i / n2) * 2 - row * 0.7)
            rect.set_width(0.52 * frac * e)
            t_.set_text(val if e >= 1 else "")
        r_.add(c.fig)
    r_.add(c.fig, int(3.5 * FPS))
    plt.close(c.fig)
    return r_.close()


def race_pace(p, D: dict, out: Path, hook: list[str], sub: str,
              src: str = "Clean laps: official timing, no lap 1, pit, safety car or traffic laps", mark: str | None = None) -> Path:
    """Race pace, team against team (Michel, 21 Nov): each team's clean lap times draw themselves across the race
    (median of the team's two cars, 5 lap rolling), then three rows fill in: race pace (median clean lap, gap to the
    best team), tyre wear (s lost per lap within a stint) and straight line (median speed trap), best in gold."""
    P.set_event(p)
    T = D["teams"]
    names = list(T)
    c = _card(p)
    _hook(c, hook, sub, y0=0.83)
    if mark:
        c.text(0.5, 0.712, mark, 13, color=P.GOLD, weight=700, track=True)
    ax = c.fig.add_axes([0.10, 0.52, 0.72, 0.15])
    allt = np.concatenate([np.array(T[k]["times"]) for k in names])
    lo, hi = np.percentile(allt, 2) - 0.3, np.percentile(allt, 98) + 0.3
    ax.set_xlim(1, D["laps"]), ax.set_ylim(hi, lo)                 # faster laps higher up
    ax.axis("off")
    for gl in np.arange(np.ceil(lo), hi, 1.0):
        ax.axhline(gl, color="#1A2130", lw=1, zorder=0)
        ax.text(0.5, gl, f"1:{gl - 60:04.1f}" if gl >= 60 else f"{gl:.1f}", fontsize=11, color=P.MUTED, family=P.FONT, va="center", ha="right")
    c.text(0.10, 0.682, "LAP TIME, CLEAN LAPS (FASTER = HIGHER)", 12, color=P.MUTED, weight=600, ha="left", track=True)
    sm = {}
    for k in names:
        x, y = np.array(T[k]["laps"]), np.array(T[k]["times"])
        ys = np.array([np.median(y[max(0, i - 2):i + 3]) for i in range(len(y))])
        sm[k] = (x, y, ys)
    dots = {k: ax.plot([], [], "o", ms=4, color=T[k]["color"], alpha=0.35, zorder=2)[0] for k in names}
    lines = {k: ax.plot([], [], color=T[k]["color"], lw=4, solid_capstyle="round", zorder=3)[0] for k in names}
    tags = {k: ax.text(0, 0, "", fontsize=15, color=T[k]["color"], family=P.FONT, weight=700, va="center") for k in names}
    best_med = min(T[k]["median"] for k in names)
    rows = [("RACE PACE", "median clean lap, gap to the quickest team", {k: T[k]["median"] - best_med for k in names}, "+{:.2f} s", False, 0.5),
            ("TYRE WEAR", "extra time lost per lap in a stint, vs the best team", {k: T[k]["wear"] - min(T[q]["wear"] for q in names)
                                                                                  for k in names}, "+{:.3f} s", False, 0.1),
            ("STRAIGHT LINE", "median speed trap, km/h", {k: T[k]["trap"] for k in names}, "{:.0f}", True, 40.0)]
    y = 0.470
    bars = []
    for title, subt, vals, fmt, hi_good, span in rows:   # fixed span: close values look close
        c.text(0.08, y, title, 17, color=P.TEXT, weight=700, ha="left", track=True)
        c.text(0.08, y - 0.016, subt, 12, color=P.MUTED, weight=400, ha="left")
        ok = {k: v for k, v in vals.items() if v == v}
        best = (max if hi_good else min)(ok, key=ok.get) if ok else None
        lo_v, hi_v = (min(ok.values()), max(ok.values())) if ok else (0, 1)
        for j, k in enumerate(names):
            yy = y - 0.032 - j * 0.017
            c.text(0.08, yy, k.upper(), 13, color=T[k]["color"], weight=700, ha="left")
            v = vals[k]
            nrm = 0.5 if v != v else (1 - (hi_v - v) / span if hi_good else 1 - (v - lo_v) / span)
            nrm = min(1.0, max(0.05, nrm))
            r = plt.Rectangle((0.30, yy - 0.005), 0.0, 0.010, transform=c.fig.transFigure, fc=T[k]["color"], alpha=0.9)
            c.fig.add_artist(r)
            tx = c.text(0.92, yy, "", 15, color=P.GOLD if k == best else P.TEXT, weight=700 if k == best else 300, ha="right")
            bars.append((r, nrm, tx, "n/a" if v != v else fmt.format(v), len(bars) // len(names)))
        y -= 0.032 + len(names) * 0.017 + 0.010
    for ev in D.get("events", []):                 # race control incidents, drawn as they are reached
        ev["_l"] = ax.axvline(ev["lap"], color=P.GOLD, lw=1.5, ls=(0, (3, 3)), alpha=0, zorder=1)
        ev["_t"] = ax.text(ev["lap"], lo + (hi - lo) * 0.04, f"L{ev['lap']} {' and '.join(ev['who'])} {ev['what']}",
                           fontsize=12, color=P.GOLD, family=P.FONT, weight=700, alpha=0,
                           ha="right" if ev["lap"] > D["laps"] * 0.6 else "left")
    _foot(c, src)
    r_ = Reel(out)
    n1 = int(9 * FPS)
    for i in range(n1 + 1):
        xl = 1 + (D["laps"] - 1) * i / n1
        for k in names:
            x, yv, ys = sm[k]
            m = x <= xl
            dots[k].set_data(x[m], yv[m])
            lines[k].set_data(x[m], ys[m])
        for ev in D.get("events", []):
            a = 1.0 if xl >= ev["lap"] else 0.0
            ev["_l"].set_alpha(0.8 * a), ev["_t"].set_alpha(a)
        live = sorted((ys[x <= xl][-1], k) for k, (x, _, ys) in sm.items() if (x <= xl).any())
        prev = None
        for yv_, k in live:                    # keep end tags apart, at least 9% of the axis
            yv_ = yv_ if prev is None else max(yv_, prev + (hi - lo) * 0.09)
            prev = yv_
            xe = sm[k][0][sm[k][0] <= xl][-1]
            tags[k].set_position((xe + D["laps"] * 0.012, yv_)), tags[k].set_text(k.upper())
        r_.add(c.fig)
    n2 = int(4 * FPS)
    for i in range(n2 + 1):
        for rect, frac, tx, val, row in bars:
            e = _ease((i / n2) * 3 - row)
            rect.set_width(0.52 * frac * e)
            tx.set_text(val if e >= 1 else "")
        r_.add(c.fig)
    r_.add(c.fig, int(3.5 * FPS))
    plt.close(c.fig)
    return r_.close()


def topspeed_data(oc, year: int, ck: int) -> dict:
    """Speed trap reading of every racing lap for every driver (OpenF1 laps.st_speed). Lap 1, laps with a pit stop
    and safety car, VSC or red flag laps are dropped. 'tow': within 1 s of the car ahead when the lap began
    (OpenF1 intervals, nearest reading within 10 s), a proxy for slipstream on the straight. The leader's interval
    reads 0 in OpenF1 (no car ahead): never a tow (Abu Dhabi 2025, VER's laps in the lead came out as towed)."""
    sk = _session(oc, year, ck, "Race")
    codes, cols = _codes(oc, sk)
    laps = oc.frame("laps", session_key=sk)
    laps = laps[laps["st_speed"].notna() & laps["date_start"].notna()].copy()
    laps["t0"] = pd.to_datetime(laps["date_start"], utc=True, format="ISO8601")
    pit_laps = {}
    for r in oc.get("pit", session_key=sk):
        pit_laps.setdefault(int(r["driver_number"]), set()).update({int(r["lap_number"]), int(r["lap_number"]) + 1})
    neutral = _neutral_laps(oc.get("race_control", session_key=sk))
    iv = oc.frame("intervals", session_key=sk)
    iv = iv[iv["interval"].notna()].copy() if len(iv) else iv
    if len(iv):
        iv["t"] = pd.to_datetime(iv["date"], utc=True, format="ISO8601")
        iv["interval"] = pd.to_numeric(iv["interval"], errors="coerce")
    n_laps = int(laps["lap_number"].max())
    rows = []
    for dn, g in laps.groupby("driver_number"):
        dn = int(dn)
        code = codes.get(dn)
        if not code:
            continue
        ivd = iv[iv["driver_number"] == dn].sort_values("t") if len(iv) else iv
        pts = []
        for _, L in g.iterrows():
            ln = int(L["lap_number"])
            if ln <= 1 or ln in neutral or ln in pit_laps.get(dn, set()) or L.get("is_pit_out_lap") is True:
                continue
            tow = False
            if len(ivd):
                k = int(np.argmin(np.abs((ivd["t"] - L["t0"]).dt.total_seconds().to_numpy())))
                if abs((ivd["t"].iloc[k] - L["t0"]).total_seconds()) < 10 and pd.notna(ivd["interval"].iloc[k]):
                    tow = 0.0 < float(ivd["interval"].iloc[k]) < 1.0   # the leader reads 0: no car ahead, no tow
            pts.append([ln, float(L["st_speed"]), bool(tow)])
        if len(pts) >= 10:
            v = np.array([q[1] for q in pts])
            rows.append({"code": code, "color": cols.get(code), "pts": pts, "median": float(np.median(v)), "max": float(v.max())})
    return {"rows": rows, "laps": n_laps}


FP_NAMES = {"fp1": "Practice 1", "fp2": "Practice 2", "fp3": "Practice 3"}
SRC_LABEL = {"OpenF1": "OpenF1 (official timing)", "FastF1": "FastF1 (official timing)"}   # on screen source, practice Reels
FP_LONG_NOTE = {"fp1": "🔎 FP1 runs are short and fuel loads vary: FP2 gives the real race read.",   # fp_long caption, per session
                "fp3": "🔎 FP3 is mostly qualifying practice and short runs: FP2 gave the real race read."}


def practice_data_ff1(year: int, event: str, fp: str) -> dict:
    """Same output as practice_data, from FastF1 (F1 live timing archive). Used when OpenF1 locks anonymous access
    during a live session, which also blocks past sessions (Qatar 2026 FP1 during FP2)."""
    import os
    import fastf1
    os.makedirs(".ff1_cache", exist_ok=True)
    fastf1.Cache.enable_cache(".ff1_cache")
    ss = fastf1.get_session(year, event, fp.upper())         # by name: round numbers differ between sources
    if event.split()[0].lower() not in str(ss.event["EventName"]).lower():
        raise RuntimeError(f"FastF1 matched {ss.event['EventName']} for {event}")
    ss.load(laps=True, telemetry=False, weather=False, messages=False)
    L = ss.laps
    L = L[L["LapTime"].notna()].copy()
    if "Deleted" in L.columns:                               # track limits deletions (FastF1 marks them)
        L = L[~L["Deleted"].fillna(False).astype(bool)]
    L["t"] = L["LapTime"].dt.total_seconds()
    res = ss.results
    team = {r["Abbreviation"]: str(r["TeamName"]) for _, r in res.iterrows()}
    col = {r["Abbreviation"]: "#" + str(r.get("TeamColor") or "888888").lstrip("#") for _, r in res.iterrows()}
    out = {}
    for c, g in L.groupby("Driver"):
        tm = team.get(c)
        if not tm:
            continue
        k = g["t"].idxmin()
        b_ = {"code": c, "lap_s": float(g.loc[k, "t"]), "compound": str(g.loc[k, "Compound"] or "").upper()}
        t = out.setdefault(tm, {"team": TEAM_SHORT.get(tm, tm), "color": col.get(c), "best": b_, "run": None})
        if b_["lap_s"] < t["best"]["lap_s"]:
            t["best"], t["color"] = b_, col.get(c)
        for (stn, cp), h in g.groupby(["Stint", "Compound"]):
            h = h[h["PitOutTime"].isna() & h["PitInTime"].isna()]
            v = h["t"].to_numpy(float)
            if len(v) < 6:
                continue
            keep = v[v <= np.percentile(v, 20) * 1.03]
            if len(keep) < 6:
                continue
            rn = {"code": c, "compound": str(cp).upper(), "laps": [float(x) for x in keep], "median": float(np.median(keep))}
            cur = t["run"]
            if cur is None or len(rn["laps"]) > len(cur["laps"]) or (len(rn["laps"]) == len(cur["laps"]) and rn["median"] < cur["median"]):
                t["run"] = rn
    return {"teams": list(out.values()), "session": fp.upper(), "source": "FastF1"}


_DEL_RE = re.compile(r"CAR (\d+)\b.*?\bTIME (\d+):(\d+\.\d+) (DELETED|REINSTATED)")


def deleted_laps(rc: list[dict]) -> set[tuple[int, int]]:
    """(car number, lap time in ms) of laps race control deleted (track limits) and did not reinstate. OpenF1 laps
    keep deleted laps, so a deleted lap could top a practice table (Qatar 2026 FP3: BOR 1:23.580, official best 1:24.231)."""
    out: set[tuple[int, int]] = set()
    for r in sorted(rc or [], key=lambda r: str(r.get("date") or "")):
        m = _DEL_RE.search(str(r.get("message") or "").upper())
        if not m:
            continue
        key = (int(m.group(1)), round((int(m.group(2)) * 60 + float(m.group(3))) * 1000))
        (out.add if m.group(4) == "DELETED" else out.discard)(key)
    return out


def practice_data(oc, year: int, ck: int, sess: str) -> dict:
    """Practice per team (Michel, 27 Nov): short runs = each team's best lap (driver, tyre); long runs = each team's
    longest run of 6+ timed laps on one set (pit out and in laps dropped, laps more than 3% over the run's quicker
    laps (20th percentile) dropped as traffic or cool down), with every lap kept for the animation."""
    sk = _session(oc, year, ck, sess)
    if not sk:
        raise RuntimeError(f"no {sess}")
    d = oc.frame("drivers", session_key=sk)
    team = {r["name_acronym"]: str(r.get("team_name") or "") for _, r in d.iterrows()}
    codes, cols = _codes(oc, sk)
    laps = oc.frame("laps", session_key=sk)
    laps = laps[laps["lap_duration"].notna()].copy()
    gone = deleted_laps(oc.get("race_control", session_key=sk))
    if gone:
        laps = laps[[(int(n), round(float(t) * 1000)) not in gone for n, t in zip(laps["driver_number"], laps["lap_duration"])]]
    laps["code"] = laps["driver_number"].map(lambda n: codes.get(int(n)))
    st = oc.frame("stints", session_key=sk)
    comp = {}
    runs = []
    for _, r in st.dropna(subset=["lap_start", "lap_end"]).iterrows():
        c = codes.get(int(r["driver_number"]))
        cp = str(r.get("compound") or "").upper()
        for ln in range(int(r["lap_start"]), int(r["lap_end"]) + 1):
            comp[(c, ln)] = cp
        mine = laps[(laps["code"] == c) & (laps["lap_number"] > r["lap_start"]) & (laps["lap_number"] < r["lap_end"])]
        mine = mine[~mine["is_pit_out_lap"].fillna(False).astype(bool)]
        v = mine["lap_duration"].to_numpy(float)
        if len(v) < 6:
            continue
        keep = v[v <= np.percentile(v, 20) * 1.03]     # push and cool down laps alternating is not a long run
        if len(keep) >= 6:
            runs.append({"code": c, "compound": cp, "laps": [float(x) for x in keep], "median": float(np.median(keep))})
    out = {}
    for c, tm in team.items():
        if not tm or c not in set(laps["code"]):
            continue
        g = laps[laps["code"] == c]
        k = g["lap_duration"].idxmin()
        b = {"code": c, "lap_s": float(g.loc[k, "lap_duration"]), "compound": comp.get((c, int(g.loc[k, "lap_number"])), "")}
        t = out.setdefault(tm, {"team": TEAM_SHORT.get(tm, tm), "color": cols.get(c), "best": b, "run": None})
        if b["lap_s"] < t["best"]["lap_s"]:
            t["best"], t["color"] = b, cols.get(c)
    for rn in runs:
        tm = team.get(rn["code"])
        if tm in out:
            cur = out[tm]["run"]
            if cur is None or len(rn["laps"]) > len(cur["laps"]) or (len(rn["laps"]) == len(cur["laps"]) and rn["median"] < cur["median"]):
                out[tm]["run"] = rn
    return {"teams": list(out.values()), "session": sess}


def overtake_data(oc, year: int, ck: int, rot: float) -> dict:
    """On track passes of a race from OpenF1 (Michel, 21 Nov: a template for every race). OpenF1's overtakes are
    every position swap, pit stops and penalties included, and may be incomplete; we keep on track passes only:
    neither driver pitting on that lap or the one either side, no safety car, VSC or red flag laps, and no swap that
    the same pair reverses within 3 s (timing noise). Returns passes with lap and the share of that lap (time)."""
    sk = _session(oc, year, ck, "Race")
    codes, cols = _codes(oc, sk)
    ov = oc.get("overtakes", session_key=sk)
    laps = oc.frame("laps", session_key=sk)
    laps = laps[laps["date_start"].notna()].copy()
    laps["t0"] = pd.to_datetime(laps["date_start"], utc=True, format="ISO8601")
    laps["dur"] = laps["lap_duration"].fillna(laps["lap_duration"].median())
    pits = oc.get("pit", session_key=sk)
    pit_laps = {}
    for r in pits:
        pit_laps.setdefault(int(r["driver_number"]), set()).add(int(r["lap_number"]))
    neutral = _neutral_laps(oc.get("race_control", session_key=sk))
    n_laps = race_laps(laps)                    # not the stray lap past the flag (Lusail 2026 showed "LAP 38 OF 58")
    last = laps.groupby("driver_number")["lap_number"].max().astype(int).to_dict()
    out_lap = {n: L for n, L in last.items() if L < n_laps - 3}      # retired (classified cars are at most 3 laps down)
    raw, keep = len(ov), []
    evs = sorted(ov, key=lambda r: r["date"])
    for k, r in enumerate(evs):
        a, b = int(r["overtaking_driver_number"]), int(r["overtaken_driver_number"])
        t = pd.Timestamp(r["date"]).tz_convert("UTC") if pd.Timestamp(r["date"]).tzinfo else pd.Timestamp(r["date"], tz="UTC")
        g = laps[(laps["driver_number"] == a) & (laps["t0"] <= t)]
        if g.empty:
            continue
        L = g.sort_values("t0").iloc[-1]
        lap = int(L["lap_number"])
        frac = float(min(max((t - L["t0"]).total_seconds() / float(L["dur"]), 0.0), 0.999))
        if lap in neutral:
            continue
        if any(lap + d in pit_laps.get(n, set()) for n in (a, b) for d in (-1, 0, 1)):
            continue
        if b in out_lap and lap >= out_lap[b] - 1:   # a car stopping, not a pass (Lusail 2026: LIN lap 13, ALO lap 35)
            continue
        rev = any(int(s["overtaking_driver_number"]) == b and int(s["overtaken_driver_number"]) == a
                  and abs((pd.Timestamp(s["date"]) - pd.Timestamp(r["date"])).total_seconds()) < 3 for s in evs[max(0, k - 6):k + 7])
        if rev:
            continue
        keep.append({"lap": lap, "tfrac": frac, "who": codes.get(a), "whom": codes.get(b)})
    keep = [q for q in keep if q["who"] and q["whom"]]
    lap1 = sum(1 for q in keep if q["lap"] == 1)
    # Lap 1 swaps are mostly timing loop noise from the grid getaway: Lusail 2026 logged 142 of them, the pole
    # sitter "passing" 11 cars while he led the whole lap. Passes count from lap 2 on.
    return {"passes": [q for q in keep if q["lap"] > 1], "lap1": lap1, "raw": raw, "laps": n_laps, "colors": cols,
            "neutral": sorted(neutral)}


def brake_rows(oc, year: int, ck: int, rot: float, ref_xy: tuple[float, float], session_name: str = "Race") -> list[dict]:
    """Brake point into one corner on each driver's fastest lap: metres before the apex, with the error bar."""
    sk = _session(oc, year, ck, session_name)
    laps = oc.frame("laps", session_key=sk)
    codes, cols = _codes(oc, sk)
    laps = laps[laps["lap_duration"].notna() & (laps["lap_number"] > 1) & ~laps["is_pit_out_lap"].fillna(False).astype(bool)]
    out = []
    for num, g in laps.groupby("driver_number"):
        lap = g.sort_values("lap_duration").iloc[0]
        try:
            tel = _lap_tel(oc, sk, lap, rot)
        except Exception as e:
            log.warning("no telemetry for %s: %s", num, e)
            continue
        x, y, dist, br = (np.array(tel[k]) for k in ("x", "y", "dist", "brake"))
        if len(x) < 50:
            continue
        apex = int(np.argmin(np.hypot(x - ref_xy[0], y - ref_xy[1])))
        on = None
        for i in range(apex, max(apex - 60, 1), -1):            # walk back from the apex to the first brake sample
            if br[i] > 0 and br[i - 1] == 0:
                on = i
                break
            if dist[apex] - dist[i] > 450:
                break
        if on is None:
            continue
        onset = (dist[on] + dist[on - 1]) / 2
        out.append({"code": codes.get(int(num)), "color": cols.get(codes.get(int(num))), "m": round(float(dist[apex] - onset), 1),
                    "err": round(float(dist[on] - dist[on - 1]) / 2, 1), "lap": int(lap["lap_number"])})
    return sorted(out, key=lambda r: r["m"])


def brake_rows_race(oc, year: int, ck: int, rot: float, ref_xy: tuple[float, float], session_name: str = "Race",
                    min_laps: int = 8, ref_frac: float | None = None) -> list[dict]:
    """Brake point into one corner on every green lap: metres from brake onset to the slowest point of the corner,
    median per driver with the standard error. Car data only (speed, brake), one request per driver: the corner is
    found by its share of the lap distance (ref_frac) and the slowest point within 350 m of it.
    One lap at about 4 samples a second is too coarse; 20+ laps per driver are not, because the sample timing
    falls at a different place on every lap."""
    sk = _session(oc, year, ck, session_name)
    laps = oc.frame("laps", session_key=sk)
    codes, cols = _codes(oc, sk)
    laps = laps[laps["lap_duration"].notna() & (laps["lap_number"] > 1) & ~laps["is_pit_out_lap"].fillna(False).astype(bool)]
    out = []
    for num, g in laps.groupby("driver_number"):
        med = g["lap_duration"].median()
        g = g[g["lap_duration"] <= med * 1.03]                    # green laps only (no SC, VSC, in laps)
        if len(g) < min_laps:
            continue
        car = oc.frame("car_data", session_key=sk, driver_number=int(num))
        if car.empty:
            continue
        ct = pd.to_datetime(car["date"], format="ISO8601", utc=True)
        c0 = ct.iloc[0]
        cs = (ct - c0).dt.total_seconds().to_numpy()
        sp, br = car["speed"].to_numpy(float), car["brake"].to_numpy(float)
        vals = []
        for _, lap in g.iterrows():
            t0 = (pd.Timestamp(lap["date_start"]) - c0).total_seconds()
            idx = np.where((cs >= t0) & (cs <= t0 + float(lap["lap_duration"])))[0]
            if len(idx) < 50:
                continue
            d = np.concatenate([[0.0], np.cumsum(np.diff(cs[idx]) * (sp[idx][1:] + sp[idx][:-1]) / 2 / 3.6)])
            target = ref_frac * d[-1]
            win = np.where(np.abs(d - target) < 350)[0]
            if len(win) < 5:
                continue
            ap = int(win[np.argmin(sp[idx][win])])
            b = br[idx]
            for i in range(ap, max(ap - 60, 1), -1):
                if b[i] > 0 and b[i - 1] == 0:
                    vals.append(float(d[ap] - (d[i] + d[i - 1]) / 2))
                    break
                if d[ap] - d[i] > 450:
                    break
        if len(vals) >= min_laps:
            v = np.array(vals)
            out.append({"code": codes.get(int(num)), "color": cols.get(codes.get(int(num))), "m": round(float(np.median(v)), 1),
                        "err": round(float(v.std(ddof=1) / math.sqrt(len(v))), 1), "n": len(v)})
    return sorted(out, key=lambda r: r["m"])


def season_quali(season: int, upto: int) -> list[dict]:
    from .. import jolpica
    rows = []
    for rnd in range(1, upto + 1):
        q = jolpica._get(f"{season}/{rnd}/qualifying.json?limit=100")["RaceTable"]["Races"]
        if not q:
            continue
        for x in q[0].get("QualifyingResults", []):
            rows.append({"round": rnd, "code": x["Driver"].get("code"), "team": x["Constructor"]["name"], "pos": int(x["position"]),
                         "race": q[0]["raceName"].replace(" Grand Prix", "")})
    return rows


def season_points(season: int, upto: int) -> list[dict]:
    from .. import jolpica
    out = []
    for rnd in range(1, upto + 1):
        ds = jolpica._get(f"{season}/{rnd}/driverStandings.json?limit=10")["StandingsTable"]["StandingsLists"]
        if not ds:
            continue
        out.append({"round": rnd, "pts": {x["Driver"].get("code"): float(x["points"]) for x in ds[0]["DriverStandings"]}})
    return out


# Caption lines for points_teams when the generic "fight for P2" is wrong (P2 decided, teams level). Checked from
# the official race and sprint points; one round left after Qatar 2026 (Abu Dhabi, no sprint: 25 + 18 = 43 pts at most).
POINTS_TEAMS_NOTES = {
    (2026, 22): ["📈 The 2026 constructors' standings, round by round.",
                 "🏎️ Ferrari 531 pts: P2 is theirs, 75 pts clear with one round left (43 pts is the most a team can score in Abu Dhabi).",
                 "🏎️ McLaren 456 pts and Red Bull 456 pts: level for P3 going into the final round."],
}
POINTS_TEAMS_SCREEN = {
    (2026, 22): {"hook": ["The fight for P3", "goes to the last round"],
                 "verdict": "Ferrari has P2. McLaren, Red Bull: 456 pts each"},
}


def season_points_teams(season: int, upto: int) -> list[dict]:
    from .. import jolpica
    out = []
    for rnd in range(1, upto + 1):
        cs = jolpica._get(f"{season}/{rnd}/constructorStandings.json?limit=12")["StandingsTable"]["StandingsLists"]
        if not cs:
            continue
        out.append({"round": rnd, "pts": {x["Constructor"]["name"]: float(x["points"]) for x in cs[0]["ConstructorStandings"]}})
    return out


def season_race_h2h(season: int, upto: int) -> list[dict]:
    """Race classification per round (finishing order, retirements count as behind), for teammate race duels."""
    from .. import jolpica
    rows = []
    for rnd in range(1, upto + 1):
        rr = jolpica._get(f"{season}/{rnd}/results.json?limit=100")["RaceTable"]["Races"]
        if not rr:
            continue
        for x in rr[0]["Results"]:
            rows.append({"round": rnd, "code": x["Driver"].get("code"), "team": x["Constructor"]["name"], "pos": int(x["position"])})
    return rows


def gather(p) -> dict:
    """Everything the week's Reels need, as plain JSON."""
    from .. import jolpica
    from ..__main__ import schedule
    from ..ingest import corner_markers
    from ..openf1 import OpenF1
    from .lapdata import zones
    oc = OpenF1()
    sess = [s for s in schedule(oc, p.season) if s["round"] == p.round]
    ck = int(sess[0]["circuit_key"])
    mk = corner_markers(p.season - 1, ck)
    rot = mk.attrs.get("rotation", 0.0) if len(mk) else 0.0
    d: dict = {"ck": ck, "rot": rot}
    d["record"] = {"t": p.t.tolist(), "dist": p.dist.tolist(), "speed": p.speed.tolist(), "throttle": p.throttle.tolist(),
                   "brake": p.brake.tolist(), "gear": p.gear.tolist(), "x": p.x.tolist(), "y": p.y.tolist(), "lap_s": p.lap_s,
                   "code": p.driver, "color": p.colors.get(p.driver), "year": p.ref_year, "session": "Race"}
    cid = next(e["circuit_id"] for e in jolpica.events(p.season) if e["round"] == p.round)
    poles = {}
    for y in range(p.season - 3, p.season):
        ev = next((e for e in jolpica.events(y) if e["circuit_id"] == cid), None)
        if not ev:
            continue
        q = jolpica._get(f"{y}/{ev['round']}/qualifying.json?limit=3")["RaceTable"]["Races"]
        if q:
            x = q[0]["QualifyingResults"][0]
            t = x.get("Q3") or x.get("Q2") or x.get("Q1")
            m, _, sec = t.rpartition(":")
            poles[y] = {"code": x["Driver"].get("code"), "time": t, "ms": (int(m or 0) * 60 + float(sec)) * 1000}
    d["poles"] = poles
    for y in sorted(poles)[:2]:                                   # two dry poles for the ghost duel
        try:
            d[f"pole{y}"] = lap_of(oc, y, ck, "Qualifying", rot, poles[y]["code"], poles[y]["ms"])
        except Exception as e:
            log.warning("pole lap %s: %s", y, e)
    try:                                                          # guess the driver: fastest race lap two years ago
        d["guess"] = lap_of(oc, p.season - 2, ck, "Race", rot)
    except Exception as e:
        log.warning("guess lap: %s", e)
    try:
        zs = zones(p)
        z = max(zs, key=lambda z: z["entry"])
        d["zone"] = {"turn": z["turn"], "entry": z["entry"], "xy": [float(p.x[z["imin"]]), float(p.y[z["imin"]])]}
        d["braker"] = brake_rows_race(oc, p.ref_year, ck, rot, tuple(d["zone"]["xy"]), ref_frac=float(p.dist[z["imin"]] / p.dist[-1]))
    except Exception as e:
        log.warning("braker: %s", e)
    done = int(jolpica._get(f"{p.season}/driverStandings.json?limit=1")["StandingsTable"]["StandingsLists"][0]["round"])
    d["after_round"] = done
    d["quali"] = season_quali(p.season, done)
    d["points"] = season_points(p.season, done)
    return d


# ---------------------------------------------------------------- drawing helpers

def _card(p):
    c = P.Card(H_REEL, story=True)
    c.header(p)
    return c


def _hook(c, lines: list[str], sub: str | None = None, y0: float = 0.80):
    from . import season_highlights as SH
    lines = SH.hook(lines)                       # a 2026 highlights Reel tells its moment (8 Dec 2026)
    out = []
    for k, s in enumerate(lines):
        out.append(c.text(0.5, y0 - k * 0.042, s, 44, weight=300))
    if sub:
        out.append(c.text(0.5, y0 - len(lines) * 0.042 - 0.005, sub.upper(), 15, color=P.CYAN, weight=600, track=True))
    return out


def _foot(c, src: str):
    c.text(0.5, 0.175, src, 13, color=P.MUTED, weight=300)
    c.text(0.5, 0.158, NOTICE, 11, color="#5D6573", weight=300)
    c.footer()


def _clock(s: float) -> str:
    return f"{int(s // 60)}:{s % 60:06.3f}"


def drop_stale(lap: dict, keys: tuple[str, ...], gap_s: float = 0.8, jump_kmh: float = 20.0,
               max_acc: float = 15.0, max_dec: float = 60.0) -> tuple[dict, list[float]]:
    """OpenF1 dropouts: after 0.8 s or more without data a few samples can carry old values on new timestamps,
    then the speed jumps 20 km/h or more at a rate no car can reach (template rule 1, Michel 5 Dec 2026).
    Removes those samples from every channel in keys and returns the lap plus the distances removed."""
    t, v = np.asarray(lap["t"], float), np.asarray(lap["speed"], float)
    keep = np.ones(len(t), bool)
    for i in np.where(np.diff(t) >= gap_s)[0] + 1:
        j = i
        while j + 1 < len(t) and v[j + 1] == v[i]:
            j += 1
        if j + 1 >= len(t):
            continue
        dv, dt = v[j + 1] - v[j], max(t[j + 1] - t[j], 1e-3)
        a = dv / 3.6 / dt
        if abs(dv) >= jump_kmh and (a > max_acc or a < -max_dec):
            keep[i:j + 1] = False
    if keep.all():
        return lap, []
    gone = [float(x) for x in np.asarray(lap["dist"], float)[~keep]] if "dist" in lap else []
    out = dict(lap)
    for k in keys:
        if k in lap and len(lap[k]) == len(t):
            out[k] = np.asarray(lap[k])[keep]
    return out, gone


def _ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def _track(c, rect, xs, ys, lw=7):
    ax = c.fig.add_axes(rect)
    ax.set_aspect("equal")
    ax.axis("off")
    pad = 0.06 * max(np.ptp(xs), np.ptp(ys))
    ax.set_xlim(min(xs) - pad, max(xs) + pad)
    ax.set_ylim(min(ys) - pad, max(ys) + pad)
    ax.plot(xs, ys, color=P.BASE, lw=lw, solid_capstyle="round", zorder=1)
    return ax


def _tyre_chip(c, x, y, compound: str | None):
    """A small tyre glyph in the compound colour with its name, centred at (x, y) in figure units."""
    if not compound:
        return
    cp = "INTER" if compound.startswith("INTER") else compound
    code = {"SOFT": "S", "MEDIUM": "M", "HARD": "H", "INTER": "I", "WET": "W"}.get(cp, "?")
    h = 0.03
    w = h * H_REEL / 1080
    ax = c.fig.add_axes([x - w / 2, y - h / 2, w, h])
    ax.set_xlim(-1.1, 1.1), ax.set_ylim(-1.1, 1.1), ax.set_aspect("equal"), ax.axis("off")
    if cp in P.COMPOUND_COLOR:
        P.tyre(ax, 0, 0, 1.0, cp, code, label=False)
    c.text(x + w / 2 + 0.01, y, cp.lower() + "s", 16, color=P.COMPOUND_COLOR.get(cp, P.TEXT), weight=600, ha="left")


# ---------------------------------------------------------------- renderers

def pedal(p, lap: dict, out: Path, hook: list[str], sub: str, src: str = SRC_TEL, target_s: float = 15.0) -> Path:
    """Inside one lap. Clock ends on the official lap time."""
    P.set_event(p)
    L = {k: np.array(v, float) if isinstance(v, list) else v for k, v in lap.items()}
    factor = max(1, round(L["lap_s"] / target_s))
    c = _card(p)
    _hook(c, hook, f"{sub}, shown at {factor}x speed")
    ax = _track(c, [0.14, 0.50, 0.72, 0.21], L["x"], L["y"])
    trail, = ax.plot([], [], color=P.EV, lw=4, zorder=2)
    dot, = ax.plot([], [], "o", ms=16, color=P.TEXT, mec=P.EV, mew=4, zorder=3)
    bars = []
    for k, (lbl, col) in enumerate((("THROTTLE", "#10B981"), ("BRAKE", "#EF4444"))):
        x0 = 0.12 + k * 0.17
        c.fig.add_artist(plt.Rectangle((x0, 0.24), 0.11, 0.22, transform=c.fig.transFigure, fc="#141923", ec="#232D3F", lw=2))
        r = plt.Rectangle((x0, 0.24), 0.11, 0.0, transform=c.fig.transFigure, fc=col)
        c.fig.add_artist(r)
        bars.append(r)
        c.text(x0 + 0.055, 0.225, lbl, 13, color=P.MUTED, weight=600, track=True)
    thr_v = c.text(0.175, 0.475, "", 22, weight=300)
    gear = c.text(0.73, 0.40, "", 130, weight=200)
    c.text(0.73, 0.335, "GEAR", 14, color=P.MUTED, weight=600, track=True)
    spd = c.text(0.73, 0.285, "", 46, color=P.CYAN, weight=300)
    c.text(0.73, 0.255, "KM/H", 13, color=P.MUTED, weight=600, track=True)
    clock = c.text(0.73, 0.225, "", 24, weight=300)
    _tyre_chip(c, 0.66, 0.475, L.get("compound"))
    _foot(c, src)
    r = Reel(out)
    T = L["t"]
    n = int(L["lap_s"] / factor * FPS)
    for i in range(n + 1):
        t = min(L["lap_s"], i / FPS * factor)
        j = min(len(T) - 1, int(np.searchsorted(T, t)))
        trail.set_data(L["x"][:j + 1], L["y"][:j + 1])
        dot.set_data([L["x"][j]], [L["y"][j]])
        th = float(np.clip(L["throttle"][j], 0, 100))
        bars[0].set_height(0.22 * th / 100)
        bars[1].set_height(0.22 if L["brake"][j] > 0 else 0)
        thr_v.set_text(f"{th:.0f}%")
        gear.set_text(f"{L['gear'][j]:.0f}")
        spd.set_text(f"{L['speed'][j]:.0f}")
        clock.set_text(_clock(t))
        r.add(c.fig)
    clock.set_text(_clock(L["lap_s"]))
    clock.set_color(P.GOLD)
    r.add(c.fig, int(2.5 * FPS))
    plt.close(c.fig)
    return r.close()


def braker(p, rows: list[dict], zone: dict, out: Path, year: int, label: str = "race") -> Path:
    P.set_event(p)
    rows = sorted(rows, key=lambda r: r["m"])[:20]
    multi = "n" in rows[0] if rows else False
    low = [(r.get("n", 99) < 10 or r["err"] > 10) if multi else r["err"] * 2 > LOW_CONF_M for r in rows]
    lead = next((r for r, l in zip(rows, low) if not l), None)
    c = _card(p)
    where = NICK.get(p.title) or f"into {zone.get('turn') or 'the fastest braking zone'}"
    _hook(c, ["Who brakes latest", f"{where}?"], f"{year} {label}, {zone['entry']} km/h on entry" + (", every green lap" if multi else ", fastest lap"))
    ax = c.fig.add_axes([0.20, 0.25, 0.72, 0.44])
    ax.set_facecolor("none")
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(colors=P.MUTED, labelsize=13, length=0)
    ax.invert_yaxis()
    names = [r["code"] for r in rows]
    vals = np.array([r["m"] for r in rows])
    errs = np.array([r["err"] for r in rows])
    ax.set_yticks(range(len(rows)), names, fontsize=14 if len(rows) > 14 else 16, color=P.TEXT)
    ax.set_xlim(0, vals.max() * 1.35)
    ax.set_xlabel("metres from the brake going on to the slowest point of the corner (shorter = later)", color=P.MUTED, fontsize=12)
    cols = ["#3A4252" if l else (r.get("color") or P.CYAN) for r, l in zip(rows, low)]   # team colours (Michel, 17 Nov)
    bars = ax.barh(range(len(rows)), np.zeros(len(rows)), color=cols, height=0.62,
                   edgecolor=[P.GOLD if r is lead else "none" for r in rows], linewidth=2.5)
    for k, r in enumerate(rows):
        ax.get_yticklabels()[k].set_color(P.GOLD if r is lead else P.TEXT)
    labels = [ax.text(0, k, "", va="center", fontsize=13, color=P.GOLD if rows[k] is lead else P.TEXT, family=P.FONT)
              for k in range(len(rows))]
    verdict = c.text(0.5, 0.215, "", 22, color=P.GOLD, weight=500)
    c.text(0.5, 0.195, ("Median of each driver's green laps, ± standard error. Grey: fewer than 10 laps or ±10 m or more" if multi
                         else "Grey: telemetry samples more than 20 m apart, low confidence"), 12, color=P.MUTED, weight=300)
    _foot(c, f"{year} {label}. Brake onset taken between two telemetry samples. OpenF1")
    if lead is not None:
        n_tie = sum(1 for r, l in zip(rows, low) if not l and r is not lead and r["m"] - r["err"] <= lead["m"] + lead["err"])
        vtxt = (f"{lead['code']} leads, but {n_tie} {'other is' if n_tie == 1 else 'others are'} within the data's error" if n_tie
                else f"{lead['code']} brakes latest, clear of the error band")
    else:
        vtxt = "Too close to call: every row is inside the data's error"
    r = Reel(out)
    run, hold = int(6 * FPS), int(4 * FPS)
    for i in range(run + hold):
        g = _ease(i / run)
        for k, b in enumerate(bars):
            b.set_width(vals[k] * g)
            if g >= 1:
                labels[k].set_position((vals[k] + 3, k))
                labels[k].set_text(f"{vals[k]:.0f} m  ±{errs[k]:.0f}")
        if i == run:
            verdict.set_text(vtxt)
        r.add(c.fig)
    plt.close(c.fig)
    return r.close()


def guess(p, lap: dict, out: Path, what: str | None = None) -> Path:
    P.set_event(p)
    L = {k: np.array(v, float) if isinstance(v, list) else v for k, v in lap.items()}
    c = _card(p)
    hook = _hook(c, ["Who is it?", "Comment your guess"], what or f"fastest lap of the {L['year']} race here")
    ax = c.fig.add_axes([0.12, 0.38, 0.80, 0.28])
    ax.set_facecolor("none")
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(colors=P.MUTED, labelsize=12, length=0)
    ax.set_xlim(0, L["dist"][-1] / 1000)
    ax.set_ylim(min(L["speed"]) - 20, max(L["speed"]) + 25)
    ax.set_xlabel("km into the lap", color=P.MUTED, fontsize=12)
    ax.set_ylabel("km/h", color=P.MUTED, fontsize=12)
    ax.grid(axis="y", color="#1E2533", lw=0.6)
    line, = ax.plot([], [], color=P.TEXT, lw=3)            # anonymous until the reveal: neutral, never data in brand cyan (house style)
    hints = c.text(0.5, 0.31, "", 20, weight=300)
    reveal = c.text(0.5, 0.26, "", 60, weight=200)
    sub = c.text(0.5, 0.215, "", 18, color=P.CYAN, weight=600, track=True)
    _foot(c, f"Lap time: official timing. Telemetry: OpenF1")
    r = Reel(out)
    n = int(9 * FPS)
    for i in range(n):
        k = int((len(L["dist"]) - 1) * _ease(i / n))
        line.set_data(L["dist"][:k + 1] / 1000, L["speed"][:k + 1])
        if i == int(0.4 * n):
            hints.set_text(f"top speed {max(L['speed']):.0f} km/h, {L['compound'].lower() if L.get('compound') else 'tyre unknown'}s")
        r.add(c.fig)
    for i in range(int(1.5 * FPS)):                              # countdown pause
        r.add(c.fig)
    reveal.set_text(L["code"])
    reveal.set_color(L.get("color") or P.TEXT)
    sub.set_text(f"{_clock(L['lap_s'])}  |  LAP {L['lap']}")
    line.set_color(L.get("color") or P.TEXT)
    r.add(c.fig, int(3.5 * FPS))
    plt.close(c.fig)
    return r.close()


def teammates(p, rows: list[dict], after_round: int, out: Path, colors: dict, order: list[str] | None = None,
              what: str = "qualifying") -> Path:
    P.set_event(p)
    df = pd.DataFrame(rows)
    teams = []
    for t, g in df.groupby("team"):
        drivers = g["code"].value_counts()
        if len(drivers) < 2:
            continue
        a, b = drivers.index[:2]
        tally = []
        ta = tb = 0
        for rnd in sorted(g["round"].unique()):
            rr = g[g["round"] == rnd].set_index("code")["pos"]
            if a in rr and b in rr:
                if rr[a] < rr[b]:
                    ta += 1
                else:
                    tb += 1
            tally.append((rnd, ta, tb))
        teams.append((t, a, b, tally))
    if order:                                                       # constructors standings order
        rank = {t: i for i, t in enumerate(order)}
        teams.sort(key=lambda x: rank.get(x[0], 99))
    teams = teams[:11]
    c = _card(p)
    _hook(c, ["Teammate wars", f"{p.season} {what}"], f"head to head, after round {after_round}")
    rows_t = []
    for i, (t, a, b, tally) in enumerate(teams):
        y = 0.68 - i * 0.041
        c.text(0.08, y, t, 13, color=P.MUTED, weight=400, ha="left")
        la = c.text(0.44, y, "", 18, weight=600, ha="right")
        lb = c.text(0.92, y, "", 18, weight=600, ha="right")
        bar_a = plt.Rectangle((0.46, y - 0.008), 0, 0.016, transform=c.fig.transFigure, color=colors.get(a, P.CYAN))
        bar_b = plt.Rectangle((0.46, y - 0.008), 0, 0.016, transform=c.fig.transFigure, color="#2A3242")
        c.fig.add_artist(bar_b)
        c.fig.add_artist(bar_a)
        rows_t.append((a, b, tally, la, lb, bar_a, bar_b))
    rnd_lbl = c.text(0.5, 0.20, "", 18, color=P.CYAN, weight=600, track=True)
    _foot(c, f"Final {what} classification each round (Jolpica, official)")
    r = Reel(out)
    n_rounds = max(len(x[2]) for x in rows_t)
    per = int(0.45 * FPS)
    for k in range(n_rounds):
        for a, b, tally, la, lb, ba, bb in rows_t:
            rnd, ta, tb = tally[min(k, len(tally) - 1)]
            tot = max(ta + tb, 1)
            ba.set_width(0.34 * ta / tot)
            bb.set_width(0.34)
            la.set_text(f"{a} {ta}")
            lb.set_text(f"{tb} {b}")
        rnd_lbl.set_text(f"ROUND {tally[min(k, len(tally) - 1)][0]}")
        r.add(c.fig, per)
    rnd_lbl.set_text(f"AFTER ROUND {after_round}")
    r.add(c.fig, int(3 * FPS))
    plt.close(c.fig)
    return r.close()


def pointsrace(p, points: list[dict], codes: list[str], colors: dict, out: Path, teams: bool = False,
               hook: list[str] | None = None, verdict: str | None = None) -> Path:
    P.set_event(p)
    c = _card(p)
    _hook(c, hook or ["The fight for P2", "round by round"],
          f"{p.season} {'constructors' if teams else 'drivers'} championship, after round {points[-1]['round']}")
    ax = c.fig.add_axes([0.12, 0.25, 0.70, 0.42])
    ax.set_facecolor("none")
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(colors=P.MUTED, labelsize=12, length=0)
    ax.grid(axis="y", color="#1E2533", lw=0.6)
    rounds = [x["round"] for x in points]
    series = {cd: [x["pts"].get(cd, 0) for x in points] for cd in codes}
    ax.set_xlim(1, rounds[-1] + 0.5)
    ax.set_ylim(0, max(max(v) for v in series.values()) * 1.1)
    ax.set_xlabel("round", color=P.MUTED, fontsize=12)
    ax.set_xticks([1, 5, 10, 15, 20][: len([t for t in (1, 5, 10, 15, 20) if t <= rounds[-1]])])
    lines = {cd: ax.plot([], [], color=colors.get(cd, P.CYAN), lw=3.4)[0] for cd in codes}
    tags = {cd: ax.text(0, 0, "", color=colors.get(cd, P.CYAN), fontsize=15, family=P.FONT, weight=700, va="center") for cd in codes}
    gap = c.text(0.5, 0.21, "", 24, color=P.GOLD, weight=500)
    _foot(c, "Official standings after each round (Jolpica)")
    short = (lambda q: q.replace(" F1 Team", "").replace(" Racing", "")) if teams else (lambda q: q)
    r = Reel(out)
    n = int(10 * FPS)
    for i in range(n + 1):
        u = 1 + (len(rounds) - 1) * _ease(i / n)
        k = int(u)
        ends = {}
        for cd in codes:
            xs = rounds[:k] + ([u] if k < len(rounds) else [])
            ys = series[cd][:k] + ([np.interp(u, rounds, series[cd])] if k < len(rounds) else [])
            lines[cd].set_data(xs, ys)
            ends[cd] = (xs[-1], ys[-1])
        span = ax.get_ylim()[1] * 0.045                              # keep the labels apart
        placed = []
        for cd in sorted(codes, key=lambda q: -ends[q][1]):
            yv = ends[cd][1]
            for py in placed:
                if abs(yv - py) < span:
                    yv = py - span
            placed.append(yv)
            tags[cd].set_position((ends[cd][0] + 0.3, yv))
            tags[cd].set_text(f"{short(cd)} {ends[cd][1]:.0f}")
        r.add(c.fig)
    last = {cd: series[cd][-1] for cd in codes}
    order = sorted(codes, key=lambda cd: -last[cd])
    gap.set_text(verdict or f"{short(order[0])} leads {short(order[1])} by {last[order[0]] - last[order[1]]:.0f}, "
                            f"{short(order[2])} {last[order[1]] - last[order[2]]:.0f} further back")
    r.add(c.fig, int(3.5 * FPS))
    plt.close(c.fig)
    return r.close()


def ghost(p, a: dict, b: dict, out: Path, hook: list[str], sub: str | None = None, foot: str | None = None) -> Path:
    """Two laps replayed on one map. The verdict uses the official lap times only."""
    P.set_event(p)
    A = {k: np.array(v, float) if isinstance(v, list) else v for k, v in a.items()}
    B = {k: np.array(v, float) if isinstance(v, list) else v for k, v in b.items()}
    c = _card(p)
    _hook(c, hook, sub or f"{A['code']} {A['year']} vs {B['code']} {B['year']}, official pole times")
    ax = _track(c, [0.08, 0.40, 0.84, 0.30], A["x"], A["y"], lw=9)
    ca, cb = A.get("color") or P.CYAN, B.get("color") or P.GOLD
    if ca == cb:
        cb = P.GOLD
    da, = ax.plot([], [], "o", ms=18, color=ca, mec=P.TEXT, mew=2, zorder=3)
    db, = ax.plot([], [], "o", ms=18, color=cb, mec=P.TEXT, mew=2, zorder=3)
    c.text(0.30, 0.355, f"{A['code']} {A['year']}", 24, color=ca, weight=600)
    c.text(0.70, 0.355, f"{B['code']} {B['year']}", 24, color=cb, weight=600)
    ta = c.text(0.30, 0.31, "", 34, weight=200)
    tb = c.text(0.70, 0.31, "", 34, weight=200)
    _tyre_chip(c, 0.22, 0.275, A.get("compound"))
    _tyre_chip(c, 0.62, 0.275, B.get("compound"))
    verdict = c.text(0.5, 0.215, "", 26, color=P.GOLD, weight=500)
    _foot(c, foot or "Lap times: official classification (Jolpica). Positions: OpenF1 telemetry")
    r = Reel(out)
    lap = max(A["lap_s"], B["lap_s"])
    n = int(14 * FPS)
    for i in range(n + 1):
        t = lap * i / n
        for L, d, tt in ((A, da, ta), (B, db, tb)):
            tl = min(t, L["lap_s"])
            d.set_data([np.interp(tl, L["t"], L["x"])], [np.interp(tl, L["t"], L["y"])])
            tt.set_text(_clock(tl))
        r.add(c.fig)
    g = B["lap_s"] - A["lap_s"]
    faster = A if g > 0 else B
    verdict.set_text(f"{faster['code']} {faster['year']} quicker by {abs(g):.3f} s")
    r.add(c.fig, int(3.5 * FPS))
    plt.close(c.fig)
    return r.close()



# ---------------------------------------------------------------- new animated formats (Michel, 20 Nov: fewer look alike
# ghost laps; simple, mesmerizing loops from the telemetry)

SPEED_CMAP = ["#1E3A8A", "#2563EB", "#00E5FF", "#10B981", "#F5C542", "#FF3D8B"]   # slow to fast


def _speed_colors(v: np.ndarray, lo: float = 60.0, hi: float = 345.0) -> np.ndarray:
    from matplotlib.colors import LinearSegmentedColormap
    cm = LinearSegmentedColormap.from_list("spd", SPEED_CMAP)
    return cm(np.clip((v - lo) / (hi - lo), 0, 1))


def _fine(L: dict, n: int = 1400) -> dict:
    """Resample a lap on an even time grid so the head moves smoothly between 240 ms car samples."""
    t = np.linspace(0, L["t"][-1], n)
    return {k: np.interp(t, L["t"], L[k]) for k in ("x", "y", "speed", "dist")} | {"t": t}


def speed_ribbon(p, lap: dict, out: Path, hook: list[str], sub: str, src: str = SRC_TEL, target_s: float = 12.0) -> Path:
    """The track draws itself as one glowing ribbon coloured by speed. One number moves: the speed.
    Ends on the full ribbon with the top and lowest speed pinned where they happen."""
    from matplotlib.collections import LineCollection
    P.set_event(p)
    L = {k: np.array(v, float) if isinstance(v, list) else v for k, v in lap.items()}
    F = _fine(L)
    c = _card(p)
    _hook(c, hook, sub)
    ax = _track(c, [0.06, 0.30, 0.88, 0.40], L["x"], L["y"], lw=10)
    pts = np.column_stack([F["x"], F["y"]])
    seg = np.stack([pts[:-1], pts[1:]], axis=1)
    col = _speed_colors((F["speed"][:-1] + F["speed"][1:]) / 2)
    glow = LineCollection([], linewidths=22, colors=[], alpha=0.18, capstyle="round", zorder=2)
    core = LineCollection([], linewidths=8, colors=[], capstyle="round", zorder=3)
    ax.add_collection(glow), ax.add_collection(core)
    head, = ax.plot([], [], "o", ms=20, color=P.TEXT, mec=P.EV, mew=4, zorder=5)
    spd = c.text(0.5, 0.262, "", 96, weight=200)
    unit = c.text(0.5, 0.218, "KM/H", 14, color=P.MUTED, weight=600, track=True)
    clock = c.text(0.5, 0.195, "", 22, color=P.MUTED, weight=300)
    _foot(c, src)
    r = Reel(out)
    n = int(target_s * FPS)
    for i in range(n + 1):
        j = max(1, int(round((len(seg)) * i / n)))
        glow.set_segments(seg[:j]), glow.set_color(col[:j])
        core.set_segments(seg[:j]), core.set_color(col[:j])
        k = min(j, len(F["t"]) - 1)
        head.set_data([F["x"][k]], [F["y"][k]])
        head.set_markeredgecolor(col[min(k, len(col) - 1)])
        spd.set_text(f"{F['speed'][k]:.0f}")
        spd.set_color(col[min(k, len(col) - 1)])
        clock.set_text(_clock(min(L["lap_s"], F["t"][k])))
        r.add(c.fig)
    head.set_data([], [])
    hi, lo = int(np.argmax(L["speed"])), int(np.argmin(L["speed"][5:-5])) + 5
    for q, lbl in ((hi, "TOP"), (lo, "LOWEST")):
        ax.plot([L["x"][q]], [L["y"][q]], "o", ms=14, color=P.TEXT, zorder=6)
        ax.annotate(f"{lbl} {L['speed'][q]:.0f}", (L["x"][q], L["y"][q]), xytext=(0, 26), textcoords="offset points",
                    ha="center", fontsize=17, color=P.TEXT, family=P.FONT, weight=600, zorder=7)
    spd.set_text(L.get("official") or _clock(L["lap_s"]))
    spd.set_color(P.GOLD)
    unit.set_text("")
    clock.set_text(f"{L['code']}  {L.get('label', '')}".strip())
    r.add(c.fig, int(3.0 * FPS))
    plt.close(c.fig)
    return r.close()


def delta_map(p, a: dict, b: dict, out: Path, hook: list[str] | None, sub: str, official: tuple[float, float],
              n_sec: int = 25, src: str = "Lap times: official timing. Mini sectors: OpenF1 telemetry") -> Path:
    """Two laps, one map, no dots racing: a single runner paints each of n_sec mini sectors in the colour of the
    driver who was quicker there. The gap counter runs underneath; it ends on the official gap and the tally."""
    from matplotlib.collections import LineCollection
    P.set_event(p)
    A = {k: np.array(v, float) if isinstance(v, list) else v for k, v in a.items()}
    B = {k: np.array(v, float) if isinstance(v, list) else v for k, v in b.items()}
    ca, cb = A.get("color") or P.CYAN, B.get("color") or P.GOLD
    if ca.lower() == cb.lower():
        cb = P.GOLD
    # both laps on A's racing line (windowed nearest point projection, as in q_board), 1200 points
    tf = np.linspace(0, A["t"][-1], 2000)
    rx_f, ry_f = np.interp(tf, A["t"], A["x"]), np.interp(tf, A["t"], A["y"])
    grid = np.linspace(0, 1, 1200)
    TT = []
    for L in (A, B):
        s_, Ltot = _along(rx_f, ry_f, L["x"], L["y"], L["t"] / L["t"][-1])
        u, keep = np.unique(s_, return_index=True)
        TT.append(np.interp(grid * Ltot, u, L["t"][keep]))
    from numpy.lib.stride_tricks import sliding_window_view
    g = TT[1] - TT[0]
    g = np.median(sliding_window_view(np.pad(g, 60, mode="edge"), 121), axis=1)
    g = np.convolve(np.pad(g, 10, mode="edge"), np.ones(21) / 21, mode="valid")
    s0 = int(0.04 * len(g))
    g[:s0] = np.linspace(0, g[s0], s0)
    g = g + ((official[1] - official[0]) - g[-1]) * np.clip((grid - 0.9) / 0.1, 0, 1)
    gap = g                                                                 # > 0: A ahead
    fin = np.linspace(0, len(rx_f) - 1, len(grid)).astype(int)
    x, y = rx_f[fin], ry_f[fin]
    d = grid
    edges = np.linspace(0, len(d) - 1, n_sec + 1).astype(int)
    win = [ca if gap[e1] - gap[e0] > 0 else cb for e0, e1 in zip(edges[:-1], edges[1:])]
    pts = np.column_stack([x, y])
    seg = np.stack([pts[:-1], pts[1:]], axis=1)
    segcol = np.empty(len(seg), dtype=object)
    for k, (e0, e1) in enumerate(zip(edges[:-1], edges[1:])):
        segcol[e0:e1] = win[k]
    if hook is None:                                       # anticipation (Michel, 21 Nov): the biggest lead, then the question
        k = int(np.argmax(np.abs(gap[: int(0.9 * len(gap))])))
        who = A["code"] if gap[k] >= 0 else B["code"]
        hook = [f"{who} {abs(gap[k]):.2f} s up", "Can he hold it?"]
    c = _card(p)
    _hook(c, hook, sub)
    ax = _track(c, [0.06, 0.33, 0.88, 0.37], A["x"], A["y"], lw=10)
    core = LineCollection([], linewidths=10, colors=[], capstyle="butt", zorder=3)
    ax.add_collection(core)
    head, = ax.plot([], [], "o", ms=16, color=P.TEXT, zorder=5)
    # each driver's own lap clock at this point of the lap (Michel, 21 Nov: the timers are the lap times; the track
    # highlight alone shows who is quicker where, no mini sector counter)
    c.text(0.30, 0.315, A["code"], 30, color=ca, weight=600)
    c.text(0.70, 0.315, B["code"], 30, color=cb, weight=600)
    na, nb = c.text(0.30, 0.272, "", 44, weight=200), c.text(0.70, 0.272, "", 44, weight=200)
    lead = c.text(0.5, 0.215, "", 30, weight=300)
    clk_a = TT[0] * official[0] / TT[0][-1]
    _foot(c, src)
    r = Reel(out)
    n = int(12 * FPS)
    for i in range(n + 1):
        j = max(1, int(round(len(seg) * i / n)))
        core.set_segments(seg[:j]), core.set_color(list(segcol[:j]))
        head.set_data([x[min(j, len(x) - 1)]], [y[min(j, len(y) - 1)]])
        q = min(j, len(gap) - 1)
        na.set_text(_clock(clk_a[q]))
        nb.set_text(_clock(clk_a[q] + gap[q]))
        r.add(c.fig)
    head.set_data([], [])
    g = official[1] - official[0]
    na.set_text(_clock(official[0])), nb.set_text(_clock(official[1]))
    (na if g >= 0 else nb).set_color(P.GOLD)
    lead.set_text(f"{A['code'] if g >= 0 else B['code']} by {abs(g):.3f} s, official")
    lead.set_color(P.GOLD)
    r.add(c.fig, int(3.0 * FPS))
    plt.close(c.fig)
    return r.close()


def _lap_stats(L: dict) -> dict:
    """Share of lap time at full throttle (98% or more) and on the brake, and the top speed (OpenF1 car data)."""
    dt = np.diff(L["t"], append=L["t"][-1])
    tot = max(float(dt.sum()), 1e-6)
    return {"full": float(dt[L["throttle"] >= 98].sum() / tot * 100), "brake": float(dt[L["brake"] > 0].sum() / tot * 100),
            "top": float(L["speed"].max())}


def _along(ref_x, ref_y, x, y, frac=None, win: float = 0.08) -> tuple[np.ndarray, float]:
    """Distance along the reference racing line of each point, by nearest point projection inside a window around
    where the car should be (its share of lap time), so parts of the circuit that run close to each other cannot
    capture it. Robust to the drift of speed integrated distance between cars. Monotonic."""
    s_ref = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(ref_x), np.diff(ref_y)))])
    N, L = len(ref_x), s_ref[-1]
    frac = np.linspace(0, 1, len(x)) if frac is None else frac
    out = np.empty(len(x))
    w = int(win * N)
    for q in range(len(x)):
        c0 = int(frac[q] * (N - 1))
        a, b = max(0, c0 - w), min(N, c0 + w + 1)
        out[q] = s_ref[a + int(np.argmin((ref_x[a:b] - x[q]) ** 2 + (ref_y[a:b] - y[q]) ** 2))]
    out[0] = 0.0
    out[-1] = L
    return np.maximum.accumulate(out), L


def gap_tag(g: float) -> str:
    """Gap to the leader on screen without a minus sign (Michel: say who was faster): +0.16 behind, ↑0.06 ahead
    (the board's axis reads "up = ahead"; "AHEAD" in words ran off the right edge)."""
    return f"\u2191{abs(g):.2f}" if round(g, 2) < 0 else f"+{abs(g):.2f}"


def q_board(p, laps: list[dict], official: list[float], out: Path, hook: list[str], sub: str,
            src: str = "Lap times: official timing. Throttle, brake, speed, mini sectors: OpenF1 telemetry", n_sec: int = 25) -> Path:
    """Top laps of a session on one board (Michel's favourite format, 20 Nov). The gap to the fastest lap draws
    itself across the lap, the map paints each mini sector in the colour of the quickest driver through it, and each
    driver's row fills in: full throttle share, braking share, top speed. Laps are aligned on the fastest lap's line
    (nearest point projection), so the gap is real, and the board ends on the official gaps."""
    P.set_event(p)
    Ls = [{k: np.array(v, float) if isinstance(v, list) else v for k, v in l.items()} for l in laps]
    used, cols = set(), []
    for L in Ls:                                                  # teammates share a colour: second one goes white
        cc = (L.get("color") or P.CYAN).lower()
        cols.append(P.TEXT if cc in used else cc)
        used.add(cc)
    ref = Ls[0]
    tf = np.linspace(0, ref["t"][-1], 2000)                       # reference line, finely resampled
    rx_f, ry_f = np.interp(tf, ref["t"], ref["x"]), np.interp(tf, ref["t"], ref["y"])
    grid = np.linspace(0, 1, 900)
    T = []
    for L in Ls:                                                  # time at each point of the fastest lap's line
        s_, Ltot = _along(rx_f, ry_f, L["x"], L["y"], L["t"] / L["t"][-1])
        u, keep = np.unique(s_, return_index=True)
        T.append(np.interp(grid * Ltot, u, L["t"][keep]))
    from numpy.lib.stride_tricks import sliding_window_view
    gaps = []
    for t in T:
        g = t - T[0]
        # median over 10% of the lap removes short location glitches (one car's position stream can lag its car
        # data for a few seconds), then a light mean smooths the 240 ms sampling
        g = np.median(sliding_window_view(np.pad(g, 45, mode="edge"), 91), axis=1)
        g = np.convolve(np.pad(g, 7, mode="edge"), np.ones(15) / 15, mode="valid")
        s0 = int(0.04 * len(g))                                   # lap start: timing offsets, not driving
        g[:s0] = np.linspace(0, g[s0], s0)
        g[-1] = 0.0
        gaps.append(g)
    for k in range(1, len(gaps)):                                 # finish on the official gap
        gaps[k] = gaps[k] + (official[k] - official[0] - gaps[k][-2]) * np.clip((grid - 0.9) / 0.1, 0, 1)
        gaps[k][-1] = official[k] - official[0]
    hi = max(0.1, max(float(g.max()) for g in gaps)) * 1.18
    lo = min(-0.05, min(float(g.min()) for g in gaps)) * 1.25
    fin = np.linspace(0, len(rx_f) - 1, len(grid)).astype(int)
    rx, ry = rx_f[fin], ry_f[fin]
    c = _card(p)
    _hook(c, hook, sub, y0=0.83)
    # map, one stroke per mini sector in the quickest driver's colour
    mp = _track(c, [0.14, 0.60, 0.72, 0.125], ref["x"], ref["y"], lw=11)
    edges = np.linspace(0, len(grid) - 1, n_sec + 1).astype(int)
    best = [int(np.argmin([t[e1] - t[e0] for t in T])) for e0, e1 in zip(edges[:-1], edges[1:])]
    strokes = [mp.plot([], [], color=cols[b], lw=9, solid_capstyle="round", zorder=3)[0] for b in best]
    dot, = mp.plot([], [], "o", ms=14, color=P.TEXT, mec=P.EV, mew=3, zorder=5)
    c.text(0.5, 0.588, f"MAP: QUICKEST THROUGH EACH OF {n_sec} MINI SECTORS", 11, color=P.MUTED, weight=600, track=True)
    # gap chart
    c.text(0.08, 0.555, f"GAP TO {Ls[0]['code']} ACROSS THE LAP, SECONDS  (UP = AHEAD)", 12, color=P.MUTED, weight=600, ha="left", track=True)
    ax = c.fig.add_axes([0.08, 0.375, 0.76, 0.17])
    ax.set_xlim(0, 1), ax.set_ylim(hi, lo)                        # behind = down
    ax.axis("off")
    step = 0.1 if hi < 0.6 else 0.25 if hi < 1.5 else 0.5
    for gl in np.arange(step, hi, step):
        ax.axhline(gl, color="#1A2130", lw=1, zorder=0)
    ax.axhline(0, color=cols[0], lw=3, alpha=0.9, zorder=1)
    lines = [ax.plot([], [], color=cc, lw=3.5, solid_capstyle="round", zorder=2)[0] for cc in cols[1:]]
    tags = [c.text(0.86, 0.5, "", 16, color=cc, weight=600, ha="left") for cc in cols]
    tags[0].set_text(Ls[0]["code"])

    def _tag_y(vals):                                             # data -> figure y, then push apart (min 0.016)
        ys = [0.375 + 0.17 * (hi - v) / (hi - lo) for v in vals]
        order = sorted(range(len(ys)), key=lambda q: -ys[q])
        for a, b in zip(order, order[1:]):
            if ys[a] - ys[b] < 0.016:
                ys[b] = ys[a] - 0.016
        return ys
    st = [_lap_stats(L) for L in Ls]
    rows = []
    y0 = 0.335
    for h, xh in (("LAP", 0.25), ("FULL THROTTLE", 0.47), ("BRAKING", 0.67), ("TOP KM/H", 0.86)):
        c.text(xh, y0, h, 11, color=P.MUTED, weight=600, track=True)
    for k, (L, cc) in enumerate(zip(Ls, cols)):
        y = y0 - 0.032 - k * 0.033
        c.text(0.10, y, L["code"], 24, color=cc, weight=600, ha="left")
        g = official[k] - official[0]
        c.text(0.25, y, _clock(official[k]) if k == 0 else f"+{g:.3f}", 20, weight=300)
        rows.append([c.text(x_, y, "", 20, weight=300) for x_ in (0.47, 0.67, 0.86)])
    _foot(c, src)
    r = Reel(out)
    n = int(13 * FPS)
    for i in range(n + 1):
        j = max(2, int(len(grid) * i / n))
        for ln, g in zip(lines, gaps[1:]):
            ln.set_data(grid[:j], g[:j])
        ys = _tag_y([0.0] + [g[j - 1] for g in gaps[1:]])
        for k, tg in enumerate(tags):
            tg.set_y(ys[k])
            if k:
                tg.set_text(f"{L_code(Ls, k)} {gap_tag(gaps[k][j - 1])}")
        for q, (e0, e1) in enumerate(zip(edges[:-1], edges[1:])):
            hi_ = min(j, e1 + 1)
            strokes[q].set_data(rx[e0:hi_], ry[e0:hi_]) if hi_ > e0 + 1 else strokes[q].set_data([], [])
        dot.set_data([rx[j - 1]], [ry[j - 1]])
        for k, L in enumerate(Ls):                                # stats so far on this lap
            m = L["t"] <= T[k][j - 1]
            if m.sum() > 2:
                s_ = _lap_stats({kk: L[kk][m] for kk in ("t", "throttle", "brake", "speed")})
                for tx, v in zip(rows[k], (f"{s_['full']:.0f}%", f"{s_['brake']:.0f}%", f"{s_['top']:.0f}")):
                    tx.set_text(v)
        r.add(c.fig)
    dot.set_data([], [])
    ys = _tag_y([0.0] + [official[k] - official[0] for k in range(1, len(Ls))])
    for k, tg in enumerate(tags):
        tg.set_y(ys[k])
        if k:
            tg.set_text(f"{L_code(Ls, k)} +{official[k] - official[0]:.3f}")
    for k in range(len(Ls)):
        for tx, v in zip(rows[k], (f"{st[k]['full']:.1f}%", f"{st[k]['brake']:.1f}%", f"{st[k]['top']:.0f}")):
            tx.set_text(v)
    r.add(c.fig, int(3.5 * FPS))
    plt.close(c.fig)
    return r.close()


def strength_data(laps: list[dict], skip: tuple[float, float] = (2.0, 2.0)) -> dict:
    """Where each car is strong, from each car's own car data clock only (no cross car position matching, whose
    per car latency can reach 0.5 s). Corners: speed minima under 150 km/h after a braking zone, one per 4% of the
    lap, matched within 1.2% of the lap; corner complexes with two minima (skip window) are left out because cars
    bottom out at different points there. Apex time and speed by a parabola through 3 samples, brake onset between
    samples. Returns per driver: segment times between corners, apex speeds, brake onset metres before the apex,
    top speed; plus corner lap fractions on the reference (first) lap."""
    Ls = [{k: np.array(v, float) if isinstance(v, list) else v for k, v in l.items()} for l in laps]
    ref = Ls[0]
    fr = lambda L, i: L["dist"][i] / L["dist"][-1]
    v = ref["speed"]
    mins = [i for i in range(2, len(v) - 2) if v[i] <= v[i - 1] and v[i] <= v[i + 1] and v[i] < 150
            and not skip[0] < fr(ref, i) < skip[1]]
    keep = []
    for i in sorted(mins, key=lambda i: v[i]):
        if all(abs(fr(ref, i) - fr(ref, j)) > 0.04 for j in keep):
            keep.append(i)
    keep = sorted(keep, key=lambda i: fr(ref, i))
    # complexes after the skip window that are still ambiguous: keep only corners whose minimum is unique
    fa = [fr(ref, i) for i in keep]

    def vmin(L, i):
        t, sp = L["t"][i - 1:i + 2], L["speed"][i - 1:i + 2]
        a, b, c = np.polyfit(t, sp, 2)
        tm = float(np.clip(-b / (2 * a), t[0], t[-1])) if a > 0 else float(L["t"][i])
        return tm, float(np.polyval([a, b, c], tm)), float(np.interp(tm, L["t"], L["dist"]))
    out = {}
    for L in Ls:
        f = L["dist"] / L["dist"][-1]
        idx = []
        for x in fa:
            w = np.where(np.abs(f - x) < 0.012)[0]
            idx.append(int(w[np.argmin(L["speed"][w])]))
        ap = [vmin(L, i) for i in idx]
        brk = []
        for i, (_, _, dm) in zip(idx, ap):
            j = i
            while j > 1 and not (L["brake"][j] > 0 and L["brake"][j - 1] == 0):
                j -= 1
            brk.append(dm - (L["dist"][j] + L["dist"][j - 1]) / 2)
        t = [0.0] + [a[0] for a in ap] + [float(L["lap_s"])]
        out[L["code"]] = {"seg": np.diff(t).tolist(), "apex": [a[1] for a in ap], "brk": brk, "top": float(L["speed"].max())}
    # clean corners: no other minimum under 150 km/h within 3% of the lap at a similar speed (complexes such as
    # Las Vegas T7 to T9 and T14 to T16, where cars bottom out at different points)
    allmins = [i for i in range(2, len(v) - 2) if v[i] <= v[i - 1] and v[i] <= v[i + 1] and v[i] < 150]
    clean = [k for k, i in enumerate(keep)
             if not any(j != i and abs(fr(ref, j) - fr(ref, i)) < 0.03 and abs(v[j] - v[i]) < 12 for j in allmins)]
    return {"fa": fa, "out": out, "codes": [L["code"] for L in Ls], "clean": clean}


# turn names of the corner minima strength_data finds, keyed by (GP title, number of minima found)
CORNER_NAMES = {("LAS VEGAS", 5): ["T1", "T5", "T7", "T12", "T14"]}


INCIDENTS_ON_REELS = False                     # race control incident markers off (Michel, 21 Nov); standalone later
RACE_PACE_TEAMS = {("LAS VEGAS", 2026): ["Mercedes", "Red Bull", "Ferrari"],
                   # top three teams of the race (PlanetF1 and Sky Sports results, 29 Nov 2026): Mercedes P1 P2,
                   # McLaren P3 P5, Red Bull P4 P8; Ferrari P6 P7
                   ("LUSAIL", 2026): ["Mercedes", "McLaren", "Red Bull"],
                   # top three teams of the race (formula1.com race report and GrandPrix.com race notes, 6 Dec 2026):
                   # Red Bull P1 P8, McLaren P2 P4, Mercedes P3 P5; Ferrari P6 P7
                   ("YAS MARINA", 2026): ["Red Bull", "McLaren", "Mercedes"]}
# context a pace comparison must carry, checked in two outlets (formula1.com and Autosport race reports, 29 Nov 2026)
# Checked context for the stint by stint duel (Michel, 29 Nov). Sources: formula1.com race report (debris trapped in
# Russell's floor from lap 2; stop at the end of lap 34 took more than 10 s, the team could not retrieve all of it),
# The Race (debris from lap two onwards), Sky Sports (Mercedes think it cost him nearly a second a lap; not all of it
# could be removed). The material is reported differently (polystyrene, ESPN; carbon fibre, The Race): not named.
PACE_STORY = {("LUSAIL", 2026, frozenset(("RUS", "ANT"))): {
    "hook": ["Debris in Russell's floor.", "How much did it cost him?"],
    "stop": {"code": "RUS", "lap": 34, "text": "RUS STOP:\nDEBRIS REMOVAL TRIED"},
    "facts": ["🔎 From lap 2, debris was trapped in Russell's floor (formula1.com, The Race).",
              "🛠️ At his second stop, end of lap 34, Mercedes spent more than 10 s trying to pull it out, and could not "
              "remove all of it (formula1.com, Sky Sports). Mercedes estimate the damage cost him nearly a second a lap (Sky Sports)."],
    "question": "🤔 How much of that gap was the debris, and how much was Antonelli?"}}
PACE_DUEL_NOTES = {("LUSAIL", 2026, frozenset(("RUS", "ANT"))):
                   "🔎 Russell raced with aero damage: debris caught in his floor from lap 2 (formula1.com, Autosport)."}
STRENGTH_HOOKS = {"strengths_q_ant_rus_lec_ham": ["Ferrari: 346 km/h.", "Still 0.7 s down on the Strip"]}
STRENGTH_ROWS = {"strengths_q_ant_rus_lec_ham": ("strip", "top", "apex")}
Q_EXTRA_SESSION = {("LAS VEGAS", 2026): {"LEC": "Q1", "HAM": "Q2"}}   # which part of qualifying Q_EXTRA's laps came from


def strength_caption(p, D: dict, cn: list[str], what: str | None = None, strip: bool = False,
                     sessions: dict | None = None) -> list[str]:
    """Caption blocks built from the same numbers as the Reel."""
    from .captions import drv
    O, codes, ck = D["out"], D["codes"], D["clean"]
    top = sorted(codes, key=lambda c_: -O[c_]["top"])
    apex = {c_: float(np.mean([O[c_]["apex"][k] for k in ck])) for c_ in codes}
    brk = {c_: float(np.mean([O[c_]["brk"][k] for k in ck])) for c_ in codes}
    fastc, latest, early = max(apex, key=apex.get), min(brk, key=brk.get), max(brk, key=brk.get)
    where = ", ".join(cn[k] for k in ck)
    extra = []
    if strip:
        last = [0.0] + D["fa"]
        cut = D["fa"][ck[-1]]
        st = {c_: sum(s_ for s_, lo in zip(O[c_]["seg"], last) if lo >= cut - 1e-9) for c_ in codes}
        b_ = min(st, key=st.get)
        extra.append(f"⏱️ {cn[ck[-1]]} to the line: {drv(b_, p.colors)} quickest; " + ", ".join(
            f"{drv(c_, p.colors)} +{st[c_] - st[b_]:.2f} s" for c_ in sorted(codes, key=st.get) if c_ != b_) + ".")
    if sessions:
        extra.append("🕒 Best laps from different parts of qualifying (" + ", ".join(f"{c_} {s_}" for c_, s_ in sessions.items())
                     + "): the track gets quicker through a session, so part of the gap is track, not car.")
    return [f"🧭 Where each car is strong, {p.title.title()} " + (f"qualifying, {what}:" if what else f"Q3, the top {len(codes)} laps:"),
            *extra,
            "🚀 Straight line: " + ", ".join(f"{drv(c_, p.colors)} {O[c_]['top']:.0f}" for c_ in top) + " km/h top speed.",
            f"🌀 Slow corners ({where}): {drv(fastc, p.colors)} carries {apex[fastc]:.0f} km/h on average at the apex, "
            f"{drv(codes[0], p.colors)} {apex[codes[0]]:.0f}.",
            f"🛑 Braking: {drv(latest, p.colors)} starts braking {brk[latest]:.0f} m before the apex, {drv(early, p.colors)} {brk[early]:.0f} m. "
            "Arrive faster, brake earlier.",
            "📐 Telemetry: OpenF1, each car on its own clock. Corner complexes left out where cars bottom out at different points.",
            "💬 Straight line speed or corners: which wins the race? Tell us below."]


def strengths(p, laps: list[dict], official: list[float], out: Path, hook: list[str], sub: str, corners: list[str],
              keep_corners: list[int] | None = None, rows_spec: tuple = ("top", "apex", "brake"), src: str = "Speeds, braking: OpenF1 telemetry. Section times: each car's own clock") -> Path:
    """Where each car is strong, displayed simply: the lap splits into sections between the clean corners, each
    painted in the colour of the quickest car there, with its margin over the next car underneath; then three rows
    fill in (straight line, slow corners, braking), best in gold."""
    P.set_event(p)
    D = strength_data(laps)
    Ls = [{k: np.array(v, float) if isinstance(v, list) else v for k, v in l.items()} for l in laps]
    used, cols = set(), {}
    for L in Ls:                                                  # team mate: a lighter shade of the team colour
        cc = (L.get("color") or P.CYAN).lower()
        if cc in used:
            rgb = [int(cc[k:k + 2], 16) for k in (1, 3, 5)]
            cc = "#" + "".join(f"{int(v + (255 - v) * 0.55):02x}" for v in rgb)
        cols[L["code"]] = cc
        used.add((L.get("color") or P.CYAN).lower())
    O, codes = D["out"], D["codes"]
    keep_corners = D["clean"] if keep_corners is None else keep_corners
    # sections between the kept corners only (merge across dropped ones)
    bounds = [0.0] + [D["fa"][k] for k in keep_corners] + [1.0]
    secs = []
    for a_, b_ in zip(bounds[:-1], bounds[1:]):
        tt = {c: sum(s for s, lo in zip(O[c]["seg"], [0.0] + D["fa"]) if a_ - 1e-9 <= lo < b_ - 1e-9) for c in codes}
        best = min(tt, key=tt.get)
        second = sorted(tt.values())[1]
        secs.append((a_, b_, best, second - tt[best]))
    ref = Ls[0]
    fr = ref["dist"] / ref["dist"][-1]
    c = _card(p)
    _hook(c, hook, sub, y0=0.83)
    mp = _track(c, [0.16, 0.605, 0.68, 0.13], ref["x"], ref["y"], lw=11)
    strokes = []
    for a_, b_, best, mg in secs:
        strokes.append(mp.plot([], [], color=cols[best], lw=10, solid_capstyle="round", zorder=3)[0])
    names = ["START"] + [corners[k] for k in keep_corners] + ["LINE"]
    chips = []
    w = 0.84 / len(secs)
    for k, (a_, b_, best, mg) in enumerate(secs):
        x = 0.08 + w * (k + 0.5)
        c.text(x, 0.585, f"{names[k]} TO {names[k + 1]}", 11, color=P.MUTED, weight=600, track=True)
        chips.append(c.text(x, 0.563, "", 17, color=cols[best], weight=700))
    ck = list(keep_corners)
    last = [0.0] + D["fa"]
    k_last = D["fa"].index(D["fa"][ck[-1]])
    strip = {cc: sum(s_ for s_, lo in zip(O[cc]["seg"], last) if lo >= D["fa"][ck[-1]] - 1e-9) for cc in codes}
    sbest = min(strip.values())
    lib = {"top": ("STRAIGHT LINE", "top speed, km/h", {cc: O[cc]["top"] for cc in codes}, "{:.0f}", True),
           "strip": (f"{corners[ck[-1]]} TO THE LINE", "time lost to the quickest here, seconds",
                     {cc: strip[cc] - sbest for cc in codes}, "+{:.2f}", False),
           "apex": ("SLOW CORNERS", "minimum speed at " + ", ".join(corners[k] for k in ck) + ", km/h",
                    {cc: float(np.mean([O[cc]["apex"][k] for k in ck])) for cc in codes}, "{:.0f}", True),
           "brake": ("BRAKING", "starts braking, metres before the apex (less = later)",
                     {cc: float(np.mean([O[cc]["brk"][k] for k in ck])) for cc in codes}, "{:.0f} m", False)}
    rows = [lib[r] for r in rows_spec]
    y = 0.525
    bars = []
    for title, subt, vals, fmt, hi_good in rows:
        c.text(0.08, y, title, 17, color=P.TEXT, weight=700, ha="left", track=True)
        c.text(0.08, y - 0.016, subt, 12, color=P.MUTED, weight=400, ha="left")
        best = (max if hi_good else min)(vals, key=vals.get)
        lo_, hi_ = min(vals.values()), max(vals.values())
        for k, cc in enumerate(codes):
            yy = y - 0.036 - k * 0.018
            c.text(0.08, yy, cc, 15, color=cols[cc], weight=700, ha="left")
            nrm = (vals[cc] - lo_) / (hi_ - lo_ + 1e-9) if hi_good else (hi_ - vals[cc]) / (hi_ - lo_ + 1e-9)
            frac = 0.55 + 0.45 * nrm
            r = plt.Rectangle((0.18, yy - 0.005), 0.0, 0.010, transform=c.fig.transFigure, fc=cols[cc], alpha=0.9)
            c.fig.add_artist(r)
            tx = c.text(0.90, yy, "", 15, color=P.GOLD if cc == best else P.TEXT, weight=700 if cc == best else 300, ha="right")
            bars.append((r, frac, tx, fmt.format(vals[cc]), len(bars) // len(codes)))
        y -= 0.036 + len(codes) * 0.018 + 0.016
    _foot(c, src)
    r_ = Reel(out)
    n1 = int(6 * FPS)
    for i in range(n1 + 1):                                       # sections paint one after another
        pos = i / n1
        for (a_, b_, best, mg), st, lb in zip(secs, strokes, chips):
            m = (fr >= a_) & (fr <= min(b_, max(a_, pos)))
            st.set_data(ref["x"][m], ref["y"][m])
            lb.set_text(f"{best} {mg:.2f} s" if pos >= b_ else "")
        r_.add(c.fig)
    for lb, (a_, b_, best, mg) in zip(chips, secs):
        lb.set_text(f"{best} {mg:.2f} s")
    n2 = int(4.5 * FPS)
    for i in range(n2 + 1):                                       # rows fill in, one after another
        for rect, frac, tx, val, row in bars:
            e = _ease((i / n2) * 3 - row)
            rect.set_width(0.60 * frac * e)
            tx.set_text(val if e >= 1 else "")
        r_.add(c.fig)
    r_.add(c.fig, int(4 * FPS))
    plt.close(c.fig)
    return r_.close()


def _spread(tags, top, gap_frac: float = 0.045):
    """Push line end labels apart vertically (data units) so they never overlap."""
    order = sorted(range(len(tags)), key=lambda q: tags[q].get_position()[1])
    min_d = top * gap_frac
    last = None
    for q in order:
        x, y = tags[q].get_position()
        if last is not None and y - last < min_d:
            y = last + min_d
            tags[q].set_position((x, y))
        last = y


def race_trace(p, rows: list[dict], laps: int, out: Path, hook: list[str], sub: str, final: dict[str, str],
               src: str = "Gaps: official lap timing. Pit stops: official timing", mark: str | None = None,
               ref: str | None = None, events: list | None = None, box: tuple | None = None) -> Path:
    """The race in one chart (Michel, 21 Nov): each driver's gap to the leader draws itself lap by lap, pit stops
    pop as dots, a big lap counter ticks, and it ends on the official finishing gaps. rows: [{code, color,
    gaps: seconds behind the leader at the end of each lap (len laps), pits: [lap numbers]}], leader first.
    ref: measure every gap to this driver instead of the leader (gap to the winner, FDataAnalysis reference sent by
    Michel, 6 Dec): his line is flat, cars ahead of him sit above it, labels say AHEAD or BEHIND (no minus signs).
    events: [(lap, label)] dashed lines that appear when the film reaches them; box: (first lap, label) shades the
    laps from there to the flag."""
    P.set_event(p)
    used, cols = set(), []
    for r in rows:                                                # team mate: a lighter shade of the team colour
        cc = (r.get("color") or P.CYAN).lower()
        if cc in used:
            rgb = [int(cc[k:k + 2], 16) for k in (1, 3, 5)]
            cc = "#" + "".join(f"{int(v + (255 - v) * 0.55):02x}" for v in rgb)
        cols.append(cc)
        used.add((r.get("color") or P.CYAN).lower())
    G = [np.array(r["gaps"], float) for r in rows]
    ref_pits = []
    if ref:
        R0 = next(np.array(r["gaps"], float) for r in rows if r["code"] == ref)
        ref_pits = next(r.get("pits", []) for r in rows if r["code"] == ref)
        G = [g - R0 for g in G]
    def _pit_idx(pits, n):
        return [pp - 1 for pp in pits if 0 < pp <= n] + [pp for pp in pits if pp < n]
    racing = [np.delete(g, sorted(set(_pit_idx(r.get("pits", []), len(g)) + _pit_idx(ref_pits, len(g))))) for r, g in zip(rows, G)]
    top = max(5.0, float(np.nanmax([g.max() for g in racing])) * 1.15)   # scale on racing gaps; pit dips run off the bottom
    up = max(5.0, float(np.nanmax([(-g).max() for g in racing])) * 1.15) if ref else top * 0.04
    c = _card(p)
    _hook(c, hook, sub, y0=0.83)
    if mark:
        c.text(0.5, 0.712, mark, 13, color=P.GOLD, weight=700, track=True)
    ax = c.fig.add_axes([0.10, 0.30, 0.72, 0.39])
    ax.set_xlim(1, laps), ax.set_ylim(top, -up)                  # leader (or ref) on top, further back = lower
    ax.axis("off")
    step = 5 if max(top, up) < 40 else 10
    grid = np.arange(0, top, step) if not ref else np.concatenate([-np.arange(step, up, step)[::-1], np.arange(0, top, step)])
    for gl in grid:
        ax.axhline(gl, color="#1A2130", lw=1, zorder=0)
        lab = ("LEADER" if not ref else ref) if gl == 0 else (f"{gl:.0f}s" if not ref else f"{abs(gl):.0f}s {'BEHIND' if gl > 0 else 'AHEAD'}")
        ax.text(0.6, gl, lab, fontsize=11 if not ref else 9, color=P.MUTED, family=P.FONT, va="center", ha="right")
    ev_art = []
    for lap_e, lab_e in (events or []):
        ln_e = ax.axvline(lap_e, color=P.GOLD, lw=1.6, ls=(0, (4, 4)), zorder=1, visible=False)
        tx_e = ax.text(lap_e + laps * 0.01, -up * 0.92, lab_e, fontsize=11, color=P.GOLD, family=P.FONT, weight=700,
                       va="top", visible=False, zorder=6,        # above the traces (Barcelona 2026: pit spikes hid the H)
                       bbox=dict(boxstyle="square,pad=0.15", fc=getattr(P, "BG", "#0B0E14"), ec="none"))
        ev_art.append((lap_e, ln_e, tx_e))
    if box:
        bx = ax.axvspan(box[0], laps, color=P.GOLD, alpha=0.07, zorder=0, visible=False)
        bt = ax.text((box[0] + laps) / 2, top * 0.97, box[1], fontsize=12, color=P.GOLD, family=P.FONT, weight=700,
                     ha="center", va="bottom", visible=False)
    lines = [ax.plot([], [], color=cc, lw=3.5, solid_capstyle="round", zorder=3)[0] for cc in cols]
    tags = [ax.text(0, 0, "", fontsize=15, color=cc, family=P.FONT, weight=700, va="center") for cc in cols]
    dots = [ax.plot([], [], "o", ms=9, color=cc, mec=P.BG if hasattr(P, "BG") else "#0B0E14", mew=2, zorder=4)[0] for cc in cols]
    lap_t = c.text(0.5, 0.255, "", 48, weight=200)
    c.text(0.5, 0.222, "LAP", 13, color=P.MUTED, weight=600, track=True)
    _foot(c, src)
    r_ = Reel(out)
    n = int(13 * FPS)
    for i in range(n + 1):
        x = 1 + (laps - 1) * i / n
        k = int(np.floor(x))
        for r, g, ln, tg, dt in zip(rows, G, lines, tags, dots):
            xs = np.arange(1, k + 1)
            ys = g[:k]
            if k < laps:                                          # smooth head between laps
                xs = np.append(xs, x)
                ys = np.append(ys, g[k - 1] + (g[k] - g[k - 1]) * (x - k))
            ln.set_data(xs, ys)
            tg.set_position((xs[-1] + laps * 0.012, min(max(ys[-1], -up), top))), tg.set_text(r["code"])
            pl = [pp for pp in r.get("pits", []) if pp <= x]
            dt.set_data(pl, [g[pp - 1] for pp in pl])
        for lap_e, ln_e, tx_e in ev_art:
            ln_e.set_visible(x >= lap_e), tx_e.set_visible(x >= lap_e)
        if box:
            bx.set_visible(x >= box[0]), bt.set_visible(x >= box[0])
        _spread(tags, top + (up if ref else 0))
        lap_t.set_text(f"{min(k, laps)}/{laps}")
        r_.add(c.fig)
    for r, tg, g in zip(rows, tags, G):
        tg.set_position((laps * 1.012, min(max(g[-1], -up), top)))
        tg.set_text(f"{r['code']} {final.get(r['code'], '')}".strip())
    _spread(tags, top + (up if ref else 0))
    lap_t.set_text("FLAG")
    lap_t.set_color(P.GOLD)
    r_.add(c.fig, int(3.5 * FPS))
    plt.close(c.fig)
    return r_.close()


def official_final(p, RR: dict) -> None:
    """Official classification from the checked session report (penalties, official gaps): keep the top trace rows
    that match it and label them with the official gaps."""
    from .gp_facts import OFFICIAL_RACE_GAPS, SESSION_NEWS
    off = [it for it in SESSION_NEWS.get(p.title, {}).get(p.season, {}).get("R", []) if it.get("title", "").lower().startswith(("verstappen wins",)) or
           (it.get("standings") and "laps" in str(it["standings"][0][1]))]
    if not off and OFFICIAL_RACE_GAPS.get(p.title, {}).get(p.season):
        off = [OFFICIAL_RACE_GAPS[p.title][p.season]]   # highlight Reels of past rounds (Suzuka 2026: PIA +13.722, timing said 13.5)
    if not off:
        return
    st = off[0]["standings"]
    keep = []
    for r, (code_, gap_) in zip(RR["trace"], st):
        if r["code"] != code_:
            break
        keep.append(r)
    if len(keep) >= 3:
        RR["trace"] = keep
        RR["final"] = {code_: ("WIN" if i == 0 else gap_ + "s") for i, (code_, gap_) in enumerate(st[:len(keep)])}


def trace_winner_story(rows: list[dict], laps: int, ref: str) -> dict:
    """Numbers for the gap to the winner Reel: the ref driver's pit laps, the length of his final stint and his
    largest gap to the leader at a lap end in that final stint, away from his own pit laps (in lap and out lap).
    Earlier gaps mix in the other cars' stop timing (Yas Marina 2026: VER 15 s off the lead on lap 17 only because
    the leaders had not stopped yet), so the hook reads the deficit he had to close with the laps left."""
    r = next(q for q in rows if q["code"] == ref)
    g = np.array(r["gaps"], float)
    pits = sorted(r.get("pits", []))
    skip = {pp for pp in pits} | {pp + 1 for pp in pits} | {1}
    first = pits[-1] if pits else 1
    ok = [L for L in range(first, len(g) + 1) if L not in skip and np.isfinite(g[L - 1])]
    worst_lap = max(ok, key=lambda L: g[L - 1]) if ok else 1
    return {"pits": pits, "stint": laps - pits[-1] if pits else laps, "worst": float(g[worst_lap - 1]) if ok else 0.0,
            "worst_lap": int(worst_lap)}


def stop_summary(rows: list[dict], laps: int) -> str:
    """Pit stops of the finishers only (cars at most 3 laps down): a retired car's stops say nothing about strategy
    (Lusail 2026: "1 one stop, 20 two stop" counted ALO, who retired, and all 19 finishers stopped twice)."""
    fin = [len(r["stints"]) - 1 for r in rows if r["stints"] and r["stints"][-1][2] >= laps - 3]
    if not fin:
        return ""
    word = {0: "no stop", 1: "one stop", 2: "two stop", 3: "three stop"}
    groups = sorted(set(fin))
    if len(groups) == 1:
        k = groups[0]
        how = {0: "did not stop", 1: "stopped once", 2: "stopped twice"}.get(k, f"stopped {k} times")
        return f"All {len(fin)} finishers {how}"
    return ", ".join(f"{fin.count(k)} {word.get(k, f'{k} stop')}" for k in groups)


def tyre_stints(p, rows: list[dict], laps: int, out: Path, hook: list[str], sub: str,
                src: str = "Stints and compounds: official timing", mark: str | None = None) -> Path:
    """Every driver's race as one bar that grows lap by lap in the colour of the tyre on the car; pit stops are the
    joins. Ends on the count of one and two stoppers. rows: [{code, color, stints: [(compound, first lap, last lap)]}]."""
    from .gp_facts import COMPOUND_COLOR
    P.set_event(p)
    c = _card(p)
    _hook(c, hook, sub, y0=0.83)
    if mark:
        c.text(0.5, 0.712, mark, 13, color=P.GOLD, weight=700, track=True)
    n_r = len(rows)
    y_top, y_bot = 0.69, 0.31
    step = (y_top - y_bot) / max(n_r, 1)
    x0, x1 = 0.20, 0.90
    bars = []
    for k, r in enumerate(rows):
        y = y_top - (k + 0.5) * step
        c.text(0.08, y, r["code"], 15, color=r.get("color") or P.TEXT, weight=700, ha="left")
        segs = []
        for cp, a, b in r["stints"]:
            rect = plt.Rectangle((x0 + (x1 - x0) * (a - 1) / laps, y - step * 0.32), 0.0, step * 0.64,
                                 transform=c.fig.transFigure, fc=COMPOUND_COLOR.get(cp.upper(), P.TEXT), ec="#0B0E14", lw=1.5)
            c.fig.add_artist(rect)
            segs.append((rect, a, b))
        bars.append(segs)
    for xl, lab in ((x0, "LAP 1"), (x1, f"LAP {laps}")):
        c.text(xl, y_bot - 0.012, lab, 11, color=P.MUTED, weight=600, track=True)
    used_c = [cp for cp in ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET") if any(s[0].upper() == cp for r in rows for s in r["stints"])]
    for k, cp in enumerate(used_c):                                 # legend
        xl = 0.5 + (k - (len(used_c) - 1) / 2) * 0.18
        c.fig.add_artist(plt.Rectangle((xl - 0.07, y_bot - 0.034), 0.022, 0.010, transform=c.fig.transFigure, fc=COMPOUND_COLOR[cp]))
        c.text(xl - 0.042, y_bot - 0.029, "INTER" if cp == "INTERMEDIATE" else cp, 12, color=P.TEXT, weight=600,
               ha="left", track=True)
    lap_t = c.text(0.5, 0.245, "", 44, weight=200)
    _foot(c, src)
    r_ = Reel(out)
    n = int(11 * FPS)
    for i in range(n + 1):
        x = laps * i / n
        for segs in bars:
            for rect, a, b in segs:
                done = min(max(x - (a - 1), 0), b - a + 1)
                rect.set_width((x1 - x0) * done / laps)
        lap_t.set_text(f"LAP {max(1, int(x))}")
        r_.add(c.fig)
    lap_t.set_text(stop_summary(rows, laps))
    lap_t.set_color(P.GOLD)
    r_.add(c.fig, int(3.5 * FPS))
    plt.close(c.fig)
    return r_.close()


def focus_colors(colors: dict[str, str], who: str | None) -> tuple[dict[str, str], list | None]:
    """Colours and legend of an overtakes map that follows one driver: his own colour, everyone else grey."""
    if not who or who not in colors:
        return colors, None
    grey = "#5D6573"
    return {k: v if k == who else grey for k, v in colors.items()}, [(who, colors[who]), ("EVERYONE ELSE", P.MUTED)]


def overtakes_map(p, ref: dict, passes: list[dict], laps: int, out: Path, hook: list[str], sub: str,
                  colors: dict[str, str], corner_fracs: dict[str, float] | None = None,
                  src: str = "On track passes: OpenF1 position swaps, pit stop swaps and safety car laps removed",
                  mark: str | None = None, counter_label: str = "POSITION SWAPS ON TRACK", legend: list | None = None,
                  final: tuple[str, str] | None = None, show_laps: bool = True, focus: str | None = None) -> Path:
    """Every on track pass of the race (Michel, 21 Nov): a big counter ticks up lap by lap and each pass pops onto
    the map where it happened, in the overtaking driver's colour, so the overtaking hot spots build up on their own.
    Ends on the total, the hot spot and the top overtaker. passes: [{lap, frac (share of the lap), who, whom}]."""
    P.set_event(p)
    R_ = {k: np.array(v, float) if isinstance(v, list) else v for k, v in ref.items()}
    fr = R_["dist"] / R_["dist"][-1]
    c = _card(p)
    _hook(c, hook, sub, y0=0.83)
    if mark:
        c.text(0.5, 0.712, mark, 13, color=P.GOLD, weight=700, track=True)
    mp = _track(c, [0.08, 0.37, 0.84, 0.33], R_["x"], R_["y"], lw=12)
    xs = np.interp([q["frac"] for q in passes], fr, R_["x"])
    ys = np.interp([q["frac"] for q in passes], fr, R_["y"])
    ring = mp.scatter([], [], s=[], facecolors="none", edgecolors=[], linewidths=2, zorder=6)
    if legend:                                                     # e.g. one colour per year
        w = 0.8 / len(legend)
        for k, (lab, col_) in enumerate(legend):
            c.text(0.1 + w * (k + 0.5), 0.705, lab, 20, color=col_, weight=600, track=True)
    cnt = c.text(0.5, 0.30, "0", 96, weight=200)
    c.text(0.5, 0.258, counter_label, 13, color=P.MUTED, weight=600, track=True)
    lap_t = c.text(0.5, 0.228, "", 18, color=P.MUTED, weight=300)
    _foot(c, src)
    order = sorted(range(len(passes)), key=lambda k: passes[k]["lap"] + passes[k]["frac"])
    when = np.array([passes[k]["lap"] - 1 + passes[k]["frac"] for k in order])
    cols = [colors.get(passes[k]["who"], P.TEXT) for k in order]
    px, py = xs[order], ys[order]
    r_ = Reel(out)
    n = int(12 * FPS)
    added = 0
    for i in range(n + 1):
        x = laps * i / n
        m = int(np.searchsorted(when, x, side="right"))
        while added < m:                                            # one marker per pass, added as it happens
            own = focus and passes[order[added]]["who"] == focus    # the followed driver stays on top of the crowd
            mp.plot([px[added]], [py[added]], "o", ms=17 if own else 12, color=cols[added], alpha=1 if own else 0.9,
                    mec=P.TEXT if own else "#0B0E14", mew=1.5 if own else 1, zorder=6.5 if own else 5)
            added += 1
        if m:
            age = x - when[:m]
            fresh = age < laps * 0.03                             # a short pulse on new passes
            ring.set_offsets(np.column_stack([px[:m][fresh], py[:m][fresh]]) if fresh.any() else np.empty((0, 2)))
            ring.set_sizes(300 + 1600 * (1 - age[fresh] / (laps * 0.03)))
            ring.set_edgecolors([cols[k] for k in np.where(fresh)[0]])
        cnt.set_text(str(m))
        lap_t.set_text(f"LAP {max(1, min(laps, int(np.ceil(x))))} OF {laps}" if show_laps else "")
        r_.add(c.fig)
    ring.set_offsets(np.empty((0, 2)))
    # hot spot: the busiest 6% of the lap; named after the nearest corner when known
    fracs = np.array([q["frac"] for q in passes if q["lap"] > 1])   # hot spot from racing passes, not the start
    if len(fracs) < 5:
        fracs = np.array([q["frac"] for q in passes])
    centers = np.linspace(0, 1, 101)
    dens = [np.sum(np.abs(((fracs - c0 + 0.5) % 1) - 0.5) < 0.03) for c0 in centers]
    hot = float(centers[int(np.argmax(dens))])
    name = None
    if corner_fracs:
        name = min(corner_fracs, key=lambda k: abs(corner_fracs[k] - hot))
        if abs(corner_fracs[name] - hot) > 0.04:                 # too far from any named corner: leave it unnamed
            name = None
    hx, hy = np.interp(hot, fr, R_["x"]), np.interp(hot, fr, R_["y"])
    mp.scatter([hx], [hy], s=2600, facecolors="none", edgecolors=P.GOLD, linewidths=3, zorder=7)
    x_lo, x_hi = mp.get_xlim()
    side = "right" if hx > (x_lo + x_hi) / 2 else "left"           # keep the label inside the card
    mp.annotate(f"HOT SPOT{': ' + name if name else ''}\n{max(dens)} passes", (hx, hy), xytext=(-40 if side == "right" else 40, 46),
                textcoords="offset points", ha=side, fontsize=17, color=P.GOLD, family=P.FONT, weight=700, zorder=8)
    tops = {}
    for q in passes:
        tops[q["who"]] = tops.get(q["who"], 0) + 1
    best = max(tops, key=tops.get)
    cnt.set_color(P.GOLD)
    lap_t.set_text(final[0] if final else f"MOST PASSES: {best}, {tops[best]}")
    lap_t.set_color(final[1] if final else colors.get(best, P.TEXT))
    r_.add(c.fig, int(3.5 * FPS))
    plt.close(c.fig)
    return r_.close()


# checked facts for the championship Reel caption (Michel, 24 Nov). Source: crash.net, standings after the Mexico City GP
TITLE_NOTES = {2026: "👑 Antonelli sealed the title in Mexico City, the youngest champion in F1 history."}

TEAM_SHORT = {"McLaren": "McLaren", "Red Bull": "Red Bull", "Red Bull Racing": "Red Bull", "Haas": "Haas", "Alpine": "Alpine",
              "Kick Sauber": "Sauber", "Audi F1 Team": "Audi", "Cadillac": "Cadillac", "Racing Bulls": "Racing Bulls", "Mercedes": "Mercedes", "Ferrari": "Ferrari",
              "Williams": "Williams", "Aston Martin": "Aston Martin", "Alpine F1 Team": "Alpine", "Haas F1 Team": "Haas",
              "RB F1 Team": "Racing Bulls", "Sauber": "Sauber", "Cadillac F1 Team": "Cadillac", "Audi": "Audi"}

SPOT_YEAR_COLORS = ["#6692FF", "#A855F7", "#FF8000", "#27F4D2", "#E8002D"]   # one per year, oldest first


def spot_passes(oc, season: int, ck: int, rot: float) -> dict:
    """Where you can pass here (Michel, 24 Nov: show where the overtake spots are). Every earlier race at this track
    we have data for, racing passes only: lap 1 is dropped (start shuffle), and so is any car passed by 4 or more
    cars on one lap (a damaged or crawling car is not overtaking). Pass positions use each year's own race lap."""
    out, years = [], []
    for yr in range(2018, season):
        try:
            O = overtake_data(oc, yr, ck, rot)
            ref = lap_of(oc, yr, ck, "Race", rot)
        except Exception:
            continue
        R_ = {k: np.array(v, float) if isinstance(v, list) else v for k, v in ref.items()}
        by = {}
        for q in O["passes"]:
            by.setdefault((q["lap"], q["whom"]), set()).add(q["who"])
        keep = [q for q in O["passes"] if q["lap"] > 1 and len(by[(q["lap"], q["whom"])]) < 4]
        for q in keep:
            q["frac"] = float(np.interp(q["tfrac"] * R_["t"][-1], R_["t"], R_["dist"]) / R_["dist"][-1])
            q["year"] = yr
        out += keep
        years.append({"year": yr, "n": len(keep), "laps": O["laps"]})
    return {"passes": out, "years": years}


def points_barrace(p, points: list[dict], names: dict, colors: dict, out: Path, hook: list[str], sub: str,
                   src: str = "Official standings after each round (Jolpica)", per_round: float = 0.85) -> Path:
    """The championship as a bar chart race (Michel, 24 Nov): every driver, bars grow and overtake round by round,
    the round counter and the race name on screen, ends on the leader and the gap to second."""
    P.set_event(p)
    c = _card(p)
    _hook(c, hook, sub, y0=0.83)
    codes = sorted({cd for x in points for cd in x["pts"]})
    n = len(codes)
    ax = c.fig.add_axes([0.17, 0.24, 0.71, 0.44])
    ax.set_facecolor("none"), ax.axis("off")
    top = max(max(x["pts"].values()) for x in points)
    rnd_t = c.text(0.08, 0.700, "", 22, color=P.TEXT, weight=300, ha="left")
    race_t = c.text(0.92, 0.700, "", 15, color=P.MUTED, weight=600, ha="right", track=True)
    verdict = c.text(0.5, 0.215, "", 24, color=P.GOLD, weight=400)
    _foot(c, src)
    bars = {cd: ax.barh(0, 0, height=0.72, color=colors.get(cd, P.TEXT))[0] for cd in codes}
    labs = {cd: ax.text(0, 0, cd, fontsize=16, color=colors.get(cd, P.TEXT), family=P.FONT, weight=700, ha="right",
                        va="center", transform=ax.transData) for cd in codes}
    vals = {cd: ax.text(0, 0, "", fontsize=15, color=P.TEXT, family=P.FONT, weight=300, va="center") for cd in codes}
    ax.set_ylim(n - 0.5, -0.5)
    ax.set_xlim(0, top * 1.12)
    pad = top * 0.015
    seq = [{cd: 0.0 for cd in codes}] + [{cd: x["pts"].get(cd, 0.0) for cd in codes} for x in points]
    r_ = Reel(out)
    steps = int(per_round * FPS)
    rank_prev = {cd: k for k, cd in enumerate(sorted(codes, key=lambda q: (-seq[1][q], q)))}   # start in round 1 order
    for i in range(1, len(seq)):
        a, b = seq[i - 1], seq[i]
        rank_new = {cd: k for k, cd in enumerate(sorted(codes, key=lambda q: (-b[q], q)))}
        for f in range(steps):
            u = (f + 1) / steps
            e = u * u * (3 - 2 * u)                              # smooth step: bars glide into their new places
            for cd in codes:
                v = a[cd] + (b[cd] - a[cd]) * e
                y = rank_prev[cd] + (rank_new[cd] - rank_prev[cd]) * e
                bars[cd].set_width(v), bars[cd].set_y(y - 0.36)
                labs[cd].set_position((-pad, y))
                vals[cd].set_position((v + pad, y)), vals[cd].set_text(f"{v:.0f}")
            rnd_t.set_text(f"ROUND {points[i - 1]['round']} OF {points[-1]['round']}")
            race_t.set_text(names.get(points[i - 1]["round"], "").upper())
            r_.add(c.fig)
        rank_prev = rank_new
    last = seq[-1]
    lead, second = sorted(codes, key=lambda q: -last[q])[:2]
    verdict.set_text(f"{lead} leads {second} by {last[lead] - last[second]:.0f} points")
    r_.add(c.fig, int(3.5 * FPS))
    plt.close(c.fig)
    return r_.close()


BATTLE_ZONES = {"LAS VEGAS": {"from": 0.80, "to": 1.0,                       # end of the Strip to the line
                              "corners": {"T14": 0.835, "T15": 0.844, "T16": 0.855, "T17": 0.980}}}


def battle_data(oc, year: int, ck: int, a: str, b: str, ref: dict, zone: dict, last: int = 5) -> dict:
    """Two cars through one corner sequence over the last laps (Michel, 21 Nov: VER and ANT, T14 to T17, last 5).
    Each car's position is its distance to the line, integrated backward over its own speed trace from its official
    line crossing (lap start plus lap time, timing). Gaps therefore rest on timing plus at most ~1.3 km of
    integration, and no cross car location data (which can lag up to 0.5 s) is used."""
    sk = _session(oc, year, ck, "Race")
    codes, cols = _codes(oc, sk)
    num = {v: k for k, v in codes.items()}
    laps = oc.frame("laps", session_key=sk)
    laps = laps[laps["lap_duration"].notna()]
    n_laps = int(laps["lap_number"].max())
    Lref = float(ref["dist"][-1])
    Z = (zone["to"] - zone["from"]) * Lref
    out = []
    for L in range(n_laps - last + 1, n_laps + 1):
        row = {"lap": L}
        for k, c in (("a", a), ("b", b)):
            lp = laps[(laps["driver_number"] == num[c]) & (laps["lap_number"] == L)]
            if lp.empty:
                break
            lp = lp.iloc[0]
            tc = pd.Timestamp(lp["date_start"]) + pd.Timedelta(seconds=float(lp["lap_duration"]))
            win = [f"date>={(tc - pd.Timedelta(seconds=40)).isoformat()}", f"date<={(tc + pd.Timedelta(seconds=2)).isoformat()}"]
            car = oc.frame("car_data", win, session_key=sk, driver_number=num[c])
            ct = (pd.to_datetime(car["date"], format="ISO8601", utc=True) - tc).dt.total_seconds().to_numpy()
            v = car["speed"].to_numpy(float) / 3.6
            m = ct <= 0
            ct, v = np.append(ct[m], 0.0), np.append(v[m], np.interp(0.0, ct, v))
            to_line = np.concatenate([np.cumsum(((np.diff(ct) * (v[1:] + v[:-1]) / 2))[::-1])[::-1], [0.0]])
            s = Z - to_line
            keep = s >= -60
            row[k] = {"t": (ct[keep] + tc.timestamp()).tolist(), "s": s[keep].tolist(), "v": (v[keep] * 3.6).tolist()}
        else:
            t0 = min(row["a"]["t"][0], row["b"]["t"][0])
            for k in ("a", "b"):
                row[k]["t"] = [round(q - t0, 3) for q in row[k]["t"]]
                row[k]["s"] = [round(q, 1) for q in row[k]["s"]]
                row[k]["v"] = [round(q, 1) for q in row[k]["v"]]
            out.append(row)
    return {"a": a, "b": b, "colors": {a: cols.get(a), b: cols.get(b)}, "Z": Z, "Lref": Lref, "from": zone["from"],
            "corners": {k: (f - zone["from"]) * Lref for k, f in zone["corners"].items()}, "laps": out, "n_laps": n_laps}


def _t_at(car: dict, s: float) -> float:
    return float(np.interp(s, car["s"], car["t"]))


def duel_lap_data(oc, year: int, ck: int, lap_no: int, a: str, b: str, rot: float) -> dict:
    """One race lap, two cars (Michel, 6 Dec 2026, reference f1.apex.metrics: Yas Marina lap 57, VER vs PIA).
    Each car's own telemetry for that lap (_lap_tel), its official line crossings (lap start, start plus lap time),
    its compound and the laps on that set (OpenF1 tyre_age_at_start plus laps since the stint began; Yas Marina
    2026 lap 57 gives 22 for both, as the timing tyre life and the f1.apex.metrics reference do)."""
    sk = _session(oc, year, ck, "Race")
    codes, cols = _codes(oc, sk)
    num = {v: k for k, v in codes.items()}
    laps = oc.frame("laps", session_key=sk)
    n_laps = int(laps.loc[laps["lap_duration"].notna(), "lap_number"].max())
    cars = []
    for c in (a, b):
        lp = laps[(laps["driver_number"] == num[c]) & (laps["lap_number"] == lap_no)]
        if lp.empty or pd.isna(lp.iloc[0]["lap_duration"]):
            raise ValueError(f"no lap {lap_no} for {c}")
        lp = lp.iloc[0]
        tel = _lap_tel(oc, sk, lp, rot)
        tel, _ = drop_stale(tel, ("t", "dist", "speed", "throttle", "brake", "gear", "x", "y"))
        tel = {k: [round(float(q), 2) for q in v] if isinstance(v, (list, np.ndarray)) else v for k, v in tel.items()}
        st = oc.frame("stints", session_key=sk, driver_number=num[c])
        comp, age = None, None
        for _, s in st.iterrows():
            if pd.notna(s["lap_start"]) and pd.notna(s["lap_end"]) and s["lap_start"] <= lap_no <= s["lap_end"]:
                comp = str(s["compound"]).upper()
                a0 = s.get("tyre_age_at_start")
                age = int((a0 if pd.notna(a0) else 0) + lap_no - int(s["lap_start"]))
        start = pd.Timestamp(lp["date_start"]).timestamp()
        cars.append(tel | {"code": c, "color": cols.get(c), "start": round(start, 3),
                           "end": round(start + float(lp["lap_duration"]), 3), "compound": comp, "tyre_laps": age})
    t0 = min(x["start"] for x in cars)
    for x in cars:                                   # seconds from the first line crossing, keeps the JSON short
        x["start"], x["end"] = round(x["start"] - t0, 3), round(x["end"] - t0, 3)
    return {"lap": lap_no, "n_laps": n_laps, "cars": cars}


def duel_lap_story(D: dict, corners: list | None = None, hold: float = 3.0) -> dict:
    """Who led into the lap and by how much, who led out of it, and where the order changed. Distances are each
    car's own (integrated speed) scaled to a common lap length, so both cross the line at the same distance and the
    gaps at the line equal the official timing gaps. Positive gap: that car ahead."""
    A, B = D["cars"]
    Lc = (A["dist"][-1] + B["dist"][-1]) / 2
    prog = {}
    for x in (A, B):
        t = np.asarray(x["t"], float)
        t = t * (x["end"] - x["start"]) / t[-1]                 # own clock pinned to the official lap time
        d = np.asarray(x["dist"], float) * Lc / x["dist"][-1]
        prog[x["code"]] = (t + x["start"], d)
    start_lead = A if A["start"] <= B["start"] else B
    end_lead = A if A["end"] <= B["end"] else B
    gap_in = abs(A["start"] - B["start"])
    gap_out = abs(A["end"] - B["end"])
    T = np.linspace(max(A["start"], B["start"]), min(A["end"], B["end"]), 4000)
    pa = np.interp(T, *prog[A["code"]])
    pb = np.interp(T, *prog[B["code"]])
    diff = pa - pb
    flips = np.where(np.sign(diff[1:]) != np.sign(diff[:-1]))[0]
    passes = []
    for i in flips:
        w = A if diff[i + 1] > 0 else B
        l_ = B if w is A else A
        passes.append({"by": w["code"], "on": l_["code"], "t": float(T[i + 1]), "d": float(pa[i + 1])})
    # side by side, or within the distance error of two integrated traces: an order held for less than `hold`
    # seconds is not a pass (Yas Marina 2026 lap 57: VER ahead into Turn 9, level for 1.4 s at Turns 11 and 12)
    keep = []
    for ps in passes:
        if keep and ps["t"] - keep[-1]["t"] < hold and ps["by"] == keep[-1]["on"]:
            keep.pop()
            continue
        keep.append(ps)
    if keep and passes and keep[-1]["by"] != (A if diff[-1] > 0 else B)["code"]:
        keep = passes[-1:]
    passes = keep
    out = {"Lc": float(Lc), "lead_in": start_lead["code"], "gap_in": round(gap_in, 3), "lead_out": end_lead["code"],
           "gap_out": round(gap_out, 3), "passes": passes,
           "lap_s": {x["code"]: round(x["end"] - x["start"], 3) for x in (A, B)}}
    if passes and corners:
        d0 = passes[-1]["d"]
        ahead = [c for c in corners if c[1] >= d0 - 60]
        if ahead and ahead[0][1] - d0 <= 450:
            out["where"] = f"into Turn {ahead[0][0]}"
        else:
            behind = [c for c in corners if c[1] < d0]
            if behind:
                out["where"] = f"after Turn {behind[-1][0]}"
        # top speed of each car on the run to the pass (the 1,200 m before it)
        for x in (A, B):
            d = np.asarray(x["dist"], float) * Lc / x["dist"][-1]
            m = (d >= d0 - 1200) & (d <= d0 + 50)
            if m.any():
                out.setdefault("vmax", {})[x["code"]] = int(round(float(np.max(np.asarray(x["speed"], float)[m]))))
    return out


def corner_dists(lap: dict, corners: list) -> list[tuple[str, float]]:
    """Corner markers [(number, letter, x, y)] placed on a lap: (label, distance along the lap), in lap order.
    Markers further than 6% of the map from the lap are left out."""
    x, y, d = (np.asarray(lap[k], float) for k in ("x", "y", "dist"))
    span = max(np.ptp(x), np.ptp(y))
    out = []
    for n, letter, cx, cy in corners:
        h = np.hypot(x - cx, y - cy)
        i = int(np.argmin(h))
        if h[i] <= 0.06 * span:
            out.append((f"{n}{letter}", float(d[i])))
    return sorted(out, key=lambda c: c[1])


def battle_zone(p, ref: dict, D: dict, out: Path, hook: list[str], sub: str,
                src: str = "Speed traces: official car data, gaps from timing line crossings", mark: str | None = None) -> Path:
    """One corner sequence, two cars, last laps (Michel, 21 Nov). Per lap the two speed traces race each other
    through the zone with a live gap, a small map shows both cars, and a grid fills in who led at each corner
    and the line. Laps with a lead change play slower, so the moves get the screen time."""
    P.set_event(p)
    A, B, Z = D["a"], D["b"], D["Z"]
    col = {A: D["colors"][A] or P.CYAN, B: D["colors"][B] or P.TEXT}
    if A in col and B in col and col[A].lower() == col[B].lower():
        col[B] = P.TEXT
    pts = dict(D["corners"]) | {"LINE": Z}
    names = list(pts)
    c = _card(p)
    _hook(c, hook, sub, y0=0.83)
    if mark:
        c.text(0.5, 0.712, mark, 13, color=P.GOLD, weight=700, track=True)
    R_ = {k: np.array(v, float) for k, v in ref.items() if k in ("x", "y", "dist")}
    fr = R_["dist"] / R_["dist"][-1]
    mp = _track(c, [0.05, 0.545, 0.30, 0.15], R_["x"], R_["y"], lw=5)
    zm = (fr >= D["from"]) & (fr <= D["from"] + Z / D["Lref"])
    mp.plot(R_["x"][zm], R_["y"][zm], color=P.GOLD, lw=7, solid_capstyle="round", zorder=2)
    dot = {k: mp.plot([], [], "o", ms=11, color=col[k], mec="#0B0E14", mew=1.5, zorder=5)[0] for k in (A, B)}
    lap_t = c.text(0.66, 0.672, "", 44, weight=200)
    c.text(0.66, 0.640, "LAP", 12, color=P.MUTED, weight=600, track=True)
    gap_t = c.text(0.66, 0.600, "", 22, weight=700)
    ax = c.fig.add_axes([0.08, 0.395, 0.84, 0.15])
    ax.set_xlim(-40, Z + 20), ax.set_ylim(70, 360)
    ax.axis("off")
    for nm, s0 in pts.items():
        ax.axvline(s0, color="#232D3F", lw=1.2, ls=(0, (2, 3)), zorder=0)
        ax.text(s0, 368, nm, fontsize=13, color=P.MUTED, family=P.FONT, weight=700, ha="center", va="bottom")
    for kmh in (100, 200, 300):
        ax.text(-44, kmh, f"{kmh}", fontsize=10, color="#5D6573", family=P.FONT, va="center", ha="right")
    c.text(0.08, 0.389, "SPEED, KM/H, ALONG THE ZONE", 11, color=P.MUTED, weight=600, ha="left", track=True)
    ln = {k: ax.plot([], [], color=col[k], lw=3.5, solid_capstyle="round", zorder=3)[0] for k in (A, B)}
    hd = {k: ax.plot([], [], "o", ms=9, color=col[k], zorder=4)[0] for k in (A, B)}
    xs = [0.29, 0.43, 0.57, 0.71, 0.86][:len(names)]
    gy = 0.352
    for x, nm in zip(xs, names):
        c.text(x, gy, nm, 13, color=P.MUTED, weight=700, track=True)
    cells = []
    for j, row in enumerate(D["laps"]):
        yy = gy - 0.030 - j * 0.026
        c.text(0.10, yy, f"L{row['lap']}", 15, color=P.MUTED, weight=600, ha="left")
        cells.append([c.text(x, yy, "", 15, weight=700) for x in xs])
    _foot(c, src)
    r_ = Reel(out)
    for j, row in enumerate(D["laps"]):
        ca, cb = row["a"], row["b"]
        lead = []
        for s0 in pts.values():
            ta, tb = _t_at(ca, s0), _t_at(cb, s0)
            lead.append((A if ta < tb else B, abs(ta - tb)))
        swap = len({w for w, _ in lead}) > 1
        t_end = max(_t_at(ca, Z), _t_at(cb, Z)) + 0.3
        t_beg = max(0.0, min(_t_at(ca, -20), _t_at(cb, -20)))
        dur = (t_end - t_beg) / (3.2 if swap else 8.0)
        n = max(2, int(dur * FPS))
        lap_t.set_text(f"{row['lap']}/{D['n_laps']}")
        done = 0
        for i in range(n + 1):
            tt = t_beg + (t_end - t_beg) * i / n
            sc = {}
            for k, car in ((A, ca), (B, cb)):
                tv, sv, vv = (np.array(car[q]) for q in ("t", "s", "v"))
                m = tv <= tt
                s_now = float(np.interp(tt, tv, sv))
                sc[k] = s_now
                ln[k].set_data(np.append(sv[m], s_now), np.append(vv[m], np.interp(tt, tv, vv)))
                hd[k].set_data([s_now], [np.interp(tt, tv, vv)])
                fq = D["from"] + min(max(s_now, -60), Z) / D["Lref"]
                dot[k].set_data([np.interp(fq, fr, R_["x"])], [np.interp(fq, fr, R_["y"])])
            fin = i == n or min(sc.values()) >= Z - 1
            ahead = lead[-1][0] if fin else (A if sc[A] >= sc[B] else B)
            behind = B if ahead == A else A
            car_ahead = ca if ahead == A else cb
            g = lead[-1][1] if fin else tt - _t_at(car_ahead, sc[behind])
            gap_t.set_text(f"{ahead} AHEAD +{max(g, 0):.2f} s"), gap_t.set_color(col[ahead])
            while done < len(names) and (min(sc.values()) >= list(pts.values())[done] - 1 or i == n):
                w, gg = lead[done]
                cells[j][done].set_text(f"{w} {gg:.2f}"), cells[j][done].set_color(col[w])
                done += 1
            r_.add(c.fig)
        r_.add(c.fig, int((0.6 if swap else 0.3) * FPS))
    r_.add(c.fig, int(2.5 * FPS))
    plt.close(c.fig)
    return r_.close()


LAST_NAMES = {"VER": "Verstappen", "ANT": "Antonelli", "RUS": "Russell", "LEC": "Leclerc", "HAM": "Hamilton",
              "NOR": "Norris", "PIA": "Piastri", "HAD": "Hadjar", "ALO": "Alonso", "GAS": "Gasly", "SAI": "Sainz",
              "ALB": "Albon", "COL": "Colapinto", "LIN": "Lindblad", "BOR": "Bortoleto", "HUL": "Hulkenberg",
              "BEA": "Bearman", "OCO": "Ocon", "LAW": "Lawson", "STR": "Stroll", "BOT": "Bottas", "PER": "Perez"}
# 2026 top moments, replayed in the duel lap format (Michel, 7 Dec 2026: "Find me the top moments and let's replay
# them. Best overtakes. Best wins. Closest finishes. Masterclass drives."). (season, round, kind) -> kicker, two hook
# lines, the story told before the lap, and where its facts come from (two outlets each; lap numbers also in our timing).
TOP_MOMENTS = {
    (2026, 13, "duel_lap_50_ANT_RUS"): {
        "kicker": "2026 top moments  ·  masterclass",
        "hook": ["From 19th on the grid.", "The pass for the win."],
        "lead": "Monza 2026. Antonelli started 19th after an engine penalty and won his home Grand Prix by 3.857 s. "
                "This is lap 50 of 53, the pass on Russell for the lead.",
        "src": "Grid, penalty and margin: formula1.com and The Race."},
    (2026, 15, "duel_lap_51_RUS_VER"): {
        "kicker": "2026 top moments  ·  closest finish",
        "hook": ["Last lap in Baku.", "Verstappen in the slipstream."],
        "lead": "Baku 2026, the final lap. Russell held off Verstappen to win by 0.196 s, the closest finish "
                "of the season.",
        "src": "Margin: Al Jazeera, theScore, Sky Sports.",
        "finish": ("RUS", "VER", 0.196)},
    (2026, 5, "duel_lap_62_HAM_VER"): {
        "kicker": "2026 top moments  ·  best overtakes",
        "hook": ["Hamilton hunts Verstappen.", "Montreal, for P2."],
        "lead": "Montreal 2026. Hamilton closed to within a second of Verstappen with 13 laps to go and made "
                "the move for P2 stick on lap 62 of 68.",
        "src": "Lap and laps to go: Sky Sports, RACER and our timing."},
    (2026, 11, "duel_lap_16_VER_HAM"): {
        "kicker": "2026 top moments  ·  best overtakes",
        "hook": ["Hamilton had the undercut.", "Verstappen had Turn 1."],
        "lead": "Hungaroring 2026. Ferrari undercut Verstappen with Hamilton's stop on lap 14. Two laps later "
                "Verstappen braked later into Turn 1 and took P3 back.",
        "src": "Laps and the move: GPblog and formula1.com."},
    (2026, 21, "duel_lap_50_VER_NOR"): {
        "kicker": "2026 top moments  ·  closest finish",
        "hook": ["Las Vegas, last lap.", "Verstappen against Norris."],
        "lead": "Las Vegas 2026, the final lap. The lead changed hands again and again; Verstappen won by 0.639 s "
                "from Norris.",
        "src": "Margin and lead changes: formula1.com and RACER.",
        "finish": ("VER", "NOR", 0.639)},
}
SEASON_QUESTION = "💬 Who was your driver of the 2026 season?"


REPLAY_HOOKS = {                                 # (GP key, season, kind) -> two hook lines, anticipation (Qatar 2026 week)
    ("YAS MARINA", 2021, "replayff1_2021_58_58"): ["One lap.", "One title."],     # Michel, 1 Dec: the 2021 last lap
    ("YAS ISLAND", 2021, "replayff1_2021_58_58"): ["One lap.", "One title."],
    ("LUSAIL", 2024, "replay_1_1"): ["Russell on pole.", "Watch turn 1."],
    ("LUSAIL", 2025, "replay_7_8"): ["Lap 7. Safety car.", "Everyone pits. Except McLaren."],
    ("LUSAIL", 2025, "replay_55_57"): ["Three laps to go.", "Can anyone catch him?"],
    ("LUSAIL", 2023, "replay_1_1"): ["Verstappen on pole.", "Lights out."],
    ("LUSAIL", 2023, "replay_57_57"): ["The last lap.", "Every lap led."],
    ("LUSAIL", 2024, "replaysprint_19_19"): ["Last lap of the sprint.", "Watch the McLarens."],
    ("LUSAIL", 2023, "replaysprint_19_19"): ["Last lap of the sprint.", "A rookie leads."],
    ("LUSAIL", 2026, "replay_34_36"): ["Lap 34. Russell leads.", "Antonelli is right behind."],
    # two laps end on the lead change (ANT P1 at the end of lap 35); three laps end with NOR, yet to stop, in front
    ("LUSAIL", 2026, "replay_34_35"): ["Lap 34. Russell leads.", "Antonelli is right behind."],
    ("LUSAIL", 2026, "replay_1_1"): ["Russell on pole.", "Lights out."],
}
REPLAY_HOOKS.update({(k, 2021, "replayff1_2021_57_58"): ["Safety car in.", "One lap for the title."]
                     for k in ("YAS MARINA", "YAS ISLAND")})   # Michel, 1 Dec: v1 had no safety car story ("sloppy")
REPLAY_SPEED = {(k, 2021, "replayff1_2021_58_58"): 2.0 for k in ("YAS MARINA", "YAS ISLAND")}   # (GP key, season, kind) -> speed (default 3x)
# speed changes along the replay: (from, speed); "green" = the restart. Under the safety car 6x, racing 2x
REPLAY_SPEEDS = {(k, 2021, "replayff1_2021_57_58"): [(0.0, 6.0), ("green", 2.0)] for k in ("YAS MARINA", "YAS ISLAND")}
# race control story banners (replay_ff1.story_notes) and the tyre line under the banner; checked against the FIA
# report on the final laps (motorsport.com, "In full: the FIA report") and FastF1 pit laps
REPLAY_STORY = {(k, 2021, "replayff1_2021_57_58"): {
    "intro": ("SAFETY CAR SINCE LAP 53", "VER PITTED FOR SOFTS, HAM STAYED OUT ON HARDS"),
    "pass": ("VER", "HAM", "VER PASSES HAM AT TURN 5", "LAST LAP"),
    "finish": ("VER WINS BY 2.256 S", "AND TAKES THE 2021 TITLE"),
    "tyres": [("VER SOFT, PIT STOP LAP 53", "#FF3333"), ("HAM HARD, PIT STOP LAP 14", "#FFFFFF")],
    "check_pits": {"VER": 53, "HAM": 14}} for k in ("YAS MARINA", "YAS ISLAND")}
REPLAY_LABELS = {                                # (GP key, season, kind) -> codes labelled on the map
    ("YAS MARINA", 2021, "replayff1_2021_58_58"): ["VER", "HAM"],
    ("YAS ISLAND", 2021, "replayff1_2021_58_58"): ["VER", "HAM"],
    ("YAS MARINA", 2021, "replayff1_2021_57_58"): ["VER", "HAM"],
    ("YAS ISLAND", 2021, "replayff1_2021_57_58"): ["VER", "HAM"],
    ("LUSAIL", 2024, "replay_1_1"): ["RUS", "VER", "NOR"],
    ("LUSAIL", 2025, "replay_7_8"): ["PIA", "NOR", "VER"],
    ("LUSAIL", 2025, "replay_55_57"): ["VER", "PIA", "SAI"],
    ("LUSAIL", 2023, "replay_1_1"): ["VER", "PIA", "NOR"],
    ("LUSAIL", 2023, "replay_57_57"): ["VER", "PIA", "NOR"],
    ("LUSAIL", 2024, "replaysprint_19_19"): ["NOR", "PIA", "RUS"],
    ("LUSAIL", 2023, "replaysprint_19_19"): ["PIA", "VER", "NOR"],
}


REPLAY_NOTES = {                                 # (GP key, season, kind) -> caption line where the tower (order on the road)
    **{(k, 2021, "replayff1_2021_58_58"):            # Michel, 1 Dec: the 2021 last lap (FastF1 timing; FIA)
       "🏆 The last lap of 2021: Verstappen passes Hamilton and takes the title. Lap 58: VER 1:26.618 on soft tyres, "
       "HAM 1:29.330 on hard tyres (FastF1 timing). VER wins by 2.256 s." for k in ("YAS MARINA", "YAS ISLAND")},
    **{(k, 2021, "replayff1_2021_57_58"):            # Michel, 1 Dec: the safety car story (FIA report; FastF1 timing)
       "🟡 Lap 53: safety car. Verstappen pitted for new soft tyres, Hamilton stayed out on the hard tyres from his lap 14 stop. "
       "Lap 57: race control let the 5 lapped cars between them through (NOR, ALO, OCO, LEC, VET) and brought the "
       "safety car in at the end of the lap. Lap 58, the last lap: Verstappen passes Hamilton at Turn 5. "
       "Lap 58: VER 1:26.618 on soft tyres, HAM 1:29.330 on hard tyres (FastF1 timing). VER wins by 2.256 s and the "
       "result stood (FIA)." for k in ("YAS MARINA", "YAS ISLAND")},
    ("LUSAIL", 2023, "replay_57_57"):            # differs from the official result after penalties
        "ℹ️ The tower shows the order on the road at the flag. After track limits penalties the official result "
        "has Zhou 9th and Perez 10th (formula1.com).",
}


# facts the ghost reel alone would get wrong (checked: Wikipedia race articles, FIA decisions)
GHOST_NOTES = {
    ("LUSAIL", "ghost_years_q"): "ℹ️ 2024: Verstappen set the fastest time, but a one place grid penalty for driving "
                                 "slowly put Russell on pole. 2021 is not shown: no car data for it (Hamilton, pole 1:20.827).",
    ("LUSAIL", "ghost_years_r"): "ℹ️ Norris's 1:22.384 in 2024 is the race lap record at Lusail (formula1.com). "
                                 "2021 is not shown: no car data for it.",
    ("LUSAIL", "ghost_years_sq"): "ℹ️ 2023 was a Sprint Shootout, 2024 and 2025 Sprint Qualifying; no sprint here in 2021.",
}
GHOST_HOOKS = {                                  # (GP key, kind) -> two hook lines; default "N years, one track."
    ("LUSAIL", "ghost_years_r"): ["The race lap record.", "Which year set it?"],
    ("LUSAIL", "ghost_years_sq"): ["Three sprint poles, all McLaren.", "Which one is fastest?"],   # not the ghost_years_q hook again
}


def _same_team(a: str, b: str, tol: int = 40) -> bool:
    """Two team colours close enough to read as one on the map (McLaren #FF8000 in 2024, #F47600 in 2025)."""
    ra, rb = (tuple(int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) for h in (a, b))
    return sum((x - y) ** 2 for x, y in zip(ra, rb)) ** 0.5 <= tol


def _tint(hexc: str, k: float) -> str:
    """A lighter shade of a colour (k = share of white), for a second car of the same team."""
    h = hexc.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#" + "".join(f"{int(v + (255 - v) * k):02X}" for v in (r, g, b))
FIRST_NAMES = {"VER": "Max", "ANT": "Kimi", "RUS": "George", "LEC": "Charles", "HAM": "Lewis", "NOR": "Lando",
               "PIA": "Oscar", "HAD": "Isack", "ALO": "Fernando", "GAS": "Pierre", "SAI": "Carlos", "ALB": "Alex"}
DEPLOY_SEGMENTS = {"LAS VEGAS": [("Main straight", 0.0, 0.045), ("The Strip", 0.53, 0.80),
                                 ("T14 to T16", 0.80, 0.86), ("T16 to the line", 0.86, 1.0)]}


def _anchored(oc, sk: int, lp, ref_t: np.ndarray, ref_d: np.ndarray, ref_sec: tuple, S: np.ndarray) -> dict:
    """One lap of one car on a common distance grid. Distance is its own speed integrated from its official lap
    start, then pinned to the reference lap at the timing anchors (sector 1 and 2 ends, the line), so integration
    drift cannot build up over more than one sector. Returns absolute time (s, epoch) and speed at each grid point."""
    t0 = pd.Timestamp(lp["date_start"])
    lap_s = float(lp["lap_duration"])
    win = [f"date>={(t0 - pd.Timedelta(seconds=2)).isoformat()}", f"date<={(t0 + pd.Timedelta(seconds=lap_s + 2)).isoformat()}"]
    car = oc.frame("car_data", win, session_key=sk, driver_number=int(lp["driver_number"]))
    ct = (pd.to_datetime(car["date"], format="ISO8601", utc=True) - t0).dt.total_seconds().to_numpy()
    v = car["speed"].to_numpy(float)
    g = np.concatenate([[0.0], ct[(ct > 0) & (ct < lap_s)], [lap_s]])
    vg = np.interp(g, ct, v) / 3.6
    s_int = np.concatenate([[0.0], np.cumsum(np.diff(g) * (vg[1:] + vg[:-1]) / 2)])
    at_t, at_d = [0.0], [0.0]
    s1, s2 = lp.get("duration_sector_1"), lp.get("duration_sector_2")
    if pd.notna(s1) and pd.notna(s2) and all(q == q for q in ref_sec):
        at_t += [float(s1), float(s1) + float(s2)]
        at_d += [float(np.interp(ref_sec[0], ref_t, ref_d)), float(np.interp(ref_sec[0] + ref_sec[1], ref_t, ref_d))]
    at_t.append(lap_s), at_d.append(float(ref_d[-1]))
    s = np.interp(s_int, np.interp(at_t, g, s_int), at_d)
    return {"t": (np.interp(S, s, g) + t0.timestamp()).tolist(), "v": (np.interp(S, s, vg) * 3.6).tolist(), "lap_s": lap_s}


def deploy_data(oc, year: int, ck: int, focus: str, other: str, ref: dict, last: int = 5, every: bool = False) -> dict:
    """Focus driver against one rival over the last laps, full lap, on a 10 m grid (Michel, 21 Nov: Max's
    deployment strategy against Antonelli). The lap shown is the last one with a lead change, else the last lap."""
    sk = _session(oc, year, ck, "Race")
    codes, cols = _codes(oc, sk)
    num = {v_: k for k, v_ in codes.items()}
    laps = oc.frame("laps", session_key=sk)
    laps = laps[laps["lap_duration"].notna()]
    n_laps = int(laps["lap_number"].max())
    ref_t, ref_d = np.array(ref["t"], float), np.array(ref["dist"], float)
    rl = laps[(laps["driver_number"] == num[ref["code"]]) & (laps["lap_number"] == ref["lap"])].iloc[0]
    ref_sec = (float(rl["duration_sector_1"]) if pd.notna(rl["duration_sector_1"]) else float("nan"),
               float(rl["duration_sector_2"]) if pd.notna(rl["duration_sector_2"]) else float("nan"))
    S = np.arange(0.0, ref_d[-1], 10.0)
    rows = []
    for L in range(n_laps - last + 1, n_laps + 1):
        got = {}
        for k, c in (("f", focus), ("o", other)):
            lp = laps[(laps["driver_number"] == num[c]) & (laps["lap_number"] == L)]
            if lp.empty:
                break
            got[k] = _anchored(oc, sk, lp.iloc[0], ref_t, ref_d, ref_sec, S)
        if len(got) == 2:
            lead = np.where(np.array(got["f"]["t"]) < np.array(got["o"]["t"]), 1, -1)
            rows.append({"lap": L, "changes": int(np.sum(np.diff(lead) != 0)), **got})
    pick = next((r for r in reversed(rows) if r["changes"]), rows[-1] if rows else None)
    if pick is None:
        return {}
    for r in rows:                               # each lap on its own clock (carousel, one lap per slide)
        t0r = min(r["f"]["t"][0], r["o"]["t"][0])
        for k in ("f", "o"):
            r[k] = {"t": [round(q - t0r, 3) for q in r[k]["t"]], "v": [round(q, 1) for q in r[k]["v"]], "lap_s": r[k]["lap_s"]}
    return {"focus": focus, "other": other, "colors": {focus: cols.get(focus), other: cols.get(other)}, "S": S.tolist(),
            "lap": pick["lap"], "f": pick["f"], "o": pick["o"], "n_laps": n_laps,
            "changes": {r["lap"]: r["changes"] for r in rows}, **({"all": rows} if every else {})}


def deployment(p, ref: dict, D: dict, out: Path, hook: list[str], sub: str, segments: list | None = None,
               src: str = "Speed: official car data, timing anchored. Deployment read from speed, battery data is not public",
               mark: str | None = None) -> Path:
    """Max's deployment strategy (Michel, 21 Nov): one lap, two cars, the whole track. The track paints itself in
    the colour of whoever is faster at each point once both cars have passed it, every pass gets a ring, the speed
    difference fills in below, and four straight line verdicts close it: where the focus driver held back and where
    he attacked."""
    from matplotlib.collections import LineCollection
    P.set_event(p)
    F, O = D["focus"], D["other"]
    col = {F: D["colors"][F] or P.CYAN, O: D["colors"][O] or P.TEXT}
    if col[F].lower() == col[O].lower():
        col[O] = P.TEXT
    S = np.array(D["S"])
    tf, to_, vf, vo = (np.array(D[k][q]) for k, q in (("f", "t"), ("o", "t"), ("f", "v"), ("o", "v")))
    Lr = float(ref["dist"][-1])
    rx, ry, rd = (np.array(ref[k], float) for k in ("x", "y", "dist"))
    X, Y = np.interp(S, rd, rx), np.interp(S, rd, ry)
    dv = np.array([np.median((vf - vo)[max(0, i - 7):i + 8]) for i in range(len(S))])   # 150 m median
    c = _card(p)
    _hook(c, hook, sub, y0=0.83)
    if mark:
        c.text(0.5, 0.712, mark, 13, color=P.GOLD, weight=700, track=True)
    mp = _track(c, [0.06, 0.445, 0.88, 0.25], X, Y, lw=12)
    seg = np.stack([np.column_stack([X[:-1], Y[:-1]]), np.column_stack([X[1:], Y[1:]])], axis=1)
    segc = [col[F] if d > 1.5 else col[O] if d < -1.5 else "#3A4458" for d in dv[:-1]]
    lc = LineCollection([], linewidths=12, capstyle="round", zorder=2)
    mp.add_collection(lc)
    dot = {k: mp.plot([], [], "o", ms=15, color=col[k], mec="#0B0E14", mew=2, zorder=6)[0] for k in (F, O)}
    lead = np.where(tf < to_, 1, -1)
    passes = [i + 1 for i in np.where(np.diff(lead) != 0)[0]]
    keep, k = [], 0                              # side by side swaps within 200 m cancel out: no label clutter
    while k < len(passes):
        if k + 1 < len(passes) and S[passes[k + 1]] - S[passes[k]] < 200:
            k += 2
            continue
        keep.append(passes[k])
        k += 1
    passes = keep
    rings = []
    for i in passes:
        who = F if lead[i] == 1 else O
        r1 = mp.scatter([X[i]], [Y[i]], s=900, facecolors="none", edgecolors=col[who], linewidths=3, zorder=7, alpha=0)
        x_lo, x_hi = mp.get_xlim()
        side = "right" if X[i] > (x_lo + x_hi) / 2 else "left"
        r2 = mp.annotate(f"{who} PASSES", (X[i], Y[i]), xytext=(-26 if side == "right" else 26, 26), textcoords="offset points",
                         ha=side, fontsize=16, color=col[who], family=P.FONT, weight=700, zorder=8, alpha=0)
        rings.append((i, r1, r2))
    clk = c.text(0.5, 0.425, "", 30, weight=200)
    c.text(0.5, 0.405, f"{F} LAP {D['lap']} OF {D['n_laps']}", 12, color=P.MUTED, weight=600, track=True)
    gap_t = c.text(0.5, 0.372, "", 22, weight=700)
    ax = c.fig.add_axes([0.08, 0.235, 0.84, 0.10])
    lim = max(8.0, float(np.percentile(np.abs(dv), 98)) * 1.15)
    ax.set_xlim(0, Lr), ax.set_ylim(-lim, lim)
    ax.axis("off")
    ax.axhline(0, color="#3A4458", lw=1)
    labels = [c.text(0.08, 0.343, f"{F} SPEED MINUS {O}, KM/H", 11, color=P.MUTED, weight=600, ha="left", track=True),
              c.text(0.08, 0.322, f"{F} faster", 11, color=col[F], weight=600, ha="left"),
              c.text(0.08, 0.245, f"{O} faster", 11, color=col[O], weight=600, ha="left")]
    _foot(c, src)
    r_ = Reel(out)
    T0, T1 = 0.0, max(tf[-1], to_[-1])
    n = int(13 * FPS)
    fills = []
    for i in range(n + 1):
        tt = T0 + (T1 - T0) * i / n
        sf, so = float(np.interp(tt, tf, S)), float(np.interp(tt, to_, S))
        for k, s_ in ((F, sf), (O, so)):
            dot[k].set_data([np.interp(s_, rd, rx)], [np.interp(s_, rd, ry)])
        m = int(np.searchsorted(S, min(sf, so)))
        lc.set_segments(seg[:m]), lc.set_color(segc[:m])
        for f_ in fills:
            f_.remove()
        fills = [ax.fill_between(S[:m], 0, dv[:m], where=dv[:m] >= 0, color=col[F], alpha=0.85, lw=0),
                 ax.fill_between(S[:m], 0, dv[:m], where=dv[:m] < 0, color=col[O], alpha=0.85, lw=0)]
        for j, r1, r2 in rings:
            a = 1.0 if m > j else 0.0
            r1.set_alpha(a), r2.set_alpha(a)
        clk.set_text(_clock(max(0.0, min(tt - tf[0], D["f"]["lap_s"]))))
        ahead, behind = (F, O) if sf >= so else (O, F)
        ta_ = tf if ahead == F else to_
        g = tt - float(np.interp(min(sf, so), S, ta_))
        if i == n:
            ahead = F if tf[-1] < to_[-1] else O
            g = abs(tf[-1] - to_[-1])
        gap_t.set_text(f"{ahead} AHEAD +{max(g, 0):.2f} s"), gap_t.set_color(col[ahead])
        r_.add(c.fig)
    r_.add(c.fig, int(1.0 * FPS))
    if segments:                                 # verdict card: mean speed difference per straight
        for f_ in fills:
            f_.remove()
        ax.set_visible(False)
        for lb in labels:
            lb.set_visible(False)
        clk.set_text("")
        box = c.fig.add_axes([0.08, 0.195, 0.84, 0.150])
        box.axis("off"), box.set_xlim(0, 1), box.set_ylim(0, 1)
        box.add_patch(plt.Rectangle((0, 0), 1, 1, color="#0B0E14", zorder=0))
        box.text(0.0, 0.94, "WHO WAS FASTER, AVERAGE SPEED", fontsize=12, color=P.MUTED, family=P.FONT, weight=600)
        vals = []
        for nm, a0, a1 in segments:
            mm = (S >= a0 * Lr) & (S <= a1 * Lr)
            vals.append((nm, float(np.mean(vf[mm] - vo[mm]))))
        big = max(abs(v_) for _, v_ in vals) or 1
        rows = []
        for k, (nm, v_) in enumerate(vals):
            yy = 0.76 - k * 0.20
            box.text(0.0, yy, nm, fontsize=17, color=P.TEXT, family=P.FONT, weight=700, va="center")
            cc = col[F] if v_ >= 0 else col[O]
            bar = box.add_patch(plt.Rectangle((0.62, yy - 0.04), 0, 0.08, color=cc))
            tx = box.text(0.62 + (0.20 if v_ >= 0 else -0.20), yy, "", fontsize=17, color=cc, family=P.FONT, weight=700,
                          va="center", ha="left" if v_ >= 0 else "right")
            rows.append((bar, v_, tx))
        box.plot([0.62, 0.62], [0.05, 0.88], color="#3A4458", lw=1)
        m2 = int(2.2 * FPS)
        for i in range(m2 + 1):
            for k, (bar, v_, tx) in enumerate(rows):
                e = _ease(i / m2 * 2 - k * 0.3)
                w = 0.17 * abs(v_) / big * e
                bar.set_x(0.62 if v_ >= 0 else 0.62 - w), bar.set_width(w)
                tx.set_text(f"{F if v_ >= 0 else O} +{abs(v_):.1f} km/h" if e >= 1 else "")   # no minus signs (house style)
            r_.add(c.fig)
        r_.add(c.fig, int(3.0 * FPS))
    plt.close(c.fig)
    return r_.close()


def race_rows(oc, year: int, ck: int, top: int = 6) -> dict:
    """Race trace and tyre stint rows from official timing (Michel, 21 Nov). Finishing order is laps completed,
    then the time at the end of the last lap. Gap to the leader at the end of each lap is each driver's lap end
    time minus the leader's (the car in front on the road, not lapped cars). Pit laps from pit stop timing."""
    sk = _session(oc, year, ck, "Race")
    codes, cols = _codes(oc, sk)
    laps = oc.frame("laps", session_key=sk)
    laps = laps[laps["date_start"].notna()].copy()
    laps["start"] = pd.to_datetime(laps["date_start"], format="ISO8601", utc=True)
    laps = laps.sort_values(["driver_number", "lap_number"])
    # End of lap L: the start of the same car's lap L+1, else start plus lap time. OpenF1 leaves lap_duration empty
    # on some laps (Lusail 2026 lap 22, 13 cars), which threw GAS from 14th to 6th for one lap.
    nxt = laps.groupby("driver_number")["start"].shift(-1)
    nxt = nxt.where(laps.groupby("driver_number")["lap_number"].shift(-1) == laps["lap_number"] + 1)
    laps["end"] = nxt.fillna(laps["start"] + pd.to_timedelta(laps["lap_duration"], unit="s"))
    laps = laps[laps["end"].notna()]
    laps["code"] = laps["driver_number"].map(lambda n: codes.get(int(n)))
    n = race_laps(laps)
    laps = laps[laps["lap_number"] <= n]
    last = laps.sort_values("lap_number").groupby("code").tail(1)
    order = last.sort_values(["lap_number", "end"], ascending=[False, True])["code"].tolist()
    ends = laps.pivot_table(index="lap_number", columns="code", values="end", aggfunc="first")
    lead = ends.min(axis=1)
    pits = {}
    for r in oc.get("pit", session_key=sk):
        c_ = codes.get(int(r["driver_number"]))
        if c_ and r.get("lap_number") is not None:
            pits.setdefault(c_, []).append(int(r["lap_number"]))
    stints = {}
    for s in sorted(race_stints(oc, sk, year, ck), key=lambda s: (s["driver_number"], s["stint_number"])):
        c_ = codes.get(int(s["driver_number"]))
        if c_ and s.get("lap_start") is not None:
            stints.setdefault(c_, []).append((str(s.get("compound") or "UNKNOWN").upper(), int(s["lap_start"]),
                                              int(s["lap_end"] if s.get("lap_end") is not None else n)))
    trace, tyre = [], []
    for c_ in order[:top]:
        g = ((ends[c_] - lead).dt.total_seconds()).reindex(range(1, n + 1)).ffill().fillna(0.0)
        trace.append({"code": c_, "color": cols.get(c_), "gaps": [round(float(q), 3) for q in g], "pits": sorted(pits.get(c_, []))})
    for L in sorted(glitch_gap_laps([r["gaps"] for r in trace])):   # bad leader lap time: join the laps either side
        log.warning("race trace: lap %d gaps are a timing glitch, joined from the laps either side", L)
        for r in trace:
            r["gaps"][L - 1] = round((r["gaps"][L - 2] + r["gaps"][L]) / 2, 3)
    for c_ in order:
        if c_ in stints:
            tyre.append({"code": c_, "color": cols.get(c_), "stints": stints[c_]})
    w = order[0]
    fin = {r["code"]: ("WIN" if r["code"] == w else
                       (f"+{r['gaps'][-1]:.1f}s" if last.set_index("code").loc[r["code"], "lap_number"] == n else "LAPPED"))
           for r in trace}
    return {"n": n, "order": order, "trace": trace, "tyre": tyre, "final": fin}


CAROUSELS = {"carousel_race_swipes": {"cover": ["{name} in", "{k} swipes"], "parts": ["race_trace", "overtakes_race",
                                                                                    "race_pace_teams", "deploy_ver_ant",
                                                                                    "tyre_stints"]},
             "carousel_last5_ver_ant": {"cover": ["5 laps.", "{changes} lead changes."], "parts": "last5"}}
CROP_Y = 285                                     # 1080x1350 window out of the 1920 Reel: hook, chart, source line


def _crop_45(src: Path, dst: Path) -> Path:
    import subprocess
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-vf", f"crop=1080:1350:0:{CROP_Y}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-an", str(dst)], check=True)
    return dst


def _still(p, lines: list[str], sub: str, out: Path, cue: str | None = "SWIPE  →", foot: str | None = None) -> Path:
    P.set_event(p)
    c = P.Card(P.H_POST)
    c.header(p)
    for k, s in enumerate(lines):
        c.text(0.5, 0.62 - k * 0.075, s, 64, weight=300)
    c.text(0.5, 0.62 - len(lines) * 0.075 - 0.01, sub.upper(), 17, color=P.CYAN, weight=600, track=True)
    if foot:
        c.text(0.5, 0.20, foot, 15, color=P.MUTED, weight=300)
    c.footer(cue)
    return c.save(out)


def build_carousel(p, kind: str, out: Path) -> tuple[list[Path], str] | None:
    """Animated carousel (Michel, 21 Nov): a still cover that earns the swipe, then Reel animations cropped to 4:5
    as video slides, then a still closing question. Research (Nov 2026): 8 to 10 slides, hook on slide 1, slide 2
    strong because Instagram re-serves unswiped carousels from slide 2, a swipe cue on slide 1."""
    from .captions import drv
    spec = CAROUSELS.get(kind)
    if spec is None:
        return None
    out.mkdir(parents=True, exist_ok=True)
    name = p.gp if getattr(p, "gp", None) else p.title.title()
    vids, caps = [], []
    if spec["parts"] == "last5":
        _, _, f_, o_ = kind.split("_")[:4]
        oc, ck, rot = _ctx(p)
        ref = lap_of(oc, p.season, ck, "Race", rot)
        D = deploy_data(oc, p.season, ck, f_.upper(), o_.upper(), ref, every=True)
        if not D:
            return None
        for row in D["all"]:
            Dl = dict(D) | {"lap": row["lap"], "f": row["f"], "o": row["o"]}
            v = deployment(p, ref, Dl, out / f"lap_{row['lap']}.mp4", [f"Lap {row['lap']} of {D['n_laps']}.",
                           ("They swap places." if row["changes"] else "No change.")],
                           f"{name} {p.season}, {D['focus']} against {D['other']}", None)
            vids.append(v)
        changes = sum(1 for r in D["all"] for _ in range(r["changes"]))
        cover = [s.format(changes=changes) for s in spec["cover"]]
        caps.append(f"⚔️ {drv(D['focus'], p.colors)} against {drv(D['other'], p.colors)}, the last {len(D['all'])} laps of {name} {p.season}, one lap per slide.")
    else:
        for k in spec["parts"]:
            b = build(p, k, out / k)
            if b is not None:
                vids.append(b[0])
                caps.append(b[1].split("\n")[0])
        cover = [s.format(name=name, k=len(vids) + 2) for s in spec["cover"]]
    if len(vids) < 2:
        return None
    files = [_still(p, cover, f"{name} {p.season}", out / "slide_01.jpg")]
    for i, v in enumerate(vids):
        files.append(_crop_45(v, out / f"slide_{i + 2:02d}.mp4"))
    files.append(_still(p, ["Who was your", "favourite driver today?"], f"{name} {p.season}", out / f"slide_{len(vids) + 2:02d}.jpg",
                        cue=None, foot="Data: official timing and car data via OpenF1"))
    files = files[:10]
    cap = _cap(p, kind, *caps, "📐 Every number from official timing and car data. Swipe through.",
               "💬 Who was your favourite driver today?")
    return files, cap


def lap_chart_data(oc, year: int, ck: int) -> dict:
    """Race position by lap for every driver (Michel, 22 Nov; reference flabo.jp lap chart). Position at the end of
    lap L is the order in which the cars completed lap L (timing), lap 0 is the starting grid. Pit laps carry the
    compound fitted for the next stint; safety car, VSC and red flag laps come from race control."""
    from .gp_facts import DRIVERS
    sk = _session(oc, year, ck, "Race")
    codes, cols = _codes(oc, sk)
    laps = oc.frame("laps", session_key=sk)
    laps = laps[laps["date_start"].notna()].copy()
    laps["start"] = pd.to_datetime(laps["date_start"], format="ISO8601", utc=True)
    laps = laps.sort_values(["driver_number", "lap_number"])
    # End of lap L: the start of the same car's lap L+1, else start plus lap time. OpenF1 leaves lap_duration empty
    # on some laps (Lusail 2026 lap 22, 13 cars), which threw GAS from 14th to 6th for one lap.
    nxt = laps.groupby("driver_number")["start"].shift(-1)
    nxt = nxt.where(laps.groupby("driver_number")["lap_number"].shift(-1) == laps["lap_number"] + 1)
    laps["end"] = nxt.fillna(laps["start"] + pd.to_timedelta(laps["lap_duration"], unit="s"))
    laps = laps[laps["end"].notna()]
    laps["code"] = laps["driver_number"].map(lambda n: codes.get(int(n)))
    n = race_laps(laps)
    laps = laps[laps["lap_number"] <= n]
    pos = {}
    reach = laps.groupby("code")["lap_number"].max().to_dict()       # last lap each car has a timed end for
    for L, g in laps.groupby("lap_number"):
        # a lap where a car still running has no end time cannot be ranked: leave it blank for everyone and let the
        # line join the laps either side (Lusail 2026 lap 22: 13 cars without a time put GAS 6th)
        have = set(g["code"])
        if any(c_ not in have for c_, m in reach.items() if m > L):
            for c_ in g["code"]:
                pos.setdefault(c_, {})
            continue
        for k, c_ in enumerate(g.sort_values("end")["code"]):
            pos.setdefault(c_, {})[int(L)] = k + 1
    for L in scrambled_laps(pos, n):            # a glitch lap is left blank for everyone; the line joins either side
        log.warning("lap chart: lap %d order is a timing glitch, left blank", L)
        for v in pos.values():
            v.pop(L, None)
    try:
        grid = {codes.get(int(r["driver_number"])): int(r["position"]) for r in oc.get("starting_grid", session_key=sk)}
    except Exception:
        grid = {}
    if not grid:
        grid = {c_: v.get(1) for c_, v in pos.items()}
    stints = {}
    for s in sorted(race_stints(oc, sk, year, ck), key=lambda s: (s["driver_number"], s["stint_number"])):
        c_ = codes.get(int(s["driver_number"]))
        if c_ and s.get("lap_start") is not None:
            stints.setdefault(c_, []).append((int(s["lap_start"]), str(s.get("compound") or "UNKNOWN").upper()))
    rows = []
    mate = {}
    for c_ in pos:
        team = DRIVERS.get(c_, (None, "?"))[1]
        mate.setdefault(team, []).append(c_)
    for c_, v in pos.items():
        team = DRIVERS.get(c_, (None, "?"))[1]
        series = [grid.get(c_)] + [v.get(L) for L in range(1, n + 1)]
        st = stints.get(c_, [])
        stops = [(a - 1, comp) for a, comp in st[1:]]
        fin = lambda q: (pos[q].get(n) or 99, -max(pos[q]))                       # finished ahead, else ran longer
        rows.append({"code": c_, "color": cols.get(c_), "dashed": len(mate[team]) > 1 and c_ != min(mate[team], key=fin),
                     "pos": series, "stops": stops, "start": st[0][1] if st else None})
    return {"n": n, "rows": rows, "neutral": sorted(_neutral_laps(oc.get("race_control", session_key=sk)))}


def scrambled_laps(pos: dict[str, dict[int, int]], n: int, jump: int = 3) -> set[int]:
    """Laps whose order is a timing glitch, not racing: at least a quarter of the field (and 4 cars) sit `jump`
    places away from both the lap before and the lap after (Yas Marina 2026 lap 20: OpenF1 lap times put PIA 11th
    and HUL 1st for one lap, every other lap clean)."""
    bad = set()
    for L in range(2, n):
        odd = sum(1 for v in pos.values() if all(v.get(q) is not None for q in (L - 1, L, L + 1))
                  and abs(v[L] - v[L - 1]) >= jump and abs(v[L] - v[L + 1]) >= jump)
        if odd >= max(4, len(pos) // 4):
            bad.add(L)
    return bad


def glitch_gap_laps(gaps: list[list[float]], jump: float = 10.0) -> set[int]:
    """Laps (1 based) where the gap to the leader jumps for the whole field at once and drops back the lap after: a
    bad leader lap time (Yas Marina 2026 lap 20: every car about 55 s further back for one lap)."""
    bad = set()
    if not gaps:
        return bad
    n = min(len(g) for g in gaps)
    for i in range(1, n - 1):
        rise = [g[i] - max(g[i - 1], g[i + 1]) for g in gaps]
        if len(rise) >= 3 and float(np.median(rise)) > jump:
            bad.add(i + 1)
    return bad


def race_laps(laps: pd.DataFrame) -> int:
    """Race distance in laps: the last lap timed for at least three drivers. OpenF1 can carry one stray lap past
    the flag (Lusail 2023 lists lap 58 of a 57 lap race)."""
    t = laps[laps["lap_duration"].notna()] if "lap_duration" in laps else laps
    per = t.groupby("lap_number")["driver_number"].nunique()
    full = per[per >= 3]
    return int(full.index.max()) if len(full) else int(laps["lap_number"].max())


def settle_start(order: list[dict], quiet: float = 3.0) -> list[dict]:
    """Timing positions just after the start come as a cascade while the cars cross the first timing lines (Lusail
    2026: HAD shown P1 and RUS dropping to 13th within 1 s, pole sitter RUS led throughout). Keep the grid order until
    the feed first goes quiet for `quiet` seconds, then show the state reached at that point in one step."""
    ev = sorted(order, key=lambda o: o["t"])
    later = [o for o in ev if o["t"] > 0]
    if not later:
        return ev
    end = later[-1]["t"]
    for a, b in zip(later, later[1:]):
        if b["t"] - a["t"] >= quiet:
            end = a["t"]
            break
    state = {}
    for o in ev:
        if o["t"] <= end:
            state[o["code"]] = o["pos"]
    grid = [o for o in ev if o["t"] <= 0]
    snap = [{"t": end, "code": c, "pos": p_} for c, p_ in state.items()]
    return grid + snap + [o for o in ev if o["t"] > end]


def replay_data(oc, year: int, ck: int, lap_from: int, lap_to: int, rot: float, session: str = "Race", dt: float = 0.33) -> dict:
    """Every car between two laps (Michel, 23 Nov: race replays with cars and timers). Window: from the start of
    lap_from (lap 1: the moment the polesitter's car moves off the grid, from its own speed trace) to the end of
    lap_to, both taken from the leader's timing. Positions on track: OpenF1 location, interpolated on a common
    clock, gaps over 2 s left empty. Tower: OpenF1 timing positions. PIT: pit timing. Safety car: race control."""
    sk = _session(oc, year, ck, session)
    codes, cols = _codes(oc, sk)
    num = {v: k for k, v in codes.items()}
    laps = oc.frame("laps", session_key=sk)
    n_laps = race_laps(laps)
    st = pd.to_datetime(laps["date_start"], format="ISO8601", utc=True, errors="coerce")
    laps = laps.assign(ts=st)
    start2 = laps[laps["lap_number"] == 2]["ts"].min()
    pos = oc.frame("position", session_key=sk)
    pos["ts"] = pd.to_datetime(pos["date"], format="ISO8601", utc=True)
    first = pos.sort_values("ts").groupby("driver_number").head(1)
    pole = int(first.sort_values("position").iloc[0]["driver_number"])
    car = oc.frame("car_data", [f"date>={(start2 - pd.Timedelta(seconds=240)).isoformat()}", f"date<={start2.isoformat()}"],
                   session_key=sk, driver_number=pole)
    ct = pd.to_datetime(car["date"], format="ISO8601", utc=True)
    still = ct[car["speed"].to_numpy(float) < 3]
    t_start = still.max() if len(still) else start2 - pd.Timedelta(seconds=100)
    t0 = t_start - pd.Timedelta(seconds=3) if lap_from == 1 else laps[laps["lap_number"] == lap_from]["ts"].min()
    if lap_to >= n_laps:
        lead = laps[laps["lap_number"] == n_laps].sort_values("ts").iloc[0]
        t1 = lead["ts"] + pd.Timedelta(seconds=float(lead["lap_duration"]) + 6)
    else:
        t1 = laps[laps["lap_number"] == lap_to + 1]["ts"].min()
    T = (t1 - t0).total_seconds()
    grid = np.arange(0.0, T, dt)
    a = math.radians(rot)
    cars = {}
    for n_, code in codes.items():
        loc = oc.frame("location", [f"date>={(t0 - pd.Timedelta(seconds=2)).isoformat()}", f"date<={(t1 + pd.Timedelta(seconds=2)).isoformat()}"],
                       session_key=sk, driver_number=n_)
        if loc.empty:
            continue
        lt = (pd.to_datetime(loc["date"], format="ISO8601", utc=True) - t0).dt.total_seconds().to_numpy()
        x, y = loc["x"].to_numpy(float), loc["y"].to_numpy(float)
        xr, yr = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
        gx, gy = np.interp(grid, lt, xr), np.interp(grid, lt, yr)
        near = np.abs(lt[np.clip(np.searchsorted(lt, grid), 0, len(lt) - 1)] - grid) <= 2.0
        gx[~near], gy[~near] = np.nan, np.nan
        ok = np.isfinite(gx)
        if not ok.any() or np.ptp(gx[ok]) + np.ptp(gy[ok]) < 200:
            continue                              # never moved in the window: did not start (Sainz, Lusail 2023)
        cars[code] = {"color": cols.get(code), "x": [None if q != q else round(float(q)) for q in gx],
                      "y": [None if q != q else round(float(q)) for q in gy]}
    order = []
    for _, r in pos.iterrows():
        tr = (r["ts"] - t0).total_seconds()
        if tr <= T:
            order.append({"t": round(max(tr, 0.0), 2), "code": codes.get(int(r["driver_number"])), "pos": int(r["position"])})
    if lap_from == 1:
        order = settle_start(order)
    pits = []
    for r in oc.get("pit", session_key=sk):
        tr = (pd.Timestamp(r["date"]) - t0).total_seconds()
        if 0 <= tr <= T:
            pits.append({"t": round(tr, 2), "code": codes.get(int(r["driver_number"])), "dur": float(r.get("pit_duration") or 25),
                         "lap": r.get("lap_number")})
    sc, on = [], None
    for r in sorted(oc.get("race_control", session_key=sk), key=lambda r: r["date"]):
        msg = (r.get("message") or "").upper()
        tr = (pd.Timestamp(r["date"]) - t0).total_seconds()
        if "SAFETY CAR DEPLOYED" in msg and "VIRTUAL" not in msg:
            on = tr
        elif on is not None and ("SAFETY CAR IN THIS LAP" in msg or "TRACK CLEAR" in msg or "GREEN" in msg):
            sc.append((round(max(on, 0.0), 2), round(min(tr, T), 2)))
            on = None
    sc = [w for w in sc if w[1] >= 0 and w[0] <= T]
    lead_laps = [{"t": round((laps[laps["lap_number"] == L]["ts"].min() - t0).total_seconds(), 2), "lap": int(L)}
                 for L in range(max(2, lap_from), min(lap_to, n_laps) + 1)]
    return {"t": grid.round(2).tolist(), "cars": cars, "order": order, "pits": pits, "sc": sc, "laps": lead_laps,
            "lap_from": lap_from, "n_laps": n_laps, "clock0": round((t0 - t_start).total_seconds(), 2),
            "pole": codes.get(pole)}


def L_code(Ls, k):
    return Ls[k]["code"]

# ---------------------------------------------------------------- production (Michel, 17 Nov: approved, post at half past)

# day offset from qualifying day -> {hour PT: kind}; posted at HH:30, between the hourly stories
REEL_SLOTS = {
    # Michel, 20 Nov growth plan: Reels reach about 35x more accounts than stories, and braking and pedal Reels
    # lead (braker_z2 2,213, pedal_record 1,853, pedal_wet 1,646 accounts reached at Las Vegas 2026). So 2 to 4
    # Reels every race week day, braking and pedal first. hourly.SLOTS adds Reels at HH:04 on days -3 to 0.
    # Michel, 30 Nov: standings, teammates and guess Reels are dropped (47 measured Reels: 258 to 736 views each
    # against a median of 1,220; braking and overtakes lead with 102,646 and 59,095). Monday and Tuesday carry
    # the Reels of the race before (posted by hand, about one every 3 h), so no slots there.
    -3: {12: "braker", 21: "pedal_record"},                    # + History Reel at 18:04
    -2: {12: "braker_z2", 15: "pedal_pole", 21: "overtake_spots"},
    -1: {12: "braker_z3", 15: "ghost"},                        # + pedal_wet 9:04, braker_fp2 18:04
    0: {12: "board_q", 15: "ghost_q", 19: "pedal_fp3"},        # board_q: the standard first quali Reel (Michel, 20 Nov)
    1: {8: "ribbon_q", 10: "strengths_q", 12: "delta_q_ver_rus", 14: "strengths_q_ant_rus_lec_ham", 22: "overtakes_race"},   # Las Vegas 2026: all approved
    # Reels before 4 PM, then race news only (Michel, 21 Nov); braker_fp2 off (not previewed)   # night qualifying; delta_q_ver_rus is the
    # Las Vegas 2026 front row (elsewhere it finds no such pair and falls back); board_q went out Friday night there   # night qualifying (Las Vegas style);
    # Michel, 20 Nov: one ghost a day at most, new formats around it. ghost_fp3_* stay buildable for other circuits.
}
# A slot whose data is not in (live session not run yet, no wet pole here) takes the next of these not yet
# posted this GP, best reach first (hourly.build_reel)
FALLBACK = ["braker_z3", "braker_z2", "braker", "pedal_pole", "pedal_record", "ghost", "overtake_spots"]
# Dropped on 30 Nov (Michel): still buildable by hand, never scheduled and never a fallback
DROPPED = ("guess", "guess2023", "teammates", "teammates_race", "points", "points_teams")
# Last line of every Reel caption and the end card: a reason to send it (sends per reach is the signal
# Instagram leans on for reach to non followers). Keyed by the start of the kind.
SEND = {
    "braker": "Send it to the friend who thinks he knows who brakes latest.",
    "pedal": "Send it to someone who has never ridden a lap from the inside.",
    "ghost": "Send it to the friend you argue F1 with.",
    "guess": "Send it to a friend and see who gets it first.",
    "teammates": "Send it to a fan of the driver on the wrong side of this.",
    "points": "Send it to the friend who already called P2.",
    "ribbon": "Send it to someone who thinks a lap is just flat out.",
    "board": "Send it to the friend who still thinks it was the car.",
    "strengths": "Send it to the friend who says it is all about the engine.",
    "delta": "Send it to the friend who argues about who was really faster.",
}


def send_line(kind: str) -> str:
    return next((v for k, v in SEND.items() if kind.startswith(k)), "Send it to the friend who needs to see this.")


TAGS = "#F1 #Formula1 {ev} #F1Telemetry #RaceWeek"


END_S = 2.5                      # seconds of end card after every Reel


def end_card(p, kind: str, out: Path) -> Path:
    """Closing frame of a Reel: the reason to send it, the site and the handle (Michel, 20 Nov growth plan)."""
    import textwrap
    from . import style as S
    P.set_event(p)
    c = _card(p)
    body = send_line(kind).removeprefix("Send it to ").rstrip(".")
    c.text(0.5, 0.64, "SEND IT TO", 18, color=P.CYAN, weight=600, track=True)
    for k, ln in enumerate(textwrap.wrap(body, 24)):
        c.text(0.5, 0.585 - k * 0.042, ln, 44, weight=300)
    c.rule(0.45, 0.55, 0.43)
    c.text(0.5, 0.38, S.SITE, 34, color=P.CYAN, weight=300)
    c.text(0.5, 0.345, "Every session, decoded in telemetry", 20, color=P.MUTED, weight=300)
    c.text(0.5, 0.29, f"Follow {S.HANDLE}", 26, weight=300)
    _foot(c, SRC_TEL)
    return c.save(out)


def append_end(video: Path, card: Path, seconds: float = END_S) -> Path:
    """Re-encode the Reel with the end card held for `seconds`, same settings as render.Reel."""
    import subprocess
    from .render import W
    tmp = video.with_name(video.stem + "_end.mp4")
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-loop", "1", "-framerate", str(FPS), "-t", f"{seconds}",
        "-i", str(card), "-filter_complex",
        f"[0:v]setsar=1,fps={FPS}[a];[1:v]scale={W}:{H_REEL},setsar=1,format=yuv420p[b];[a][b]concat=n=2:v=1:a=0[o]",
        "-map", "[o]", "-an", "-c:v", "libx264", "-profile:v", "high", "-preset", "veryfast", "-crf", "21",
        "-maxrate", "12M", "-bufsize", "24M", "-pix_fmt", "yuv420p", "-g", str(FPS * 2), "-movflags", "+faststart",
        str(tmp)], check=True)
    tmp.replace(video)
    return video


def _ctx(p):
    from ..__main__ import schedule
    from ..ingest import corner_markers
    from ..openf1 import OpenF1
    oc = OpenF1()
    sess = [s for s in schedule(oc, p.season) if s["round"] == p.round]
    ck = int(sess[0]["circuit_key"])
    mk = corner_markers(p.season - 1, ck)
    return oc, ck, (mk.attrs.get("rotation", 0.0) if len(mk) else 0.0)


def _poles(p) -> dict:
    from .. import jolpica
    cid = next(e["circuit_id"] for e in jolpica.events(p.season) if e["round"] == p.round)
    out = {}
    for y in range(p.season - 3, p.season):
        ev = next((e for e in jolpica.events(y) if e["circuit_id"] == cid), None)
        if not ev:
            continue
        q = jolpica._get(f"{y}/{ev['round']}/qualifying.json?limit=3")["RaceTable"]["Races"]
        if q and q[0].get("QualifyingResults"):
            x = q[0]["QualifyingResults"][0]
            t = x.get("Q3") or x.get("Q2") or x.get("Q1")
            m_, _, sec = t.rpartition(":")
            out[y] = {"code": x["Driver"].get("code"), "time": t, "ms": (int(m_ or 0) * 60 + float(sec)) * 1000}
    return out


def _dry_poles(p, oc, ck, rot) -> list[dict]:
    laps = []
    for y, v in sorted(_poles(p).items(), reverse=True):
        try:
            lap = lap_of(oc, y, ck, "Qualifying", rot, v["code"], v["ms"])
        except Exception as e:
            log.warning("pole lap %s: %s", y, e)
            continue
        if (lap.get("compound") or "").upper() in ("SOFT", "MEDIUM", "HARD"):
            lap["official"] = v["time"]
            laps.append(lap)
    return laps


def _colors_now(oc, season: int, fallback: dict) -> dict:
    """Team colours of this season's latest race (so new drivers and teams get theirs)."""
    try:
        rs = oc.frame("sessions", year=season, session_name="Race")
        sk = int(rs.sort_values("date_start").iloc[-1]["session_key"])
        return {**fallback, **_codes(oc, sk)[1]}
    except Exception:
        return dict(fallback)


def _q_official(p) -> list[dict]:
    """Official qualifying order and times: Jolpica, or while Jolpica has not published yet, the session report
    in SESSION_NEWS (times checked in two outlets by the report task). Same shape as live._q_results."""
    from .live import _q_results
    res = _q_results(p)
    if res and any(r.get("q1") or r.get("q2") or r.get("q3") for r in res):
        return res
    if res:                                       # Jolpica has the order but no times yet (Lusail 2026, a day on)
        log.info("Jolpica qualifying has no times yet: using the session report")
    from .gp_facts import SESSION_NEWS
    try:
        rows = SESSION_NEWS[p.title][p.season]["Q"][0]["standings"]
    except (KeyError, IndexError, TypeError):
        return []
    m_, _, sec = rows[0][1].rpartition(":")
    base = int(m_ or 0) * 60 + float(sec)
    out = []
    for k, r in enumerate(rows):
        s_ = base if k == 0 else base + float(r[1].lstrip("+"))
        t = f"{int(s_ // 60)}:{s_ % 60:06.3f}"
        out.append({"code": r[0], "pos": k + 1, "team": None, "q1": None, "q2": None, "q3": t})
    log.info("qualifying times from the session report (Jolpica not published yet)")
    return out


def prebuilt(p, name: str, video: Path, fetch=None) -> list[str] | None:
    """A Reel that was rendered and frame checked outside this workflow (the 3D Reels, Three.js), then approved by
    Michel as a file. The spec in prebuilt/<name>.json pins the file by commit and sha256, so what posts is exactly
    what he saw, and names the Grand Prix it belongs to. Writes the video and returns the caption blocks; None when
    the spec is for another Grand Prix or the file does not match."""
    import hashlib
    path = Path(__file__).parent / "prebuilt" / f"{name}.json"
    if not path.exists():
        log.warning("prebuilt %s: no spec", name)
        return None
    spec = json.loads(path.read_text())
    if (spec["season"], spec["round"]) != (p.season, p.round):
        log.warning("prebuilt %s is for %s round %s, not %s round %s", name, spec["season"], spec["round"], p.season, p.round)
        return None
    if fetch is None:
        import requests

        def fetch(url):
            r = requests.get(url, timeout=120)
            r.raise_for_status()
            return r.content
    data = fetch(spec["url"])
    if hashlib.sha256(data).hexdigest() != spec["sha256"]:
        log.error("prebuilt %s: the file does not match the approved sha256, nothing built", name)
        return None
    video.write_bytes(data)
    log.info("prebuilt %s: %d bytes, sha256 matches", name, len(data))
    return list(spec["caption"])


def _cap(p, kind: str, *blocks) -> str:
    from .captions import FOOTER, clean, event_tag, paragraphs
    return clean(paragraphs(*blocks, FOOTER, TAGS.format(ev=event_tag(p.event))))


def build(p, kind: str, out: Path) -> tuple[Path, str] | None:
    """Render one Reel for the hourly pipeline: (video, caption), or None when its data is not in."""
    import subprocess
    from .captions import drv
    from .extras import circuit_history
    out.mkdir(parents=True, exist_ok=True)
    video = out / f"reel_{kind}.mp4"
    oc, ck, rot = _ctx(p)
    name = p.title.title()
    if kind == "pedal_record":
        h = [x for x in circuit_history(p.season, p.round) if x["year"] == p.ref_year]
        if not h or h[0]["fl_code"] != p.driver:
            return None
        from .insights import gather as ig
        plan = ig(p.season, p.round, p.title).get("plan", {}).get(p.driver, [])
        cpd = next((c_ for c_, a_, b_ in plan if a_ <= h[0]["fl_lap"] <= b_), None)
        lap = {"t": p.t.tolist(), "dist": p.dist.tolist(), "speed": p.speed.tolist(), "throttle": p.throttle.tolist(),
               "brake": p.brake.tolist(), "gear": p.gear.tolist(), "x": p.x.tolist(), "y": p.y.tolist(), "lap_s": p.lap_s,
               "compound": cpd, "lap": h[0]["fl_lap"]}
        # last year's fastest race lap, not always the circuit record (Yas Marina 2025: LEC 1:26.725, record MAG 1:25.637 in 2024)
        pedal(p, lap, video, ["Inside the", f"{p.ref_year} fastest lap"], f"{p.driver}, {p.ref_year}, lap {h[0]['fl_lap']}, {h[0]['fl_time']}")
        cap = _cap(p, kind, f"🎥 Inside the fastest lap of the {p.ref_year} {name} race: {drv(p.driver, p.colors)}, {h[0]['fl_time']} on lap {h[0]['fl_lap']} (official timing).",
                   "👀 Throttle, brake, gear and speed, live on the map, shown faster than real time.",
                   f"🏁 Top speed {p.stats['top_speed']} km/h, {p.stats['flat_pct']}% of the lap flat out.",
                   "💾 Save it.\n💬 Who are you backing this weekend?")
    elif kind in ("braker", "braker_fp2"):
        from .lapdata import zones
        z = max(zones(p), key=lambda z: z["entry"])
        zone = {"turn": z["turn"], "entry": z["entry"], "xy": [float(p.x[z["imin"]]), float(p.y[z["imin"]])]}
        frac = float(p.dist[z["imin"]] / p.dist[-1])
        if kind == "braker":
            rows, year, label = brake_rows_race(oc, p.ref_year, ck, rot, tuple(zone["xy"]), ref_frac=frac), p.ref_year, "race"
        else:
            rows, year, label = brake_rows_race(oc, p.season, ck, rot, tuple(zone["xy"]), "Practice 2", 5, frac), p.season, "FP2"
        if len(rows) < 8:
            return None
        log.info("BRAKER_JSON " + json.dumps({"rows": rows, "zone": zone, "year": year, "label": label,   # local review render
                                              "p": {"title": p.title, "season": p.season, "round": p.round, "country": p.country}},
                                             default=float, separators=(",", ":")))
        braker(p, rows, zone, video, year, label)
        good = [r for r in rows if r.get("n", 0) >= 10 and r["err"] <= 10] or rows
        lead = good[0]
        cap = _cap(p, kind, f"🛑 Who brakes latest {NICK.get(p.title, 'into the fastest braking zone')}? {year} {label}, every green lap.",
                   f"🥇 {drv(lead['code'], p.colors)} leads: brakes {lead['m']:.0f} m before the slowest point of the corner (±{lead['err']:.0f} m).",
                   "ℹ️ Median of each driver's green laps; the ± is the standard error. Telemetry: OpenF1.",
                   "💬 Who are you backing this weekend?" if kind == "braker" else "💬 Who was your favourite driver today?")
    elif kind in ("guess", "guess_fp2"):
        if kind == "guess":
            lap = lap_of(oc, p.season - 2, ck, "Race", rot)
            what = f"fastest lap of the {lap['year']} race here"
        else:
            try:
                lap = lap_of(oc, p.season, ck, "Practice 2", rot)
            except Exception:
                return None
            what = f"fastest lap of FP2, {name} {p.season}"
        log.info("GUESS_JSON " + json.dumps({"lap": lap, "what": what,                                    # local review render
                                             "p": {"title": p.title, "season": p.season, "round": p.round, "country": p.country}},
                                            default=float, separators=(",", ":")))
        guess(p, lap, video, what)
        cap = _cap(p, kind, f"🕵️ Who is it? The {what}.", "👀 One speed trace, no names. Watch to the end for the answer.",
                   "💬 Comment your guess before the reveal!", "ℹ️ Lap time: official timing. Telemetry: OpenF1.")
    elif kind == "teammates":
        from . import news
        st = news.standings(p.season)
        rows = season_quali(p.season, st["after_round"])
        cols = _colors_now(oc, p.season, p.colors)
        teammates(p, rows, st["after_round"], video, cols, [t["name"] for t in st["teams"]])
        cap = _cap(p, kind, f"⚔️ Teammate wars: {p.season} qualifying head to head, after round {st['after_round']}.",
                   "📊 Final qualifying classification each round, the rounds both drivers took part in.",
                   "💬 Which duel surprises you most? Tell us below.")
    elif kind == "points":
        from . import news
        st = news.standings(p.season)
        pts = season_points(p.season, st["after_round"])
        codes = [r["code"] for r in st["drivers"][1:5]]
        pointsrace(p, pts, codes, _colors_now(oc, p.season, p.colors), video)
        a, b = st["drivers"][1], st["drivers"][2]
        cap = _cap(p, kind, f"📈 The fight for P2 in {p.season}, round by round.",
                   f"{drv(a['code'], p.colors)} {a['pts']:.0f} pts\n{drv(b['code'], p.colors)} {b['pts']:.0f} pts",
                   f"ℹ️ Official standings after round {st['after_round']}.", "💬 Who finishes second? Tell us below.")
    elif kind in ("ghost", "pedal_pole"):
        laps = _dry_poles(p, oc, ck, rot)
        if kind == "ghost":
            if len(laps) < 2:
                return None
            a, b = sorted(laps[:2], key=lambda l: l["year"])
            ghost(p, a, b, video, ["Two poles,", "one Strip" if p.title == "LAS VEGAS" else "one track"])
            fast = a if a["lap_s"] < b["lap_s"] else b
            cap = _cap(p, kind, f"👻 Two {name} poles on one map: {drv(a['code'], p.colors)} {a['year']} {a['official']} vs {drv(b['code'], p.colors)} {b['year']} {b['official']}.",
                       f"⏱️ {fast['code']} {fast['year']} quicker by {abs(a['lap_s'] - b['lap_s']):.3f} s (official pole times).",
                       "💬 Who are you backing this weekend?")
        else:
            if not laps:
                return None
            lap = laps[0]
            pedal(p, lap, video, ["Inside the", f"{lap['year']} pole lap"], f"{lap['code']}, {lap['year']} qualifying, {lap['official']}")
            cap = _cap(p, kind, f"🎥 Inside the {lap['year']} {name} pole lap: {drv(lap['code'], p.colors)}, {lap['official']}.",
                       "👀 Throttle, brake, gear and speed on the map, shown faster than real time.",
                       "💾 Save it.\n💬 Who are you backing this weekend?")
    elif kind == "pedal_q":
        res = _q_official(p)
        pole = res[0] if res else None
        try:
            ms = None
            if pole:
                t = pole["q3"] or pole["q2"] or pole["q1"]
                m_, _, sec = t.rpartition(":")
                ms = (int(m_ or 0) * 60 + float(sec)) * 1000
            lap = lap_of(oc, p.season, ck, "Qualifying", rot, pole["code"] if pole else None, ms)
        except Exception:
            return None
        official = (pole["q3"] or pole["q2"]) if pole else _clock(lap["lap_s"])
        from .gp_facts import grid_pole
        gp = grid_pole(p.season, p.round, lap["code"])
        pedal(p, lap, video, ["Inside the", "fastest quali lap" if gp else "pole lap"], f"{lap['code']}, {name} {p.season}, {official}")
        cap = _cap(p, kind, (f"🎥 Inside the fastest qualifying lap in {name}: {drv(lap['code'], p.colors)}, {official}. {gp} starts from pole after grid penalties."
                             if gp else f"🎥 Inside the {name} pole lap: {drv(lap['code'], p.colors)}, {official}."),
                   "👀 Every input on the lap, live on the map, shown faster than real time.",
                   "💾 Save it.\n💬 Who beats it in the race? Tell us below.")
    elif kind in ("lap_dna_q", "lap_dna_r"):     # throttle, brake and gear, every metre of one lap (Michel, 24 Nov)
        from . import reels_cam
        sess, what = ("Qualifying", "qualifying") if kind == "lap_dna_q" else ("Race", "race")
        try:
            lap = lap_of(oc, p.season, ck, sess, rot)
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        need = ("throttle", "brake", "gear", "speed", "x", "y", "dist", "t")
        if any(k not in lap for k in need):
            return None
        lap, gone = drop_stale(lap, need)
        if gone:
            log.info("%s: removed %d stale samples after an OpenF1 dropout at %s m", kind, len(gone),
                     ", ".join(f"{d:.0f}" for d in gone))
        off = _clock(lap["lap_s"])
        log.info("LAPDNA_JSON " + json.dumps({k: (list(map(float, lap[k])) if k in need else lap[k])
                                              for k in need + ("lap_s", "code", "color", "compound")}, separators=(",", ":")))
        # the header already names the GP and season: with them the line ran edge to edge (Yas Marina 2026)
        reels_cam.lap_dna(p, lap, video, ["Every input.", "One lap."],
                          f"{lap['code']}, fastest {what} lap, {off}", official=off)
        cap = _cap(p, kind, f"🧬 The fastest {what} lap at {name} in {p.season}: {drv(lap['code'], p.colors)}, {off}. "
                            "Every input, painted on the track as it happens.",
                   "🟢 full throttle  🟡 part throttle  ⚪ coasting  🔴 braking. Line width is speed, the circled numbers are "
                   "the gear at each slow corner. The wheel is the whole lap, its inner ring the gear.",
                   "📐 OpenF1 car data at about 4 samples a second: brake is on or off, not pressure.",
                   "💬 Who are you backing this weekend?")
    elif kind == "team_ghost_q":                 # best lap of each of the 4 quickest teams, one map (Michel, 24 Nov)
        from . import reels_cam
        res = _q_official(p)
        seen, pick = set(), []
        big4 = ("McLaren", "Red Bull", "Mercedes", "Ferrari")          # Michel: one driver per top team
        for r_ in res:
            tm = r_.get("team") or ""
            if tm in big4 and tm not in seen and (r_.get("q3") or r_.get("q2") or r_.get("q1")):
                seen.add(tm), pick.append(r_)
            if len(pick) == 4:
                break
        if len(pick) < 4:
            return None
        laps = []
        try:
            for r_ in pick:
                t_ = r_["q3"] or r_["q2"] or r_["q1"]
                m_, _, sec = t_.rpartition(":")
                s_ = int(m_ or 0) * 60 + float(sec)
                laps.append(lap_of(oc, p.season, ck, "Qualifying", rot, r_["code"], s_ * 1000)
                            | {"official_s": s_, "official": t_, "team": TEAM_SHORT.get(r_["team"], r_["team"])})
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        need = ("speed", "x", "y", "dist", "t")
        log.info("TEAMS_JSON " + json.dumps([{k: (list(map(float, L[k])) if k in need else L.get(k)) for k in
                                               need + ("lap_s", "code", "color", "official_s", "official", "sectors", "team")}
                                              for L in laps], separators=(",", ":")))
        reels_cam.team_ghost(p, laps, video, ["4 teams.", "One lap."], f"Best lap of each team, {name} {p.season} qualifying")
        lines = [f"{L['team']}: {drv(L['code'], p.colors)} {L['official']}" for L in laps]
        cap = _cap(p, kind, f"🏁 The best qualifying lap of the four quickest teams at {name} {p.season}, on one map.",
                   "\n".join(lines),
                   "🗺️ The track fills in with the quickest team in each mini sector; the gaps move once per mini sector.",
                   "📐 OpenF1 telemetry, scaled to the official lap times. Sector winners from official timing.",
                   "💬 Who are you backing this weekend?")
    elif kind.startswith("fp_short_") or kind.startswith("fp_long_"):   # practice per team (Michel, 27 Nov)
        from . import reels_cam
        fp = kind.split("_")[-1]
        sess = FP_NAMES.get(fp)
        if not sess:
            return None
        try:
            D = practice_data(oc, p.season, ck, sess)
        except Exception as e:
            log.warning("%s: OpenF1 not available (%s), trying FastF1", kind, e)
            try:
                D = practice_data_ff1(p.season, p.event, fp)
            except Exception as e2:
                log.warning("%s: data not in: %s", kind, e2)
                return None
        log.info("PRACTICE_JSON " + json.dumps(D, separators=(",", ":")))
        FP = fp.upper()
        if kind.startswith("fp_short_"):
            T = [t for t in D["teams"] if t["best"]]
            if len(T) < 8:
                return None
            reels_cam.team_reveal(p, T, video, [f"{FP}: one lap pace.", "Every team."], f"{name} {FP}, best lap per team",
                                  src=f"Lap times and tyres: {SRC_LABEL.get(D.get('source'), SRC_LABEL['OpenF1'])}. Fuel loads unknown")
            T.sort(key=lambda t: t["best"]["lap_s"])
            lead = T[0]["best"]["lap_s"]
            soft = [t["team"] for t in T if t["best"]["compound"] == "SOFT"]
            lines = [f"{k + 1}. {t['team']}: {drv(t['best']['code'], p.colors)} {lap_time(round(t['best']['lap_s'] * 1000))} "
                     f"({(t['best']['compound'] or '?').lower()})" + ("" if k == 0 else f" +{t['best']['lap_s'] - lead:.3f}")
                     for k, t in enumerate(T)]
            cap = _cap(p, kind, f"⏱️ {FP} at {name}: the best lap of every team, revealed from slowest to fastest.",
                       "\n".join(lines),
                       f"🔴 Set on softs: {len(soft)} of {len(T)} teams. Practice: fuel loads and engine modes are unknown, "
                       "so read the order as a hint, not a verdict.",
                       f"📐 {D.get('source', 'OpenF1')} lap times and tyre stints.", "💬 Who was your favourite driver today?")
        else:
            T = [t for t in D["teams"] if t["run"]]
            if len(T) < 5:
                return None
            reels_cam.longrun_dots(p, T, video, [f"{FP}: race pace.", "Who is quickest over a run?"],
                                   f"{name} {FP}, longest run per team", race_call=(fp == "fp2"),
                                   src=f"Runs of 6+ timed laps on one set. {D.get('source', 'OpenF1')} lap times. Fuel loads unknown")
            T.sort(key=lambda t: t["run"]["median"])
            lead = T[0]["run"]["median"]
            lines = [f"{k + 1}. {t['team']}: {drv(t['run']['code'], p.colors)} {lap_time(round(t['run']['median'] * 1000))} "
                     f"median over {len(t['run']['laps'])} laps on {t['run']['compound'].lower()}s"
                     + ("" if k == 0 else f" (+{t['run']['median'] - lead:.3f})") for k, t in enumerate(T)]
            gap2 = T[1]["run"]["median"] - lead if len(T) > 1 else 0
            call = (f"🏁 For Sunday: {T[0]['team']} looks quickest on race runs, {gap2:.3f} s a lap clear of {T[1]['team']}."
                    if gap2 >= 0.1 else f"🏁 For Sunday: {T[0]['team']} and {T[1]['team']} are within {gap2:.3f} s a lap. Too close to call.")
            cap = _cap(p, kind, f"🔁 {FP} at {name}: each team's longest run on one set of tyres, one dot per lap.",
                       "\n".join(lines),
                       call if fp == "fp2" else FP_LONG_NOTE.get(fp, FP_LONG_NOTE["fp1"]),
                       "📐 Runs of 6+ timed laps on one set; pit laps and laps more than 3% off the run's pace left out. "
                       f"Fuel loads and compounds differ between teams, so this is a hint, not a verdict. {D.get('source', 'OpenF1')} lap times and stints.",
                       "💬 Who are you backing this weekend?")
    elif kind == "topspeed_race":                # every lap's speed trap, dot by dot (Michel, 24 Nov)
        from . import reels_cam
        try:
            D = topspeed_data(oc, p.season, ck)
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        if len(D["rows"]) < 10 or sum(1 for r in D["rows"] if sum(1 for q in r["pts"] if not q[2]) >= 8) < 5:
            return None                                     # too few clean air laps to rank anyone honestly
        log.info("TOPSPEED_JSON " + json.dumps(D, separators=(",", ":")))
        drs = p.season < 2026                                   # DRS was dropped from 2026
        reels_cam.speed_swarm(p, D, video, ["Every lap.", "Who is really fastest?"], f"{name} {p.season} race, speed trap, every lap",
                              tow="TOW, DRS" if drs else "TOW")
        cl = lambda r: (float(np.median([q[1] for q in r["pts"] if not q[2]]))
                        if sum(1 for q in r["pts"] if not q[2]) >= 8 else 0.0)
        med = max(D["rows"], key=cl)
        tow_all = [q[1] for r in D["rows"] for q in r["pts"] if q[2]]
        cln_all = [q[1] for r in D["rows"] for q in r["pts"] if not q[2]]
        gain_ = float(np.median(tow_all) - np.median(cln_all)) if tow_all and cln_all else 0.0
        cap = _cap(p, kind, f"💨 Every lap's speed trap reading at {name} {p.season}, one dot per lap, every driver.",
                   f"🥇 Fastest in clean air: {drv(med['code'], p.colors)} {cl(med):.0f} km/h (median)\n" +
                   (f"🌀 Being within 1 s of another car was worth about {gain_:.0f} km/h at the trap" if gain_ >= 3 else
                    "🌀 Running within 1 s of another car gave no clear speed gain at the trap here"),
                   ("⚪ Hollow dots: within 1 s of the car ahead as that lap began (tow, and DRS range). " if drs else
                    "⚪ Hollow dots: within 1 s of the car ahead as that lap began (a tow). ") +
                   "Lap 1, pit laps and safety car laps are left out.",
                   "📐 OpenF1 speed trap and interval data.",
                   "💬 Who are you backing this weekend?")
    elif kind == "lap_dna_duel_q" or kind.startswith("lap_dna_duel_q_"):   # two laps as Lap DNA wheels (Michel, 24 Nov)
        from . import reels_cam
        res = _q_official(p)
        if len(res) < 2:
            return None
        want = kind.split("_")[4:] if kind != "lap_dna_duel_q" else []      # e.g. lap_dna_duel_q_pia_ver
        if want:
            pick = [r for w in want for r in res if r["code"] == w.upper()]
            if len(pick) < 2:
                return None
            pos_ = [res.index(r) + 1 for r in pick]
            res = pick
        else:
            pos_ = [1, 2]

        def _ms2(r):
            t = r["q3"] or r["q2"] or r["q1"]
            m_, _, sec = t.rpartition(":")
            return (int(m_ or 0) * 60 + float(sec)), t
        try:
            (sa, ta_), (sb, tb_) = _ms2(res[0]), _ms2(res[1])
            a = lap_of(oc, p.season, ck, "Qualifying", rot, res[0]["code"], sa * 1000) | {"official_s": sa, "official": ta_}
            b = lap_of(oc, p.season, ck, "Qualifying", rot, res[1]["code"], sb * 1000) | {"official_s": sb, "official": tb_}
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        need = ("throttle", "brake", "gear", "speed", "x", "y", "dist", "t")
        dump = lambda L: {k: (list(map(float, L[k])) if k in need else L.get(k)) for k in need + ("lap_s", "code", "color", "official_s", "official", "sectors")}
        log.info("DUEL_JSON " + json.dumps({"a": dump(a), "b": dump(b), "pos": pos_}, separators=(",", ":")))
        lab = lambda q: "Pole" if q == 1 else f"P{q}"
        reels_cam.lap_dna_duel(p, a, b, video, [f"{lab(pos_[0])} vs {lab(pos_[1])}.", "Where was it won?"],
                               f"{a['code']} vs {b['code']}, {name} {p.season} qualifying")
        cap = _cap(p, kind, f"🧬 {lab(pos_[0])} vs {lab(pos_[1])} at {name} {p.season}: {drv(a['code'], p.colors)} {ta_} vs {drv(b['code'], p.colors)} {tb_}, "
                            "both laps as Lap DNA wheels on one clock. The wheel that trails is the slower lap.",
                   "🗺️ The track fills in, mini sector by mini sector, in the colour of whoever was quicker there. "
                   "The final split is by the three official timing sectors.",
                   "📐 OpenF1 car data at about 4 samples a second, brake on or off. Mini sector gaps measured along the lap, scaled to the official times.",
                   "💬 Who are you backing this weekend?")
    elif kind == "ghost_q":                      # this year's pole lap vs P2, official qualifying times
        res = _q_official(p)
        if len(res) < 2:
            return None

        def _ms(r):
            t = r["q3"] or r["q2"] or r["q1"]
            m_, _, sec = t.rpartition(":")
            return (int(m_ or 0) * 60 + float(sec)) * 1000, t
        try:
            (ma, ta), (mb, tb) = _ms(res[0]), _ms(res[1])
            a = lap_of(oc, p.season, ck, "Qualifying", rot, res[0]["code"], ma) | {"year": p.season, "official": ta}
            b = lap_of(oc, p.season, ck, "Qualifying", rot, res[1]["code"], mb) | {"year": p.season, "official": tb}
        except Exception:
            return None
        from .gp_facts import grid_pole
        gp = grid_pole(p.season, p.round, a["code"])
        ghost(p, a, b, video, ["Fastest vs P2," if gp else "Pole vs P2,", "one map"], f"{a['code']} vs {b['code']}, {name} {p.season} qualifying, official times")
        cap = _cap(p, kind, (f"👻 The two fastest qualifying laps in {name}, replayed on one map: {drv(a['code'], p.colors)} {ta} vs {drv(b['code'], p.colors)} {tb}. {gp} starts from pole after grid penalties."
                             if gp else f"👻 Pole vs P2 in {name}, replayed on one map: {drv(a['code'], p.colors)} {ta} vs {drv(b['code'], p.colors)} {tb}."),
                   f"⏱️ The gap: {abs(ma - mb) / 1000:.3f} s (official qualifying times).",
                   "💬 Where was pole won? Tell us below.")
    elif kind == "pedal_fp3":                    # this year's fastest FP3 lap
        try:
            lap = lap_of(oc, p.season, ck, "Practice 3", rot)
        except Exception:
            return None
        pedal(p, lap, video, ["Inside the", "fastest FP3 lap"], f"{lap['code']}, {name} {p.season}, FP3, {_clock(lap['lap_s'])}")
        cap = _cap(p, kind, f"🎥 Inside the fastest FP3 lap in {name}: {drv(lap['code'], p.colors)}, {_clock(lap['lap_s'])}.",
                   "👀 Throttle, brake, gear and speed on the map, shown faster than real time.",
                   "💬 Does it carry into the race? Tell us below.")
    elif kind in ("ribbon_q", "delta_q") or kind.startswith("delta_q_"):
        from .gp_facts import grid_pole
        res = _q_official(p)

        def _ms(r):
            t = r["q3"] or r["q2"] or r["q1"]
            m_, _, sec = t.rpartition(":")
            return (int(m_ or 0) * 60 + float(sec)) * 1000, t
        if kind == "ribbon_q":
            if not res:
                return None
            ms, t = _ms(res[0])
            try:
                lap = lap_of(oc, p.season, ck, "Qualifying", rot, res[0]["code"], ms)
            except Exception:
                return None
            if abs(lap["lap_s"] * 1000 - ms) > 5:
                return None
            gp = grid_pole(p.season, p.round, lap["code"])
            label = "fastest in qualifying" if gp else "pole lap"
            speed_ribbon(p, lap | {"official": t, "label": label}, video, ["Every km/h of", "the fastest lap" if gp else "the pole lap"],
                         f"{lap['code']}, {name} {p.season} qualifying, {t}")
            sp = np.array(lap["speed"], float)
            cap = _cap(p, kind, f"🌈 Every km/h of the {'fastest qualifying' if gp else 'pole'} lap in {name} {p.season}: {drv(lap['code'], p.colors)}, {t}."
                                + (f" {gp} starts from pole after grid penalties." if gp else ""),
                       f"⚡ Top speed {sp.max():.0f} km/h, slowest corner {sp[5:-5].min():.0f} km/h (OpenF1 telemetry).",
                       "💬 Which corner would you take flat? Tell us below.")
        else:
            parts = kind.split("_")[2:]
            if len(parts) == 2:
                ra = next((r for r in res if r["code"] == parts[0].upper()), None)
                rb = next((r for r in res if r["code"] == parts[1].upper()), None)
            else:
                ra, rb = (res[0], res[1]) if len(res) > 1 else (None, None)
            if not ra or not rb:
                return None
            (ma, ta), (mb, tb) = _ms(ra), _ms(rb)
            try:
                a = lap_of(oc, p.season, ck, "Qualifying", rot, ra["code"], ma)
                b = lap_of(oc, p.season, ck, "Qualifying", rot, rb["code"], mb)
            except Exception:
                return None
            if abs(a["lap_s"] * 1000 - ma) > 5 or abs(b["lap_s"] * 1000 - mb) > 5:
                log.warning("delta_q: OpenF1 laps do not match the official qualifying times")
                return None
            delta_map(p, a, b, video, None, f"{a['code']} vs {b['code']}, {name} {p.season} qualifying",
                      (ma / 1000, mb / 1000))
            cap = _cap(p, kind, f"🟩 Mini sector by mini sector, {name} qualifying: {drv(a['code'], p.colors)} {ta} vs {drv(b['code'], p.colors)} {tb}.",
                       f"⏱️ The gap: {abs(mb - ma) / 1000:.3f} s (official qualifying times). The track turns the colour of whoever was quicker there.",
                       "💬 Where would you have found the time? Tell us below.")
    elif kind in ("board_q", "board_q_v2"):        # board_q_v2: the fixed board, reposted at Las Vegas 2026                      # top four qualifying laps on one animated board
        from .gp_facts import grid_pole
        res = _q_official(p)[:4]
        if len(res) < 2:
            return None
        laps, off, rows = [], [], []
        for r_ in res:
            t = r_["q3"] or r_["q2"] or r_["q1"]
            m_, _, sec = t.rpartition(":")
            ms = (int(m_ or 0) * 60 + float(sec)) * 1000
            try:
                L = lap_of(oc, p.season, ck, "Qualifying", rot, r_["code"], ms)
            except Exception:
                continue
            if abs(L["lap_s"] * 1000 - ms) > 5:
                continue
            laps.append(L), off.append(ms / 1000), rows.append((r_["code"], t))
        if len(laps) < 2 or rows[0][0] != res[0]["code"]:
            log.warning("board_q: OpenF1 laps do not match the official qualifying times")
            return None
        log.info("BOARD_LAPS_JSON " + json.dumps([{k: L[k] for k in ("code", "color", "t", "dist", "speed", "throttle", "brake", "x", "y", "lap_s")}
                                                 | {"official": o_} for L, o_ in zip(laps, off)], separators=(",", ":")))
        q_board(p, laps, off, video, ["Q3, the top four", "laps on one board"], f"{name} {p.season} qualifying, official times")
        gp = grid_pole(p.season, p.round, rows[0][0])
        st = [_lap_stats({k: np.array(L[k], float) for k in ("t", "throttle", "brake", "speed")}) for L in laps]
        lines = [f"{drv(c_, p.colors)} {t}: {s_['full']:.1f}% full throttle, top {s_['top']:.0f} km/h" for (c_, t), s_ in zip(rows, st)]
        cap = _cap(p, kind, f"📊 Q3 in {name}, the top {len(laps)} laps on one board." + (f" {gp} starts from pole after grid penalties." if gp else ""),
                   "\n".join(lines),
                   "📐 Throttle, brake and top speed: OpenF1 telemetry. Lap times: official qualifying.",
                   "💬 Who had the best lap in them? Tell us below.")
    elif kind == "strengths_q" or kind.startswith("strengths_q_"):   # where each car is strong (Michel, 20 and 21 Nov)
        from .gp_facts import Q_EXTRA
        allres = _q_official(p)
        pick = [c_.upper() for c_ in kind.split("_")[2:]]
        if pick:                                  # named drivers, best qualifying lap of each (Q1, Q2 or Q3)
            extra = Q_EXTRA.get((p.title, p.season), {})
            res = []
            for c_ in pick:
                r_ = next((r for r in allres if r["code"] == c_), None)
                if r_ is None and c_ in extra:
                    r_ = {"code": c_, "q1": None, "q2": None, "q3": extra[c_]}
                if r_ is None:
                    return None
                res.append(r_)
        else:
            res = allres[:4]
        laps, off = [], []
        for r_ in res:
            ts = [x for x in (r_["q1"], r_["q2"], r_["q3"]) if x]
            t = min(ts, key=lambda x: (int(x.rpartition(":")[0] or 0) * 60 + float(x.rpartition(":")[2]))) if ts else None
            m_, _, sec = t.rpartition(":")
            ms = (int(m_ or 0) * 60 + float(sec)) * 1000
            try:
                L = lap_of(oc, p.season, ck, "Qualifying", rot, r_["code"], ms)
            except Exception:
                continue
            if abs(L["lap_s"] * 1000 - ms) <= 5:
                laps.append(L), off.append(ms / 1000)
        if len(laps) < 3 or laps[0]["code"] != res[0]["code"]:
            return None
        log.info("STRENGTH_LAPS_JSON " + json.dumps([{k: L[k] for k in ("code", "color", "t", "dist", "speed", "throttle", "brake", "x", "y", "lap_s")}
                                                    | {"official": o_} for L, o_ in zip(laps, off)], separators=(",", ":")))
        D = strength_data(laps)
        if len(D["clean"]) < 2:
            return None
        cn = CORNER_NAMES.get((p.title, len(D["fa"]))) or [f"C{k + 1}" for k in range(len(D["fa"]))]
        if pick:
            hk = STRENGTH_HOOKS.get(kind, ["Where each car", "is strong"])
            sb_ = f"{name} {p.season} qualifying, best laps: " + ", ".join(L["code"] for L in laps)
        else:
            hk, sb_ = ["Where each car", "is strong"], f"{name} {p.season} Q3, the top {len(laps)} laps"
        strengths(p, laps, off, video, hk, sb_, cn, D["clean"], STRENGTH_ROWS.get(kind, ("top", "apex", "brake")))
        sess = {}
        for r_ in res:
            ts = {q: r_[q] for q in ("q1", "q2", "q3") if r_[q]}
            if ts:
                sess[r_["code"]] = min(ts, key=lambda q: int(ts[q].rpartition(":")[0] or 0) * 60 + float(ts[q].rpartition(":")[2])).upper()
        sess.update(Q_EXTRA_SESSION.get((p.title, p.season), {}))
        cap = _cap(p, kind, *strength_caption(p, D, cn, "best qualifying laps" if pick else None,
                                              "strip" in STRENGTH_ROWS.get(kind, ()), sess if pick and len(set(sess.values())) > 1 else None))
    elif kind == "overtakes_race":              # every on track pass, every race (Michel, 21 Nov)
        from . import season_highlights as SH
        try:
            O = overtake_data(oc, p.season, ck, rot)
            ref = lap_of(oc, p.season, ck, "Race", rot)
        except Exception as e:
            log.warning("overtakes_race: data not in: %s", e)
            return None
        if len(O["passes"]) < 5:
            return None
        R_ = {k: np.array(v, float) if isinstance(v, list) else v for k, v in ref.items()}
        for q in O["passes"]:                     # time share of the lap -> distance share on the reference lap
            q["frac"] = float(np.interp(q["tfrac"] * R_["t"][-1], R_["t"], R_["dist"]) / R_["dist"][-1])
        D = strength_data([ref, ref])
        cn = CORNER_NAMES.get((p.title, len(D["fa"])))
        cf = dict(zip(cn, D["fa"])) if cn else None
        log.info("PASSES_JSON " + json.dumps({"passes": O["passes"], "raw": O["raw"], "laps": O["laps"], "neutral": O["neutral"],
                                              "ref": {k: ref[k] for k in ("x", "y", "dist", "t", "speed", "code", "lap_s")}},
                                             separators=(",", ":")))
        shown, legend = focus_colors(O["colors"], SH.focus())
        overtakes_map(p, ref, O["passes"], O["laps"], video, [f"{len(O['passes'])} position swaps", "after lap 1. Watch them"],
                      f"{name} {p.season}, every position swap after lap 1", shown, cf, legend=legend, focus=SH.focus())
        tops = {}
        for q in O["passes"]:
            tops[q["who"]] = tops.get(q["who"], 0) + 1
        best = sorted(tops, key=lambda c_: -tops[c_])[:3]
        cap = _cap(p, kind, f"🔁 {name} {p.season}: {len(O['passes'])} position swaps on track after lap 1, every one on the map where it happened.",
                   "🏁 Most passes: " + ", ".join(f"{drv(c_, p.colors)} {tops[c_]}" for c_ in best) + ".",
                   f"📐 Our count from OpenF1 position swaps ({O['raw']} in total): lap 1, pit stop swaps, safety car laps, cars "
                   "retiring and instant swap backs removed. Counts differ by method: we count every swap at a timing loop, including passes "
                   "that were reversed later in the lap, so our number can differ from published totals.",
                   "💬 Who was your favourite driver today?")
    elif kind in ("overtake_spots", "overtake_spots_q"):   # where you can pass here (Michel, 24 Nov, T1 and T2)
        try:
            S = spot_passes(oc, p.season, ck, rot)
            ref = lap_of(oc, max(y["year"] for y in S["years"]), ck, "Race", rot)
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        if len(S["passes"]) < 5:
            return None
        yrs = [y["year"] for y in S["years"]]
        ycol = {str(y): SPOT_YEAR_COLORS[k % len(SPOT_YEAR_COLORS)] for k, y in enumerate(yrs)}
        passes = [q | {"who": str(q["year"]), "lap": q["lap"]} for q in S["passes"]]
        D = strength_data([ref, ref])
        cn = CORNER_NAMES.get((p.title, len(D["fa"])))
        cf = dict(zip(cn, D["fa"])) if cn else None
        if not cf:                                # no corner map here: name turn 1, the first big stop after the line
            dd, vv = np.asarray(ref["dist"], float), np.asarray(ref["speed"], float)
            m = dd < 0.35 * dd[-1]
            i0 = int(np.argmax(vv[m]))
            i1 = i0 + int(np.argmin(vv[m][i0:]))
            if vv[i0] - vv[i1] > 80:
                cf = {"TURN 1": float(dd[i1] / dd[-1])}
        log.info("SPOTS_JSON " + json.dumps({"passes": passes, "years": S["years"], "colors": ycol,
                                             "ref": {k: ref[k] for k in ("x", "y", "dist", "t", "speed", "code", "lap_s")}},
                                            separators=(",", ":")))
        N, k_ = len(passes), len(yrs)
        hook = ([f"{N} passes in {k_} races.", "Here is where."] if kind == "overtake_spots" else
                ["Where can you", f"overtake at {name}?"])
        per = ", ".join(f"{y['year']}: {y['n']}" for y in S["years"])
        overtakes_map(p, ref, passes, max(y["laps"] for y in S["years"]), video, hook,
                      f"{name} races {yrs[0]} to {yrs[-1]}, every pass after lap 1", ycol, cf,
                      src="Passes: OpenF1 position swaps. Lap 1, pit stops, safety cars and damaged cars removed",
                      counter_label="RACING PASSES", legend=[(str(y), ycol[str(y)]) for y in yrs],
                      final=(per.upper(), P.MUTED), show_laps=True)
        cap = _cap(p, kind, f"📍 Where you can pass at {name}: every racing pass in the last {k_} races here, on the map where it happened.",
                   f"🔢 {N} passes in total ({per}).",
                   "🎯 The gold ring marks the busiest spot. Watch it on Sunday.",
                   "📐 Our count from OpenF1 position swaps: lap 1, pit stop swaps, safety car laps, swaps reversed within "
                   "3 s and cars passed by 4 or more cars on one lap (damaged or slow) are removed. Other counts use other rules.",
                   "💬 Who are you backing this weekend?")
    elif kind == "points_race_all":              # championship bar chart race, every driver (Michel, 24 Nov, T4)
        from .. import jolpica
        try:
            from . import news
            st = news.standings(p.season)
            pts = []
            for rnd in range(1, st["after_round"] + 1):
                ds = jolpica._get(f"{p.season}/{rnd}/driverStandings.json?limit=40")["StandingsTable"]["StandingsLists"]
                if ds:
                    pts.append({"round": rnd, "pts": {x["Driver"].get("code"): float(x["points"]) for x in ds[0]["DriverStandings"]}})
            sched = jolpica._get(f"{p.season}.json?limit=40")["RaceTable"]["Races"]
            names = {int(r["round"]): r["raceName"].replace(" Grand Prix", " GP") for r in sched}
        except Exception as e:
            log.warning("points_race_all: data not in: %s", e)
            return None
        if len(pts) < 3:
            return None
        cols = _colors_now(oc, p.season, p.colors)
        log.info("POINTSALL_JSON " + json.dumps({"pts": pts, "names": names, "colors": cols}, separators=(",", ":")))
        last = pts[-1]["pts"]
        lead, second = sorted(last, key=lambda q: -last[q])[:2]
        points_barrace(p, pts, names, cols, video, [f"{len(pts)} rounds.", "Find your driver."],
                       f"{p.season} drivers championship, every driver")
        cap = _cap(p, kind, f"🏆 The {p.season} drivers championship, round by round, every driver.",
                   TITLE_NOTES.get(p.season, ""),
                   f"{drv(lead, p.colors)} {last[lead]:.0f} pts\n{drv(second, p.colors)} {last[second]:.0f} pts",
                   f"ℹ️ Official standings after round {pts[-1]['round']}.", "💬 Who are you backing this weekend?")
    elif kind.startswith("race_trace_"):         # gap to the winner, e.g. race_trace_ver (FDataAnalysis reference, Michel, 6 Dec)
        ref_c = kind.split("_")[2].upper()
        try:
            RR = race_rows(oc, p.season, ck)
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        official_final(p, RR)                    # official gaps at the flag (RUS +9.533, timing said 9.6)
        rows = RR["trace"]
        if len(rows) < 3 or ref_c not in [r["code"] for r in rows]:
            log.warning("%s: %s not in the top %d", kind, ref_c, len(rows))
            return None
        log.info("RACEROWS_JSON " + json.dumps(RR, separators=(",", ":")))
        W = trace_winner_story(rows, int(RR["n"]), ref_c)
        won = rows[0]["code"] == ref_c
        hook = ([f"Lap {W['worst_lap']}: {ref_c} {W['worst']:.0f} s off the lead.", f"{int(RR['n']) - W['worst_lap']} laps to go."]
                if W["worst"] >= 3 else [f"{ref_c}: the race", "measured to him"])
        events = [(pp, f"{ref_c} PITS") for pp in W["pits"]]
        box = (W["pits"][-1], f"FINAL STINT · {W['stint']} LAPS") if W["pits"] else None
        race_trace(p, rows, RR["n"], video, hook, f"{name} {p.season}, gap to {'the winner' if won else ref_c}, top {len(rows)}",
                   RR["final"], ref=ref_c, events=events, box=box)
        cap = _cap(p, kind, f"📈 {name} {p.season}, every gap measured to {'the winner, ' if won else ''}{drv(ref_c, p.colors)}, lap by lap. "
                            f"Above his line: ahead of him. Below: behind.",
                   (f"⏱️ Lap {W['worst_lap']}: {ref_c} {W['worst']:.1f} s behind the leader with {int(RR['n']) - W['worst_lap']} laps to go, "
                    f"his largest gap of the final stint."
                    if W["worst"] >= 3 else None),
                   (f"🛞 {ref_c} pitted at the end of lap{'s' if len(W['pits']) > 1 else ''} " +
                    " and ".join(filter(None, [", ".join(str(q) for q in W["pits"][:-1]), str(W["pits"][-1])])) +
                    (f"; the final stint ran {W['stint']} laps." if W["pits"] else ".")) if W["pits"] else None,
                   "🏁 At the flag: " + ", ".join(f"{r['code']} {RR['final'][r['code']]}" for r in rows) + ".",
                   "📐 Gap at the end of every lap from official timing via OpenF1; dots are pit stops.",
                   "💬 Who was your favourite driver today?")
    elif kind in ("race_trace", "tyre_stints"):  # the race in one chart / every strategy (Michel, 21 Nov)
        try:
            RR = race_rows(oc, p.season, ck)
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        if len(RR["trace"]) < 3:
            return None
        log.info("RACEROWS_JSON " + json.dumps(RR, separators=(",", ":")))
        if kind == "race_trace":
            official_final(p, RR)
            race_trace(p, RR["trace"], RR["n"], video, ["The race in", "15 seconds"], f"{name} {p.season}, gap to the leader, top {len(RR['trace'])}",
                       RR["final"])
            cap = _cap(p, kind, f"📈 {name} {p.season}, the gap to the leader lap by lap: " + ", ".join(
                           f"{r['code']} {RR['final'][r['code']]}" for r in RR["trace"]) + ".",
                       "🛞 Dots are pit stops, from official timing.", "💬 Who was your favourite driver today?")
        else:
            tyre_stints(p, RR["tyre"], RR["n"], video, ["Every strategy", "in one picture"], f"{name} {p.season}, every driver's tyres")
            cap = _cap(p, kind, f"🛞 {name} {p.season}: every driver's tyres, lap by lap, in finishing order.",
                       f"⏱️ {stop_summary(RR['tyre'], int(RR['n']))}.", "💬 Who was your favourite driver today?")
    elif kind.startswith("ghost_years_"):        # fastest laps of every year here, cars and timers (Michel, 23 Nov)
        from . import reels_cam
        sess = {"q": "Qualifying", "r": "Race", "sq": "Sprint Qualifying", "s": "Sprint"}[kind.split("_")[2]]
        laps = []
        for yr in range(2018, p.season + 1):
            try:
                L = lap_of(oc, yr, ck, sess, rot)
            except Exception:
                continue
            laps.append(L | {"official": L["lap_s"]})
        if len(laps) < 2:
            return None
        seen = []
        for L in reversed(laps):                  # same team colour twice (or nearly): tint the older one
            cc = (L["color"] or P.TEXT).lower()
            for _ in range(3):                    # at most three shades, never an endless loop
                if not any(_same_team(cc, s_) for s_ in seen):
                    break
                cc = _tint(cc, 0.45)
            L["color"] = cc
            seen.append(cc)
        log.info("GHOST_JSON " + json.dumps([{k: L[k] for k in ("year", "code", "color", "t", "dist", "x", "y", "lap_s", "official")}
                                             for L in laps], separators=(",", ":")))
        what = "qualifying" if sess == "Qualifying" else sess.lower()
        best = min(laps, key=lambda L: L["official"])
        reels_cam.ghost_years(p, laps, video, GHOST_HOOKS.get((p.title, kind), [f"{len(laps)} years, one track.", "Who is fastest?"]),
                              f"{name}, fastest {what} lap of every year")
        cap = _cap(p, kind, f"⏱️ The fastest {what} lap at {name} in each year from {laps[0]['year']} to {laps[-1]['year']}, "
                   "racing on one track: " + ", ".join(f"{L['year']} {L['code']} {_clock(L['official'])}" for L in laps) + ".",
                   f"🏁 Fastest of all: {best['code']} in {best['year']}.",
                   GHOST_NOTES.get((p.title, kind), ""),
                   "📐 Lap times: official timing via OpenF1. Each car runs on its own lap clock.",
                   "💬 Who are you backing this weekend?")              # one plain fan question (Michel, 20 Nov)
    elif kind.startswith("duel_lap_"):           # one race lap, two cars (Michel, 6 Dec 2026, f1.apex.metrics reference)
        from . import reels_cam
        from . import season_highlights as SH
        parts = kind.split("_")                  # duel_lap_<lap>_<a>_<b>
        if len(parts) != 5 or not parts[2].isdigit():
            return None
        lap_no, a_, b_ = int(parts[2]), parts[3].upper(), parts[4].upper()
        try:
            D = duel_lap_data(oc, p.season, ck, lap_no, a_, b_, rot)
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        tm = TOP_MOMENTS.get((p.season, p.round, kind))
        fin = tm and tm.get("finish")
        if fin and lap_no == D["n_laps"]:
            # last lap: the line crossings are pinned to the official classification. OpenF1 lap timing put VER
            # 0.003 s ahead at the flag in Baku 2026, where Russell won by 0.196 s. Both lap times stay as timed;
            # the trailing car's whole lap moves, so the gap into the lap absorbs the difference.
            cb = {x["code"]: x for x in D["cars"]}
            shift = cb[fin[0]]["end"] + fin[2] - cb[fin[1]]["end"]
            cb[fin[1]]["start"] = round(cb[fin[1]]["start"] + shift, 3)
            cb[fin[1]]["end"] = round(cb[fin[1]]["end"] + shift, 3)
            log.info("%s: last lap pinned to the official result, %s %.3f s behind %s (moved %.3f s)",
                     kind, fin[1], fin[2], fin[0], shift)
        log.info("DUEL_LAP_JSON " + json.dumps(D, separators=(",", ":")))
        S0 = duel_lap_story(D)
        F_ = min(D["cars"], key=lambda x: x["end"] - x["start"])
        lapF = dict(F_, dist=[q * S0["Lc"] / F_["dist"][-1] for q in F_["dist"]])
        cs = corner_dists(lapF, p.corners or [])
        S = duel_lap_story(D, cs)
        log.info("DUEL_LAP_STORY " + json.dumps(S, separators=(",", ":")))
        nm = lambda c_: LAST_NAMES.get(c_, c_)
        lead, other = S["lead_in"], (b_ if S["lead_in"] == a_ else a_)
        n_ = D["n_laps"]
        when = f"Lap {lap_no} of {n_}."
        hook = ([when, f"{nm(other)} {S['gap_in']:.2f} s behind {nm(lead)}."] if S["passes"]
                else [when, f"{nm(lead)} against {nm(other)}."])
        if tm:
            hook = tm["hook"]
        reels_cam.duel_lap(p, D, S, video, hook, f"{name} {p.season} race, lap {lap_no} of {n_}",
                           names={c_: nm(c_) for c_ in (a_, b_)}, corners=cs,
                           kicker=SH.ACTIVE["category"] if SH.ACTIVE else (tm and tm["kicker"]))
        by = {x["code"]: x for x in D["cars"]}

        def tyre_(x):
            if not x.get("compound"):
                return ""
            return f" on {x['compound'].lower()}s" + (f" (lap {x['tyre_laps']} on the set)" if x.get("tyre_laps") else "")
        story_ = (f"{nm(other)} began the lap {S['gap_in']:.2f} s behind {nm(lead)} and "
                  + (f"finished it {S['gap_out']:.2f} s ahead." if S["lead_out"] == other else
                     f"finished it {S['gap_out']:.2f} s behind."))
        if S["passes"]:
            ps = S["passes"][-1]
            story_ += f" {nm(ps['by'])} passed {nm(ps['on'])}" + (f" {S['where']}." if S.get("where") else ".")
        vm = S.get("vmax") or {}
        if tm:                                   # top moment: the story first, the season question, no race week tag
            cap = _cap(p, kind, f"🏆 {tm['lead']}",
                       f"🎬 Lap {lap_no} of {n_}: {story_}",
                       "\n".join(f"⏱️ {drv(c_, p.colors)} {lap_time(round(S['lap_s'][c_] * 1000))}{tyre_(by[c_])}"
                                 for c_ in sorted(S["lap_s"], key=S["lap_s"].get)) +
                       (("\n💨 Top speed on the run to the pass: " +
                         ", ".join(f"{c_} {v} km/h" for c_, v in sorted(vm.items(), key=lambda kv: -kv[1]))) if vm else ""),
                       f"📐 {tm['src']} Telemetry: OpenF1 car data and location; gaps from the official line crossings"
                       + ("; the finishing gap is the official result." if fin and lap_no == D["n_laps"] else "."),
                       SEASON_QUESTION).replace("#RaceWeek", "#F1Highlights")
        else:
            cap = _cap(p, kind, f"🎬 Lap {lap_no} of {n_}, {name} {p.season}: {story_}",
                       "\n".join(f"⏱️ {drv(c_, p.colors)} {lap_time(round(S['lap_s'][c_] * 1000))}{tyre_(by[c_])}"
                                 for c_ in sorted(S["lap_s"], key=S["lap_s"].get)) +
                       (("\n💨 Top speed on the run to the pass: " +
                         ", ".join(f"{c_} {v} km/h" for c_, v in sorted(vm.items(), key=lambda kv: -kv[1]))) if vm else ""),
                       "📐 OpenF1 car data and location. Gaps from the official line crossings; each car's distance "
                       "is scaled to one lap length so both meet the line together.",
                       "💬 Who was your favourite driver today?")
    elif kind.startswith("replay_") or kind.startswith("replaysprint_"):   # race replay, every car (Michel, 23 Nov)
        from . import reels_cam
        parts = kind.split("_")
        lf, lt_ = int(parts[1]), int(parts[2])
        sess = "Sprint" if kind.startswith("replaysprint_") else "Race"
        try:
            ref = lap_of(oc, p.season, ck, sess, rot)
            RD = replay_data(oc, p.season, ck, lf, lt_, rot, sess)
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        log.info("REPLAY_JSON " + json.dumps({"D": RD, "ref": {k: ref[k] for k in ("x", "y", "dist")}}, separators=(",", ":")))
        hook = REPLAY_HOOKS.get((p.title, p.season, kind), [f"{name} {p.season}", f"laps {lf} to {lt_}, every car"])
        what = "sprint" if sess == "Sprint" else "race"
        sub_ = f"{name} {p.season} {what}, " + (f"lap {lf}" if lf == lt_ else f"laps {lf} to {lt_}")
        reels_cam.race_replay(p, ref, RD, video, hook, sub_, label=REPLAY_LABELS.get((p.title, p.season, kind)))
        cap = _cap(p, kind, f"🎬 {name} {p.season} {what}, " + (f"lap {lf}" if lf == lt_ else f"laps {lf} to {lt_}") +
                   ", every car on the map, with the timing tower.",
                   REPLAY_NOTES.get((p.title, p.season, kind), ""),
                   "📐 Positions: OpenF1 location and timing data, shown faster than real time.",
                   # one plain fan question (Michel, 20 Nov): a replay of this season's race just run is session
                   # content, a replay of an earlier edition is race week prep
                   "💬 Who was your favourite driver today?" if p.season >= datetime.now(timezone.utc).year
                   else "💬 Who are you backing this weekend?")
    elif kind.startswith("replayff1_"):          # race replay of an edition before OpenF1, from FastF1 (Michel, 1 Dec)
        from . import reels_cam
        from .replay_ff1 import replay_data_ff1
        _, yr_, lf, lt_ = kind.split("_")         # replayff1_2021_58_58: Abu Dhabi 2021, lap 58
        yr_, lf, lt_ = int(yr_), int(lf), int(lt_)
        try:
            RD, ref, facts = replay_data_ff1(yr_, p.event, lf, lt_, rot)
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        log.info("REPLAYFF1_FACTS " + json.dumps(facts, default=str, separators=(",", ":")))
        log.info("REPLAY_JSON " + json.dumps({"D": RD, "ref": ref}, separators=(",", ":")))
        key = (p.title, yr_, kind)
        hook = REPLAY_HOOKS.get(key, [f"{name} {yr_}", f"laps {lf} to {lt_}, every car"])
        sub_ = f"{name} {yr_} race, " + (f"lap {lf}" if lf == lt_ else f"laps {lf} to {lt_}")
        story = REPLAY_STORY.get(key)
        notes = speeds = None
        if story:
            from .replay_ff1 import story_notes
            for c_, lap_ in story.get("check_pits", {}).items():    # the tyre line must match the timing data
                if lap_ not in facts["pit_laps"].get(c_, []):
                    log.warning("%s: %s pit laps %s do not include lap %s", kind, c_, facts["pit_laps"].get(c_), lap_)
                    return None
            notes = story_notes(RD, story)
            log.info("REPLAY_NOTES_JSON " + json.dumps(notes, separators=(",", ":")))
            green = next((e["t"] for e in notes if e["head"] == "GREEN FLAG"), None)
            if any(q[0] == "green" for q in REPLAY_SPEEDS.get(key, [])) and green is None:
                log.warning("%s: no restart found in the window", kind)
                return None
            speeds = [(max(0.0, green - 4.0) if q[0] == "green" else q[0], q[1]) for q in REPLAY_SPEEDS.get(key, [])] or None
        reels_cam.race_replay(p, ref, RD, video, hook, sub_, speedup=REPLAY_SPEED.get(key, 3.0), label=REPLAY_LABELS.get(key),
                              src="Positions: F1 live timing via FastF1. Tower: race order", speeds=speeds,
                              notes=notes, tyres=(story or {}).get("tyres"))
        cap = _cap(p, kind, f"🎬 {name} {yr_} race, " + (f"lap {lf}" if lf == lt_ else f"laps {lf} to {lt_}") +
                   ", every car on the map, with the race order (laps done plus distance along the lap).",
                   REPLAY_NOTES.get(key, ""),
                   "📐 Positions: F1 live timing position data via FastF1, shown faster than real time.",
                   "💬 Who are you backing this weekend?")
        cap = cap.replace("📊 Data: OpenF1.", "📊 Data: F1 live timing via FastF1, race control messages, FIA.")
    elif kind.startswith("story_spec_"):         # narrated story Reel written by Agent Binotto from checked sources
        from . import story_reel
        spec = json.loads((Path(__file__).parent / "stories" / f"{kind[len('story_spec_'):]}.json").read_text())
        for s in spec["scenes"]:                  # colours by driver code, brand names allowed
            for k_ in ("ca", "cb", "color"):
                if isinstance(s.get(k_), str) and len(s[k_]) == 3 and s[k_].isupper():
                    s[k_] = p.colors.get(s[k_], P.TEXT)
            for t_ in s.get("tiles", []) + s.get("rows", []):
                if isinstance(t_.get("color"), str) and len(t_["color"]) == 3 and t_["color"].isupper():
                    t_["color"] = p.colors.get(t_["color"], P.TEXT)
        story_reel.build(p, spec["scenes"], video, spec.get("tag", "The story"), spec.get("src", "Data: official results"))
        cap = _cap(p, kind, *spec["caption"], "💬 " + spec.get("question", "Who are you backing this weekend?"))
        if spec.get("src"):                       # the footer names the spec's own sources, not OpenF1 (23 Nov)
            cap = cap.replace("📊 Data: OpenF1.", "📊 " + spec["src"].rstrip(".") + ".")
    elif kind.startswith("story_duel_"):         # narrated story Reel, two cars, one lap (Michel, 22 Nov)
        from . import story_reel
        _, _, f_, o_ = kind.split("_")[:4]
        try:
            ref = lap_of(oc, p.season, ck, "Race", rot)
            D = deploy_data(oc, p.season, ck, f_.upper(), o_.upper(), ref)
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        if not D or not DEPLOY_SEGMENTS.get(p.title):
            return None
        log.info("STORY_JSON " + json.dumps({"D": D, "ref_len": ref["dist"][-1]}, separators=(",", ":")))
        names = {c_: LAST_NAMES.get(c_, c_) for c_ in (D["focus"], D["other"])}
        scenes = story_reel.duel_scenes(D, ref["dist"][-1], DEPLOY_SEGMENTS[p.title], names, name.replace(" GP", ""))
        story_reel.build(p, scenes, video, "The duel", "Data: OpenF1")
        cap = _cap(p, kind, f"🎙️ {names[D['focus']]} against {names[D['other']]}, lap {D['lap']} of {name} {p.season}, told in 30 seconds.",
                   "📐 Speeds from official car data; positions from each car's speed trace pinned to its timing at every sector line.",
                   "💬 Who was your favourite driver today?")
    elif kind == "lap_chart":                   # race position by lap, every driver (Michel, 22 Nov)
        from . import reels_cam
        try:
            LC = lap_chart_data(oc, p.season, ck)
        except Exception as e:
            log.warning("lap_chart: data not in: %s", e)
            return None
        log.info("LAPCHART_JSON " + json.dumps(LC, separators=(",", ":")))
        reels_cam.lap_chart(p, LC, video, f"Round {p.round} · {name}")
        lead = {}
        for r in LC["rows"]:
            for L, q in enumerate(r["pos"][1:], start=1):
                if q == 1:
                    lead[r["code"]] = lead.get(r["code"], 0) + 1
        top = sorted(lead, key=lambda c_: -lead[c_])
        cap = _cap(p, kind, f"📈 {name} {p.season}, race position lap by lap, every driver.",   # laps led: counts differ, left out
                   "🛞 Dots are pit stops in the colour of the new tyre." + (" Shaded laps: safety car or VSC." if LC["neutral"] else ""),
                   "📐 Positions at the end of each lap, from official timing via OpenF1.",
                   "💬 Who was your favourite driver today?")
    elif kind.startswith("deploy_"):             # Max's deployment strategy (Michel, 21 Nov)
        _, f_, o_ = kind.split("_")[:3]
        try:
            ref = lap_of(oc, p.season, ck, "Race", rot)
            D = deploy_data(oc, p.season, ck, f_.upper(), o_.upper(), ref)
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        if not D:
            return None
        log.info("DEPLOY_JSON " + json.dumps({"D": D, "ref": {k: ref[k] for k in ("x", "y", "dist", "t", "code", "lap")}},
                                            separators=(",", ":")))
        F_, O_ = D["focus"], D["other"]
        nm_f = FIRST_NAMES.get(F_, F_)                  # "Max's deployment strategy" (Michel)
        deployment(p, ref, D, video, [f"{nm_f}'s deployment strategy.", "Watch where he attacks."],
                   f"{name} {p.season}, lap {D['lap']}, against {O_}", DEPLOY_SEGMENTS.get(p.title))
        Sx = np.array(D["S"]); Lr = Sx[-1] + 10
        dvs = np.array(D["f"]["v"]) - np.array(D["o"]["v"])
        seg_txt = ", ".join(f"{nm}: {F_ if mv >= 0 else O_} +{abs(mv):.1f} km/h" for nm, mv in
                            ((nm, float(np.mean(dvs[(Sx >= a0 * Lr) & (Sx <= a1 * Lr)]))) for nm, a0, a1 in DEPLOY_SEGMENTS.get(p.title, [])))
        win = F_ if D["f"]["t"][-1] < D["o"]["t"][-1] else O_
        cap = _cap(p, kind, f"🔋 {nm_f}'s deployment strategy against {drv(O_, p.colors)}, lap {D['lap']} of {name} {p.season}.",
                   *([f"📈 Who was faster on average, and by how much: {seg_txt}."] if seg_txt else []),
                   f"🏁 {win} ahead at the line by {abs(D['f']['t'][-1] - D['o']['t'][-1]):.2f} s.",
                   "📐 Speed from official car data, positions anchored to timing at each sector line. Battery data is not public, so deployment is read from speed.",
                   "💬 Who was your favourite driver today?")
    elif kind.startswith("battle_"):             # two cars, one corner sequence, last 5 laps (Michel, 21 Nov)
        _, a_, b_ = kind.split("_")[:3]
        zone = BATTLE_ZONES.get(p.title)
        if zone is None:
            return None
        try:
            ref = lap_of(oc, p.season, ck, "Race", rot)
            D = battle_data(oc, p.season, ck, a_.upper(), b_.upper(), ref, zone)
        except Exception as e:
            log.warning("%s: data not in: %s", kind, e)
            return None
        if len(D["laps"]) < 3:
            return None
        log.info("BATTLE_JSON " + json.dumps({"D": D, "ref": {k: ref[k] for k in ("x", "y", "dist")}}, separators=(",", ":")))
        A, B = D["a"], D["b"]
        pts = dict(D["corners"]) | {"LINE": D["Z"]}
        rows = []
        for r in D["laps"]:
            ld = [(A if _t_at(r["a"], s0) < _t_at(r["b"], s0) else B, nm) for nm, s0 in pts.items()]
            rows.append((r["lap"], ld))
        moves = [(L, ld) for L, ld in rows if len({w for w, _ in ld}) > 1]
        if moves:
            L0, ld0 = moves[0]
            first = next(nm for (w, nm), (w0, _) in zip(ld0[1:], ld0) if w != w0)
            mover = next(w for (w, nm) in ld0 if nm == first)
            hook = [f"{drv(mover, p.colors)} makes the move at {first}.", "Does it stick?"]
        else:
            hook = [f"{drv(A, p.colors)} against {drv(B, p.colors)}", "through the last 5 laps"]
        cn = "T14 to T17" if p.title == "LAS VEGAS" else "the final sector"
        battle_zone(p, ref, D, video, hook, f"{name} {p.season}, {cn}, last {len(D['laps'])} laps")
        cap = _cap(p, kind, f"⚔️ {drv(A, p.colors)} against {drv(B, p.colors)}, {cn}, the last {len(D['laps'])} laps of {name} {p.season}.",
                   "🔁 " + " ".join(f"Lap {L}: {ld[0][0]} leads into {ld[0][1]}, {ld[-1][0]} at the line." for L, ld in rows),
                   "📐 Positions from each car's own speed trace, anchored to its official line crossing. Leader per point is who got there first.",
                   "💬 Who was your favourite driver today?")
    elif kind == "race_pace_teams":             # Mercedes, Red Bull, Ferrari race pace (Michel, 21 Nov)
        teams = RACE_PACE_TEAMS.get((p.title, p.season), ["Mercedes", "Red Bull", "Ferrari"])
        try:
            D = race_pace_data(oc, p.season, ck, teams)
        except Exception as e:
            log.warning("race_pace_teams: data not in: %s", e)
            return None
        if len(D["teams"]) < 2:
            return None
        log.info("RACEPACE_JSON " + json.dumps(D, separators=(",", ":")))
        if not INCIDENTS_ON_REELS:              # Michel, 21 Nov: no crash markers in the main Reels
            D["events"] = []
        race_pace(p, D, video, ["Race pace:", ", ".join(D["teams"])], f"{name} {p.season}, clean laps only")
        T = D["teams"]
        best = min(T, key=lambda k: T[k]["median"])
        cap = _cap(p, kind, f"⏱️ Race pace in {name}, clean laps only: " + ", ".join(
                       f"{k} {'quickest' if k == best else '+' + format(T[k]['median'] - T[best]['median'], '.2f') + ' s'}" for k in sorted(T, key=lambda k: T[k]["median"])) + ".",
                   "🛞 Tyre wear, extra time lost per lap in a stint against the best team (fuel burn is similar for every car, so it largely cancels): "
                   + ", ".join(f"{k} +{T[k]['wear'] - min(T[q]['wear'] for q in T):.3f} s" for k in T if T[k]["wear"] == T[k]["wear"]) + ".",
                   "🚀 Median speed trap: " + ", ".join(f"{k} {T[k]['trap']:.0f} km/h" for k in T if T[k]["trap"] == T[k]["trap"]) + ".",
                   *[f"⚠️ Lap {e['lap']}: race control noted {' and '.join(e['who'])} {e['what']}." for e in D.get("events", [])],
                   "📐 Clean laps: no lap 1, pit in or out laps, safety car laps or laps over 107% of the driver's median.",
                   "💬 Who was your favourite driver today?")
    elif kind.startswith("pace_story_"):         # head to head race pace by stint, e.g. pace_story_ant_rus (Michel, 29 Nov)
        try:
            a_, b_ = (s_.upper() for s_ in kind.split("_")[2:4])
            D = race_pace_duel_data(oc, p.season, ck, a_, b_)
        except Exception as e:
            log.warning("pace_story: data not in: %s", e)
            return None
        CH = pace_chapters(D)
        if len(CH) < 2:
            return None
        off = official_race_gap(p, a_, b_)
        log.info("PACESTORY_JSON " + json.dumps({"D": D, "CH": CH, "official": off}, separators=(",", ":")))
        st = PACE_STORY.get((p.title, p.season, frozenset((a_, b_))), {})
        g = [h["gap"] for h in CH]
        fmt = lambda v: "LEVEL" if abs(v) < 0.10 else f"{abs(v):.2f} s"
        verdict = [f"Gap per lap: " + "  →  ".join(fmt(v) for v in g)]
        if len(g) >= 3 and abs(g[-2]) >= 0.10 and g[-1] * g[-2] > 0:
            ratio = abs(g[-1]) / abs(g[-2])
            word = "tripled" if 2.8 <= ratio < 3.5 else "doubled" if 1.8 <= ratio < 2.3 else f"grew {ratio:.1f} times" if ratio > 1.2 else None
            if word and st.get("stop"):
                verdict.insert(0, f"After the debris stop, the gap {word}." if "DEBRIS" in st["stop"]["text"].upper()
                               else f"After {st['stop']['code']}'s stop, the gap {word}.")
        if off:
            verdict.append(f"At the flag: {off['ahead']} by {off['gap']:.3f} s")
        stop_note = st.get("stop")
        pace_story(p, D, CH, video, st.get("hook") or [f"{a_} vs {b_}.", "Where was the race won?"],
                   f"{name} {p.season}, {a_} vs {b_}, head to head", stop_note=stop_note, verdict=verdict)
        cols = {D["a"]["code"]: D["a"]["color"], D["b"]["code"]: D["b"]["color"]}
        lines = []
        for h in CH:
            who = a_ if h["gap"] > 0 else b_
            q = h["a_quicker"] if h["gap"] > 0 else h["b_quicker"]
            lines.append(f"Stint {h['stint']} (laps {h['first']} to {h['last']}, {h['comp_a'].lower()}s): " +
                         ("level, " if abs(h["gap"]) < 0.10 else f"{who} {abs(h['gap']):.2f} s a lap quicker, ") +
                         f"{who} quicker on {q} of {len(h['laps'])} laps")
        last = CH[-1]
        secl = (f"📍 Stint {last['stint']}: " + ", ".join(f"S{j + 1} {abs(v):.2f} s" for j, v in enumerate(last["sec"])) +
                f" a lap in {a_ if last['gap'] > 0 else b_}'s favour (medians)") if all(v is not None for v in last["sec"]) else None
        cap = _cap(p, kind, f"⏱️ {drv(a_, cols)} vs {drv(b_, cols)}, head to head race pace in {name} {p.season}, stint by stint.",
                   "\n".join(lines), secl, *(st.get("facts") or []),
                   (f"🏁 At the flag: {off['ahead']} ahead by {off['gap']:.3f} s (official classification)." if off else None),
                   "📐 Median lap gap on the laps both ran clean on the same stint: no lap 1, pit or safety car laps. "
                   "Running in clean air or behind the other car also moves lap times. Official timing via OpenF1.",
                   st.get("question"), "💬 Who was your favourite driver today?")
    elif kind.startswith("race_pace_duel_"):     # two drivers' race pace, e.g. race_pace_duel_rus_ant (Michel, 29 Nov)
        try:
            a_, b_ = (s.upper() for s in kind.split("_")[3:5])
            D = race_pace_duel_data(oc, p.season, ck, a_, b_)
        except Exception as e:
            log.warning("race_pace_duel: data not in: %s", e)
            return None
        S_ = D["shared"]
        if S_["n"] < 10 or len(D["gap"]["s"]) < 10:               # too few laps to compare (an early retirement)
            log.warning("race_pace_duel: %s laps both ran clean, not enough", S_["n"])
            return None
        off = official_race_gap(p, a_, b_)
        g_end, full = D["gap"]["s"][-1], D["gap"]["laps"][-1] == D["laps"]
        if off and full and (off["ahead"] == a_) == (g_end >= 0) and abs(abs(g_end) - off["gap"]) <= 0.5:
            D["official"] = off                                   # timing agrees with the classification
        elif off:
            log.warning("race_pace_duel: gap at the line %.3f s, official %s +%.3f s: official gap left out", g_end, off["ahead"], off["gap"])
        log.info("PACEDUEL_JSON " + json.dumps(D, separators=(",", ":")))
        cols = {D["a"]["code"]: D["a"]["color"], D["b"]["code"]: D["b"]["color"]}
        ahead, gap = (off["ahead"], off["gap"]) if D.get("official") else (a_ if g_end >= 0 else b_, abs(g_end))
        behind = b_ if ahead == a_ else a_
        led = sum(1 for g in D["gap"]["s"] if (g > 0) == (behind == a_) and g != 0)   # laps the one who lost out ended ahead
        gs = f"{gap:.1f}" if gap < 10 else f"{gap:.0f}"          # Yas Marina 2026: VER by 1.672 s reads "1.7 s", not "2 s"
        hook = ([f"{behind} ahead for {led} laps.", f"{ahead} wins by {gs} s." if D["official"].get("won") else f"{ahead} finishes {gs} s clear."]
                if D.get("official") and led >= 0.3 * D["laps"] and gap >= 0.5 else [f"{a_} vs {b_}: race pace.", "Watch the gap move."])
        flips = pace_duel_flips(D)
        race_pace_duel(p, D, video, hook, f"{name} {p.season}, {a_} vs {b_}, race pace")
        quick, slow = (a_, b_) if S_["med_a"] <= S_["med_b"] else (b_, a_)
        wins = {a_: S_["wins_a"], b_: S_["wins_b"]}
        tyres = lambda d: ", ".join(s[0].lower() for s in d["stints"]) + f" ({len(d['stints']) - 1} stop{'s' if len(d['stints']) != 2 else ''})"
        note = PACE_DUEL_NOTES.get((p.title, p.season, frozenset((a_, b_))))
        cap = _cap(p, kind, f"⏱️ {drv(a_, cols)} vs {drv(b_, cols)}, race pace in {name} {p.season}: on the {S_['n']} laps both ran clean, "
                            f"{quick} was {abs(S_['med_a'] - S_['med_b']):.2f} s a lap quicker (median) and quicker on {wins[quick]} of them, {slow} on {wins[slow]}.",
                   (f"🏁 At the flag: {ahead} ahead by {gap:.3f} s (official classification)." if D.get("official") else
                    f"🏁 Last lap both finished: {ahead} ahead by {gap:.1f} s on track.") if full else None,
                   [(f"🔧 The order changed in the pits: {f_['was']} {f_['by0']:.1f} s ahead after lap {f_['lap0']}, {f_['now']} {f_['by']:.1f} s ahead after lap {f_['lap']}."
                     if f_["pits"] else f"🔁 {f_['now']} got ahead on lap {f_['lap']}.") for f_ in flips[:3]],
                   f"🛞 Tyres: {a_} {tyres(D['a'])}. {b_} {tyres(D['b'])}.",
                   note,
                   "📐 Clean laps: no lap 1, pit in or out laps, safety car laps or laps over 107% of the driver's median. "
                   "Gap on track from official line crossings, not read on a lap a car enters the pits.",
                   "💬 Who was your favourite driver today?")
    elif kind.startswith("ghost_fp3_"):          # fastest FP3 lap vs one rival, official FP3 times (Michel, 20 Nov)
        from .gp_facts import SESSION_NEWS
        code = kind.rsplit("_", 1)[1].upper()
        try:
            rows = SESSION_NEWS[p.title][p.season]["FP3"][0]["standings"]
        except (KeyError, IndexError, TypeError):
            return None
        other = next((r for r in rows if r[0] == code), None)
        if other is None or rows[0][0] == code:
            return None

        def _ms(t):
            m_, _, sec = t.rpartition(":")
            return (int(m_ or 0) * 60 + float(sec)) * 1000
        ma = _ms(rows[0][1])
        mb = ma + float(other[1].lstrip("+")) * 1000
        try:
            a = lap_of(oc, p.season, ck, "Practice 3", rot, rows[0][0], ma) | {"year": "FP3"}
            b = lap_of(oc, p.season, ck, "Practice 3", rot, code, mb) | {"year": "FP3"}
        except Exception:
            return None
        if abs(a["lap_s"] * 1000 - ma) > 5 or abs(b["lap_s"] * 1000 - mb) > 5:   # telemetry lap must be the classified one
            log.warning("ghost_fp3: OpenF1 laps do not match the official FP3 times")
            return None
        ta, tb = _clock(ma / 1000), _clock(mb / 1000)
        ghost(p, a, b, video, [f"{a['code']} vs {b['code']},", "FP3 on one map"],
              f"{name} {p.season}, third practice, official times", "Lap times: official FP3 classification. Positions: OpenF1 telemetry")
        cap = _cap(p, kind, f"👻 FP3 in {name}, replayed on one map: {drv(a['code'], p.colors)} {ta} vs {drv(b['code'], p.colors)} {tb}.",
                   f"⏱️ The gap: {(mb - ma) / 1000:.3f} s (official FP3 times).",
                   "💬 Where does the time go? Tell us below.")
    elif kind == "points_teams":
        from . import news
        st = news.standings(p.season)
        pts = season_points_teams(p.season, st["after_round"])
        names = [t["name"] for t in st["teams"][1:5]]
        cols = _colors_now(oc, p.season, {})
        drv_team = {}
        for r in news.standings(p.season)["drivers"]:
            drv_team.setdefault(r["team"], r["code"])
        tcol = {t: cols.get(drv_team.get(t), P.CYAN) for t in names}
        scr = POINTS_TEAMS_SCREEN.get((p.season, st["after_round"]), {})
        pointsrace(p, pts, names, tcol, video, teams=True, hook=scr.get("hook"), verdict=scr.get("verdict"))
        a, b = st["teams"][1], st["teams"][2]
        lines = POINTS_TEAMS_NOTES.get((p.season, st["after_round"]))
        if lines:                                 # checked wording when P2 is decided or teams are level
            cap = _cap(p, kind, *lines, f"ℹ️ Official standings after round {st['after_round']}.",
                       "💬 Who are you backing this weekend?")
        else:
            cap = _cap(p, kind, f"📈 The constructors fight for P2 in {p.season}, round by round.",
                       f"🏎️ {a['name']} {a['pts']:.0f} pts\n🏎️ {b['name']} {b['pts']:.0f} pts",
                       f"ℹ️ Official standings after round {st['after_round']}.", "💬 Who keeps second? Tell us below.")
    elif kind == "pedal_wet":
        pol = _poles(p)
        wet = [(y, v) for y, v in sorted(pol.items(), reverse=True)]
        lap = None
        for y, v in wet:
            try:
                l_ = lap_of(oc, y, ck, "Qualifying", rot, v["code"], v["ms"])
            except Exception:
                continue
            if (l_.get("compound") or "").upper() in ("INTERMEDIATE", "WET"):
                lap, lap["official"] = l_, v["time"]
                break
        if lap is None:
            return None
        pedal(p, lap, video, ["Inside the", "wet pole lap"], f"{lap['code']}, {lap['year']} qualifying, {lap['official']}")
        cap = _cap(p, kind, f"🌧️ Inside the wet {name} pole lap: {drv(lap['code'], p.colors)}, {lap['year']}, {lap['official']} on {lap['compound'].lower()}s.",
                   "👀 Every input on a cold, wet track, shown faster than real time.",
                   "💾 Save it.\n💬 Could it rain again this year? Tell us below.")
    elif kind in ("braker_z2", "braker_z3"):                # 2nd and 3rd fastest braking zones
        from .lapdata import zones
        k = int(kind[-1])
        zs = sorted(zones(p), key=lambda z: -z["entry"])
        if len(zs) < k:
            return None
        z = zs[k - 1]
        zone = {"turn": z["turn"], "entry": z["entry"], "xy": [float(p.x[z["imin"]]), float(p.y[z["imin"]])]}
        rows = brake_rows_race(oc, p.ref_year, ck, rot, tuple(zone["xy"]), ref_frac=float(p.dist[z["imin"]] / p.dist[-1]))
        if len(rows) < 8:
            return None
        saved = NICK.pop(p.title, None)                      # this is not the end of the Strip: use the turn name
        try:
            braker(p, rows, zone, video, p.ref_year, "race")
        finally:
            if saved:
                NICK[p.title] = saved
        good = [r for r in rows if r.get("n", 0) >= 10 and r["err"] <= 10] or rows
        cap = _cap(p, kind, f"🛑 Who brakes latest into {zone['turn']}? {p.ref_year} race, every green lap.",
                   f"🥇 {drv(good[0]['code'], p.colors)} leads: brakes {good[0]['m']:.0f} m before the slowest point (±{good[0]['err']:.0f} m).",
                   "ℹ️ Median of each driver's green laps; the ± is the standard error. Telemetry: OpenF1.",
                   "💬 Who are you backing this weekend?")
    elif kind == "teammates_race":
        from . import news
        st = news.standings(p.season)
        rows = season_race_h2h(p.season, st["after_round"])
        teammates(p, rows, st["after_round"], video, _colors_now(oc, p.season, p.colors), [t["name"] for t in st["teams"]], "races")
        cap = _cap(p, kind, f"⚔️ Teammate wars, race edition: {p.season} race head to head, after round {st['after_round']}.",
                   "📊 Official race classification each round, the rounds both drivers started.",
                   "💬 Quali pace or race craft: which matters more? Tell us below.")
    elif kind == "guess2023":
        lap = lap_of(oc, p.season - 3, ck, "Race", rot)
        what = f"fastest lap of the {lap['year']} race here"
        guess(p, lap, video, what)
        cap = _cap(p, kind, f"🕵️ Who is it? The {what}.", "👀 One speed trace, no names. Watch to the end for the answer.",
                   "💬 Comment your guess before the reveal!", "ℹ️ Lap time: official timing. Telemetry: OpenF1.")
    elif kind.startswith("prebuilt_"):           # a Reel rendered outside the workflow (3D, Three.js): Michel approved this exact file
        got = prebuilt(p, kind[len("prebuilt_"):], video)
        if got is None:
            return None
        cap = _cap(p, kind, *got, "💬 Who was your favourite driver today?")
    else:
        return None
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-sseof", "-1", "-i", str(video), "-frames:v", "1", str(out / "cover.jpg")], check=True)
    # Michel, 20 Nov: no "send it to a friend" end card any more (end_card and append_end kept, unused)
    return video, cap
