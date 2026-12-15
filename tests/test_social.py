"""Instagram story, captions and rendering on synthetic laps (no network)."""
import json
import shutil
import subprocess

import numpy as np
import pandas as pd
import pytest

from pipeline.social import captions, render, story
from pipeline.social.publish import Instagram

TRACK_M = 4000.0
CORNERS = pd.DataFrame({"corner": ["1", "4", "8", "12"], "apex_m": [600.0, 1500.0, 2500.0, 3400.0]})


def speed_profile(d, slow=None):
    v = np.full_like(d, 300.0)
    for apex, vmin in zip(CORNERS["apex_m"], [110.0, 160.0, 90.0, 200.0]):
        if slow and slow[0] == apex:
            vmin -= slow[1]
        v = np.minimum(v, vmin + np.abs(d - apex) * 0.6)
    return v


def lap_rows(lap, slow=None, start=0.0, dt=0.24):
    """Samples of one lap, from 50 m before the line to 50 m after the next one."""
    d = np.arange(-50.0, TRACK_M + 50, 1.0)
    v = speed_profile(np.mod(d, TRACK_M), slow) / 3.6
    t = np.concatenate([[0.0], np.cumsum(np.diff(d) / v[1:])])
    t -= np.interp(0.0, d, t)
    ts = np.arange(t[0], t[-1], dt)
    ds = np.interp(ts, t, d)
    ang = 2 * np.pi * np.mod(ds, TRACK_M) / TRACK_M
    sp = np.interp(ds, d, v * 3.6)
    return pd.DataFrame({
        "lap_number": lap, "t": ts + start, "lap_dist_m": ds, "in_lap": (ds >= 0) & (ds <= TRACK_M),
        "speed": sp.round().astype(int), "throttle": np.where(np.gradient(sp) > 0, 100, 0),
        "brake": (np.gradient(sp) < -0.5).astype(int), "gear": np.clip((sp / 40).astype(int), 1, 8),
        "rpm": (sp * 35).astype(int) + np.arange(len(sp)) % 7, "drs": 0,
        "x": 10000 * np.cos(ang) + 3000 * np.cos(3 * ang), "y": 6000 * np.sin(ang),
    }), float(np.interp(TRACK_M, d, t))


def quali_fixture():
    tr_a, la = lap_rows(10, start=1000)
    tr_b, lb = lap_rows(11, slow=(2500.0, 12.0), start=1100)
    results = pd.DataFrame({"driver_number": ["1", "63", "12", "44"], "driver_code": ["NOR", "RUS", "ANT", "HAM"],
                            "position": [1, 2, 3, 11], "grid": None, "status": None,
                            "q3_ms": [round(la * 1000), round(lb * 1000), round(lb * 1000) + 300, None]})
    def split(tr, start, d):  # official style sector time: lap clock at distance d
        return round((np.interp(d, tr["lap_dist_m"], tr["t"]) - start) * 1000)
    s1a, s2a = split(tr_a, 1000, 1300), split(tr_a, 1000, 2700) - split(tr_a, 1000, 1300)
    s1b, s2b = split(tr_b, 1100, 1300), split(tr_b, 1100, 2700) - split(tr_b, 1100, 1300)
    laps = pd.DataFrame({
        "driver_number": ["44", "1", "63"], "lap_number": [5, 10, 11],
        "lap_time_ms": [90000, round(la * 1000), round(lb * 1000)],
        "sector1_ms": [30000, s1a, s1b], "sector2_ms": [30000, s2a, s2b],
        "sector3_ms": [30000, round(la * 1000) - s1a - s2a, round(lb * 1000) - s1b - s2b],
        "lap_start_s": [800.0, 1000.0, 1100.0], "lap_end_s": [890.0, 1000 + la, 1100 + lb],
    })
    drivers = pd.DataFrame({"driver_number": ["1", "63"], "abbreviation": ["NOR", "RUS"], "team_color": ["F47600", "00D7B6"]})
    return results, laps, drivers, {"1": tr_a, "63": tr_b}


def race_fixture(n=20):
    rows = []
    pace = {"1": 90.0, "3": 90.3, "6": 90.6, "16": 90.8, "44": 91.0}
    grid = {"1": 1, "3": 15, "6": 5, "16": 2, "44": 3}
    for drv, p in pace.items():
        t = grid[drv] * 0.5
        for lap in range(1, n + 1):
            t += p
            rows.append({"driver_number": drv, "lap_number": lap, "lap_time_ms": int(p * 1000), "lap_start_s": t - p, "lap_end_s": t})
    laps = pd.DataFrame(rows)
    order = sorted(pace, key=lambda d: laps[(laps.driver_number == d) & (laps.lap_number == n)].lap_end_s.iloc[0])
    results = pd.DataFrame({"driver_number": order, "driver_code": order, "position": range(1, 6),
                            "grid": [grid[d] for d in order], "status": "Finished", "q3_ms": None})
    drivers = pd.DataFrame({"driver_number": list(pace), "abbreviation": ["NOR", "VER", "HAD", "LEC", "HAM"],
                            "team_color": ["F47600", "4781D7", "4781D7", "ED1131", "ED1131"]})
    return results, laps, drivers


def test_quali_story_matches_official_gap_and_finds_the_corner():
    results, laps, drivers, traces = quali_fixture()
    st = story.quali_story(results, laps, drivers, CORNERS, traces, TRACK_M)
    assert st.a.code == "NOR" and st.b.code == "RUS"
    assert st.checks["line_error_ms"] < 5
    assert st.best_a.corner == "8" and st.best_a.diff == pytest.approx(12, abs=2)
    assert st.best_b is None
    assert sum(st.sector_gaps) == pytest.approx(st.official_gap_s, abs=0.003)
    assert abs(st.sector_gaps[0]) < 0.003 and min(st.sector_gaps[1:]) > 0   # T8 straddles the S2 split; S1 is level


def test_quali_story_refuses_a_gap_that_disagrees_with_the_official_one():
    results, laps, drivers, traces = quali_fixture()
    results.loc[1, "q3_ms"] += 0      # lap still matches
    traces["63"] = traces["63"].assign(t=traces["63"]["t"] * 1.002)  # stretch RUS's clock: gap no longer matches
    with pytest.raises(story.StoryError):
        story.quali_story(results, laps, drivers, CORNERS, traces, TRACK_M)


def test_quali_story_refuses_when_a_split_disagrees():
    results, laps, drivers, traces = quali_fixture()
    laps.loc[laps.driver_number == "63", "sector1_ms"] += 400
    laps.loc[laps.driver_number == "63", "sector2_ms"] -= 400   # same lap time, but the splits no longer fit the trace
    with pytest.raises(story.StoryError, match="split"):
        story.quali_story(results, laps, drivers, CORNERS, traces, TRACK_M)


def test_apex_speed_ignores_flat_out_kinks_and_neighbouring_corners():
    results, laps, drivers, traces = quali_fixture()
    corners = pd.concat([CORNERS, pd.DataFrame({"corner": ["9"], "apex_m": [2560.0]}),
                         pd.DataFrame({"corner": ["K"], "apex_m": [1000.0]})])   # 9: 60 m after T8; K: on a straight
    st = story.quali_story(results, laps, drivers, corners, traces, TRACK_M)
    names = [c.corner for c in story.corner_speeds(st.a, st.b, corners)]
    assert "K" not in names and "9" not in names and st.best_a.corner == "8"


def test_race_story_and_biggest_climb():
    results, laps, drivers = race_fixture()
    st = story.race_story(results, laps, drivers)
    assert st.winner["code"] == "NOR"
    assert st.mover["code"] == "VER" and st.mover["grid"] == 15 and st.mover["position"] == 2
    assert st.positions["VER"][0] == 15 and st.positions["VER"][-1] == 2
    assert st.colors["HAD"] != st.colors["VER"]   # teammates get distinct colours
    assert st.gaps["VER"] > 0 and set(st.positions) >= {"NOR", "VER", "HAD", "LEC", "HAM"}


def test_race_story_refuses_a_wrong_order_at_the_flag():
    results, laps, drivers = race_fixture()
    results = results.assign(driver_number=results["driver_number"].iloc[[1, 0, 2, 3, 4]].to_numpy())
    with pytest.raises(story.StoryError):
        story.race_story(results, laps, drivers)


def test_captions_have_no_hyphens_and_fit():
    results, laps, drivers, traces = quali_fixture()
    st = story.quali_story(results, laps, drivers, CORNERS, traces, TRACK_M)
    meta = {"event": "Brazilian Grand Prix", "code": "Q", "round": 20}
    for kind in ("reel", "carousel"):
        c = captions.quali(st, meta, kind)
        assert "-" not in c and len(c) <= 2200 and "#BrazilianGP" in c
    rs = story.race_story(*race_fixture())
    assert "-" not in captions.race(rs, {"event": "Las Vegas Grand Prix", "code": "R", "round": 21}, "reel")


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="needs ffmpeg")
def test_reel_meets_instagram_spec(tmp_path):
    results, laps, drivers, traces = quali_fixture()
    st = story.quali_story(results, laps, drivers, CORNERS, traces, TRACK_M)
    meta = {"event": "Test Grand Prix", "code": "Q", "round": 1}
    video, cover = render.quali_reel(st, meta, 0.0, tmp_path, lap_s=2.0)
    p = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)],
                                  capture_output=True, text=True, check=True).stdout)
    v = [s for s in p["streams"] if s["codec_type"] == "video"]
    assert len(v) == 1 and not [s for s in p["streams"] if s["codec_type"] == "audio"]
    v = v[0]
    assert v["codec_name"] == "h264" and v["pix_fmt"] == "yuv420p"
    assert (v["width"], v["height"]) == (1080, 1920)
    assert v["r_frame_rate"] == "30/1"
    assert 3 <= float(p["format"]["duration"]) <= 900
    assert video.stat().st_size < 300e6
    head = video.read_bytes()[:64]
    assert b"moov" in video.read_bytes()[:4096] or head.find(b"moov") >= 0   # faststart: moov before mdat
    assert video.read_bytes().find(b"moov") < video.read_bytes().find(b"mdat")
    assert cover.suffix == ".jpg" and cover.stat().st_size < 8e6


def test_carousels_render(tmp_path):
    results, laps, drivers, traces = quali_fixture()
    st = story.quali_story(results, laps, drivers, CORNERS, traces, TRACK_M)
    files = render.quali_carousel(st, {"event": "Test Grand Prix", "code": "Q", "round": 1}, 0.0, tmp_path / "q")
    assert 3 <= len(files) <= 10
    from PIL import Image
    for f in files:
        with Image.open(f) as im:
            assert im.size == (1080, 1350) and im.format == "JPEG"
    rs = story.race_story(*race_fixture())
    assert len(render.race_carousel(rs, {"event": "Test Grand Prix", "code": "R", "round": 1}, tmp_path / "r")) >= 3


class FakeHTTP:
    """Records calls; container status goes IN_PROGRESS then FINISHED."""
    def __init__(self):
        self.calls, self.polls, self.n = [], {}, 0

    def request(self, method, url, params=None, data=None, timeout=None):
        body = params or data
        self.calls.append((method, url.split("/v26.0/")[-1], {k: v for k, v in body.items() if k != "access_token"}))
        path = url.split("/v26.0/")[-1]
        if path.endswith("/media"):
            self.n += 1
            return Resp({"id": f"c{self.n}"})
        if path.endswith("/media_publish"):
            return Resp({"id": "m1"})
        if "fields" in body and "status_code" in body["fields"]:
            self.polls[path] = self.polls.get(path, 0) + 1
            return Resp({"status_code": "FINISHED" if self.polls[path] > 1 else "IN_PROGRESS"})
        return Resp({})


class Resp:
    def __init__(self, body, status=200):
        self.body, self.status_code, self.text = body, status, json.dumps(body)

    def json(self):
        return self.body


def test_publisher_carousel_and_reel_flow(monkeypatch):
    monkeypatch.setattr("pipeline.social.publish.POLL_S", 0)
    http = FakeHTTP()
    ig = Instagram("TOKEN", "123", session=http)
    assert ig.post_carousel(["https://x/1.jpg", "https://x/2.jpg"], "cap") == ("c3", "m1")
    kinds = [c[2].get("media_type") or ("item" if c[2].get("is_carousel_item") else None) for c in http.calls if c[1].endswith("/media")]
    assert kinds == ["item", "item", "CAROUSEL"]
    assert ig.post_reel("https://x/r.mp4", "https://x/c.jpg", "cap")[1] == "m1"
    reel = [c for c in http.calls if c[2].get("media_type") == "REELS"][0][2]
    assert reel["share_to_feed"] == "true" and reel["cover_url"] == "https://x/c.jpg"
    assert all("TOKEN" not in json.dumps(c) for c in http.calls)


class FakeTable:
    def __init__(self, db, name):
        self.db, self.name, self.f = db, name, {}

    def select(self, *_):
        return self

    def eq(self, k, v):
        self.f[k] = v
        return self

    def upsert(self, row, on_conflict=None):
        keys = on_conflict.split(",")
        rows = self.db.setdefault(self.name, [])
        old = next((r for r in rows if all(r.get(k) == row.get(k) for k in keys)), None)
        if old:
            old.update(row)
        else:
            rows.append(dict(row))
        self.data = [old or rows[-1]]
        return self

    def execute(self):
        if not hasattr(self, "data"):
            self.data = [r for r in self.db.get(self.name, []) if all(r.get(k) == v for k, v in self.f.items())]
        return self


class FakeBucket:
    def __init__(self, files):
        self.files = files

    def upload(self, path, data, opts):
        self.files[path] = len(data)

    def remove(self, paths):
        for p in paths:
            self.files.pop(p, None)


class FakeSB:
    def __init__(self):
        self.db, self.files, self.removed_after_publish = {}, {}, None
        self.storage = self

    def table(self, name):
        return FakeTable(self.db, name)

    def from_(self, bucket):
        return FakeBucket(self.files)


class FakeIG:
    def __init__(self, sb, fail=False):
        self.sb, self.fail = sb, fail

    def post_reel(self, v, c, cap):
        assert any(p.endswith("reel.mp4") for p in self.sb.files)   # video is up while Instagram fetches it
        if self.fail:
            raise RuntimeError("boom")
        return "c1", "m1"

    def post_carousel(self, urls, cap):
        return "c2", "m2"

    def permalink(self, m):
        return f"https://instagram.com/p/{m}"


def test_live_post_records_row_and_deletes_the_video(tmp_path, monkeypatch):
    from pipeline.social import __main__ as m
    results, laps, drivers, traces = quali_fixture()
    st = story.quali_story(results, laps, drivers, CORNERS, traces, TRACK_M)
    meta = {"event": "Test Grand Prix", "code": "Q", "round": 1, "season": 2026}
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(render, "quali_reel", lambda st, meta, rot, out: (_touch(out / "reel.mp4"), _touch(out / "cover.jpg")))
    sb, cache, report = FakeSB(), {"2026_01_Q": (meta, st, 0.0)}, []
    assert m.handle(sb, FakeIG(sb), "2026_01_Q", "reel", "session", tmp_path, cache, report)
    row = sb.db["ig_posts"][0]
    assert row["status"] == "published" and row["permalink"].endswith("m1") and row["attempts"] == 1
    assert not any(p.endswith(".mp4") for p in sb.files) and any(p.endswith("cover.jpg") for p in sb.files)
    assert not m.handle(sb, FakeIG(sb), "2026_01_Q", "reel", "session", tmp_path, cache, report)   # never twice

    sb2 = FakeSB()
    with pytest.raises(RuntimeError):
        m.handle(sb2, FakeIG(sb2, fail=True), "2026_01_Q", "reel", "session", tmp_path, cache, [])
    assert sb2.db["ig_posts"][0]["status"] == "failed" and not any(p.endswith(".mp4") for p in sb2.files)


def _touch(p):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")
    return p


class FakeUpHTTP:
    """Upload-Post: records multipart posts; status goes pending, in_progress, completed."""
    def __init__(self, fail=False):
        self.posts, self.polls, self.fail = [], 0, fail

    def post(self, url, headers=None, data=None, files=None, timeout=None):
        self.posts.append((url.rsplit("/", 1)[-1], dict(data), [f[0] for f in files], headers))
        return Resp({"success": True, "request_id": dict(data)["request_id"]})

    def get(self, url, headers=None, params=None, timeout=None):
        self.polls += 1
        if self.polls == 1:
            return Resp({"status": "pending", "results": []})
        if self.fail:
            return Resp({"status": "completed", "results": [{"platform": "instagram", "success": False, "error": "bad media"}]})
        if self.polls == 2:
            return Resp({"status": "in_progress", "results": [{"platform": "instagram", "success": True, "message": "Queued"}]})
        return Resp({"status": "completed", "results": [{"platform": "instagram", "success": True, "url": "https://www.instagram.com/reel/abc/"}]})


def test_uploadpost_reel_sends_the_file_and_records_the_link(tmp_path, monkeypatch):
    from pipeline.social import __main__ as m
    monkeypatch.setattr(m, "REQUIRE_APPROVAL", False)          # the approval gate has its own test
    from pipeline.social.publish import UploadPost
    monkeypatch.setattr("pipeline.social.publish.POLL_S", 0)
    results, laps, drivers, traces = quali_fixture()
    st = story.quali_story(results, laps, drivers, CORNERS, traces, TRACK_M)
    meta = {"event": "Test Grand Prix", "code": "Q", "round": 1, "season": 2026}
    monkeypatch.setattr(render, "quali_reel", lambda st, meta, rot, out: (_touch(out / "reel.mp4"), _touch(out / "cover.jpg")))
    sb, http = FakeSB(), FakeUpHTTP()
    up = UploadPost("KEY", "f1telemetryhub", session=http)
    assert m.handle(sb, up, "2026_01_Q", "reel", "session", tmp_path, {"2026_01_Q": (meta, st, 0.0)}, [])
    path, data, files, headers = http.posts[0]
    assert path == "upload" and files == ["video", "cover_image"]
    assert data["platform[]"] == "instagram" and data["media_type"] == "REELS" and data["async_upload"] == "true"
    assert data["user"] == "f1telemetryhub" and headers["Idempotency-Key"] == data["request_id"]
    row = sb.db["ig_posts"][0]
    assert row["status"] == "published" and row["permalink"] == "https://www.instagram.com/reel/abc/"
    assert sb.files == {}   # nothing stored in the bucket
    assert not m.handle(sb, up, "2026_01_Q", "reel", "session", tmp_path, {"2026_01_Q": (meta, st, 0.0)}, [])
    assert len(http.posts) == 1   # never sent twice


def test_uploadpost_timeout_resumes_instead_of_resending(tmp_path, monkeypatch):
    from pipeline.social import __main__ as m
    from pipeline.social.publish import UploadPost
    monkeypatch.setattr("pipeline.social.publish.POLL_S", 0)
    monkeypatch.setattr("pipeline.social.publish.POLL_MAX_S", -1)   # first check times out
    results, laps, drivers, traces = quali_fixture()
    st = story.quali_story(results, laps, drivers, CORNERS, traces, TRACK_M)
    meta = {"event": "Test Grand Prix", "code": "Q", "round": 1, "season": 2026}
    monkeypatch.setattr(render, "quali_carousel", lambda st, meta, rot, out: [_touch(out / "s1.jpg"), _touch(out / "s2.jpg")])
    sb, http = FakeSB(), FakeUpHTTP()
    up = UploadPost("KEY", "f1telemetryhub", session=http)
    cache = {"2026_01_Q": (meta, st, 0.0)}
    assert not m.handle(sb, up, "2026_01_Q", "carousel", "session", tmp_path, cache, [])
    assert sb.db["ig_posts"][0]["status"] == "queued" and http.posts[0][2] == ["photos[]", "photos[]"]
    monkeypatch.setattr("pipeline.social.publish.POLL_MAX_S", 60)
    assert m.handle(sb, up, "2026_01_Q", "carousel", "session", tmp_path, cache, [])
    assert len(http.posts) == 1 and sb.db["ig_posts"][0]["status"] == "published"


def test_uploadpost_rejection_marks_failed(tmp_path, monkeypatch):
    from pipeline.social import __main__ as m
    monkeypatch.setattr(m, "REQUIRE_APPROVAL", False)          # the approval gate has its own test
    from pipeline.social.publish import UploadPost
    monkeypatch.setattr("pipeline.social.publish.POLL_S", 0)
    results, laps, drivers, traces = quali_fixture()
    st = story.quali_story(results, laps, drivers, CORNERS, traces, TRACK_M)
    meta = {"event": "Test Grand Prix", "code": "Q", "round": 1, "season": 2026}
    monkeypatch.setattr(render, "quali_reel", lambda st, meta, rot, out: (_touch(out / "reel.mp4"), _touch(out / "cover.jpg")))
    sb = FakeSB()
    up = UploadPost("KEY", "f1telemetryhub", session=FakeUpHTTP(fail=True))
    with pytest.raises(Exception, match="bad media"):
        m.handle(sb, up, "2026_01_Q", "reel", "session", tmp_path, {"2026_01_Q": (meta, st, 0.0)}, [])
    assert sb.db["ig_posts"][0]["status"] == "failed"


def preview_fixture():
    from pipeline.social.preview import Preview, lap_stats
    tr, lap = lap_rows(1)
    tr = tr[(tr.lap_dist_m >= 0) & (tr.lap_dist_m <= TRACK_M)]
    p = Preview("LAS VEGAS", "Las Vegas Grand Prix", 2026, 21, 2025, "NOR", lap, tr.t.to_numpy() - tr.t.iloc[0],
                tr.lap_dist_m.to_numpy(), tr.speed.to_numpy(float), tr.throttle.to_numpy(float),
                tr.brake.to_numpy(float) * 100, tr.gear.to_numpy(float), tr.x.to_numpy(float), tr.y.to_numpy(float),
                {"Q": "Fri 8 PM", "R": "Sat 8 PM"})
    p.stats = lap_stats(p)
    return p


def test_preview_numbers_and_caption():
    from pipeline.social import preview
    p = preview_fixture()
    assert p.stats["top_speed"] == 300 and p.stats["braking_zones"] == 4
    assert 0 < p.stats["flat_pct"] < 100 and p.stats["longest_flat_m"] > 0
    t = np.arange(0, 3, 0.25)
    b = np.array([0, 100, 100, 0, 100, 0, 0, 0, 0, 100, 0, 0])   # 0.25..1.0 one zone (gap 0.5 merged), 2.25 blip dropped
    assert preview.braking_zones(t, b) == 1
    c = preview.caption(p, "reel")
    assert "300 km/h" in c and "#LasVegasGP" in c and "-" not in c and "Quali Fri 8 PM" in c and "DRS" not in c and "C3 hard" in c


def test_preview_renders(tmp_path):
    from pipeline.social import preview
    p = preview_fixture()
    slides = preview.carousel(p, tmp_path)
    assert len(slides) == 2 + len(preview.facts(p)) <= 10            # cover, facts, closing; Instagram max 10
    assert len(preview.stories(p, tmp_path / "s")) == len(slides)
    slow = round((p.lap_s + 14.6) * 1000)
    p.last_year = {"pole": "NOR", "pole_ms": slow, "winner": "VER"}
    assert not any("pole" in f["kicker"] or "rain" in f["kicker"] for f in preview.facts(p))   # conditions unknown: no card
    p.last_year |= {"quali_wet": True, "pole_compound": "INTERMEDIATE"}
    rain = [f for f in preview.facts(p) if "rain" in f["kicker"]]
    assert rain and rain[0]["number"] == "14.6" and "intermediates" in rain[0]["line"]
    p.last_year = {"pole": "RUS", "pole_ms": round((p.lap_s - 2.6) * 1000), "quali_wet": False}
    dry = [f for f in preview.facts(p) if "pole vs race" in f["kicker"]]
    assert dry and dry[0]["unit"] == "s faster" and dry[0]["number"] == "2.6"
    p.last_year = {"pole": "NOR", "pole_ms": slow, "quali_wet": False}            # dry yet slower: odd, so no card
    assert not any("pole" in f["kicker"] for f in preview.facts(p))
    p.last_year = {"pole": "NOR", "pole_ms": slow, "quali_wet": True, "pole_compound": "INTERMEDIATE"}
    from PIL import Image
    with Image.open(preview.stories(p, tmp_path / "s2")[1]) as im:
        assert im.size == (1080, 1920)
    if shutil.which("ffmpeg"):
        v, c = preview.reel(p, tmp_path, lap_s=1.0)
        assert v.stat().st_size > 0 and c.exists()


def test_uploadpost_story_is_one_image_as_stories(tmp_path):
    from pipeline.social.publish import UploadPost
    http = FakeUpHTTP()
    img = _touch(tmp_path / "s.jpg")
    UploadPost("KEY", "f1telemetryhub", session=http).send_story(str(img), "rid-1")
    path, data, files, _ = http.posts[0]
    assert path == "upload_photos" and data["media_type"] == "STORIES" and files == ["photos[]"]


def test_logo_and_site_on_every_post():
    from pipeline.social import style as S
    img = S.logo_image()
    assert img.shape[2] == 4 and abs(img.shape[1] / img.shape[0] - S.LOGO_ASPECT) < 0.01
    assert S.SITE == "f1telemetryhub.com"
    from pipeline.social import captions
    assert "f1telemetryhub.com" in captions.FOOTER


def test_gp_facts_sourced_and_history_caption():
    from pipeline.social import gp_facts, history
    for t in gp_facts.TYRES.values():
        assert {"hard", "medium", "soft", "source", "refs"} <= t.keys() and t["refs"]
    for h in gp_facts.HISTORY.values():
        assert h["refs"] and all(ch["source"] and ch["number"] for ch in h["chapters"])
    p = preview_fixture()
    p.country, p.gp = "United States", "Las Vegas GP"
    assert history.available(p)
    c = history.caption(p)
    assert "Sources:" in c and "f1telemetryhub.com" in c and "-" not in c and "DRS" not in c


def test_new_race_week_posts_render(tmp_path):
    from pipeline.social import brand, lapdata, preview
    p = preview_fixture()
    p.country, p.gp = "United States", "Las Vegas GP"
    zs = lapdata.zones(p)
    assert len(zs) == p.stats["braking_zones"] and all(z["entry"] >= z["min"] for z in zs)
    assert len(lapdata.braking_carousel(p, tmp_path / "b")) == len(zs) + 2
    assert lapdata.lap_in_data(p, tmp_path).exists() and lapdata.gear_map(p, tmp_path).exists()
    assert abs(sum(lapdata.gear_share(p).values()) - 100) < 0.5
    assert brand.race_day(p, tmp_path).exists() and len(brand.start_here(tmp_path / "s")) == 4
    assert len(brand.highlight_covers(tmp_path / "h")) == len(brand.HIGHLIGHTS)
    for c in (lapdata.braking_caption(p), lapdata.lap_caption(p), lapdata.gear_caption(p), brand.race_day_caption(p),
              brand.start_here_caption()):
        assert "-" not in c and "f1telemetryhub.com" in c and "DRS" not in c


def test_hourly_pool_and_window(tmp_path):
    try:                                         # needs OpenF1, which locks anonymous access during live sessions
        _hourly_pool_and_window(tmp_path)
    except RuntimeError as e:
        if "OpenF1" not in str(e):
            raise
        pytest.skip(f"OpenF1 unreachable: {e}")


def _hourly_pool_and_window(tmp_path):
    from pipeline.social import hourly
    from argparse import Namespace
    p = preview_fixture()
    p.country, p.gp = "United States", "Las Vegas GP"
    items = hourly.pool(p)
    assert len(items) == len(set(items)) and items[0][0] != items[1][0]          # no repeats, varied
    assert not any(g == "start" for g, _ in items) and ("preview", 0) not in items  # data cards only
    assert hourly.pool(None) == [("start", i) for i in range(4)]                  # new circuit: brand stories
    img = hourly.render_story(p, ("gears", 0), tmp_path)
    from PIL import Image
    with Image.open(img) as im:
        assert im.size == (1080, 1920)
    a = Namespace(now="2026-11-18T03:05:00-08:00", dry_run=True, season=2026, round=21, out=str(tmp_path))
    assert hourly.cmd_hourly(a) == 0                                              # 3 AM PT: outside the window
    assert all(h in hourly.WINDOW for d in hourly.SLOTS.values() for h in d)


def test_cadence_every_race_and_next_season():
    import pandas as pd
    from datetime import datetime
    from pipeline.social import hourly
    TZ = hourly.TZ
    ts = lambda s: pd.Timestamp(s, tz="UTC")
    c26 = pd.DataFrame([{"season": 2026, "round": 21, "q": ts("2026-11-21T04:00"), "r": ts("2026-11-22T04:00")},
                        {"season": 2026, "round": 22, "q": ts("2026-11-28T18:00"), "r": ts("2026-11-29T16:00")},
                        {"season": 2026, "round": 24, "q": ts("2026-12-05T14:00"), "r": ts("2026-12-06T13:00")}])
    c27 = pd.DataFrame([{"season": 2027, "round": 1, "q": ts("2027-03-06T05:00"), "r": ts("2027-03-07T04:00")}])
    at = lambda s: datetime.fromisoformat(s).astimezone(TZ)
    w = hourly.where_are_we(None, at("2026-11-17T14:04:00-08:00"), [c26, c27])         # Vegas race week, Tuesday
    assert (w["round"], w["race_week"]) == (21, True) and hourly.due(w, at("2026-11-17T14:04:00-08:00"))
    w = hourly.where_are_we(None, at("2026-11-22T10:04:00-08:00"), [c26, c27])         # Sunday after Vegas
    assert w["round"] == 22 and w["last"] == (2026, 21)
    assert w["race_week"] is False                                                     # Qatar week starts Monday 23
    assert hourly.due(w, at("2026-11-22T09:04:00-08:00")) and not hourly.due(w, at("2026-11-22T10:04:00-08:00"))
    assert not hourly.rewinding(w)                                                     # one week gap: recap and teasers
    w = hourly.where_are_we(None, at("2026-12-20T09:04:00-08:00"), [c26, c27])         # off season: 2027 round 1 next
    assert (w["season"], w["round"], w["race_week"], w["last"]) == (2027, 1, False, (2026, 24))
    assert hourly.due(w, at("2026-12-20T09:04:00-08:00")) and not hourly.due(w, at("2026-12-20T15:04:00-08:00"))
    assert hourly.rewinding(w)                                                         # 2.5 months away: season rewind
    items = hourly.rewind_items(w)
    assert len(items) == 3 * 2 * 3 and items[0][2] == (2026, 21, "R", 0)                # 3 rounds raced, R and Q, 3 slides
    w = hourly.where_are_we(None, at("2026-12-20T09:04:00-08:00"), [c26])               # 2027 calendar not out yet
    assert w["round"] is None and hourly.rewinding(w) and hourly.due(w, at("2026-12-20T09:04:00-08:00"))
    w = hourly.where_are_we(None, at("2027-03-02T16:04:00-08:00"), [c26, c27])         # 2027 opener race week
    assert (w["season"], w["round"], w["race_week"]) == (2027, 1, True)
    assert hourly.where_are_we(None, at("2027-12-31T09:04:00-08:00"), [])  is None


def test_tyre_trio_label():
    from pipeline.social.gp_facts import streak_text, trio
    assert trio({"hard": "C3", "medium": "C4", "soft": "C5", "range": 5}) == "softest"
    assert trio({"hard": "C1", "medium": "C2", "soft": "C3", "range": 5}) == "hardest"
    assert trio({"hard": "C2", "medium": "C3", "soft": "C4", "range": 5}) == "middle"
    assert streak_text({"streak": 4}) == "for the 4th year running" and streak_text({"streak": 1}) == "Pirelli's pick this year"


def test_story_counter_ignores_feed_post_ids():
    import inspect
    from pipeline.social import hourly
    src = inspect.getsource(hourly)
    assert 'published_count(sb, f"{prefix}20")' in src and "published_count(sb, prefix)" not in src


# ---------------------------------------------------------------- growth plan (20 Nov 2026)

def test_hashtags_capped_at_five_and_send_line():
    results, laps, drivers, traces = quali_fixture()
    st = story.quali_story(results, laps, drivers, CORNERS, traces, TRACK_M)
    c = captions.quali(st, {"event": "Qatar Grand Prix", "code": "Q", "round": 21}, "reel")
    assert c.split("\n")[-1].count("#") <= captions.MAX_TAGS and "#QatarGP" in c
    assert "Send it to" not in c and "📤" not in c and c.count("💬") == 1 and "favourite driver" in c   # Michel, 20 Nov
    assert captions.tags("Qatar Grand Prix", "VER", "NOR", "LEC").count("#") == 5


def test_reel_slots_are_buildable_kinds_and_fill_every_race_week_day():
    import inspect
    from pipeline.social import hourly, reels_tel
    src = inspect.getsource(reels_tel.build)
    kinds = {k for d in reels_tel.REEL_SLOTS.values() for k in d.values()} | set(reels_tel.FALLBACK)
    kinds |= {s.split(":", 1)[1] for d in hourly.SLOTS.values() for s in d.values() if s.startswith("reeltel:")}
    for k in kinds:
        assert f'"{k}"' in src or (k.startswith("ghost_fp3_") and '"ghost_fp3_"' in src) or (k.startswith("delta_q_") and '"delta_q_"' in src) or (k.startswith("strengths_q_") and '"strengths_q_"' in src), k   # every scheduled kind has a renderer
    assert not kinds & set(reels_tel.DROPPED)                       # standings, teammates and guess: dropped (Michel, 30 Nov)
    assert not {-5, -4} & set(reels_tel.REEL_SLOTS)                 # Monday, Tuesday: the Reels of the race before
    for day in range(-3, 1):                                        # Wednesday to qualifying day: at least 2 Reels
        n = len(reels_tel.REEL_SLOTS.get(day, {})) + sum(
            1 for s in hourly.SLOTS.get(day, {}).values() if s.startswith("reeltel:") or s == "history")
        assert n >= 2, day
    for day, hours in reels_tel.REEL_SLOTS.items():                 # never at a slot hour that already has a Reel
        clash = {h for h, s in hourly.SLOTS.get(day, {}).items() if s.startswith("reeltel:")} & set(hours)
        assert not clash, (day, clash)
    assert all(h in hourly.WINDOW for d in reels_tel.REEL_SLOTS.values() for h in d)
    assert len(hourly.STORY_HOURS) == 4 and all("-" not in v for v in reels_tel.SEND.values())
    assert reels_tel.send_line("braker_z3").startswith("Send it to") and reels_tel.send_line("x").startswith("Send it to")


class _Q:
    """Minimal stand in for the Supabase query builder: only what build_reel reads."""
    def __init__(self, hits):
        self.hits = hits

    def __getattr__(self, name):
        return lambda *a, **k: self

    def execute(self):
        return type("R", (), {"data": self.hits})()


class _SB:
    def __init__(self, hits=()):
        self.hits = list(hits)

    def table(self, name):
        return _Q(self.hits)


def test_build_reel_falls_back_and_never_repeats(tmp_path, monkeypatch):
    from pipeline.social import hourly, reels_tel
    published = {"2026_22_PREVIEW_REEL_BRAKER_Z3"}
    tried = []

    def fake_build(p, kind, out):
        tried.append(kind)
        if kind in ("pedal_wet", "braker_z2"):
            return None                                             # data not in
        out.mkdir(parents=True, exist_ok=True)
        return out / "reel.mp4", f"cap {kind}"

    def post_row(sb, sid, kind, story):
        return {"status": "published"} if sid in published else None

    monkeypatch.setattr(reels_tel, "build", fake_build)
    got = hourly.build_reel(_SB(), object(), None, "2026_22_PREVIEW", "pedal_wet", tmp_path, post_row)
    # pedal_wet has no data, braker_z3 is already out, braker_z2 has no data, braker is next
    assert got[0] == "braker" and got[1] == "2026_22_PREVIEW_REEL_BRAKER" and tried == ["pedal_wet", "braker_z2", "braker"]
    tried.clear()
    published.add("2026_22_PREVIEW_REEL_PEDAL_WET")
    got = hourly.build_reel(_SB(), object(), None, "2026_22_PREVIEW", "pedal_wet", tmp_path, post_row)
    assert "pedal_wet" not in tried                                  # never posted twice in a GP
    from datetime import datetime
    w = (datetime(2026, 11, 27, 12, 25, tzinfo=hourly.TZ), datetime(2026, 11, 27, 13, tzinfo=hourly.TZ))
    assert hourly.build_reel(_SB([{"session_id": "x"}]), object(), None, "2026_22_PREVIEW", "ghost", tmp_path, post_row, w) == "done"


def test_follows_per_1k():
    from pipeline.social.metrics import follows_per_1k
    ts = [{"date": f"2026-11-{d}", "value": v} for d, v in zip(range(14, 21), (0, 80, 232, 665, 2738, 3164, 1384))]
    g = follows_per_1k(980, 969, ts)
    assert g == {"days": 7, "net_followers": 11, "reach": 8263, "per_1k": 1.33}
    assert follows_per_1k(None, 969, ts) is None and follows_per_1k(970, 969, []) is None


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="needs ffmpeg")
def test_end_card_appended_to_reel(tmp_path):
    from pipeline.social import reels_tel
    p = preview_fixture()
    video = tmp_path / "reel.mp4"
    r = render.Reel(video)
    c = reels_tel._card(p)
    r.add(c.fig, render.FPS)                                        # 1 s of data frame
    render.plt.close(c.fig)
    r.close()
    card = reels_tel.end_card(p, "braker_z2", tmp_path / "end_card.jpg")
    reels_tel.append_end(video, card)
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)],
                                   capture_output=True, text=True, check=True).stdout)
    v = [s for s in pr["streams"] if s["codec_type"] == "video"][0]
    assert (v["width"], v["height"], v["pix_fmt"], v["r_frame_rate"]) == (1080, 1920, "yuv420p", "30/1")
    assert abs(float(pr["format"]["duration"]) - (1 + reels_tel.END_S)) < 0.15
    assert not [s for s in pr["streams"] if s["codec_type"] == "audio"]


def test_unapproved_reel_is_held_with_a_preview_and_never_sent(tmp_path, monkeypatch):
    """Michel, 21 Nov: Reels publish only after he has seen them."""
    from pipeline.social import __main__ as m
    saved, sent = [], []
    monkeypatch.setattr(m, "approved", lambda sb, sid: False)
    monkeypatch.setattr(m, "post_row", lambda sb, sid, kind, story: None)
    monkeypatch.setattr(m, "upload", lambda sb, local, remote: f"https://example/{remote}")
    monkeypatch.setattr(m, "save_row", lambda sb, row: saved.append(row) or row)

    class IG:
        def send_reel(self, *a):
            sent.append(a)
    v = tmp_path / "v.mp4"
    v.write_bytes(b"x")
    report = []
    ok = m.send_files(None, IG(), "2026_21_PREVIEW_REEL_X", "reel", "session",
                      {"video": v, "cover": None, "caption": "c"}, 1, {}, report)
    assert ok is False and not sent and saved[-1]["status"] == "held" and "preview https://example/pending/" in saved[-1]["error"]


def test_held_reel_preview_refreshed_only_on_a_manual_rebuild(tmp_path, monkeypatch):
    """A held Reel rebuilt by hand (a fix after the first preview) gets a new preview link and caption;
    slot runs keep the held preview as it is (no new upload every run)."""
    from pipeline.social import __main__ as m
    saved, ups = [], []
    monkeypatch.setattr(m, "approved", lambda sb, sid: False)
    monkeypatch.setattr(m, "post_row", lambda sb, sid, kind, story: {"status": "held", "attempts": 1})
    monkeypatch.setattr(m, "upload", lambda sb, local, remote: ups.append(remote) or f"https://example/{remote}")
    monkeypatch.setattr(m, "save_row", lambda sb, row: saved.append(row) or row)
    v = tmp_path / "v.mp4"
    v.write_bytes(b"x")
    built = {"video": v, "cover": None, "caption": "new caption"}
    report = []
    assert m.send_files(None, None, "2026_23_PREVIEW_REEL_X", "reel", "session", built, 2, {"checks": {}}, report) is False
    assert not ups and not saved and report[-1]["status"] == "held for approval (already)"
    assert m.send_files(None, None, "2026_23_PREVIEW_REEL_X", "reel", "session", built, 2,
                        {"checks": {"manual": True}}, report) is False
    assert len(ups) == 1 and saved[-1]["status"] == "held" and saved[-1]["caption"] == "new caption"
    assert report[-1]["status"] == "held for approval (rebuilt)"


def test_posted_reel_row_keeps_the_caption_that_was_sent(tmp_path, monkeypatch):
    """Montreal duel, 15 Dec 2026: the row still showed the caption of the preview held before the series began."""
    from pipeline.social import __main__ as m
    saved, sent = [], []
    monkeypatch.setattr(m, "approved", lambda sb, sid: True)
    monkeypatch.setattr(m, "is_trial", lambda sb, sid: False)
    monkeypatch.setattr(m, "save_row", lambda sb, row: saved.append(row) or row)
    monkeypatch.setattr(m, "resume", lambda *a, **k: True)

    class IG:
        def send_reel(self, video, cover, caption, rid, trial=False):
            sent.append(caption)
    built = {"video": tmp_path / "v.mp4", "cover": None, "caption": "as sent"}
    assert m.send_files(None, IG(), "2026_05_PREVIEW_REEL_X", "reel", "session", built, 1, {}, []) is True
    assert sent == ["as sent"] and saved[0]["status"] == "queued" and saved[0]["caption"] == "as sent"


def test_caption_keeps_race_week_question():
    """A race week caption keeps "who are you backing" although #RaceWeek in the tags reads like a session (23 Nov)."""
    from pipeline.social.captions import clean
    s = clean("🏆 Every Qatar GP winner.\n\n💬 Who are you backing this weekend?\n\n#F1 #RaceWeek")
    assert "💬 Who are you backing this weekend?" in s and "favourite driver" not in s
    s = clean("🏁 Q3 in 30 seconds.\n\n💬 Where would you find the time?\n\n#F1")
    assert "💬 Who was your favourite driver today?" in s and "find the time" not in s


def test_history_reel_captions_ask_one_fan_question():
    """Ghost years and race replay Reels (race week history) end on the one plain race week question (24 Nov)."""
    import re
    from pathlib import Path
    src = (Path(__file__).parent.parent / "pipeline" / "social" / "reels_tel.py").read_text()
    for start in ('elif kind.startswith("ghost_years_")', 'elif kind.startswith("replay_") or kind.startswith("replaysprint_")'):
        block = src[src.index(start):]
        block = block[:block.index("\n    elif ", 10)]
        assert len(re.findall(r"💬 Who are you backing this weekend\?", block)) == 1, start


def test_ghost_years_tints_near_identical_team_colours():
    """McLaren 2024 (#FF8000) and 2025 (#F47600) read as one colour on the map: the older lap is tinted (25 Nov)."""
    from pipeline.social.reels_tel import _same_team, _tint
    assert _same_team("#FF8000", "#F47600")
    assert not _same_team("#FF8000", "#3671C6")
    assert not _same_team(_tint("#ff8000", 0.45), "#f47600")


def test_ghost_years_race_lap_hook_and_note():
    """The race lap version has its own truthful hook and names the lap record source (25 Nov)."""
    from pipeline.social.reels_tel import GHOST_HOOKS, GHOST_NOTES
    assert GHOST_HOOKS[("LUSAIL", "ghost_years_r")] == ["The race lap record.", "Which year set it?"]
    assert "1:22.384" in GHOST_NOTES[("LUSAIL", "ghost_years_r")]


def test_preview_load_skips_a_year_without_a_race(monkeypatch):
    """Lusail had no race in 2022: a 2023 history Reel takes the reference lap from the next race with data (25 Nov)."""
    import pandas as pd
    import pytest
    import pipeline.__main__ as pm
    import pipeline.openf1 as po
    from pipeline.social import preview

    class Picked(Exception):
        pass

    class FakeOC:
        def frame(self, what, *a, **kw):
            if what == "sessions":
                return pd.DataFrame([{"session_key": 9000 + kw["year"]}]) if kw["year"] == 2023 else pd.DataFrame()
            raise Picked(kw.get("session_key"))

    monkeypatch.setattr(po, "OpenF1", FakeOC)
    monkeypatch.setattr(pm, "schedule", lambda oc, season: [{"round": 18, "circuit_key": 150, "location": "Lusail"}])
    with pytest.raises(Picked) as e:
        preview.load(2023, 18)
    assert e.value.args[0] == 11023


def test_race_laps_ignores_a_stray_lap_past_the_flag():
    """OpenF1 lists a lap 58 at Lusail 2023 (57 lap race): the replay counts laps timed for three drivers (25 Nov)."""
    import pandas as pd
    from pipeline.social.reels_tel import race_laps
    rows = [{"driver_number": d, "lap_number": L, "lap_duration": 85.0} for d in (1, 11, 44) for L in range(1, 58)]
    rows.append({"driver_number": 1, "lap_number": 58, "lap_duration": None})
    rows.append({"driver_number": 11, "lap_number": 58, "lap_duration": 120.0})
    assert race_laps(pd.DataFrame(rows)) == 57


def test_fp_long_caption_note_names_its_session():
    from pipeline.social.reels_tel import FP_LONG_NOTE, FP_NAMES
    assert set(FP_LONG_NOTE) | {"fp2"} == set(FP_NAMES)
    assert "FP3" in FP_LONG_NOTE["fp3"] and "FP1" not in FP_LONG_NOTE["fp3"]


def test_practice_source_labels():
    from pipeline.social.reels_tel import SRC_LABEL
    assert SRC_LABEL["FastF1"].startswith("FastF1") and SRC_LABEL["OpenF1"].startswith("OpenF1")


def test_deleted_laps_from_race_control():
    from pipeline.social.reels_tel import deleted_laps
    rc = [{"date": "2026-11-28T14:50:00", "message": "CAR 5 (BOR) TIME 1:23.580 DELETED - TRACK LIMITS AT TURN 16 LAP 9 17:50:00"},
          {"date": "2026-11-28T14:52:00", "message": "CAR 1 (NOR) TIME 1:24.001 DELETED - TRACK LIMITS AT TURN 4 LAP 3 17:52:00"},
          {"date": "2026-11-28T14:58:00", "message": "CAR 1 (NOR) TIME 1:24.001 REINSTATED"},
          {"date": "2026-11-28T14:59:00", "message": "GREEN LIGHT - PIT EXIT OPEN"}]
    assert deleted_laps(rc) == {(5, 83580)}
    assert deleted_laps([]) == set()


def test_jolpica_backs_off_on_429(monkeypatch):
    from pipeline import jolpica

    class R:
        def __init__(self, code):
            self.status_code, self.headers = code, {}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(self.status_code)

        def json(self):
            return {"MRData": {"ok": 1}}

    seq = [R(429), R(429), R(200)]
    monkeypatch.setattr(jolpica.requests, "get", lambda *a, **k: seq.pop(0))
    slept = []
    monkeypatch.setattr(jolpica.time, "sleep", slept.append)
    assert jolpica._get("x") == {"ok": 1}
    assert sum(slept) >= 8


def test_lusail_2026_q_report_gaps_add_up():
    from pipeline.social.gp_facts import SESSION_NEWS
    rows = SESSION_NEWS["LUSAIL"][2026]["Q"][0]["standings"]
    assert rows[0] == ["RUS", "1:21.695"]
    base = 81.695
    official = {"ANT": 81.823, "NOR": 82.175, "PIA": 82.245}     # formula1.com and Autosport, 28 Nov 2026
    for code, gap in rows[1:]:
        if code in official:
            assert abs(base + float(gap.lstrip("+")) - official[code]) < 1e-6


def test_lusail_2026_q_extra_matches_si_gaps():
    from pipeline.social.gp_facts import Q_EXTRA
    x = Q_EXTRA[("LUSAIL", 2026)]
    sec = lambda t: int(t.split(":")[0]) * 60 + float(t.split(":")[1])
    assert abs(sec(x["LEC"]) - 81.695 - 1.260) < 1e-6 and abs(sec(x["HAM"]) - 81.695 - 1.413) < 1e-6


def test_board_gap_tag_has_no_minus_sign():
    from pipeline.social.reels_tel import gap_tag
    assert gap_tag(-0.06) == "\u21910.06" and gap_tag(0.16) == "+0.16"
    for g in (-0.004, -0.0, 0.0, 0.004, -1.5, 2.0):
        assert "-" not in gap_tag(g)


def test_midweek_history_reels_ask_who_you_back():
    """Braking and pedal Reels from last year's race and poles run Monday to Thursday: they ask who you back
    this weekend, not who was your favourite driver "today" (#RaceWeek in the tags read as a session, 30 Nov)."""
    import re
    from pathlib import Path
    from pipeline.social.captions import clean
    src = (Path(__file__).parent.parent / "pipeline" / "social" / "reels_tel.py").read_text()
    for start in ('if kind == "pedal_record":', 'elif kind in ("braker", "braker_fp2"):', 'elif kind in ("ghost", "pedal_pole"):',
                  'elif kind in ("braker_z2", "braker_z3"):'):
        block = src[src.index(start):]
        block = block[:block.index("\n    elif ", 10)]
        assert re.search(r"💬 Who are you backing this weekend\?", block), start
        assert "Tell us below" not in block, start
    s = clean("🛑 Who brakes latest? 2025 race.\n\n💬 Who are you backing this weekend?\n\n#F1 #RaceWeek")
    assert "backing this weekend" in s and "today" not in s


def test_pedal_record_never_claims_the_circuit_record():
    """pedal_record rides last year's fastest race lap, which is not always the circuit record
    (Yas Marina 2025: LEC 1:26.725 against MAG 1:25.637 in 2024, formula1.com). It says "fastest lap" (30 Nov)."""
    from pathlib import Path
    src = (Path(__file__).parent.parent / "pipeline" / "social" / "reels_tel.py").read_text()
    block = src[src.index('if kind == "pedal_record":'):]
    block = block[:block.index("\n    elif ", 10)]
    code = "\n".join(ln.split("#")[0] for ln in block.splitlines())
    assert "lap record" not in code and "fastest lap" in code
