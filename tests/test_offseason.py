"""Off season (Michel, 6 Dec 2026): daily Reel at our followers' best hour, news stories with the website."""
from pathlib import Path

from pipeline.social.metrics import RUN_HOURS, best_hour


def test_best_hour_from_the_weekday_grid():
    grid = [[0.1] * 24 for _ in range(7)]
    grid[1][18] = grid[1][19] = grid[1][20] = 1.0          # Tuesday evening peak
    grid[2][9] = grid[2][10] = grid[2][11] = 1.0            # Wednesday morning peak
    bt = {"by_day_hour": grid}
    assert best_hour(bt, 1) == 18
    assert best_hour(bt, 2) == 9


def test_best_hour_from_the_24_hour_profile():
    by_hour = [{"hour": h, "score": 0.2} for h in range(24)]
    for h in (12, 13, 14):
        by_hour[h]["score"] = 0.9
    assert best_hour({"by_hour": by_hour}, 4) == 12


def test_best_hour_without_data_is_the_default():
    assert best_hour({"by_hour": [], "source": "none"}, 0) == 12
    assert best_hour({}, 6) == 12
    assert all(h in RUN_HOURS for h in (best_hour({}, d) for d in range(7)))


def test_breaking_story_card(tmp_path):
    from pipeline.social import news
    spec = {"kicker": "Breaking", "headline": "A driver signs for a team", "date": "8 Dec 2026",
            "lines": ["First fact", "Second fact"], "sources": [["Outlet A", "u"], ["Outlet B", "v"]]}
    out = news.breaking_story(spec).save(tmp_path / "n.jpg")
    assert out.exists() and out.stat().st_size > 20_000


def test_news_stories_pass_the_reels_only_gate():
    import pipeline.social.__main__ as m
    assert m.REELS_ONLY and m.NEWS_PREFIX == "NEWS_"
    src = Path(m.__file__).read_text()
    assert 'kind == "story" and jsid.startswith(NEWS_PREFIX)' in src
