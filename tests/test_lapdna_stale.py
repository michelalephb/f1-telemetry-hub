import numpy as np

from pipeline.social.reels_tel import drop_stale

KEYS = ("t", "speed", "dist", "gear")


def _lap(t, v):
    return {"t": t, "speed": v, "dist": list(np.arange(len(t)) * 20.0), "gear": [7] * len(t)}


def test_removes_stale_samples_after_dropout():
    # Yas Marina 2026 HAD pole lap: 0.88 s hole, two samples hold 266 km/h, then 290 km/h 0.2 s later
    lap = _lap([25.25, 25.53, 25.85, 26.73, 27.05, 27.25, 27.53], [240, 250, 259, 266, 266, 290, 295])
    out, gone = drop_stale(lap, KEYS)
    assert list(out["speed"]) == [240, 250, 259, 290, 295]
    assert len(out["t"]) == len(out["dist"]) == len(out["gear"]) == 5
    assert gone == [60.0, 80.0]


def test_keeps_hard_braking_and_clean_gaps():
    # 5 g braking is real; a 0.88 s gap followed by a plausible rise is real
    lap = _lap([0, 0.24, 0.44, 0.68, 1.56, 1.8], [282, 237, 208, 184, 200, 205])
    out, gone = drop_stale(lap, KEYS)
    assert gone == [] and out is lap
