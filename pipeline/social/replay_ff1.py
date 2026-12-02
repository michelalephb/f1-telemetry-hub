"""Race replay from FastF1 (F1 live timing archive) for races before OpenF1 (2018 to 2022).

Michel, 1 Dec 2026: "Replay the last lap of 2021 when Verstappen overtook Hamilton" for the Abu Dhabi prep week.
OpenF1 starts in 2023, so the 2021 positions come from the F1 live timing position feed through FastF1 (the
same X and Y coordinate system as OpenF1 location, so the circuit rotation of the round still applies).

Output: the same dict as reels_tel.replay_data, so reels_cam.race_replay draws it unchanged.
The tower is the race order, from each car's race progress (laps completed plus the distance along
the lap, the car's position projected onto a reference lap).
"""
from __future__ import annotations

import logging
import math
import os

import numpy as np

log = logging.getLogger(__name__)

# house team colours (brand palette v02); older team names map to their 2026 successors' colour
HOUSE_TEAM = {"red bull": "#3671C6", "ferrari": "#E8002D", "mclaren": "#FF8000", "mercedes": "#27F4D2",
              "aston martin": "#229971", "alpine": "#0093CC", "williams": "#64C4FF", "alphatauri": "#6692FF",
              "rb": "#6692FF", "racing bulls": "#6692FF", "toro rosso": "#6692FF", "alfa romeo": "#52E252",
              "sauber": "#52E252", "kick sauber": "#52E252", "haas": "#B6BABD", "racing point": "#229971",
              "renault": "#0093CC"}


def house_colour(team: str) -> str:
    t = (team or "").lower()
    for k in sorted(HOUSE_TEAM, key=len, reverse=True):   # longest name first: "red bull" before "rb"
        if k in t:
            return HOUSE_TEAM[k]
    return "#B6BABD"


def project(rx: np.ndarray, ry: np.ndarray, rd: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Distance along the reference lap of the nearest reference point to each (x, y)."""
    out = np.full(len(x), np.nan)
    for i in range(0, len(x), 2000):                      # chunks keep the distance matrix small
        dx = x[i:i + 2000, None] - rx[None, :]
        dy = y[i:i + 2000, None] - ry[None, :]
        out[i:i + 2000] = rd[np.argmin(dx * dx + dy * dy, axis=1)]
    return out


def progress(t: np.ndarray, d: np.ndarray, lap_starts: list[tuple[int, float]], lap_len: float) -> np.ndarray:
    """Race progress in metres at times t: (lap number minus 1) times the lap length plus the distance along
    the lap. Near the line the timing lap and the projected distance can disagree by a few metres: a car
    just past its lap start but projected near the end of the lap is counted on the lap before, and the
    other way round."""
    ls = sorted(lap_starts)
    starts = np.array([s for _, s in ls], float)
    nums = np.array([n for n, _ in ls], float)
    k = np.searchsorted(starts, t, side="right") - 1
    lap = np.where(k >= 0, nums[np.clip(k, 0, len(nums) - 1)], np.nan)
    dd = d.copy()
    dd = np.where(dd > 0.75 * lap_len, np.where(t - starts[np.clip(k, 0, len(starts) - 1)] < 20, dd - lap_len, dd), dd)
    nxt = np.clip(k + 1, 0, len(starts) - 1)
    near_next = (k + 1 < len(starts)) & (starts[nxt] - t < 20) & (dd < 0.25 * lap_len)
    dd = np.where(near_next, dd + lap_len, dd)
    return (lap - 1) * lap_len + dd


def after_flag(grid: np.ndarray, pg: np.ndarray, fin_t: float, laps_done: int, lap_len: float) -> np.ndarray:
    """After his last crossing of the line a car keeps its place: laps done times the lap length, plus less than
    a metre that ranks the earlier finisher ahead. A car still running on the same lap count stays behind, a car
    a lap up stays ahead."""
    if not np.isfinite(fin_t):
        return pg
    return np.where(grid >= fin_t, laps_done * lap_len + 1.0 - min(fin_t, 9999.0) / 1e4, pg)


def road_order(grid: np.ndarray, prog: dict[str, np.ndarray], every: float = 0.5, hold: float = 1.5) -> list[dict]:
    """Tower events: the race order (laps done plus distance), emitted at t = 0 for everyone and then whenever a place changes.
    A new order counts only once it has held for `hold` seconds (two cars side by side, or a position sample
    that lands on the wrong part of the reference lap, would otherwise flick the tower); it is then dated
    back to the moment it first appeared, so a pass shows when it happened."""
    out, last = [], {}
    step = max(1, int(round(every / max(1e-9, float(grid[1] - grid[0])))) if len(grid) > 1 else 1)
    idx = list(range(0, len(grid), step))
    if idx[-1] != len(grid) - 1:
        idx.append(len(grid) - 1)
    need = max(1, int(math.ceil(hold / every)))
    cand, since, seen = None, None, 0
    for n_, i in enumerate(idx):
        live = [(float(v[i]), c) for c, v in prog.items() if np.isfinite(v[i])]
        now = tuple(c for _, c in sorted(live, reverse=True))
        if now != cand:
            cand, since, seen = now, float(grid[i]), 0
        seen += 1
        if seen >= need or n_ == 0 or n_ == len(idx) - 1:
            for pos, c in enumerate(cand, start=1):
                if last.get(c) != pos:
                    out.append({"t": round(since, 2), "code": c, "pos": pos})
                    last[c] = pos
    return out


def sc_windows(rc: list[dict], lap_starts: list[float], T: float) -> list[tuple[float, float]]:
    """Safety car windows on the replay clock, clipped to [0, T]. A safety car deployed before the window is out
    from t = 0. "SAFETY CAR IN THIS LAP" means the car stays out to the end of that lap: the window closes at the
    leader's next lap start (the restart), not at the message. A "TRACK CLEAR" with no "IN THIS LAP" before it
    closes the window at the message."""
    out, on, coming_in = [], None, False
    for m in sorted(rc, key=lambda m: m["t"]):
        msg = m["msg"]
        if "SAFETY CAR DEPLOYED" in msg and "VIRTUAL" not in msg:
            on, coming_in = m["t"], False
        elif on is not None and "SAFETY CAR IN THIS LAP" in msg:
            nxt = [s for s in lap_starts if s > m["t"]]
            out.append((on, nxt[0] if nxt else m["t"]))
            on, coming_in = None, True
        elif on is not None and "TRACK CLEAR" in msg and not coming_in:
            out.append((on, m["t"]))
            on = None
    if on is not None:
        out.append((on, T))
    return [(round(max(a, 0.0), 2), round(min(b, T), 2)) for a, b in out if b >= 0 and a <= T]


def replay_data_ff1(year: int, event: str, lap_from: int, lap_to: int, rot: float, dt: float = 0.33) -> tuple[dict, dict, dict]:
    """(D, ref, facts): D as reels_tel.replay_data, ref = {x, y, dist} of the fastest lap, facts = lap times and
    results of the window for the caption check."""
    import fastf1
    import pandas as pd
    os.makedirs(".ff1_cache", exist_ok=True)
    fastf1.Cache.enable_cache(".ff1_cache")
    ss = fastf1.get_session(year, event, "R")
    if event.split()[0].lower() not in str(ss.event["EventName"]).lower():
        raise RuntimeError(f"FastF1 matched {ss.event['EventName']} for {event}")
    ss.load(laps=True, telemetry=True, weather=False, messages=True)
    res = ss.results
    num2code = {str(r["DriverNumber"]): r["Abbreviation"] for _, r in res.iterrows()}
    col = {r["Abbreviation"]: house_colour(str(r["TeamName"])) for _, r in res.iterrows()}
    laps = ss.laps
    n_laps = int(laps["LapNumber"].max())
    sec = lambda td: td.total_seconds() if pd.notna(td) else float("nan")

    starts = laps[laps["LapNumber"] == lap_from]["LapStartTime"].dropna()
    t0 = sec(starts.min())
    if lap_to >= n_laps:
        fin = laps[laps["LapNumber"] == n_laps]["Time"].dropna()
        t1 = sec(fin.min()) + 6.0
    else:
        t1 = sec(laps[laps["LapNumber"] == lap_to + 1]["LapStartTime"].dropna().min())
    # race clock: lights out = the end of the leader's lap 1 minus his lap 1 time
    l1 = laps[(laps["LapNumber"] == 1) & laps["Time"].notna()].sort_values("Time").iloc[0]
    t_start = sec(l1["Time"]) - sec(l1["LapTime"]) if pd.notna(l1["LapTime"]) else t0

    # reference lap: the fastest lap of the race, rotated like the round's map
    fl = laps.pick_fastest()
    tel = fl.get_telemetry().add_distance()
    a = math.radians(rot)
    rot_xy = lambda x, y: (x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a))
    rx, ry = rot_xy(tel["X"].to_numpy(float), tel["Y"].to_numpy(float))
    rd = tel["Distance"].to_numpy(float)
    lap_len = float(rd[-1])

    T = t1 - t0
    grid = np.arange(0.0, T, dt)
    cars, prog = {}, {}
    for num, pdf in ss.pos_data.items():
        code = num2code.get(str(num))
        if code is None or pdf.empty:
            continue
        st = pdf["SessionTime"].dt.total_seconds().to_numpy(float) - t0
        m = (st >= -2) & (st <= T + 2)
        if m.sum() < 10:
            continue
        x, y = rot_xy(pdf["X"].to_numpy(float)[m], pdf["Y"].to_numpy(float)[m])
        lt = st[m]
        gx, gy = np.interp(grid, lt, x), np.interp(grid, lt, y)
        near = np.abs(lt[np.clip(np.searchsorted(lt, grid), 0, len(lt) - 1)] - grid) <= 2.0
        gx[~near], gy[~near] = np.nan, np.nan
        ok = np.isfinite(gx)
        if not ok.any() or np.ptp(gx[ok]) + np.ptp(gy[ok]) < 200:
            continue                                      # parked or retired: not on the map, not in the tower
        dl = laps.pick_drivers(code) if hasattr(laps, "pick_drivers") else laps.pick_driver(code)
        ls = [(int(r["LapNumber"]), sec(r["LapStartTime"]) - t0) for _, r in dl.iterrows() if pd.notna(r["LapStartTime"])]
        if not ls:
            continue
        cars[code] = {"color": col.get(code), "x": [None if q != q else round(float(q)) for q in gx],
                      "y": [None if q != q else round(float(q)) for q in gy]}
        d = np.full(len(grid), np.nan)
        d[ok] = project(rx, ry, rd, gx[ok], gy[ok])
        pg = progress(grid, d, ls, lap_len)
        prog[code] = after_flag(grid, pg, sec(dl["Time"].max()) - t0, int(dl["LapNumber"].max()), lap_len)
    order = road_order(grid, prog)
    for num, pdf in ss.pos_data.items():                 # cars that are not drivers (e.g. 241 to 243): for a later look
        if str(num) not in num2code and not pdf.empty:
            st = pdf["SessionTime"].dt.total_seconds().to_numpy(float) - t0
            m = (st >= 0) & (st <= T)
            if m.any():
                xs_, ys_ = pdf["X"].to_numpy(float)[m], pdf["Y"].to_numpy(float)[m]
                log.info("NONDRIVER_POS %s samples=%d t=%.1f..%.1f moving=%.0f", num, int(m.sum()), st[m].min(), st[m].max(),
                         float(np.ptp(xs_) + np.ptp(ys_)))

    pits = []
    for _, r in laps[laps["PitInTime"].notna()].iterrows():
        tr = sec(r["PitInTime"]) - t0
        if 0 <= tr <= T:
            pits.append({"t": round(tr, 2), "code": r["Driver"], "dur": 25.0, "lap": int(r["LapNumber"])})
    lead_laps = []
    for L in range(max(2, lap_from), min(lap_to, n_laps) + 1):
        s_ = laps[laps["LapNumber"] == L]["LapStartTime"].dropna()
        if len(s_):
            lead_laps.append({"t": round(sec(s_.min()) - t0, 2), "lap": L})
    all_starts = sorted(sec(v) - t0 for v in laps.groupby("LapNumber")["LapStartTime"].min().dropna())
    rc_all = []
    for _, r in ss.race_control_messages.sort_values("Time").iterrows():
        if pd.notna(r["Time"]):
            lap_ = r.get("Lap")
            msg = str(r.get("Message") or "").upper()
            rc_all.append({"t": round((pd.Timestamp(r["Time"]) - ss.t0_date).total_seconds() - t0, 2),
                           "lap": int(lap_) if pd.notna(lap_) else None, "msg": msg, "codes": rc_codes(msg, num2code)})
    sc = sc_windows(rc_all, all_starts, T)
    rc = [m for m in rc_all if 0 <= m["t"] <= T]
    flag = laps[laps["LapNumber"] == n_laps]["Time"].dropna()
    flag_t = round(sec(flag.min()) - t0, 2) if lap_to >= n_laps and len(flag) else None
    D = {"t": grid.round(2).tolist(), "cars": cars, "order": order, "pits": pits, "sc": sc, "laps": lead_laps,
         "lap_from": lap_from, "n_laps": n_laps, "clock0": round(t0 - t_start, 2), "pole": None,
         "rc": rc, "flag_t": flag_t}
    ref = {"x": rx.tolist(), "y": ry.tolist(), "dist": rd.tolist()}
    win = laps[(laps["LapNumber"] >= lap_from) & (laps["LapNumber"] <= lap_to)]
    facts = {"laps": [{"code": r["Driver"], "lap": int(r["LapNumber"]), "lap_s": sec(r["LapTime"]),
                       "compound": str(r.get("Compound") or ""), "tyre_life": float(r["TyreLife"]) if pd.notna(r.get("TyreLife")) else None}
                      for _, r in win.iterrows()],
             "result": [{"pos": r["Position"], "code": r["Abbreviation"], "team": str(r["TeamName"]), "time": str(r.get("Time") or ""),
                         "status": str(r.get("Status") or "")} for _, r in res.iterrows()],
             "fastest": {"code": fl["Driver"], "lap": int(fl["LapNumber"]), "lap_s": sec(fl["LapTime"])},
             # the story around the window, for the caption check: every race control message of the window and
             # the laps before it, each driver's pit laps (PitInTime) and the safety car windows on the replay clock
             "rc": [m for m in rc_all if m["t"] <= T and (m["lap"] or 0) >= lap_from - 6],
             "pit_laps": {c_: sorted(int(v) for v in laps[(laps["Driver"] == c_) & laps["PitInTime"].notna()]["LapNumber"])
                          for c_ in num2code.values()},
             "sc": sc, "flag_t": flag_t, "lap_starts": lead_laps}
    return D, ref, facts


def rc_codes(msg: str, num2code: dict) -> list[str]:
    """Driver codes of the cars a lapped cars message names. The 2021 feed names the first car with its code and
    the rest by number only: "LAPPED CARS 4 (NOR) - 14 - 31 - 16 - 5 TO OVERTAKE SAFETY CAR"."""
    import re
    m = msg.upper()
    if "LAPPED CARS" not in m or "OVERTAKE" not in m:
        return []
    out = []
    for n_ in re.findall(r"(?<![\d:.])(\d{1,2})(?![\d:.])", m):
        c_ = num2code.get(n_)
        if c_ and c_ not in out:
            out.append(c_)
    return out


def rc_banner(msg: str, lap: int | None, n_laps: int, codes: list[str] | None = None) -> tuple[str, str] | None:
    """Short on screen banner (head, sub) for the race control messages that tell a safety car story, or None.
    Car codes come from the message itself, e.g. "LAPPED CARS 4 (NOR) - 14 (ALO) ... TO OVERTAKE SAFETY CAR"."""
    import re
    m = msg.upper()
    if "LAPPED CARS" in m and "NOT" in m:
        return "LAPPED CARS STAY IN PLACE", "RACE CONTROL MESSAGE"
    if "LAPPED CARS" in m and "OVERTAKE" in m:
        codes = codes or re.findall(r"\(([A-Z]{3})\)", m)
        return "LAPPED CARS MAY OVERTAKE", (" ".join(codes) + " GO THROUGH") if codes else "RACE CONTROL MESSAGE"
    if "SAFETY CAR IN THIS LAP" in m:
        left = n_laps - lap if lap else None
        return "SAFETY CAR IN THIS LAP", "ONE RACING LAP LEFT" if left == 1 else (f"RESTART ON LAP {lap + 1}" if lap else "")
    if "SAFETY CAR DEPLOYED" in m and "VIRTUAL" not in m:
        return "SAFETY CAR", f"LAP {lap}" if lap else ""
    return None


def story_notes(D: dict, story: dict) -> list[dict]:
    """Banner events {t, head, sub} for a replay: story["intro"] at t = 0, the race control messages of the window
    (rc_banner), GREEN FLAG at each restart (the end of a safety car window that falls on a lap start), the pass
    story["pass"] = (a, b, head, sub) at the first moment after the last restart when a is ahead of b in the
    order, and story["finish"] at the chequered flag."""
    T = D["t"][-1]
    ev = [{"t": 0.0, "head": story["intro"][0], "sub": story["intro"][1]}] if story.get("intro") else []
    for m in D.get("rc", []):
        b = rc_banner(m["msg"], m.get("lap"), D["n_laps"], m.get("codes"))
        if b and 0 < m["t"] <= T:
            ev.append({"t": m["t"], "head": b[0], "sub": b[1]})
    starts = {round(e["t"], 2): e["lap"] for e in D.get("laps", [])}
    restart = None
    for _, b in D.get("sc", []):
        if b < T and round(b, 2) in starts:
            L = starts[round(b, 2)]
            restart = b
            ev.append({"t": b, "head": "GREEN FLAG", "sub": "SAFETY CAR IN THE PITS. LAST LAP" if L == D["n_laps"]
                       else f"SAFETY CAR IN THE PITS. LAP {L}"})
    if story.get("pass"):
        a, bb, head, sub = story["pass"]
        pos = {}
        for e in sorted(D["order"], key=lambda e: e["t"]):
            pos[e["code"]] = e["pos"]
            if e["t"] > (restart or 0) and a in pos and bb in pos and pos[a] < pos[bb]:
                ev.append({"t": e["t"], "head": head, "sub": sub})
                break
    if story.get("finish") and D.get("flag_t") is not None:
        ev.append({"t": D["flag_t"], "head": story["finish"][0], "sub": story["finish"][1]})
    return sorted(ev, key=lambda e: e["t"])
