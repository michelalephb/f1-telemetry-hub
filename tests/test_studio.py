"""Studio: the sample job goes through prep and comes out with numbers a client could check."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio"))
sys.path.insert(0, str(ROOT / "studio" / "sample"))

import make_sample  # noqa: E402
import prep  # noqa: E402


def _scene(tmp_path):
    make_sample.main(tmp_path / "job")
    return prep.build(tmp_path / "job")


def test_sample_scene_has_corners_classes_stops_and_sectors(tmp_path):
    s = _scene(tmp_path)
    assert 900 < s["len_m"] < 1000 and len(s["x"]) == prep.N == len(s["y"])
    assert len(s["corners"]) >= 5 and [c["n"] for c in s["corners"]] == list(range(1, len(s["corners"]) + 1))
    assert set(s["classes"]) == {"SLOW", "MEDIUM", "FAST"}
    assert sorted(n for v in s["classes"].values() for n in v["corners"]) == [c["n"] for c in s["corners"]]
    for c in s["corners"]:                                       # one row per driver, sane speeds and times
        assert len(c["rows"]) == 4 and all(20 < r["vmin"] < 120 and 0.5 < r["time_s"] < 15 for r in c["rows"])
        assert c["win"] == min(c["rows"], key=lambda r: r["time_s"])["code"]
    assert 2 <= len(s["stops"]) <= 4
    for st in s["stops"]:                                        # latest braker first, whole metres
        assert [r["di"] for r in st["rows"]] == sorted(r["di"] for r in st["rows"])
        assert all(isinstance(r["m"], int) and 3 < r["m"] < 80 for r in st["rows"])


def test_sectors_add_up_and_the_ideal_lap_beats_every_real_lap(tmp_path):
    s = _scene(tmp_path)
    laps = {d["code"]: d["lap_ms"] for d in s["drivers"]}
    for code, ms in laps.items():
        assert sum(r["ms"] for rows in s["sectors"]["rows"] for r in rows if r["code"] == code) == ms
    assert s["sectors"]["ideal_ms"] == sum(rows[0]["ms"] for rows in s["sectors"]["rows"]) <= min(laps.values())
    assert s["sectors"]["best"]["ms"] == min(laps.values()) and s["drivers"][0]["code"] == s["sectors"]["best"]["code"]


def test_the_brake_board_follows_the_driver_with_the_strongest_brakes(tmp_path):
    s = _scene(tmp_path)                                         # the sample gives Rivera the best brakes
    assert all(st["rows"][0]["code"] == "RIV" for st in s["stops"])
    assert "Rivera" in s["texts"]["brakes"]["verdict"]


def test_no_minus_sign_and_no_bare_number_reaches_the_screen(tmp_path):
    s = _scene(tmp_path)
    assert all(r["gap"] >= 0 for r in s["duel"]["rows"]) and all(c["by"] >= 0 for c in s["corners"])
    assert all(v["by"] >= 0 for v in s["classes"].values())
    for t in s["texts"].values():
        for line in [*t.get("hook", []), t.get("sub", ""), t.get("verdict", ""), t.get("note", "")]:
            plain = re.sub(r"<[^>]+>", "", line)
            assert "-" not in plain and "–" not in plain and "—" not in plain, plain
            for num in re.findall(r"\d+\.\d+", plain):           # every decimal on screen is a time in seconds
                assert re.search(re.escape(num) + r" s\b", plain), plain


def test_a_lap_without_speed_or_brake_columns_still_gives_brake_points(tmp_path):
    import csv
    make_sample.main(tmp_path / "job")
    for f in (tmp_path / "job" / "laps").glob("*.csv"):
        rows = list(csv.DictReader(open(f)))
        with open(f, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["t_s", "x_m", "y_m"])
            w.writerows([r["t_s"], r["x_m"], r["y_m"]] for r in rows)
    s = prep.build(tmp_path / "job")
    assert len(s["corners"]) >= 5 and len(s["stops"]) >= 2
    assert json.dumps(s)                                         # the scene is plain JSON


def test_gps_degrees_give_the_same_circuit_as_metres(tmp_path):
    import csv
    import math
    make_sample.main(tmp_path / "job")
    flat = prep.build(tmp_path / "job")
    for f in (tmp_path / "job" / "laps").glob("*.csv"):
        rows = list(csv.DictReader(open(f)))
        with open(f, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["t_s", "lat", "lon", "speed_kph", "brake"])
            for r in rows:                                       # the circuit placed at 45 degrees north
                lat = 45 + math.degrees(float(r["y_m"]) / 6371000.0)
                lon = 9 + math.degrees(float(r["x_m"]) / (6371000.0 * math.cos(math.radians(45))))
                w.writerow([r["t_s"], f"{lat:.8f}", f"{lon:.8f}", r["speed_kph"], r["brake"]])
    gps = prep.build(tmp_path / "job")
    assert abs(gps["len_m"] - flat["len_m"]) < 0.01 * flat["len_m"]
    assert [c["cls"] for c in gps["corners"]] == [c["cls"] for c in flat["corners"]]
    assert [st["rows"][0]["code"] for st in gps["stops"]] == [st["rows"][0]["code"] for st in flat["stops"]]
