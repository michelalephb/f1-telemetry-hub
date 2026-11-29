"""Race pace duel Reel (two drivers, e.g. race_pace_duel_rus_ant): data, head to head, official gap."""
from types import SimpleNamespace

import pandas as pd
import pytest

from pipeline.social import reels_tel as rt


def test_pace_duel_shared_uses_only_laps_both_ran_clean():
    a = {"laps": [2, 3, 4, 5, 7], "times": [90.0, 90.2, 90.1, 95.0, 90.0]}
    b = {"laps": [2, 3, 4, 6, 7], "times": [90.5, 90.1, 90.6, 80.0, 90.3]}
    s = rt.pace_duel_shared(a, b)
    assert s["laps"] == [2, 3, 4, 7] and s["n"] == 4            # lap 5 (only a) and lap 6 (only b) are left out
    assert s["wins_a"] == 3 and s["wins_b"] == 1
    assert s["med_a"] == pytest.approx(90.05) and s["med_b"] == pytest.approx(90.4)


def test_pace_duel_shared_without_common_laps():
    s = rt.pace_duel_shared({"laps": [2], "times": [90.0]}, {"laps": [3], "times": [90.0]})
    assert s["n"] == 0 and s["wins_a"] == 0 and s["wins_b"] == 0


def _oc(n=20, a_pit=10, b_pit=11):
    """Two cars: car 63 leads by 1 s, both lap in 90 s; 63 loses 20 s in the pits, 12 loses 30 s. VSC on lap 5."""
    t0 = pd.Timestamp("2026-11-29T16:00:00Z")
    laps = []
    for num, off, pit, loss in ((63, 0.0, a_pit, 20.0), (12, 1.0, b_pit, 30.0)):
        t = off
        for L in range(1, n + 1):
            dur = 90.0 + (loss if L == pit + 1 else 0.0) + (0.5 if num == 12 else 0.0) * (L > 12)
            laps.append({"driver_number": num, "lap_number": L, "date_start": (t0 + pd.Timedelta(seconds=t)).isoformat(),
                         "lap_duration": dur, "is_pit_out_lap": L == pit + 1})
            t += dur
    # a third car so the race distance (laps timed for three drivers) is found, and one stray lap past the flag
    laps += [{"driver_number": 1, "lap_number": L, "date_start": (t0 + pd.Timedelta(seconds=5 + 91.0 * (L - 1))).isoformat(),
              "lap_duration": 91.0, "is_pit_out_lap": False} for L in range(1, n + 1)]
    laps.append({"driver_number": 12, "lap_number": n + 1, "date_start": (t0 + pd.Timedelta(seconds=99999)).isoformat(),
                 "lap_duration": None, "is_pit_out_lap": False})
    answers = {"pit": [{"driver_number": 63, "lap_number": a_pit}, {"driver_number": 12, "lap_number": b_pit}],
               "stints": [{"driver_number": 63, "stint_number": 1, "compound": "MEDIUM", "lap_start": 1, "lap_end": a_pit},
                          {"driver_number": 63, "stint_number": 2, "compound": "HARD", "lap_start": a_pit + 1, "lap_end": None},
                          {"driver_number": 12, "stint_number": 1, "compound": "MEDIUM", "lap_start": 1, "lap_end": b_pit},
                          {"driver_number": 12, "stint_number": 2, "compound": "HARD", "lap_start": b_pit + 1, "lap_end": n + 1}],
               "race_control": [{"date": "1", "message": "VIRTUAL SAFETY CAR DEPLOYED", "lap_number": 5},
                                {"date": "2", "message": "VIRTUAL SAFETY CAR ENDING", "lap_number": 5}]}

    class OC:
        def frame(self, what, **kw):
            return pd.DataFrame(laps)

        def get(self, what, **kw):
            return answers.get(what, [])

    return OC()


def test_race_pace_duel_data(monkeypatch):
    monkeypatch.setattr(rt, "_session", lambda *a, **k: 1)
    monkeypatch.setattr(rt, "_codes", lambda oc, sk: ({63: "RUS", 12: "ANT", 1: "NOR"}, {"RUS": "#00D7B6", "ANT": "#00D7B6", "NOR": "#F47600"}))
    D = rt.race_pace_duel_data(_oc(), 2026, 1, "RUS", "ANT")
    assert D["laps"] == 20                                       # the stray lap 21 is not race distance
    a, b = D["a"], D["b"]
    assert a["code"] == "RUS" and b["code"] == "ANT"
    # clean laps: no lap 1, no VSC laps (5, 6), no pit in lap, no pit out lap
    assert a["laps"] == [L for L in range(2, 21) if L not in (5, 6, 10, 11)]
    assert b["laps"] == [L for L in range(2, 21) if L not in (5, 6, 11, 12)]
    assert a["stints"] == [["MEDIUM", 1, 10], ["HARD", 11, 20]]
    assert b["stints"] == [["MEDIUM", 1, 11], ["HARD", 12, 20]]  # open or overlong stint ends are cut to race distance
    g = dict(zip(D["gap"]["laps"], D["gap"]["s"]))
    assert g[1] == pytest.approx(1.0) and g[10] == pytest.approx(1.0)     # positive: the first driver is ahead
    assert g[11] == pytest.approx(-19.0)                         # RUS has stopped (20 s), ANT not yet
    assert g[12] == pytest.approx(11.0)                          # ANT's slower stop (30 s)
    assert g[20] == pytest.approx(11.0 + 0.5 * 8)                # ANT 0.5 s a lap slower from lap 13
    assert a["pits"] == [10] and b["pits"] == [11]
    # like for like readings: not at the end of a lap on which either car entered the pits
    laps, gs = rt.pace_duel_gap(D)
    assert 10 not in laps and 11 not in laps and laps[:3] == [1, 2, 3] and len(laps) == len(gs) == 18
    assert rt.pace_duel_flips(D) == []                           # RUS ahead before and after the stops
    s = D["shared"]
    assert s["laps"] == [L for L in range(2, 21) if L not in (5, 6, 10, 11, 12)]
    assert s["wins_a"] == 8 and s["wins_b"] == 0                 # laps 13 to 20; the equal laps count for neither
    assert s["med_a"] == pytest.approx(90.0) and s["med_b"] == pytest.approx(90.5)


def test_race_pace_duel_data_needs_both_drivers(monkeypatch):
    monkeypatch.setattr(rt, "_session", lambda *a, **k: 1)
    monkeypatch.setattr(rt, "_codes", lambda oc, sk: ({63: "RUS", 12: "ANT", 1: "NOR"}, {}))
    with pytest.raises(ValueError):
        rt.race_pace_duel_data(_oc(), 2026, 1, "RUS", "HAM")


def test_official_race_gap_from_session_report():
    p = SimpleNamespace(title="LUSAIL", season=2026, round=22)
    assert rt.official_race_gap(p, "RUS", "ANT") == {"ahead": "ANT", "gap": 31.476, "won": True}
    assert rt.official_race_gap(p, "PIA", "RUS") == {"ahead": "RUS", "gap": 1.541, "won": False}


def test_pace_duel_note_lusail_2026():
    assert "lap 2" in rt.PACE_DUEL_NOTES[("LUSAIL", 2026, frozenset(("ANT", "RUS")))]


def test_pace_duel_flips_in_the_pits_and_on_track():
    # Lusail 2026 shape: RUS ahead to lap 33, stops on laps 34 (RUS) and 35 (ANT), ANT ahead from lap 36
    D = {"a": {"code": "RUS", "pits": [11, 34]}, "b": {"code": "ANT", "pits": [11, 35]},
         "gap": {"laps": [32, 33, 34, 35, 36, 37], "s": [0.4, 0.59, -3.685, -30.255, -8.674, -9.28]}}
    assert rt.pace_duel_gap(D) == ([32, 33, 36, 37], [0.4, 0.59, -8.674, -9.28])
    assert rt.pace_duel_flips(D) == [{"lap0": 33, "lap": 36, "was": "RUS", "by0": 0.59, "now": "ANT", "by": 8.674, "pits": True}]
    D2 = {"a": {"code": "RUS", "pits": []}, "b": {"code": "ANT", "pits": []}, "gap": {"laps": [1, 2, 3], "s": [0.5, -0.2, -0.9]}}
    assert rt.pace_duel_flips(D2) == [{"lap0": 1, "lap": 2, "was": "RUS", "by0": 0.5, "now": "ANT", "by": 0.2, "pits": False}]
