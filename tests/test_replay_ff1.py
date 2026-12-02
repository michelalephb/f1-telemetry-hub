"""Replay of races before OpenF1, from FastF1 (Michel, 1 Dec 2026: the 2021 Abu Dhabi last lap)."""
import numpy as np

from pipeline.social.replay_ff1 import house_colour, progress, project, road_order


def test_house_colours_for_older_team_names():
    assert house_colour("Red Bull Racing Honda") == "#3671C6"
    assert house_colour("Mercedes") == "#27F4D2"
    assert house_colour("AlphaTauri Honda") == "#6692FF"
    assert house_colour("Alfa Romeo Racing") == "#52E252"
    assert house_colour("Unknown") == "#B6BABD"


def test_project_finds_distance_along_reference():
    rd = np.linspace(0, 1000, 101)
    rx, ry = rd.copy(), np.zeros_like(rd)
    d = project(rx, ry, rd, np.array([0.0, 503.0, 999.0]), np.array([5.0, -3.0, 1.0]))
    assert list(d) == [0.0, 500.0, 1000.0]


def test_progress_handles_the_line():
    L = 1000.0
    t = np.array([0.0, 1.0, 50.0, 99.0, 101.0])
    d = np.array([980.0, 990.0, 500.0, 5.0, 20.0])         # t=1: timing lap started at 0.5, car still 10 m short
    pg = progress(t, d, [(57, -90.0), (58, 0.5), (59, 100.0)], L)
    assert np.isclose(pg[0], 56 * L + 980)
    assert np.isclose(pg[1], 57 * L - 10)                   # counted on lap 57, not 58
    assert np.isclose(pg[2], 57 * L + 500)
    assert np.isclose(pg[3], 58 * L + 5)                    # just short of the lap 59 start, already over the line
    assert np.isclose(pg[4], 58 * L + 20)


def test_road_order_emits_the_pass():
    grid = np.arange(0.0, 10.0, 0.5)
    ham = 1000 + 50 * grid
    ver = 990 + 52 * grid                                    # catches 10 m at 2 m/s: passes at t = 5 s
    ev = road_order(grid, {"HAM": ham, "VER": ver})
    assert ev[:2] == [{"t": 0.0, "code": "HAM", "pos": 1}, {"t": 0.0, "code": "VER", "pos": 2}]
    swap = [e for e in ev if e["t"] > 0]
    assert {e["code"]: e["pos"] for e in swap} == {"VER": 1, "HAM": 2}
    assert all(4.5 <= e["t"] <= 6.0 for e in swap)


def test_replayff1_caption_asks_one_fan_question():
    import re
    from pathlib import Path
    src = (Path(__file__).parent.parent / "pipeline" / "social" / "reels_tel.py").read_text()
    block = src[src.index('elif kind.startswith("replayff1_")'):]
    block = block[:block.index("\n    elif ", 10)]
    assert len(re.findall(r"💬 Who are you backing this weekend\?", block)) == 1


def test_after_flag_keeps_the_winner_ahead():
    from pipeline.social.replay_ff1 import after_flag
    L = 1000.0
    grid = np.arange(0.0, 10.0, 1.0)
    ver = after_flag(grid, 57 * L + 900 + 20 * grid, 5.0, 58, L)          # crosses the line at t = 5
    ham = after_flag(grid, 57 * L + 880 + 20 * grid, 6.0, 58, L)          # 1 s later
    lapped = after_flag(grid, 56 * L + 950 + 20 * grid, 3.0, 57, L)       # a lap down, flagged first
    assert (ver[5:] > ham[5:]).all() and (ham > lapped).all()


def test_road_order_ignores_a_flicker():
    grid = np.arange(0.0, 10.0, 0.5)
    ver = 1000 + 50 * grid
    ham = 990 + 50 * grid
    ham[8] = ver[8] + 1                                       # one bad sample at t = 4 s
    ev = road_order(grid, {"HAM": ham, "VER": ver})
    assert [e for e in ev if e["t"] > 0] == []


def test_2021_last_lap_caption_note():
    from pipeline.social.reels_tel import REPLAY_NOTES
    n = REPLAY_NOTES[("YAS MARINA", 2021, "replayff1_2021_58_58")]
    assert "1:26.618" in n and "1:29.330" in n and "2.256 s" in n and "-" not in n


def test_sc_window_runs_to_the_restart_not_the_message():
    from pipeline.social.replay_ff1 import sc_windows
    rc = [{"t": -300.0, "lap": 53, "msg": "SAFETY CAR DEPLOYED"},
          {"t": 40.0, "lap": 57, "msg": "LAPPED CARS 4 (NOR) - 14 (ALO) TO OVERTAKE SAFETY CAR"},
          {"t": 60.0, "lap": 57, "msg": "SAFETY CAR IN THIS LAP"},
          {"t": 125.0, "lap": 58, "msg": "TRACK CLEAR"}]
    assert sc_windows(rc, [-500.0, 0.0, 120.0], 220.0) == [(0.0, 120.0)]


def test_rc_banners_name_the_cars_and_the_last_lap():
    from pipeline.social.replay_ff1 import rc_banner
    h, sub = rc_banner("LAPPED CARS 4 (NOR) - 14 (ALO) - 31 (OCO) - 16 (LEC) - 5 (VET) TO OVERTAKE SAFETY CAR", 57, 58)
    assert h == "LAPPED CARS MAY OVERTAKE" and sub == "NOR ALO OCO LEC VET GO THROUGH"
    assert rc_banner("LAPPED CARS WILL NOT BE ALLOWED TO OVERTAKE", 56, 58)[0] == "LAPPED CARS STAY IN PLACE"
    assert rc_banner("SAFETY CAR IN THIS LAP", 57, 58) == ("SAFETY CAR IN THIS LAP", "ONE RACING LAP LEFT")
    assert rc_banner("TRACK CLEAR", 58, 58) is None


def test_story_notes_order_restart_pass_finish():
    from pipeline.social.replay_ff1 import story_notes
    D = {"t": [0.0, 100.0, 220.0], "n_laps": 58, "laps": [{"t": 0.0, "lap": 57}, {"t": 120.0, "lap": 58}],
         "sc": [(0.0, 120.0)], "flag_t": 210.0,
         "rc": [{"t": 40.0, "lap": 57, "msg": "LAPPED CARS 4 (NOR) TO OVERTAKE SAFETY CAR"},
                {"t": 60.0, "lap": 57, "msg": "SAFETY CAR IN THIS LAP"}],
         "order": [{"t": 0.0, "code": "HAM", "pos": 1}, {"t": 0.0, "code": "VER", "pos": 2},
                   {"t": 140.5, "code": "VER", "pos": 1}, {"t": 140.5, "code": "HAM", "pos": 2}]}
    ev = story_notes(D, {"intro": ("SAFETY CAR SINCE LAP 53", "x"), "pass": ("VER", "HAM", "VER PASSES HAM AT TURN 5", "LAST LAP"),
                         "finish": ("VER WINS BY 2.256 S", "y")})
    assert [(e["t"], e["head"]) for e in ev] == [(0.0, "SAFETY CAR SINCE LAP 53"), (40.0, "LAPPED CARS MAY OVERTAKE"),
                                                (60.0, "SAFETY CAR IN THIS LAP"), (120.0, "GREEN FLAG"),
                                                (140.5, "VER PASSES HAM AT TURN 5"), (210.0, "VER WINS BY 2.256 S")]
    assert ev[3]["sub"] == "SAFETY CAR IN THE PITS. LAST LAP"


def test_replay_frames_change_speed_and_hold_banners():
    from pipeline.social.reels_cam import replay_frames
    f = replay_frames(100.0, [(0.0, 6.0), (60.0, 2.0)], 30, [{"t": 0.0}, {"t": 30.0}], freeze=1.0)
    assert f[-1] == 100.0 and f.count(30.0) >= 30                  # one second held at the banner
    n_sc = sum(1 for x in f if x < 60.0) - 30
    assert abs(n_sc - 60 / 6 * 30) <= 2 and abs((len(f) - 30 - n_sc) - 40 / 2 * 30) <= 2
    assert len(replay_frames(9.0, [(0.0, 3.0)], 30)) == 91          # one speed: the old frame count


def test_2021_safety_car_caption_and_story():
    from pipeline.social.reels_tel import REPLAY_NOTES, REPLAY_STORY
    key = ("YAS MARINA", 2021, "replayff1_2021_57_58")
    n = REPLAY_NOTES[key]
    assert "Lap 53" in n and "Turn 5" in n and "2.256 s" in n and "-" not in n
    st = REPLAY_STORY[key]
    words = [st["intro"], st["finish"], st["pass"][2:]] + [(t, "") for t, _ in st["tyres"]]
    assert not any("-" in w for pair in words for w in pair)


def test_lapped_cars_by_number_get_their_codes():
    from pipeline.social.replay_ff1 import rc_banner, rc_codes
    num2code = {"4": "NOR", "14": "ALO", "31": "OCO", "16": "LEC", "5": "VET", "33": "VER", "44": "HAM"}
    msg = "LAPPED CARS 4 (NOR) - 14 - 31 - 16 - 5 TO OVERTAKE SAFETY CAR"
    codes = rc_codes(msg, num2code)
    assert codes == ["NOR", "ALO", "OCO", "LEC", "VET"]
    assert rc_banner(msg, 57, 58, codes)[1] == "NOR ALO OCO LEC VET GO THROUGH"
    assert rc_codes("WAVED BLUE FLAG FOR CAR 18 (STR) TIMED AT 18:32:11", num2code) == []
