import numpy as np

from pipeline.social import avgtel


def _D():
    f = np.linspace(0, 1, avgtel.GRID)
    base = np.interp(f, [0, 0.2, 0.3, 0.6, 0.7, 1], [150, 300, 80, 310, 90, 150])
    t = np.cumsum(1 / base)
    t = t / t[-1] * 90.0
    a = {"code": "VER", "team": "Red Bull", "color": "#3671C6", "speed": base.tolist(), "time": t.tolist(), "mean_s": 90.0, "len_m": 5000}
    tb = t + np.where(f > 0.6, (f - 0.6) * 1.0, 0)            # loses 0.4 s, all of it after 60% of the lap
    b = {"code": "NOR", "team": "McLaren", "color": "#FF8000", "speed": (base - 2).tolist(), "time": tb.tolist(), "mean_s": 90.4, "len_m": 5000}
    return {"drivers": [a, b], "corners": [{"n": "T1", "f": 0.3}, {"n": "T2", "f": 0.7}]}


def test_points_are_the_straights_and_slow_corners_in_lap_order():
    pts = avgtel.points(_D())
    kinds = [(p["kind"], p["name"]) for p in pts]
    assert ("slow", "T1") in kinds and ("slow", "T2") in kinds and ("fast", "before T1") in kinds
    assert [p["i"] for p in pts] == sorted(p["i"] for p in pts)
    assert all(p["rows"][0]["code"] == "VER" for p in pts)  # higher speed everywhere sorts first


def test_biggest_gain_finds_where_the_gap_grows():
    D = _D()
    g = avgtel.biggest_gain(D, avgtel.points(D))
    assert g["ref"] == "VER" and g["over"] == "NOR" and g["gain"] > 0.2
    assert g["from"] in ("before T2", "T2")


def test_second_driver_of_a_team_gets_a_lighter_shade():
    R = [{"team": "McLaren", "color": "#FF8000"}, {"team": "McLaren", "color": "#FF8000"}]
    c = avgtel.colors(R)
    assert c[0] == "#FF8000" and c[1] != c[0]


def test_a_lap_window_off_the_line_is_moved_back():
    f = np.linspace(0, 1, avgtel.GRID)
    ref = np.interp(f, [0, 0.2, 0.3, 0.6, 0.7, 1], [150, 300, 80, 310, 90, 150])
    late = np.roll(ref, -12)                                 # window starts 12 samples after the line
    assert avgtel._shift(late, ref) == 12
    t = np.linspace(0, 90, avgtel.GRID)
    sp, tp = avgtel._aligned(f, t, late, 90.0, 12)
    assert np.allclose(sp[20:-20], ref[20:-20], atol=1.0) and abs(tp[0]) < 1e-9 and abs(tp[-1] - 90.0) < 1e-6
