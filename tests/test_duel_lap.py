"""Duel lap Reel (Michel, 6 Dec 2026, reference f1.apex.metrics: Yas Marina 2026 lap 57, VER vs PIA)."""
import numpy as np

from pipeline.social.reels_tel import corner_dists, duel_lap_story

L = 5280.0


def _car(code, start, lap_s, slow_from=None, slow_k=1.0):
    """A car on a circle of length L: constant speed, optionally slower after slow_from metres."""
    t = np.arange(0.0, lap_s + 0.25, 0.25)
    t[-1] = lap_s
    if slow_from is None:
        d = L * t / lap_s
    else:
        # fast until slow_from, then slow_k times slower; scaled so the lap ends at L exactly at lap_s
        v1 = (slow_from + (L - slow_from) * slow_k) / lap_s
        t_split = slow_from / v1
        d = np.where(t <= t_split, v1 * t, slow_from + (t - t_split) * v1 / slow_k)
    sp = np.gradient(d, t) * 3.6
    ang = 2 * np.pi * d / L
    r = L / (2 * np.pi)
    return {"code": code, "color": "#4781D7" if code == "VER" else "#F47600", "t": t.tolist(), "dist": d.tolist(),
            "speed": sp.tolist(), "throttle": [100.0] * len(t), "brake": [0.0] * len(t), "gear": [8.0] * len(t),
            "x": (r * np.cos(ang)).tolist(), "y": (r * np.sin(ang)).tolist(), "start": start, "end": start + lap_s,
            "compound": "SOFT" if code == "VER" else "MEDIUM", "tyre_laps": 22}


def _duel():
    # PIA crosses the line first; VER starts 0.934 s later and laps 1.961 s quicker (Yas Marina 2026, lap 57)
    pia = _car("PIA", 0.0, 90.009, slow_from=3000.0, slow_k=1.08)
    ver = _car("VER", 0.934, 88.048)
    return {"lap": 57, "n_laps": 58, "cars": [ver, pia]}


def test_story_gaps_and_pass():
    D = _duel()
    S = duel_lap_story(D, corners=[("8", 2860.0), ("9", 3674.0)])
    assert S["lead_in"] == "PIA" and abs(S["gap_in"] - 0.934) < 1e-6
    assert S["lead_out"] == "VER" and abs(S["gap_out"] - 1.027) < 1e-3
    assert len(S["passes"]) == 1 and S["passes"][0]["by"] == "VER" and S["passes"][0]["on"] == "PIA"
    assert 3000 < S["passes"][0]["d"] < L
    assert S["lap_s"] == {"VER": 88.048, "PIA": 90.009}


def test_story_names_the_corner_ahead_of_the_pass():
    D = _duel()
    S0 = duel_lap_story(D)
    d0 = S0["passes"][0]["d"]
    S = duel_lap_story(D, corners=[("8", d0 - 700.0), ("9", d0 + 120.0)])
    assert S["where"] == "into Turn 9"
    S = duel_lap_story(D, corners=[("8", d0 - 300.0), ("9", d0 + 900.0)])
    assert S["where"] == "after Turn 8"
    assert set(S["vmax"]) == {"VER", "PIA"}


def test_no_pass_when_the_order_holds():
    D = _duel()
    D["cars"][0]["start"], D["cars"][0]["end"] = 3.0, 3.0 + 88.048
    S = duel_lap_story(D)
    assert S["passes"] == [] and S["lead_out"] == "PIA"


def test_yas_marina_2026_lap_57_real_laps():
    """VER passes PIA into Turn 9; the 1.4 s side by side at Turns 11 and 12 is not a second pass."""
    import json
    from pathlib import Path
    D = json.loads((Path(__file__).parent / "fixtures" / "duel_lap_yas2026_57.json").read_text())
    apex = {"8": 2860.3, "9": 3674.4, "10": 4015.0, "11": 4174.1, "12": 4312.1}      # Supabase corners, 2026_23_R
    k = duel_lap_story(D)["Lc"] / 5281.0
    S = duel_lap_story(D, [(n, d * k) for n, d in apex.items()])
    assert [(p_["by"], p_["on"]) for p_ in S["passes"]] == [("VER", "PIA")]
    assert S["where"] == "into Turn 9"
    assert (S["lead_in"], S["gap_in"], S["lead_out"], S["gap_out"]) == ("PIA", 0.934, "VER", 1.027)


def test_corner_dists_in_lap_order():
    lap = _car("VER", 0.0, 88.0)
    x, y = np.asarray(lap["x"]), np.asarray(lap["y"])
    i, j = 100, 40
    cs = corner_dists(lap, [(9, "", x[i], y[i]), (3, "", x[j], y[j]), (5, "", 1e6, 1e6)])
    assert [c[0] for c in cs] == ["3", "9"]
    assert abs(cs[1][1] - lap["dist"][i]) < 1e-6


def test_render_smoke(tmp_path):
    from pipeline.social import reels_cam
    from tests.test_social import preview_fixture

    p = preview_fixture()
    D = _duel()
    S = duel_lap_story(D, corners=[("9", 4000.0)])
    out = reels_cam.duel_lap(p, D, S, tmp_path / "duel.mp4", ["Lap 57 of 58.", "Verstappen 0.93 s behind."],
                             "Yas Marina 2026 race, lap 57", names={"VER": "Verstappen", "PIA": "Piastri"},
                             corners=[("9", 4000.0)], speed=30.0, slow=10.0)
    assert out.exists() and out.stat().st_size > 10_000


def test_top_moments_have_story_and_sources():
    """2026 top moments (Michel, 7 Dec 2026): every entry tells the story, names its sources, no hyphens or minus."""
    from pipeline.social.captions import FAN_QUESTIONS
    from pipeline.social.reels_tel import SEASON_QUESTION, TOP_MOMENTS
    assert SEASON_QUESTION in FAN_QUESTIONS
    for (season, rnd, kind), tm in TOP_MOMENTS.items():
        assert season == 2026 and 1 <= rnd <= 24 and kind.startswith("duel_lap_")
        assert len(tm["hook"]) == 2 and tm["kicker"] and tm["lead"] and tm["src"]
        for s in [*tm["hook"], tm["lead"], tm["src"], tm["kicker"]]:
            assert "-" not in s and "—" not in s and "–" not in s


def test_last_lap_pinned_to_official_result():
    """Baku 2026 lap 51: OpenF1 timing put VER 0.003 s ahead at the flag; Russell won by 0.196 s (official)."""
    from pipeline.social.reels_tel import TOP_MOMENTS
    D = _duel()                                   # VER laps quicker and passes PIA before the line
    fin = ("PIA", "VER", 0.196)
    cb = {x["code"]: x for x in D["cars"]}
    shift = cb[fin[0]]["end"] + fin[2] - cb[fin[1]]["end"]
    cb["VER"]["start"] += shift
    cb["VER"]["end"] += shift
    S = duel_lap_story(D)
    assert S["lead_out"] == "PIA" and abs(S["gap_out"] - 0.196) < 1e-3 and S["passes"] == []
    assert TOP_MOMENTS[(2026, 15, "duel_lap_51_RUS_VER")]["finish"] == ("RUS", "VER", 0.196)
