"""Qualifying duel Reel (straights against corners) and the pinned lap alignment of the board and the delta map."""
import numpy as np

from pipeline.social import reels_duel as rd
from pipeline.social import reels_tel as rt


def test_zone_gains_add_up_to_the_lap_gap():
    M = np.linspace(0, 1000, 1001)
    ta = M / 50.0                                   # car a: 50 m/s all the way
    tb = np.where(M <= 400, M / 52.0, 400 / 52.0 + (M - 400) / 48.5)   # car b: quicker to 400 m, slower after
    Z = rd.zone_gains(M, ta, tb, [("straight", 0, 400, "flat"), ("corner", 400, 1000, "corner")])
    assert Z[0]["gain"] < 0 < Z[1]["gain"]          # b wins the first zone, a the second
    assert abs(sum(z["gain"] for z in Z) - (tb[-1] - ta[-1])) < 1e-9


def test_pinned_needs_every_lap():
    assert rt._pinned([{"pinned": True}, {"pinned": True}])
    assert not rt._pinned([{"pinned": True}, {}])


def test_line_xy_reads_the_map_by_distance_not_by_time():
    # a lap that crawls through its first half: the half distance point is at x = 50, wherever the clock is
    t = np.array([0.0, 9.0, 10.0])
    ref = {"t": t, "dist": np.array([0.0, 50.0, 100.0]), "x": np.array([0.0, 50.0, 100.0]), "y": np.zeros(3)}
    tf = np.linspace(0, t[-1], 200)
    rx_f, ry_f = np.interp(tf, t, ref["x"]), np.interp(tf, t, ref["y"])
    grid = np.array([0.0, 0.5, 1.0])
    for pinned in (True, False):
        x, _ = rt._line_xy(grid, ref, rx_f, ry_f, pinned)
        assert abs(x[1] - 50.0) < 1.0


def test_yas_marina_qualifying_report_feeds_the_reels():
    import types
    out = rt._q_official(types.SimpleNamespace(title="YAS MARINA", season=2026, round=99))
    if out and out[0].get("q1") is None:            # session report path (Jolpica not reachable or not published)
        assert [r["code"] for r in out[:4]] == ["HAD", "ANT", "RUS", "VER"]
        assert out[0]["q3"] == "1:23.956" and out[1]["q3"] == "1:24.073" and out[1]["team"] == "Mercedes"
