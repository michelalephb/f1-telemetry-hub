"""2026 season highlights (Michel, 8 Dec 2026): 30 days, one Reel a day, never the same format two days running,
a 2026 SEASON HIGHLIGHTS banner on top."""
import types
from datetime import date

import numpy as np
import pytest

from pipeline.social import season_highlights as SH

APPROVED = ["2026_13_PREVIEW_REEL_DUEL_LAP_50_ANT_RUS", "2026_15_PREVIEW_REEL_DUEL_LAP_51_RUS_VER",
            "2026_05_PREVIEW_REEL_DUEL_LAP_62_HAM_VER", "2026_21_PREVIEW_REEL_DUEL_LAP_50_VER_NOR"]


@pytest.fixture(autouse=True)
def _off():
    yield
    SH.activate(None)


def test_thirty_days_from_9_december():
    assert [e["day"] for e in SH.PLAN] == list(range(1, 31))
    assert SH.PLAN[0]["date"] == "2026-12-09" and SH.PLAN[-1]["date"] == "2027-01-07"
    assert len({SH.session_id(e) for e in SH.PLAN}) == 30


def test_never_the_same_format_two_days_running():
    assert SH.consecutive_clashes() == []
    assert len({e["family"] for e in SH.PLAN}) >= 6


def test_only_2026_and_no_qatar_or_abu_dhabi():
    assert all(e["round"] not in (22, 23) for e in SH.PLAN)
    assert all("@" not in e["kind"] for e in SH.PLAN)


def test_the_four_approved_duels_are_spread_out():
    ids = [SH.session_id(e) for e in SH.PLAN]
    days = sorted(ids.index(i) + 1 for i in APPROVED)
    assert len(days) == 4 and min(b - a for a, b in zip(days, days[1:])) >= 3


def test_lookup_and_hook():
    e = SH.lookup(2026, 20, "lap_chart")
    assert e and e["day"] == 2
    assert SH.lookup(2025, 20, "lap_chart") is None
    assert SH.lookup(2026, 16, "tyre_stints") is None     # Sepang stints in OpenF1 are corrupt (8 Dec 2026)
    assert SH.hook(["own"]) == ["own"]
    SH.activate(e, 2)
    assert SH.hook(["own"]) == e["hook"]
    assert SH.banner_text() == "2026 SEASON HIGHLIGHTS  ·  02 / 30"


def test_caption_tells_the_moment_first_and_asks_one_question():
    e = SH.lookup(2026, 13, "board_q")
    SH.activate(e, 4)
    cap = ("🏁 Monza qualifying, the top four laps.\n\n📐 Official qualifying times.\n\n"
           "💬 Who was your favourite driver today?\n\n🔗 Every lap, every corner: f1telemetryhub.com (link in bio)"
           "\n\n📊 Data: OpenF1.\n\n#F1 #Formula1 #ItalianGP #F1Telemetry #RaceWeek")
    out = SH.caption(cap)
    assert out.startswith("🏆 2026 season highlights, 4 of 30: first pole.")
    assert out.index("Gasly") < out.index("🏁 Monza")
    assert out.count("💬") == 1 and SH.QUESTION in out
    assert out.index(SH.QUESTION) < out.index("🔗")
    assert "#F1Highlights" in out and "#RaceWeek" not in out
    assert "formula1.com and Sky Sports" in out
    assert "-" not in out.replace("f1telemetryhub", "")


def test_banner_on_the_header(tmp_path):
    from pipeline.social import preview as P
    from pipeline.social.render import H_REEL
    p = types.SimpleNamespace(country=None, season=2026, round=13, gp="Italian GP", event="Italian Grand Prix",
                              title="MONZA")

    def top_band(active):
        SH.activate(SH.PLAN[3] if active else None, 4)
        c = P.Card(H_REEL, story=True)
        c.header(p)
        c.fig.canvas.draw()
        img = np.asarray(c.fig.canvas.buffer_rgba())[..., :3].astype(int)
        h = img.shape[0]
        y = int(round((1 - (c.top + 0.040)) * h))
        band = img[y - 8:y + 8, img.shape[1] // 2 - 300: img.shape[1] // 2 + 300]
        P.plt.close(c.fig)
        return band

    gold = np.array([int(P.GOLD[i:i + 2], 16) for i in (1, 3, 5)])
    on, off = top_band(True), top_band(False)
    near = lambda b: (np.abs(b - gold).sum(axis=-1) < 60).mean()
    assert near(on) > 0.3 and near(off) < 0.01


def test_number_counts_published_highlights():
    import pipeline.social.__main__ as m

    class Q:
        def __init__(self, data): self.data = data
        def select(self, *_): return self
        def in_(self, *_): return self
        def eq(self, *_): return self
        def execute(self): return types.SimpleNamespace(data=self.data)

    sb = types.SimpleNamespace(table=lambda _: Q([{"session_id": APPROVED[0]}, {"session_id": APPROVED[1]}]))
    assert m.highlight_number(sb, SH.lookup(2026, 20, "lap_chart")) == 3
    assert m.highlight_number(sb, SH.lookup(2026, 13, "duel_lap_50_ANT_RUS")) == 2


def test_preview_shows_its_plan_day():
    import pipeline.social.__main__ as m

    class Q:
        def __init__(self, t): self.t = t
        def select(self, *_): return self
        def in_(self, *_): return self
        def eq(self, *_): return self
        def execute(self): return types.SimpleNamespace(data=[] if self.t == "ig_approvals" else [{"session_id": APPROVED[0]}])

    sb = types.SimpleNamespace(table=Q)
    assert m.highlight_number(sb, SH.lookup(2026, 19, "replay_71_71")) == 3


def test_wet_race_tyres_have_their_colours():
    from pipeline.social.gp_facts import COMPOUND_COLOR
    assert COMPOUND_COLOR["INTERMEDIATE"] == "#39B54A" and COMPOUND_COLOR["WET"] == "#00AEEF"
    assert COMPOUND_COLOR["INTERMEDIATE"] != COMPOUND_COLOR["HARD"]


def test_sources_go_above_the_footer_when_the_reel_has_none():
    SH.activate(SH.lookup(2026, 20, "lap_chart"), 2)
    cap = ("🏁 Interlagos 2026, every driver's position lap by lap.\n\n💬 Who was your favourite driver today?\n\n"
           "🔗 Every lap, every corner: f1telemetryhub.com (link in bio)\n\n📊 Data: OpenF1.\n\n#F1 #BrazilGP #RaceWeek")
    out = SH.caption(cap)
    parts = out.split("\n\n")
    assert parts[-1].startswith("#") and "RacingNews365" in out
    assert out.index("📐 ") < out.index(SH.QUESTION) < out.index("🔗")


def test_event_tag_keeps_accented_letters():
    from pipeline.social.captions import event_tag
    assert event_tag("São Paulo Grand Prix") == "#SaoPauloGP"
    assert event_tag("Mexico City Grand Prix") == "#MexicoCityGP"


def test_proper_names_keep_their_capital_in_the_series_line():
    txt = {e["day"]: SH.category_text(e) for e in SH.PLAN}
    assert txt[7] == "first Ferrari pole" and txt[20] == "Spa passes" and txt[10] == "best overtake"


def test_interlagos_overtakes_map_follows_verstappen():
    from pipeline.social.reels_tel import focus_colors
    cols = {"VER": "#3671C6", "HAD": "#3671C6", "NOR": "#FF8000"}
    SH.activate(SH.lookup(2026, 20, "overtakes_race"))
    shown, legend = focus_colors(cols, SH.focus())
    assert shown["VER"] == "#3671C6" and shown["HAD"] == shown["NOR"] != "#3671C6"
    assert [x[0] for x in legend] == ["VER", "EVERYONE ELSE"]
    SH.activate(SH.lookup(2026, 10, "overtakes_race"))         # Spa keeps every team colour
    assert focus_colors(cols, SH.focus()) == (cols, None)
