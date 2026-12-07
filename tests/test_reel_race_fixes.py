"""Lusail 2026 race Reel fixes: VSC messages without a lap number, race pace teams."""
from pipeline.social.reels_tel import RACE_PACE_TEAMS, _neutral_laps
import numpy as np


def test_neutral_laps_vsc_without_lap_number():
    rc = [{"date": "2026-11-29T16:20:00Z", "message": "CAR 12 (ANT) TIME 1:25.0", "lap_number": 11},
          {"date": "2026-11-29T16:21:00Z", "message": "VIRTUAL SAFETY CAR DEPLOYED", "lap_number": None},
          {"date": "2026-11-29T16:22:30Z", "message": "VIRTUAL SAFETY CAR ENDING", "lap_number": 12}]
    assert _neutral_laps(rc) == {11, 12, 13}


def test_neutral_laps_safety_car_with_laps():
    rc = [{"date": "1", "message": "SAFETY CAR DEPLOYED", "lap_number": 7},
          {"date": "2", "message": "SAFETY CAR IN THIS LAP", "lap_number": 9}]
    assert _neutral_laps(rc) == {7, 8, 9, 10}


def test_race_pace_teams_lusail_2026_top_three():
    assert RACE_PACE_TEAMS[("LUSAIL", 2026)] == ["Mercedes", "McLaren", "Red Bull"]


def test_race_pace_teams_yas_marina_2026_top_three():
    assert RACE_PACE_TEAMS[("YAS MARINA", 2026)] == ["Red Bull", "McLaren", "Mercedes"]


def test_lap_chart_end_from_next_lap_start(monkeypatch):
    import pandas as pd
    from pipeline.social import reels_tel as rt

    # car 1 leads; its lap 2 has no lap_duration (OpenF1 gap), car 2 has every lap time
    rows = []
    for num, t0, dur in ((1, 0.0, 90.0), (2, 1.0, 90.0)):
        for L in (1, 2, 3):
            rows.append({"driver_number": num, "lap_number": L,
                         "date_start": (pd.Timestamp("2026-11-29T16:00:00Z") + pd.Timedelta(seconds=t0 + (L - 1) * dur)).isoformat(),
                         "lap_duration": None if (num == 1 and L == 2) else dur})

    class OC:
        def frame(self, what, **kw):
            return pd.DataFrame(rows)

        def get(self, what, **kw):
            return []

    monkeypatch.setattr(rt, "_session", lambda *a, **k: 1)
    monkeypatch.setattr(rt, "_codes", lambda oc, sk: ({1: "RUS", 2: "ANT"}, {"RUS": "#00D7B6", "ANT": "#00D7B6"}))
    D = rt.lap_chart_data(OC(), 2026, 1)
    pos = {r["code"]: r["pos"] for r in D["rows"]}
    assert pos["RUS"][2] == 1 and pos["ANT"][2] == 2


def test_overtakes_skip_retiring_car(monkeypatch):
    import pandas as pd
    from pipeline.social import reels_tel as rt

    t0 = pd.Timestamp("2026-11-29T16:00:00Z")
    laps = []
    for num, last in ((1, 20), (2, 20), (4, 20), (3, 12)):
        for L in range(1, last + 1):
            laps.append({"driver_number": num, "lap_number": L, "date_start": (t0 + pd.Timedelta(seconds=90 * (L - 1) + num)).isoformat(),
                         "lap_duration": 90.0})
    ov = [{"date": (t0 + pd.Timedelta(seconds=90 * 11 + 30)).isoformat(), "overtaking_driver_number": 1, "overtaken_driver_number": 3},
          {"date": (t0 + pd.Timedelta(seconds=90 * 5 + 30)).isoformat(), "overtaking_driver_number": 1, "overtaken_driver_number": 2}]

    class OC:
        def frame(self, what, **kw):
            return pd.DataFrame(laps)

        def get(self, what, **kw):
            return ov if what == "overtakes" else []

    monkeypatch.setattr(rt, "_session", lambda *a, **k: 1)
    monkeypatch.setattr(rt, "_codes", lambda oc, sk: ({1: "ANT", 2: "RUS", 3: "LIN"}, {}))
    O = rt.overtake_data(OC(), 2026, 1, 0.0)
    assert [(q["who"], q["whom"]) for q in O["passes"]] == [("ANT", "RUS")]


def test_lap_chart_blanks_lap_with_missing_times(monkeypatch):
    import pandas as pd
    from pipeline.social import reels_tel as rt

    t0 = pd.Timestamp("2026-11-29T16:00:00Z")
    rows = []
    for num, off in ((1, 0.0), (2, 1.0), (3, 2.0)):
        for L in (1, 2, 3, 4):
            if num in (1, 2) and L == 3:         # laps 3 of the two leaders lost: start and time both missing
                continue
            rows.append({"driver_number": num, "lap_number": L, "date_start": (t0 + pd.Timedelta(seconds=off + 90 * (L - 1))).isoformat(),
                         "lap_duration": None if (num in (1, 2) and L == 2) else 90.0})

    class OC:
        def frame(self, what, **kw):
            return pd.DataFrame(rows)

        def get(self, what, **kw):
            return []

    monkeypatch.setattr(rt, "_session", lambda *a, **k: 1)
    monkeypatch.setattr(rt, "_codes", lambda oc, sk: ({1: "RUS", 2: "ANT", 3: "GAS"}, {}))
    D = rt.lap_chart_data(OC(), 2026, 1)
    pos = {r["code"]: r["pos"] for r in D["rows"]}
    assert pos["GAS"][2] is None and pos["RUS"][2] is None      # lap 2 cannot be ranked
    assert pos["RUS"][1] == 1 and pos["GAS"][1] == 3


def test_stop_summary_finishers_only():
    from pipeline.social.reels_tel import stop_summary
    rows = [{"stints": [["MEDIUM", 1, 11], ["HARD", 12, 35], ["HARD", 36, 57]]},
            {"stints": [["MEDIUM", 1, 11], ["HARD", 12, 31], ["HARD", 32, 54]]},     # 3 laps down: a finisher
            {"stints": [["MEDIUM", 1, 18], ["MEDIUM", 19, 34]]},                    # retired
            {"stints": [["MEDIUM", 1, 12]]}]                                         # retired
    assert stop_summary(rows, 57) == "All 2 finishers stopped twice"
    rows[1]["stints"] = [["MEDIUM", 1, 20], ["HARD", 21, 57]]
    assert stop_summary(rows, 57) == "1 one stop, 1 two stop"


def test_replay_hook_lusail_2026():
    from pipeline.social.reels_tel import REPLAY_HOOKS
    assert REPLAY_HOOKS[("LUSAIL", 2026, "replay_34_36")] == ["Lap 34. Russell leads.", "Antonelli is right behind."]
    assert REPLAY_HOOKS[("LUSAIL", 2026, "replay_34_35")] == REPLAY_HOOKS[("LUSAIL", 2026, "replay_34_36")]


def test_points_teams_after_qatar_2026():
    from pipeline.social.reels_tel import POINTS_TEAMS_NOTES, POINTS_TEAMS_SCREEN
    assert any("531" in x and "75" in x and "43" in x for x in POINTS_TEAMS_NOTES[(2026, 22)])
    assert "456" in POINTS_TEAMS_SCREEN[(2026, 22)]["verdict"]
    assert "-" not in POINTS_TEAMS_SCREEN[(2026, 22)]["verdict"]


def test_settle_start_holds_grid_through_cascade():
    from pipeline.social.reels_tel import settle_start
    order = [{"t": 0.0, "code": "RUS", "pos": 1}, {"t": 0.0, "code": "HAD", "pos": 2}, {"t": 0.0, "code": "NOR", "pos": 3},
             {"t": 9.85, "code": "HAD", "pos": 1}, {"t": 9.85, "code": "RUS", "pos": 2},
             {"t": 10.9, "code": "RUS", "pos": 3}, {"t": 11.25, "code": "RUS", "pos": 1}, {"t": 11.25, "code": "HAD", "pos": 2},
             {"t": 12.38, "code": "NOR", "pos": 3}, {"t": 18.15, "code": "NOR", "pos": 2}, {"t": 18.15, "code": "HAD", "pos": 3}]
    out = settle_start(order)
    assert not any(o["code"] == "HAD" and o["pos"] == 1 for o in out)       # the cascade never reaches the tower
    snap = {o["code"]: o["pos"] for o in out if o["t"] == 12.38}
    assert snap == {"RUS": 1, "HAD": 2, "NOR": 3}
    assert [o for o in out if o["t"] == 18.15] == order[-2:]


def test_q_official_falls_back_when_jolpica_has_no_times(monkeypatch):
    import types
    from pipeline.social import live
    from pipeline.social import reels_tel as rt
    monkeypatch.setattr(live, "_q_results", lambda p: [{"code": "RUS", "pos": 1, "team": "Mercedes", "q1": None, "q2": None, "q3": None}])
    out = rt._q_official(types.SimpleNamespace(title="LUSAIL", season=2026))
    assert out[0]["code"] == "RUS" and out[0]["q3"] == "1:21.695"
    assert out[4]["code"] == "HAD" and out[4]["q3"] == "1:22.291"


def test_prebuilt_posts_only_the_approved_file(tmp_path):
    import hashlib
    import json
    import types
    from pathlib import Path
    from pipeline.social import reels_tel as rt

    spec = json.loads((Path(rt.__file__).parent / "prebuilt" / "r3d_brakes.json").read_text())
    p = types.SimpleNamespace(season=2026, round=22)
    good = b"approved video bytes"
    # the real spec pins the real file: other bytes are refused, nothing is written
    assert rt.prebuilt(p, "r3d_brakes", tmp_path / "a.mp4", fetch=lambda url: good) is None
    assert not (tmp_path / "a.mp4").exists()
    # another Grand Prix never gets this Reel
    assert rt.prebuilt(types.SimpleNamespace(season=2026, round=23), "r3d_brakes", tmp_path / "b.mp4", fetch=lambda url: good) is None
    assert rt.prebuilt(p, "no_such_reel", tmp_path / "c.mp4", fetch=lambda url: good) is None
    assert spec["url"].startswith("https://raw.githubusercontent.com/michelalephb/f1-telemetry-hub/") and len(spec["sha256"]) == 64


def test_prebuilt_specs_are_complete():
    import json
    from pathlib import Path
    from pipeline.social import reels_tel as rt
    from pipeline.social.captions import clean, paragraphs

    files = sorted((Path(rt.__file__).parent / "prebuilt").glob("*.json"))
    assert len(files) >= 5
    for f in files:
        s = json.loads(f.read_text())
        assert {"season", "round", "url", "sha256", "caption", "approved"} <= set(s)
        cap = clean(paragraphs(*s["caption"], "💬 Who was your favourite driver today?"))
        assert len(cap) < 1800 and "send it" not in cap.lower()


def test_topspeed_leader_is_not_towed(monkeypatch):
    import pandas as pd
    from pipeline.social import reels_tel as rt

    t0 = pd.Timestamp("2025-12-07T13:00:00Z")
    laps, iv = [], []
    for num, gap in ((1, 0.0), (81, 0.6), (4, 2.5)):        # leader reads 0, P2 in the tow, P3 in clean air
        for L in range(1, 16):
            ts = t0 + pd.Timedelta(seconds=90 * (L - 1))
            laps.append({"driver_number": num, "lap_number": L, "date_start": ts.isoformat(), "st_speed": 310.0,
                         "is_pit_out_lap": False})
            iv.append({"driver_number": num, "date": (ts + pd.Timedelta(seconds=2)).isoformat(), "interval": gap})

    class OC:
        def frame(self, what, **kw):
            return pd.DataFrame(laps if what == "laps" else iv if what == "intervals" else [])

        def get(self, what, **kw):
            return []

    monkeypatch.setattr(rt, "_session", lambda *a, **k: 1)
    monkeypatch.setattr(rt, "_codes", lambda oc, sk: ({1: "VER", 81: "PIA", 4: "NOR"}, {}))
    D = rt.topspeed_data(OC(), 2025, 1)
    tows = {r["code"]: sum(q[2] for q in r["pts"]) for r in D["rows"]}
    assert tows == {"VER": 0, "PIA": 14, "NOR": 0}


def _winner_rows():
    n = 58
    lap = np.arange(1, n + 1)
    lead_ver = np.where(lap < 15, 0.0, np.where(lap < 35, 2.0 + 0.4 * (lap - 15), 10.0 - 0.42 * (lap - 35)))
    lead_ver = np.clip(lead_ver, 0, None)
    pia = np.where(lap >= 56, 1.7, 0.0)
    rows = [{"code": "VER", "color": "#3671C6", "gaps": list(lead_ver), "pits": [14, 34]},
            {"code": "PIA", "color": "#FF8000", "gaps": list(pia + 0.0), "pits": [35]},
            {"code": "ANT", "color": "#27F4D2", "gaps": list(lead_ver * 0.5 + 2.3), "pits": [15, 33]}]
    return rows, n


def test_trace_winner_story_skips_pit_laps():
    from pipeline.social.reels_tel import trace_winner_story
    rows, n = _winner_rows()
    rows[0]["gaps"][14] = 30.0                     # in lap spike on lap 15 (out lap of the lap 14 stop) is skipped
    W = trace_winner_story(rows, n, "VER")
    assert W["pits"] == [14, 34] and W["stint"] == 24
    assert W["worst_lap"] not in (1, 14, 15, 34, 35) and W["worst"] < 30
    assert W["worst_lap"] >= 36                      # read in the final stint only


def test_trace_winner_story_yas_marina_shape():
    from pipeline.social.reels_tel import trace_winner_story
    g = [0.0] * 13 + [3.0, 30.0, 16.0, 15.4] + [12.0] * 17 + [25.0, 9.8, 9.5, 9.0] + [5.0] * 19 + [0.0]
    assert len(g) == 58
    W = trace_winner_story([{"code": "VER", "gaps": g, "pits": [14, 34]}], 58, "VER")
    assert (W["worst_lap"], round(W["worst"], 1), W["stint"]) == (36, 9.8, 24)


def test_race_trace_to_the_winner_renders(tmp_path):
    import shutil
    import pytest
    if shutil.which("ffmpeg") is None:             # CI runners have no ffmpeg; render checked locally
        pytest.skip("ffmpeg not installed")
    from pipeline.social.reels_tel import race_trace
    from tests.test_social import preview_fixture
    rows, n = _winner_rows()
    out = race_trace(preview_fixture(), rows, n, tmp_path / "rt.mp4", ["Lap 37: VER 10 s off the lead.", "Then the final stint."],
                     "Test, gap to the winner", {"VER": "WIN", "PIA": "+1.7s", "ANT": "+2.3s"},
                     ref="VER", events=[(14, "VER PITS"), (34, "VER PITS")], box=(34, "FINAL STINT · 24 LAPS"))
    assert out.exists() and out.stat().st_size > 10_000


def _yas_stints():
    return [{"driver_number": 1, "stint_number": 1, "compound": "UNKNOWN", "lap_start": 1, "lap_end": 20},
            {"driver_number": 1, "stint_number": 2, "compound": "MEDIUM", "lap_start": 15, "lap_end": 34},
            {"driver_number": 1, "stint_number": 3, "compound": "SOFT", "lap_start": 35, "lap_end": 58},
            {"driver_number": 30, "stint_number": 1, "compound": "UNKNOWN", "lap_start": 1, "lap_end": 21},
            {"driver_number": 30, "stint_number": 2, "compound": "MEDIUM", "lap_start": 2, "lap_end": 58},
            {"driver_number": 43, "stint_number": 1, "compound": None, "lap_start": 1, "lap_end": 20},
            {"driver_number": 81, "stint_number": 1, "compound": "SOFT", "lap_start": 1, "lap_end": 34},
            {"driver_number": 81, "stint_number": 2, "compound": "MEDIUM", "lap_start": 35, "lap_end": 58}]


def test_tidy_stints_cuts_overlaps_and_fills_documented_first_stint():
    from pipeline.social.reels_tel import FIRST_STINT, tidy_stints
    codes = {1: "VER", 30: "LAW", 43: "COL", 81: "PIA"}
    out = tidy_stints(_yas_stints(), FIRST_STINT[(2026, "yas")], codes)
    got = [(codes[r["driver_number"]], r["compound"], r["lap_start"], r["lap_end"]) for r in out]
    assert got == [("VER", "SOFT", 1, 14), ("VER", "MEDIUM", 15, 34), ("VER", "SOFT", 35, 58),
                   ("LAW", "SOFT", 1, 1), ("LAW", "MEDIUM", 2, 58), ("COL", "MEDIUM", 1, 20),
                   ("PIA", "SOFT", 1, 34), ("PIA", "MEDIUM", 35, 58)]
    assert tidy_stints(_yas_stints())[0]["compound"] == "UNKNOWN"      # no documented entry: left unknown


def test_race_stints_applies_the_fix_only_at_that_race():
    import pandas as pd
    from pipeline.social.reels_tel import race_stints

    class OC:
        def __init__(self, where):
            self.where = where

        def get(self, path, filters=None, **kw):
            return _yas_stints()

        def frame(self, path, filters=None, **kw):
            if path == "sessions":
                return pd.DataFrame([{"session_key": 1, "circuit_short_name": self.where, "location": self.where}])
            return pd.DataFrame([{"driver_number": 1, "name_acronym": "VER", "team_colour": "4781D7"},
                                 {"driver_number": 30, "name_acronym": "LAW", "team_colour": "6C98FF"},
                                 {"driver_number": 43, "name_acronym": "COL", "team_colour": "00A1E8"},
                                 {"driver_number": 81, "name_acronym": "PIA", "team_colour": "F47600"}])

    yas = race_stints(OC("Yas Marina Circuit"), 1, 2026, 70)
    assert yas[0]["compound"] == "SOFT" and yas[5]["compound"] == "MEDIUM"
    other = race_stints(OC("Lusail"), 1, 2026, 150)
    assert other[0]["compound"] == "UNKNOWN" and other[0]["lap_end"] == 14


def test_official_race_gap_yas_marina_2026_from_the_checked_report():
    from types import SimpleNamespace
    from pipeline.social.reels_tel import official_race_gap
    p = SimpleNamespace(title="YAS MARINA", season=2026, round=23)
    assert official_race_gap(p, "VER", "PIA") == {"ahead": "VER", "gap": 1.672, "won": True}


def test_scrambled_lap_found_and_racing_laps_kept():
    from pipeline.social.reels_tel import scrambled_laps
    codes = [f"D{i}" for i in range(12)]
    pos = {c: {L: i + 1 for L in range(1, 31)} for i, c in enumerate(codes)}
    for i, c in enumerate(codes):                    # lap 20: the order reversed for one lap (timing glitch)
        pos[c][20] = 12 - i
    pos["D0"][10], pos["D1"][10] = 2, 1              # a real pass on lap 10 stays
    pos["D0"][11], pos["D1"][11] = 2, 1
    assert scrambled_laps(pos, 30) == {20}


def test_glitch_gap_lap_found_and_pit_drops_kept():
    from pipeline.social.reels_tel import glitch_gap_laps
    base = [[0.0] * 30, [2.0 + 0.1 * L for L in range(30)], [5.0] * 30, [8.0] * 30]
    for g in base:                                   # lap 20: everyone 55 s further back for one lap
        g[19] += 55.0
    base[2][9] += 22.0                               # a pit stop: one car drops back and stays back
    for L in range(10, 30):
        base[2][L] += 22.0
    assert glitch_gap_laps(base) == {20}


def test_official_final_labels_yas_marina_2026():
    from types import SimpleNamespace
    from pipeline.social.reels_tel import official_final
    RR = {"trace": [{"code": c} for c in ("VER", "PIA", "ANT", "NOR", "RUS", "HAM")],
          "final": {"VER": "WIN", "PIA": "+1.7s", "ANT": "+2.3s", "NOR": "+8.8s", "RUS": "+9.6s", "HAM": "+15.8s"}}
    official_final(SimpleNamespace(title="YAS MARINA", season=2026), RR)
    assert RR["final"]["RUS"] == "+9.533s" and RR["final"]["PIA"] == "+1.672s" and len(RR["trace"]) == 6


def test_official_final_labels_suzuka_2026_from_official_gaps():
    from types import SimpleNamespace
    from pipeline.social.reels_tel import official_final
    RR = {"trace": [{"code": c} for c in ("ANT", "PIA", "LEC", "RUS", "NOR", "HAM")],
          "final": {"ANT": "WIN", "PIA": "+13.5s", "LEC": "+15.1s", "RUS": "+15.6s", "NOR": "+23.3s", "HAM": "+24.9s"}}
    official_final(SimpleNamespace(title="SUZUKA", season=2026), RR)
    assert RR["final"] == {"ANT": "WIN", "PIA": "+13.722s", "LEC": "+15.270s", "RUS": "+15.754s",
                           "NOR": "+23.479s", "HAM": "+25.037s"}
