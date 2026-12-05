from pipeline.social.__main__ import earlier_season


def test_earlier_seasons_blocked():
    for sid in ("2026_23_PREVIEW_REEL_LAP_DNA_DUEL_Q_Y2025", "2026_23_PREVIEW_REEL_TYRE_STINTS_Y2024",
                "2026_23_PREVIEW_REEL_REPLAYFF1_2021_57_58", "2026_23_PREVIEW_REEL_GHOST_YEARS_Q",
                "2026_23_PREVIEW_REEL_PEDAL_RECORD"):
        assert earlier_season(sid), sid


def test_2026_reels_pass():
    for sid in ("2026_23_PREVIEW_REEL_FP_LONG_FP2", "2026_23_PREVIEW_REEL_BRAKER_FP2", "2026_23_PREVIEW_REEL_BOARD_Q",
                "2026_23_PREVIEW_REEL_STORY_SPEC_YAS_FP_VERDICT", "2026_23_PREVIEW_REEL_OVERTAKES_RACE",
                "2026_23_PREVIEW_REEL_PEDAL_Q", "2026_23_PREVIEW_REEL_LAP_DNA_DUEL_Q_Y2026"):
        assert not earlier_season(sid), sid
