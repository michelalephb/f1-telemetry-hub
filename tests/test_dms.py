"""Private replies to commenters (no network)."""
import json
from datetime import datetime, timedelta, timezone

from pipeline.social import dms
from pipeline.social.publish import DailyLimit, IGError, UploadPost

NOW = datetime(2026, 12, 6, 16, 0, tzinfo=timezone.utc)


def ts(hours_ago):
    return (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")


def c(cid, uid, name, hours_ago, **kw):
    return {"id": cid, "text": "secret text", "timestamp": ts(hours_ago), "user": {"id": uid, "username": name}, **kw}


PAGES = {
    "https://ig/reel/a/": [
        {"comments": [c("c1", "u1", "fan_one", 2), c("c2", "u2", "F1TelemetryHub", 3), c("c3", "u1", "fan_one", 5)],
         "pagination": {"has_next": True, "next_cursor": "p2"}},
        {"comments": [c("c4", "u3", "fan_three", 30), c("c5", "u4", "too_old", 7 * 24)],
         "pagination": {"has_next": True, "next_cursor": "p3"}},
        {"comments": [c("c6", "u5", "never_read", 8 * 24)], "pagination": {"has_next": False}},
    ],
    "https://ig/reel/b/": [
        {"comments": [c("c7", "u3", "fan_three", 1), c("c8", "u6", "fan_six", 4)], "pagination": {"has_next": False}},
    ],
}


def fetcher(calls=None):
    def f(url, after):
        if calls is not None:
            calls.append((url, after))
        i = {None: 0, "p2": 1, "p3": 2}[after]
        return PAGES[url][i]
    return f


POSTS = [{"permalink": "https://ig/reel/a/"}, {"permalink": "https://ig/reel/b/"}]


def _real_urls(monkeypatch):
    monkeypatch.setattr(dms, "POST_URL", __import__("re").compile(r"^https://ig/reel/"))


def test_one_dm_per_person_skips_own_and_old_comments():
    calls = []
    out = dms.candidates(POSTS, fetcher(calls), [], NOW, "f1telemetryhub")
    assert sorted(r["commenter_username"] for r in out) == ["fan_one", "fan_six", "fan_three"]
    assert [r["comment_id"] for r in out] == ["c4", "c8", "c1"]           # oldest comment first
    assert ("https://ig/reel/a/", "p3") not in calls                        # stops at the first comment out of window
    assert all("text" not in r for r in out)                                # comment text is never kept


def test_people_already_messaged_are_never_messaged_again():
    rows = [{"comment_id": "c1", "commenter_id": "u1", "status": "sent"},
            {"comment_id": "c8", "commenter_id": "u6", "status": "failed", "error": "HTTP 400"},
            {"comment_id": "c4", "commenter_id": "u3", "status": "failed", "error": "daily limit: 429"}]
    out = dms.candidates(POSTS, fetcher(), rows, NOW, "f1telemetryhub")
    ids = [r["comment_id"] for r in out]
    assert "c1" not in ids and "c3" not in ids        # u1 got one already
    assert "c8" not in ids                            # failed send: that comment is never retried
    assert "c4" in ids                                # daily limit failures are retried


class Res:
    def __init__(self, data):
        self.data = data


class Q:
    def __init__(self, db, name):
        self.db, self.name, self.filters = db, name, []

    def select(self, *_):
        return self

    def eq(self, k, v):
        self.filters.append((k, v))
        return self

    def gte(self, *_):
        return self

    def upsert(self, row, on_conflict=None):
        rows = self.db.setdefault(self.name, [])
        old = next((r for r in rows if r["comment_id"] == row["comment_id"]), None)
        old.update(row) if old else rows.append(dict(row))
        return self

    def execute(self):
        rows = self.db.get(self.name, [])
        if self.name == "ig_dms":
            rows = [r for r in rows if all(r.get(k) == v for k, v in self.filters)]
        return Res(rows)


class SB:
    def __init__(self):
        self.db = {"ig_posts": [dict(p, status="published") for p in POSTS], "ig_dms": []}

    def table(self, name):
        return Q(self.db, name)


class FakeUp:
    def __init__(self, limit_after=99, fail=()):
        self.sent, self.limit_after, self.fail = [], limit_after, fail

    def comments(self, url, after):
        return fetcher()(url, after)

    def private_reply(self, cid, msg, buttons):
        if len(self.sent) >= self.limit_after:
            raise DailyLimit("limit 10")
        if cid in self.fail:
            raise IGError("HTTP 400")
        self.sent.append((cid, msg, buttons))
        return {"success": True, "message_id": f"m_{cid}"}


def approve(sb, *ids):
    for r in sb.db["ig_dms"]:
        if r["comment_id"] in ids:
            r["status"] = "approved"


def test_only_approved_rows_are_ever_sent(monkeypatch):
    _real_urls(monkeypatch)
    sb, up = SB(), FakeUp()
    rep = dms.run(sb, up, live=False, limit=10, now=NOW)
    assert up.sent == [] and rep["planned"] == 3
    assert {r["status"] for r in sb.db["ig_dms"]} == {"planned"}
    rep = dms.run(sb, up, live=True, limit=10, now=NOW)     # live, nothing approved: nothing sent
    assert up.sent == [] and rep["planned"] == 0             # and planned rows are not planned twice
    approve(sb, "c4", "c1")
    rep = dms.run(sb, up, live=True, limit=10, now=NOW)
    assert [cid for cid, _, _ in up.sent] == ["c4", "c1"] and rep["sent"] == 2
    assert all(m == dms.DM_TEXT for _, m, _ in up.sent)
    st = {r["comment_id"]: r["status"] for r in sb.db["ig_dms"]}
    assert st == {"c4": "sent", "c1": "sent", "c8": "planned"}
    assert dms.run(sb, up, live=True, limit=10, now=NOW)["sent"] == 0    # never twice


def test_limit_daily_cap_failures_and_window(monkeypatch):
    _real_urls(monkeypatch)
    sb, up = SB(), FakeUp(limit_after=1, fail=("c4",))
    dms.run(sb, up, live=False, limit=10, now=NOW)
    approve(sb, "c4", "c8", "c1")
    rep = dms.run(sb, up, live=True, limit=2, now=NOW)
    st = {r["comment_id"]: r["status"] for r in sb.db["ig_dms"]}
    assert st == {"c4": "failed", "c8": "sent", "c1": "approved"} and rep["sent"] == 1 and rep["failed"] == 1
    rep = dms.run(sb, up, live=True, limit=10, now=NOW)
    c1 = next(r for r in sb.db["ig_dms"] if r["comment_id"] == "c1")
    assert rep["stopped"] == "daily limit" and c1["status"] == "approved" and c1["error"].startswith("daily limit")
    later = NOW + timedelta(days=8)                          # out of the window: never sent
    rep = dms.run(sb, FakeUp(), live=True, limit=10, now=later)
    assert rep["sent"] == 0


class Http:
    def __init__(self, status=200, body=None):
        self.status, self.body, self.calls = status, body or {"success": True, "message_id": "m1"}, []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append((url, headers, json))
        from tests.test_social import Resp
        return Resp(self.body, self.status)

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append((url, headers, params))
        from tests.test_social import Resp
        return Resp({"comments": [], "pagination": {}})


def test_uploadpost_reply_and_comments_requests():
    h = Http()
    up = UploadPost("KEY", "f1telemetryhub", session=h)
    up.private_reply("c1", "hi", [{"title": "Open", "url": "https://f1telemetryhub.com"}])
    url, hdr, body = h.calls[-1]
    assert url.endswith("/uploadposts/comments/reply") and hdr["Authorization"] == "Apikey KEY"
    assert body == {"platform": "instagram", "user": "f1telemetryhub", "comment_id": "c1", "message": "hi",
                    "buttons": [{"title": "Open", "url": "https://f1telemetryhub.com"}]}
    up.comments("https://ig/reel/a/", "p2")
    assert h.calls[-1][2]["after"] == "p2" and h.calls[-1][2]["post_url"] == "https://ig/reel/a/"
    try:
        UploadPost("KEY", "x", session=Http(429, {"daily_dm_limit": 10})).private_reply("c1", "hi")
        assert False
    except DailyLimit:
        pass


def test_dm_text_and_buttons_fit_the_rules():
    assert "-" not in dms.DM_TEXT and "–" not in dms.DM_TEXT and "—" not in dms.DM_TEXT
    assert all(len(b["title"]) <= 20 for b in dms.BUTTONS) and len(dms.BUTTONS) <= 3
    assert json.dumps(dms.DM_TEXT)


def test_stories_are_skipped_and_one_bad_post_does_not_stop_the_run():
    sb = SB()
    sb.db["ig_posts"].append({"permalink": "https://www.instagram.com/stories/f1telemetryhub/", "status": "published"})
    sb.db["ig_posts"] = [{"permalink": "https://www.instagram.com/reel/AAA/", "status": "published"},
                         {"permalink": "https://www.instagram.com/stories/f1telemetryhub/", "status": "published"}]
    assert [p["permalink"] for p in dms.recent_posts(sb, NOW)] == ["https://www.instagram.com/reel/AAA/"]

    def flaky(url, after):
        if url.endswith("/a/"):
            raise IGError("HTTP 400")
        return fetcher()(url, after)
    out = dms.candidates(POSTS, flaky, [], NOW, "f1telemetryhub")
    assert [r["comment_id"] for r in out] == ["c8", "c7"]          # post a unreadable, post b still answered


def conv(cid, msgs):
    return {"id": cid, "messages": {"data": [
        {"id": mid, "created_time": ts(h), "from": {"id": uid, "username": name}, "message": text}
        for mid, uid, name, h, text in msgs]}}


INBOX = {"conversations": [
    conv("k1", [("m1", "u7", "fan_seven", 3, "where can I see the full data?")]),
    conv("k2", [("m2", "u8", "fan_eight", 5, "hi"), ("m3", "me", "f1telemetryhub", 4, "hey!")]),   # we answered
    conv("k3", [("m4", "u9", "fan_nine", 30, "old message")]),                                      # window shut
    conv("k4", [("m5", "u1", "fan_one", 1, "thanks for the link")]),                                # already DMed
], "pagination": {"has_more": False}}


def test_inbox_replies_only_unanswered_open_windows_and_new_people():
    rows = [{"comment_id": "c1", "commenter_id": "u1", "status": "sent"}]
    out = dms.inbox_candidates(lambda cur: INBOX, rows, NOW, "f1telemetryhub")
    assert [(r["comment_id"], r["commenter_username"], r["source"]) for r in out] == [("dm_m1", "fan_seven", "dm")]
    assert out[0]["their_text"] == "where can I see the full data?"


class InboxUp(FakeUp):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.dms = []

    def conversations(self, since, cursor):
        return INBOX

    def send_dm(self, rid, msg, buttons):
        self.dms.append((rid, msg))
        return {"success": True, "message_id": "d1"}


def test_inbox_reply_needs_approval_and_uses_its_own_text(monkeypatch):
    _real_urls(monkeypatch)
    sb, up = SB(), InboxUp()
    dms.run(sb, up, live=True, limit=10, now=NOW)
    row = next(r for r in sb.db["ig_dms"] if r["comment_id"] == "dm_m1")
    assert row["status"] == "planned" and up.dms == []
    approve(sb, "dm_m1")
    dms.run(sb, up, live=True, limit=10, now=NOW)
    assert up.dms == [("u7", dms.DM_REPLY_TEXT)] and up.sent == []
    approve(sb, "c4")                                  # planned rows rebuilt from ig_dms keep their source
    later = NOW + timedelta(hours=23)                  # the inbox window (22 h) has shut, the comment one has not
    sb.db["ig_dms"].append({"comment_id": "dm_x", "commenter_id": "u99", "status": "approved", "source": "dm",
                            "commented_at": NOW.isoformat(), "post_permalink": "dm"})
    dms.run(sb, up, live=True, limit=10, now=later)
    assert [c for c, _, _ in up.sent] == ["c4"] and len(up.dms) == 1


def test_reply_text_has_no_dashes():
    for t in (dms.DM_TEXT, dms.DM_REPLY_TEXT):
        assert not any(ch in t for ch in "-–—")
