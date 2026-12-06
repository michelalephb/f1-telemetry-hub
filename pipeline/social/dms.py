"""Private replies: one DM to each new commenter on our Reels, pointing to the site (Michel, 6 Dec 2026).

Instagram (Meta's Private Replies API, sent through Upload-Post) allows one private reply per comment, within
7 days of the comment. Followers who never commented cannot be messaged: Meta has no endpoint for it.

Rules:
- one DM per person, ever (a fan who comments on every Reel gets one message, not ten);
- never our own comments; only comments younger than WINDOW;
- at most --limit sends per run (Upload-Post's daily DM limit: Free 10, Basic 500); a 429 stops the run;
- live sends only when social_settings.dms_enabled is true and the run is not a dry run;
- the public repo's Actions logs never show a commenter: names go to ig_dms (service role only), logs carry counts.

Inbox: people who DM us get one reply with the link (DM_REPLY_TEXT), once per person ever, only while
Instagram's 24 hour window is open (INBOX_WINDOW), and never when we already answered them last.

Every run writes new commenters and new inbox writers to ig_dms as 'planned'. Michel approves rows (status 'approved'); only those
are ever sent, oldest first, while still inside the window. Dry run: nothing is sent.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone

from .. import store
from .publish import DailyLimit, UploadPost, now_iso

log = logging.getLogger(__name__)

WINDOW = timedelta(days=6, hours=20)     # Meta: 7 days; 4 h margin for a run that starts late
SITE = "https://f1telemetryhub.com"
# Exact text Michel approves before the first live send. Changing it needs his OK again.
DM_TEXT = ("Thanks for watching. Every session this season, lap by lap and corner by corner, "
           "is live at f1telemetryhub.com")
# Reply to someone who wrote to us first. Same rule: Michel approves the exact text.
DM_REPLY_TEXT = ("Thanks for the message. Every session this season, lap by lap and corner by corner, "
                 "is live at f1telemetryhub.com")
INBOX_WINDOW = timedelta(hours=22)       # Instagram: 24 h after their last message; 2 h margin
BUTTONS = [{"title": "Open the telemetry", "url": SITE}]   # Upload-Post: up to 3, title 20 characters max
DONE = ("sending", "sent", "skipped")    # a comment or person in one of these is never sent again
PAGES_MAX = 20
POSTS_DAYS = 14
POST_URL = re.compile(r"^https://(www\.)?instagram\.com/(p|reel|tv)/[A-Za-z0-9_-]+/?$")   # stories have no comments


def own_handle() -> str:
    return (os.environ.get("IG_HANDLE") or "f1telemetryhub").lower()


def parse_ts(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    if len(s) > 5 and s[-5] in "+-" and s[-3] != ":":      # Instagram style +0000
        s = s[:-2] + ":" + s[-2:]
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def blocked(rows: list[dict]) -> tuple[set, set]:
    """Comment ids and person ids that must not get a DM. A failed send blocks its comment (Meta may have
    used the one reply) but not the person, except a daily limit failure, which is retried."""
    comments, people = set(), set()
    for r in rows:
        st, err = r.get("status"), r.get("error") or ""
        if st in DONE:
            comments.add(r["comment_id"])
            people.add(r["commenter_id"])
        elif st == "failed" and not err.startswith("daily limit"):
            comments.add(r["comment_id"])
    return comments, people


def candidates(posts: list[dict], fetch, rows: list[dict], now: datetime, own: str) -> list[dict]:
    """New commenters to answer, oldest comment first, one per person. fetch(url, after) -> one page."""
    done_c, done_p = blocked(rows)
    seen, out = set(), []
    for post in posts:
        url, after = post["permalink"], None
        for _ in range(PAGES_MAX):
            try:
                page = fetch(url, after)
            except Exception as e:               # one post that cannot be read must not stop the others
                log.warning("comments of %s not read: %s", url, str(e)[:200])
                break
            stop = False
            for c in page.get("comments") or []:
                ts = parse_ts(c.get("timestamp"))
                if ts is None:
                    continue
                if now - ts > WINDOW:
                    stop = True                  # newest first: the rest are older
                    break
                u = c.get("user") or {}
                uid, name = str(u.get("id") or ""), (u.get("username") or "")
                if not uid or name.lower() == own or c.get("is_owner"):
                    continue
                if c["id"] in done_c or uid in done_p or uid in seen:
                    continue
                seen.add(uid)
                out.append({"comment_id": c["id"], "commenter_id": uid, "commenter_username": name,
                            "post_permalink": url, "commented_at": ts.isoformat()})
            pg = page.get("pagination") or {}
            if stop or not pg.get("has_next") or not pg.get("next_cursor"):
                break
            after = pg["next_cursor"]
    out.sort(key=lambda r: r["commented_at"])
    return out


def inbox_candidates(fetch, rows: list[dict], now: datetime, own: str) -> list[dict]:
    """People whose latest message to us is unanswered and still inside the 24 h window, one per person,
    never someone who already got a DM from us. fetch(cursor) -> one page of conversations."""
    done_c, done_p = blocked(rows)
    seen, out, cursor = set(), [], None
    for _ in range(PAGES_MAX):
        page = fetch(cursor)
        for conv in page.get("conversations") or []:
            msgs = [m for m in ((conv.get("messages") or {}).get("data") or []) if parse_ts(m.get("created_time"))]
            if not msgs:
                continue
            last = max(msgs, key=lambda m: parse_ts(m["created_time"]))
            frm = last.get("from") or {}
            name = frm.get("username") or ""
            if name.lower() == own:
                continue                             # we (or Michel) answered last
            ts = parse_ts(last["created_time"])
            uid, key = str(frm.get("id") or ""), f"dm_{last.get('id')}"
            if now - ts > INBOX_WINDOW or not uid or uid in done_p or uid in seen or key in done_c:
                continue
            seen.add(uid)
            out.append({"comment_id": key, "commenter_id": uid, "commenter_username": name,
                        "post_permalink": "dm", "commented_at": ts.isoformat(), "source": "dm",
                        "their_text": (last.get("message") or "")[:200]})
        pg = page.get("pagination") or {}
        if not pg.get("has_more") or not pg.get("next_cursor"):
            break
        cursor = pg["next_cursor"]
    out.sort(key=lambda r: r["commented_at"])
    return out


# ---------------------------------------------------------------- store

def recent_posts(sb, now: datetime) -> list[dict]:
    """Our Reels of the last POSTS_DAYS: an older Reel can still get a fresh comment, which is answerable."""
    res = (sb.table("ig_posts").select("session_id,permalink,published_at").eq("status", "published")
           .gte("published_at", (now - timedelta(days=POSTS_DAYS)).isoformat()).execute())
    return [r for r in res.data or [] if POST_URL.match(r.get("permalink") or "")]


def dm_rows(sb) -> list[dict]:
    res = sb.table("ig_dms").select("comment_id,commenter_id,status,error").execute()
    return res.data or []


def save(sb, row: dict) -> None:
    sb.table("ig_dms").upsert(row, on_conflict="comment_id").execute()


def enabled(sb) -> bool:
    res = sb.table("social_settings").select("dms_enabled").eq("id", 1).execute()
    return bool(res.data and res.data[0].get("dms_enabled"))


# ---------------------------------------------------------------- run

def approved(sb, now: datetime) -> list[dict]:
    """Rows Michel approved (status 'approved'), still inside the reply window, oldest comment first."""
    res = sb.table("ig_dms").select("*").eq("status", "approved").execute()
    out = []
    for r in res.data or []:
        ts = parse_ts(r.get("commented_at"))
        win = INBOX_WINDOW if r.get("source") == "dm" else WINDOW
        if ts and now - ts <= win:
            out.append(r)
    out.sort(key=lambda r: r["commented_at"])
    return out


def run(sb, up: UploadPost, live: bool, limit: int, now: datetime | None = None) -> dict:
    """Every run writes new commenters to ig_dms as 'planned' (for Michel). A live run then sends only to
    rows Michel moved to 'approved': nobody gets a DM he has not seen."""
    now = now or datetime.now(timezone.utc)
    posts = recent_posts(sb, now)
    rows = dm_rows(sb)
    known = {r["comment_id"] for r in rows}
    todo = candidates(posts, lambda url, after: up.comments(url, after), rows, now, own_handle())
    try:
        since = (now - timedelta(hours=24)).isoformat()
        todo += inbox_candidates(lambda cur: up.conversations(since, cur), rows, now, own_handle())
    except Exception as e:                       # the inbox failing must not stop the comment replies
        log.warning("inbox not read: %s", str(e)[:200])
    new = [r for r in todo if r["comment_id"] not in known]
    for r in new:
        save(sb, r | {"status": "planned", "message": DM_REPLY_TEXT if r.get("source") == "dm" else DM_TEXT})
    report = {"posts": len(posts), "candidates": len(new), "planned": len(new), "sent": 0, "failed": 0,
              "stopped": None}
    if not live:
        return report
    _, done_p = blocked(rows)
    keys = ("comment_id", "commenter_id", "commenter_username", "post_permalink", "commented_at", "source")
    for full in approved(sb, now):
        if report["sent"] + report["failed"] >= limit:
            break
        r = {k: full.get(k) for k in keys}
        if r["commenter_id"] in done_p:
            save(sb, r | {"status": "skipped", "error": "person already messaged"})
            continue
        dm = r.get("source") == "dm"
        text = DM_REPLY_TEXT if dm else DM_TEXT
        save(sb, r | {"status": "sending", "message": text, "error": None})
        try:
            res = (up.send_dm(r["commenter_id"], DM_REPLY_TEXT, BUTTONS) if dm
                   else up.private_reply(r["comment_id"], DM_TEXT, BUTTONS))
        except DailyLimit as e:
            save(sb, r | {"status": "approved", "error": f"daily limit: {e}"})   # stays approved: next run
            report["stopped"] = "daily limit"
            break
        except Exception as e:                   # Meta may have used the one reply: never retried
            save(sb, r | {"status": "failed", "error": str(e)[:500]})
            report["failed"] += 1
            continue
        done_p.add(r["commenter_id"])
        save(sb, r | {"status": "sent", "message_id": str(res.get("message_id") or ""), "sent_at": now_iso()})
        report["sent"] += 1
    return report


def cmd_dms(a) -> int:
    key = os.environ.get("UPLOADPOST_API_KEY")
    if not key:
        log.error("dms need the Upload-Post publisher (UPLOADPOST_API_KEY)")
        return 1
    sb = store.client()
    up = UploadPost(key, os.environ.get("UPLOADPOST_USER") or "f1telemetryhub")
    live = not a.dry_run and enabled(sb)
    if not a.dry_run and not live:
        log.info("dms disabled (social_settings.dms_enabled is not true): dry run")
    rep = run(sb, up, live, a.limit)
    # counts only: the repo is public, commenter names stay in ig_dms
    log.info("dms %s: %s posts checked, %s new commenters, %s planned, %s sent, %s failed%s",
             "LIVE" if live else "dry run", rep["posts"], rep["candidates"], rep["planned"], rep["sent"],
             rep["failed"], f", stopped: {rep['stopped']}" if rep["stopped"] else "")
    return 1 if rep["failed"] else 0
