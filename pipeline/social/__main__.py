"""Command line entry point for the Instagram automation (see pipeline/social/__init__.py).

Live posting needs all of: the social_settings row with enabled = true, an access token
(social_settings.access_token, else the IG_ACCESS_TOKEN secret), and no --dry-run.
Otherwise everything is rendered into --out and nothing is written or posted.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import store
from . import captions, render, style
from .data import load_story, rows
import uuid

from .publish import Instagram, UploadPost, now_iso, refresh_token
from .story import StoryError

log = logging.getLogger("social")
CODES = ("R", "Q", "S", "SQ")
RECENT = timedelta(hours=72)        # only sessions this recent are posted (never the back catalogue)
OFF_SEASON = timedelta(days=10)     # no session this recently means rewind posts may run
MAX_ATTEMPTS = 3                    # publish failures before giving up on a post
MAX_WAITS = 12                      # hourly runs a session may wait for data or the official result
KINDS = ("reel", "carousel")        # Reel first; one publish per run spaces them an hour apart


# ---------------------------------------------------------------- settings and queue

def settings(sb) -> dict:
    try:
        d = sb.table("social_settings").select("*").eq("id", 1).execute().data
        return d[0] if d else {}
    except Exception as e:
        log.warning("social_settings unreadable (%s); treating as disabled", type(e).__name__)
        return {}


def token_of(cfg: dict) -> str | None:
    return cfg.get("access_token") or os.environ.get("IG_ACCESS_TOKEN") or None


def post_row(sb, sid: str, kind: str, story: str) -> dict | None:
    d = sb.table("ig_posts").select("*").eq("session_id", sid).eq("kind", kind).eq("story", story).execute().data
    return d[0] if d else None


def save_row(sb, row: dict) -> dict:
    return sb.table("ig_posts").upsert(row, on_conflict="session_id,kind,story").execute().data[0]


def recent_sessions(sb) -> list[str]:
    since = (datetime.now(timezone.utc) - RECENT).isoformat()
    d = (sb.table("sessions").select("session_id,session_code,start_utc").eq("status", "ingested")
         .gte("start_utc", since).order("start_utc").execute().data)
    return [r["session_id"] for r in d if r["session_code"] in CODES]


# ---------------------------------------------------------------- render

def build(meta: dict, st, rot: float, kind: str, out: Path, rewind: bool = False) -> dict:
    """Render one post. Returns {"files": [...], "video": path or None, "cover": path or None, "caption": str}."""
    out.mkdir(parents=True, exist_ok=True)
    if st.kind == "quali":
        cap = captions.quali(st, meta, kind, rewind)
        if kind == "reel":
            v, c = render.quali_reel(st, meta, rot, out)
            return {"files": [], "video": v, "cover": c, "caption": cap}
        return {"files": render.quali_carousel(st, meta, rot, out), "video": None, "cover": None, "caption": cap}
    cap = captions.race(st, meta, kind)
    if kind == "reel":
        v, c = render.race_reel(st, meta, out)
        return {"files": [], "video": v, "cover": c, "caption": cap}
    return {"files": render.race_carousel(st, meta, out), "video": None, "cover": None, "caption": cap}


def upload(sb, local: Path, remote: str) -> str:
    ctype = "video/mp4" if local.suffix == ".mp4" else "image/jpeg"
    sb.storage.from_(store.WEB_BUCKET).upload(remote, local.read_bytes(), {"content-type": ctype, "upsert": "true"})
    return f"{os.environ['SUPABASE_URL'].rstrip('/')}/storage/v1/object/public/{store.WEB_BUCKET}/{remote}"


def remove(sb, paths: list[str]) -> None:
    """Delete rendered videos from the web bucket (approved: every video goes once posted)."""
    if paths:
        try:
            sb.storage.from_(store.WEB_BUCKET).remove(paths)
            log.info("deleted from bucket: %s", paths)
        except Exception as e:
            log.error("could not delete %s: %s", paths, e)


# ---------------------------------------------------------------- one post

def handle(sb, ig: Instagram | None, sid: str, kind: str, story: str, out: Path, cache: dict, report: list) -> bool:
    """Render (and in live mode publish) one post. Returns True when something was published."""
    live = ig is not None
    row = post_row(sb, sid, kind, story) if live else None
    if row and (row["status"] in ("published", "skipped") or (row["status"] == "failed" and row["attempts"] >= MAX_ATTEMPTS)):
        return False
    if row and row["status"] == "queued" and (row.get("container_id") or "").startswith("up:"):
        return resume(sb, ig, row, report)   # an earlier run sent it: never send twice
    entry = {"session_id": sid, "kind": kind, "story": story}
    try:
        if sid not in cache:
            cache[sid] = load_story(sb, sid)
        meta, st, rot = cache[sid]
        entry["checks"] = st.checks
        built = build(meta, st, rot, kind, out / sid / f"{story}_{kind}", rewind=(story == "rewind"))
    except StoryError as e:
        log.warning("%s %s: not posted: %s", sid, kind, e)
        if live:
            # results or traces can land hours after the session: wait, then give up
            n = ((row or {}).get("attempts", 0) + 1) if (row or {}).get("status") in (None, "waiting") else 1
            status = "skipped" if n >= MAX_WAITS else "waiting"
            save_row(sb, {"session_id": sid, "kind": kind, "story": story, "status": status, "error": str(e)[:1000], "attempts": n})
            report.append(entry | {"status": status, "reason": str(e)})
        else:
            report.append(entry | {"status": "not postable", "reason": str(e)})
        return False

    entry |= {"caption": built["caption"], "files": [str(p) for p in built["files"]],
              "video": str(built["video"]) if built["video"] else None}
    if not live:
        report.append(entry | {"status": "rendered (dry run)"})
        return False

    base = f"ig/{meta['season']}/{meta['round']:02d}/{meta['code']}/{story}_{kind}"
    attempts = ((row or {}).get("attempts", 0) + 1) if (row or {}).get("status") == "failed" else 1
    save_row(sb, {"session_id": sid, "kind": kind, "story": story, "status": "queued", "caption": built["caption"],
                        "attempts": attempts, "error": None})
    if getattr(ig, "sends_files", False):
        return send_files(sb, ig, sid, kind, story, built, attempts, entry, report)
    video_paths = []
    try:
        if kind == "reel":
            video_paths = [f"{base}/reel.mp4"]
            v_url = upload(sb, built["video"], video_paths[0])
            c_url = upload(sb, built["cover"], f"{base}/cover.jpg")
            container, media = ig.post_reel(v_url, c_url, built["caption"])
            media_paths = video_paths + [f"{base}/cover.jpg"]
        else:
            media_paths = [f"{base}/{p.name}" for p in built["files"]]
            urls = [upload(sb, p, r) for p, r in zip(built["files"], media_paths)]
            container, media = ig.post_carousel(urls, built["caption"])
        link = ig.permalink(media)
        save_row(sb, {"session_id": sid, "kind": kind, "story": story, "status": "published", "container_id": container,
                      "media_id": media, "permalink": link, "published_at": now_iso(), "media_paths": media_paths,
                      "attempts": attempts, "error": None})
        report.append(entry | {"status": "published", "permalink": link})
        log.info("published %s %s: %s", sid, kind, link)
        return True
    except Exception as e:
        msg = f"{type(e).__name__}: {e}"[:1000]
        log.error("%s %s failed (attempt %d): %s", sid, kind, attempts, msg)
        save_row(sb, {"session_id": sid, "kind": kind, "story": story, "status": "failed", "error": msg, "attempts": attempts})
        report.append(entry | {"status": "failed", "reason": msg})
        raise
    finally:
        remove(sb, video_paths)   # posted or failed, the video is not kept (a retry renders it again)


REQUIRE_APPROVAL = True        # Michel, 21 Nov: "I need to see the Reels before publishing"
REELS_ONLY = True              # Michel, 22 Nov: "moving forward it will be reels only" (no stories, no carousels)
# Michel, 6 Dec 2026: breaking news and F1 updates as stories, with the website on every one; they post on their
# own once two outlets confirm the news (spec rows in ig_news, rendered by news.breaking_story)
NEWS_PREFIX = "NEWS_"


# Michel, 4 Dec 2026: "Do not post anything anymore about 24, 25. Focus on 2026 entirely from today onwards."
# Reels built from an earlier season never publish, even with an approval row (they stay held).
FIRST_SEASON = 2026
EARLIER_SEASON_MARKS = ("_REPLAYFF1_", "_GHOST_YEARS_")
EARLIER_SEASON_KINDS = ("_REEL_PEDAL_RECORD",)      # last year's fastest race lap


def earlier_season(sid: str) -> bool:
    """True for a Reel session id built from data before FIRST_SEASON (e.g. ..._Y2025, replays of 2021)."""
    s = sid.upper()
    m = re.search(r"_Y(\d{4})$", s)
    return bool((m and int(m.group(1)) < FIRST_SEASON) or any(k in s for k in EARLIER_SEASON_MARKS)
                or s.endswith(EARLIER_SEASON_KINDS))


def approved(sb, sid: str) -> bool:
    return bool(sb.table("ig_approvals").select("session_id").eq("session_id", sid).execute().data)


def is_trial(sb, sid: str) -> bool:
    """Michel, 24 Nov: test Reels as Instagram Trial Reels (shown to non followers first). An approval whose note
    starts with TRIAL publishes the Reel as a trial; Instagram shares it with followers only if it performs."""
    rows = sb.table("ig_approvals").select("note").eq("session_id", sid).execute().data or []
    return any((r.get("note") or "").strip().upper().startswith("TRIAL") for r in rows)


def send_files(sb, ig: UploadPost, sid: str, kind: str, story: str, built: dict, attempts: int, entry: dict, report: list) -> bool:
    """Upload-Post: send the local files. The request id is saved first, so a crash or timeout is
    picked up by resume() on the next run instead of being sent again.
    Reels publish only once Michel has approved them (ig_approvals); otherwise the Reel is held: its video goes
    to a preview link in the web bucket, saved with the caption on the ig_posts row (status held)."""
    rid = f"{sid}-{story}-{kind}-a{attempts}-{uuid.uuid4().hex[:8]}"
    key = {"session_id": sid, "kind": kind, "story": story}
    if kind == "reel" and earlier_season(sid):
        log.warning("BLOCKED %s: built from a season before %d (Michel, 4 Dec 2026: 2026 only)", sid, FIRST_SEASON)
        report.append(entry | {"status": f"blocked: data before {FIRST_SEASON}"})
        return False
    if (kind == "reel" or "_REEL_CAROUSEL_" in sid) and REQUIRE_APPROVAL and not approved(sb, sid):
        row = post_row(sb, sid, kind, story)
        rebuilt = bool(row and row["status"] == "held" and (entry.get("checks") or {}).get("manual"))
        if row and row["status"] == "held" and not rebuilt:   # slot runs keep the held preview as it is
            report.append(entry | {"status": "held for approval (already)"})
            return False
        if built.get("video"):
            url = upload(sb, Path(built["video"]), f"pending/{sid.lower()}_{uuid.uuid4().hex[:10]}.mp4")
        else:                                    # held carousel: every slide gets a preview link
            tag = uuid.uuid4().hex[:10]
            url = " ".join(upload(sb, Path(f_), f"pending/{sid.lower()}_{tag}_{Path(f_).name}") for f_ in built["files"])
        save_row(sb, key | {"status": "held", "caption": built["caption"], "attempts": attempts,
                            "error": f"awaiting Michel's approval; preview {url}"})
        log.info("HELD for approval%s: %s preview %s", " (rebuilt, new preview)" if rebuilt else "", sid, url)
        report.append(entry | {"status": "held for approval" + (" (rebuilt)" if rebuilt else ""), "preview": url})
        return False
    # the caption as sent: a Reel held before a caption change kept its old text here after posting (15 Dec 2026)
    save_row(sb, key | {"status": "queued", "container_id": f"up:{rid}", "attempts": attempts, "error": None,
                        "caption": built["caption"]})
    try:
        if kind == "reel":
            ig.send_reel(str(built["video"]), str(built["cover"]) if built["cover"] else None, built["caption"], rid,
                         trial=is_trial(sb, sid))
        elif kind == "story":
            ig.send_story(str(built["files"][0]), rid)
        else:
            ig.send_carousel([str(p) for p in built["files"]], built["caption"], rid)
    except Exception as e:
        msg = f"{type(e).__name__}: {e}"[:1000]
        log.error("%s %s not sent (attempt %d): %s", sid, kind, attempts, msg)
        save_row(sb, key | {"status": "failed", "error": msg, "attempts": attempts})
        report.append(entry | {"status": "failed", "reason": msg})
        raise
    return resume(sb, ig, key | {"container_id": f"up:{rid}", "attempts": attempts}, report, entry)


def resume(sb, ig: UploadPost, row: dict, report: list, entry: dict | None = None) -> bool:
    """Check a sent Upload-Post request: published, failed, or still processing (left queued)."""
    rid = row["container_id"][3:]
    key = {k: row[k] for k in ("session_id", "kind", "story")}
    entry = entry or dict(key)
    try:
        res = ig.wait(rid)
    except TimeoutError as e:
        log.warning("%s: still processing, will check again next run (%s)", rid, e)
        report.append(entry | {"status": "processing", "reason": str(e)})
        return False
    except Exception as e:
        msg = f"{type(e).__name__}: {e}"[:1000]
        save_row(sb, key | {"status": "failed", "error": msg, "attempts": row.get("attempts", 1)})
        report.append(entry | {"status": "failed", "reason": msg})
        raise
    link = res.get("url") or res.get("post_url")
    media = res.get("post_id") or res.get("media_id") or res.get("container_id")
    save_row(sb, key | {"status": "published", "media_id": str(media) if media else None, "permalink": link,
                        "published_at": now_iso(), "media_paths": None, "attempts": row.get("attempts", 1), "error": None})
    report.append(entry | {"status": "published", "permalink": link})
    log.info("published %s %s: %s", key["session_id"], key["kind"], link)
    return True


# ---------------------------------------------------------------- commands

def connect(sb, dry_run: bool) -> Instagram | UploadPost | None:
    """Upload-Post when UPLOADPOST_API_KEY is set (no Facebook account needed), else Meta's API."""
    if dry_run:
        return None
    cfg = settings(sb)
    tok = token_of(cfg)
    if not cfg.get("enabled"):
        log.info("posting disabled (social_settings.enabled is not true): dry run")
        return None
    if os.environ.get("UPLOADPOST_API_KEY"):
        return UploadPost(os.environ["UPLOADPOST_API_KEY"], os.environ.get("UPLOADPOST_USER") or "f1telemetryhub")
    if not tok:
        log.info("no Instagram token: dry run")
        return None
    ig = Instagram(tok, cfg.get("ig_user_id") or os.environ.get("IG_USER_ID") or None)
    left = ig.quota_left()
    if left is not None and left < 2:
        log.warning("publishing quota nearly used (%s left): skipping this run", left)
        return None
    return ig


def cmd_run(a) -> int:
    sb = store.client()
    ig = connect(sb, a.dry_run)
    sids = [a.session] if a.session else recent_sessions(sb)
    kinds = [a.kind] if a.kind else list(KINDS)
    log.info("%s mode, sessions: %s", "LIVE" if ig else "dry run", sids)
    report, cache, failed = [], {}, 0
    for sid in sids:
        for kind in kinds:
            try:
                if handle(sb, ig, sid, kind, "session", Path(a.out), cache, report) and not a.session:
                    return finish(report, a.out, failed)   # one post per scheduled run
            except Exception:
                failed += 1
    return finish(report, a.out, failed)


def cmd_rewind(a) -> int:
    """Off season: one qualifying Reel a week from the archive, oldest round first."""
    sb = store.client()
    since = (datetime.now(timezone.utc) - OFF_SEASON).isoformat()
    if sb.table("sessions").select("session_id").eq("status", "ingested").gte("start_utc", since).limit(1).execute().data and not a.force:
        log.info("season is running: no rewind post")
        return 0
    ig = connect(sb, a.dry_run)
    q = rows(sb, "sessions", "session_id,season,round,session_code,status", session_code="Q", status="ingested")
    q = q.sort_values(["season", "round"])
    done = set()
    if ig is not None:
        done = {r["session_id"] for r in sb.table("ig_posts").select("session_id,status").eq("story", "rewind").execute().data
                if r["status"] in ("published", "skipped")}
    report, cache, failed = [], {}, 0
    latest = q["season"].max() if len(q) else None
    for sid in q[q["season"] == latest]["session_id"]:
        if sid in done:
            continue
        try:
            if handle(sb, ig, sid, "reel", "rewind", Path(a.out), cache, report) or ig is None:
                break
        except Exception:
            failed += 1
            break
    return finish(report, a.out, failed)


def publish_jobs(sb, ig, jobs: list, checks: dict) -> tuple[list, int]:
    """Post each job once: skip what is published, resume what is queued, send the rest."""
    report, failed = [], 0
    for jsid, kind, built in jobs:
        entry = {"session_id": jsid, "kind": kind, "story": "session", "checks": checks, "caption": built["caption"]}
        if REELS_ONLY and kind != "reel" and not (kind == "story" and jsid.startswith(NEWS_PREFIX)):
            log.info("reels only: %s %s not posted", kind, jsid)
            report.append(entry | {"status": "skipped (reels only)"})
            continue
        if ig is None:
            report.append(entry | {"status": "rendered (dry run)"})
            continue
        row = post_row(sb, jsid, kind, "session")
        if row and row["status"] == "published":
            report.append(entry | {"status": "already published", "permalink": row.get("permalink")})
            continue
        try:
            if row and row["status"] == "queued" and (row.get("container_id") or "").startswith("up:"):
                resume(sb, ig, row, report, entry)
            else:
                send_files(sb, ig, jsid, kind, "session", built, (row or {}).get("attempts", 0) + 1, entry, report)
        except Exception:
            failed += 1
    return report, failed


def preview_jobs(p, sid: str, kinds: list[str], out_dir: str, season: int, story: int | None = None) -> list | None:
    """(session id, kind, built) for each requested race week post; None when a GP lacks checked facts."""
    from . import preview
    jobs = []
    for kind in kinds:
        out = Path(out_dir) / sid / f"preview_{kind}"
        if kind == "reel":
            v, c = preview.reel(p, out)
            jobs.append((sid, "reel", {"video": v, "cover": c, "files": [], "caption": preview.caption(p, kind)}))
        elif kind == "history":
            from . import history
            if not history.available(p):
                log.error("no checked history facts for %s: add them to gp_facts.HISTORY", p.title)
                return None
            v, c = history.reel(p, out)
            jobs.append((f"{sid}_HISTORY", "reel", {"video": v, "cover": c, "files": [], "caption": history.caption(p)}))
        elif kind in ("braking", "lap", "gears", "raceday", "starthere"):
            from . import brand, lapdata
            if kind == "braking":
                jobs.append((f"{sid}_BRAKING", "carousel", {"video": None, "cover": None, "files": lapdata.braking_carousel(p, out),
                                                            "caption": lapdata.braking_caption(p)}))
            elif kind == "lap":
                jobs.append((f"{sid}_LAP", "carousel", {"video": None, "cover": None, "files": [lapdata.lap_in_data(p, out)],
                                                        "caption": lapdata.lap_caption(p)}))
            elif kind == "gears":
                jobs.append((f"{sid}_GEARS", "carousel", {"video": None, "cover": None, "files": [lapdata.gear_map(p, out)],
                                                          "caption": lapdata.gear_caption(p)}))
            elif kind == "raceday":
                if p.title not in brand.RACE_DAY:
                    log.error("no checked race day facts for %s: add them to gp_facts.RACE_DAY", p.title)
                    return None
                jobs.append((f"{sid}_RACEDAY", "carousel", {"video": None, "cover": None, "files": [brand.race_day(p, out)],
                                                            "caption": brand.race_day_caption(p)}))
            else:
                jobs.append((f"{season}_BRAND_START", "carousel", {"video": None, "cover": None, "files": brand.start_here(out),
                                                                     "caption": brand.start_here_caption()}))
        elif kind == "titlemath":
            from . import news
            try:
                files = news.title_carousel(p, out)
            except Exception as e:
                log.error("no championship math for %s: %s", p.title, e)
                return None
            jobs.append((f"{sid}_TITLE", "carousel", {"video": None, "cover": None, "files": files, "caption": news.title_caption(p)}))
        elif kind == "strategy":
            from . import insights
            try:
                files = insights.carousel(p, out)
            except Exception as e:
                log.error("no strategy carousel for %s: %s", p.title, e)
                return None
            jobs.append((f"{sid}_STRATEGY", "carousel", {"video": None, "cover": None, "files": files,
                                                         "caption": insights.caption(p)}))
        elif kind == "reels_data":                    # review only: the data the telemetry Reels need, as JSON in the log
            from . import reels_tel
            import json as _json
            from . import learn as _learn
            try:
                lp = _learn.laps_data(p.season, p.round)[["code", "lap_number", "st_speed", "lap_duration", "duration_sector_1",
                                                          "duration_sector_2", "duration_sector_3"]]
                lj = lp.to_json(orient="records")
                for k in range(0, len(lj), 20000):
                    print(f"LAPS_PART {k // 20000:04d} {lj[k:k + 20000]}", flush=True)
            except Exception as e:
                log.warning("laps dump: %s", e)
            blob = _json.dumps(reels_tel.gather(p), default=str)
            print(f"REELS_SIZE {len(blob)}", flush=True)
            for k in range(0, len(blob), 20000):                    # GitHub drops very long log lines
                print(f"REELS_PART {k // 20000:04d} {blob[k:k + 20000]}", flush=True)
            print("PREVIEW_JSON " + _json.dumps({"title": p.title, "event": p.event, "season": p.season, "round": p.round,
                                                 "ref_year": p.ref_year, "driver": p.driver, "lap_s": p.lap_s,
                                                 "sessions": p.sessions, "country": p.country, "gp": p.gp, "colors": p.colors,
                                                 "corners": p.corners, "stats": {k: (list(v) if isinstance(v, tuple) else v) for k, v in p.stats.items()}},
                                                default=str))
        elif kind == "insights":                      # review only: every insight card, one image each
            from . import insights
            import json as _json
            print("INSIGHTS_JSON " + _json.dumps(insights.gather(p.season, p.round, p.title), default=str))
            from . import news
            try:
                print("STANDINGS_JSON " + _json.dumps(news.standings(p.season), default=str))
            except Exception as e:
                log.warning("standings unavailable: %s", e)
            from . import extras
            print("CRAFT_JSON " + _json.dumps({k: v for k, v in extras.craft_data(p.season, p.round, p.title).items()
                                                if k != "positions"}, default=str))
            print("CIRCUIT_JSON " + _json.dumps(extras.circuit_history(p.season, p.round), default=str))
            from . import live
            import dataclasses as _dc
            prev = _dc.replace(p, round=p.round - 1)          # live cards tested on the previous round's practice
            for name, _ in live.available(prev):
                try:
                    jobs.append((f"{sid}_REVIEW_live_{name}", "story", {"video": None, "cover": None, "caption": "",
                                 "files": [live.card_path(prev, name, out)]}))
                except Exception as e:
                    log.warning("review live %s: %s", name, e)
            for g, fns in extras.GROUPS.items():
                for f in fns:
                    try:
                        path = extras.card_path(p, f.__name__, out)
                        jobs.append((f"{sid}_REVIEW_{g}_{f.__name__}", "story", {"video": None, "cover": None, "caption": "", "files": [path]}))
                    except Exception as e:
                        log.warning("review card %s: %s", f.__name__, e)
        elif kind == "history_carousel":
            from . import history
            if not history.available(p):
                log.error("no checked history facts for %s: add them to gp_facts.HISTORY", p.title)
                return None
            jobs.append((f"{sid}_HISTORY", "carousel", {"video": None, "cover": None, "files": history.carousel(p, out),
                                                        "caption": history.caption(p)}))
        elif kind == "carousel":
            jobs.append((sid, "carousel", {"video": None, "cover": None, "files": preview.carousel(p, out), "caption": preview.caption(p, kind)}))
        else:
            imgs = preview.stories(p, out)
            pick = range(len(imgs)) if story is None else [story - 1]
            for i in pick:
                jobs.append((f"{sid}_S{i + 1:02d}", "story", {"video": None, "cover": None, "files": [imgs[i]], "caption": ""}))
    return jobs


def cmd_preview(a) -> int:
    """Race week fact posts for one round: Reel, carousel and/or stories (original artwork, own data).
    Stories go out one image per story, in order; each is recorded so none is ever posted twice."""
    from . import preview
    sb = store.client()
    ig = connect(sb, a.dry_run)
    if ig is not None and not getattr(ig, "sends_files", False):
        log.error("preview posts need the Upload-Post publisher")
        return 1
    if a.kind in ("insights", "reels_data") and not a.dry_run:
        log.error("kind insights is for review only: run it as a dry run")
        return 1
    p = preview.load(a.season, a.round)
    if a.dump:
        import dataclasses
        import pickle
        Path(a.dump).write_bytes(pickle.dumps(dataclasses.asdict(p)))
    sid = f"{a.season}_{a.round:02d}_PREVIEW"
    checks = p.stats | {"driver": p.driver, "lap_s": p.lap_s, "ref_year": p.ref_year, "sessions": p.sessions, "last_year": p.last_year}
    jobs = preview_jobs(p, sid, [a.kind] if a.kind else ["reel", "carousel"], a.out, a.season, a.story)
    if jobs is None:
        return 1
    report, failed = publish_jobs(sb, ig, jobs, checks)
    return finish(report, a.out, failed)


def cmd_refresh(a) -> int:
    sb = store.client()
    cfg = settings(sb)
    tok = token_of(cfg)
    if not tok:
        log.info("no token yet: nothing to refresh")
        return 0
    new, ttl = refresh_token(tok)
    exp = (datetime.now(timezone.utc) + timedelta(seconds=ttl)).isoformat() if ttl else None
    sb.table("social_settings").upsert({"id": 1, "access_token": new, "token_expires_at": exp, "updated_at": now_iso()}).execute()
    log.info("token refreshed, expires %s", exp)
    return 0


def finish(report: list, out: str, failed: int) -> int:
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "report.json").write_text(json.dumps(report, indent=2, default=str))
    for r in report:
        print(f"{r['status']:>20}  {r['session_id']}  {r['kind']:<8}  {r.get('permalink') or r.get('reason') or ''}")
        if r.get("checks"):
            print(f"{'checks':>20}  {json.dumps(r['checks'], default=str)}")
        if r["status"].startswith("rendered") and r.get("caption"):        # dry run: show the exact caption
            for line in r["caption"].splitlines():
                print(f"{'caption |':>20}  {line}")
    return 1 if failed else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="pipeline.social")
    ap.add_argument("cmd", choices=["run", "rewind", "refresh", "preview", "hourly", "metrics", "optimize", "reel", "news", "dms"])
    ap.add_argument("--season", type=int, default=datetime.now(timezone.utc).year)
    ap.add_argument("--round", type=int, help="preview: round of the coming Grand Prix")
    ap.add_argument("--session", help="one session id, e.g. 2026_20_Q (default: ingested sessions from the last 72 h)")
    ap.add_argument("--kind", choices=KINDS + ("stories", "history", "history_carousel", "braking", "lap", "gears", "raceday", "starthere", "strategy", "insights", "titlemath", "reels_data"))
    ap.add_argument("--story", type=int, help="preview stories: post only story number N (1 = cover)")
    ap.add_argument("--dry-run", action="store_true", help="render only: no uploads, no rows, no posts")
    ap.add_argument("--force", action="store_true", help="rewind even while the season is running")
    ap.add_argument("--out", default="ig_out")
    ap.add_argument("--dump", help="preview: also save the lap data (pickle) for design work")
    ap.add_argument("--now", help="hourly: pretend it is this time (ISO), for testing")
    ap.add_argument("--news", help="news: post the grid penalty story of this driver code (gp_facts.NEWS, story: True) now")
    ap.add_argument("--reel", help="reel: post this telemetry Reel now (a reels_tel.REEL_SLOTS kind); its slot then stays done")
    ap.add_argument("--limit", type=int, default=10, help="dms: most private replies this run (Upload-Post Free plan: 10 a day)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)   # request URLs can carry the token
    style.load_fonts()
    from .hourly import cmd_hourly
    from .metrics import cmd_metrics, cmd_optimize
    from .dms import cmd_dms
    return {"run": cmd_run, "rewind": cmd_rewind, "refresh": cmd_refresh, "preview": cmd_preview,
            "hourly": cmd_hourly, "metrics": cmd_metrics, "optimize": cmd_optimize, "reel": cmd_reel, "news": cmd_news, "dms": cmd_dms}[a.cmd](a)


def highlight_number(sb, e: dict) -> int:
    """The number on a 2026 highlights banner: highlights already published, plus this one (8 Dec 2026)."""
    from . import season_highlights as SH
    ids = [SH.session_id(x) for x in SH.PLAN]
    try:
        approved = sb.table("ig_approvals").select("session_id").eq("session_id", SH.session_id(e)).execute().data
        if not approved:                         # a preview for Michel shows its plan day; the post counts for real
            return e["day"]
        done = {r["session_id"] for r in (sb.table("ig_posts").select("session_id").in_("session_id", ids)
                                            .eq("kind", "reel").eq("status", "published").execute().data or [])}
    except Exception as ex:                      # the number is cosmetic; never block a post on it
        log.warning("highlights count: %s", ex)
        return e["day"]
    return len(done - {SH.session_id(e)}) + 1


def cmd_reel(a) -> int:
    """Post one telemetry Reel now, outside its slot (Michel asked, 17 Nov). Same id as the slot, so it never
    posts twice. Nothing else is posted by this command."""
    from . import preview, reels_tel
    from .hourly import TZ, where_are_we
    from ..openf1 import OpenF1
    sb = store.client()
    ig = connect(sb, a.dry_run)
    if a.round:                                  # a finished race weekend, after the calendar moved on (22 Nov)
        w = {"season": a.season, "round": a.round}
    else:
        w = where_are_we(OpenF1(), datetime.now(TZ))
    p = preview.load(w["season"], w["round"])
    sid = f"{w['season']}_{w['round']:02d}_PREVIEW_REEL_{a.reel.upper().replace('@', '_Y')}"
    history = "@" in a.reel
    if history:                                  # history Reel: same circuit, an earlier year ("lap_chart@2025")
        base, yr = a.reel.split("@")
        from ..__main__ import schedule
        oc_ = OpenF1()
        ck_ = next(s["circuit_key"] for s in schedule(oc_, w["season"]) if s["round"] == w["round"])
        r_old = next((s["round"] for s in schedule(oc_, int(yr)) if s["circuit_key"] == ck_), None)
        if r_old is None:
            log.warning("reel %s: no %s race at this circuit", a.reel, yr)
            return 0
        p = preview.load(int(yr), r_old)
        a.reel = base
    row = post_row(sb, sid, "reel", "session") if ig is not None else None
    if row and row["status"] == "published":
        log.info("reel %s already published", a.reel)
        return 0
    from . import season_highlights as SH        # 2026 highlights series: banner, hook, caption (8 Dec 2026)
    hl = None if history else SH.lookup(w["season"], w["round"], a.reel)
    if hl:
        SH.activate(hl, highlight_number(sb, hl))
        log.info("2026 highlights Reel, day %s of the plan, number %s on the banner", hl["day"], SH.ACTIVE["number"])
    if a.reel.startswith("carousel_"):          # animated carousel: still cover, video slides, still close (21 Nov)
        try:
            cb = reels_tel.build_carousel(p, a.reel, Path(a.out) / a.reel)
        except Exception as e:
            log.warning("carousel %s: data not in: %s", a.reel, e)
            cb = None
        if cb is None:
            log.warning("carousel %s: data not in yet, nothing posted", a.reel)
            return 0
        files, cap = cb
        jobs = [(sid, "carousel", {"video": None, "cover": None, "files": files, "caption": cap})]
        report, failed = publish_jobs(sb, ig, jobs, {"reel": a.reel, "manual": True})
        return finish(report, a.out, failed)
    built = reels_tel.build(p, a.reel, Path(a.out) / f"reel_{a.reel}")
    if built is None:
        log.warning("reel %s: data not in yet, nothing posted", a.reel)
        return 0                                 # not a failure: no red run, no failure email (Michel, 21 Nov)
    video, cap = built
    if hl:
        cap = SH.caption(cap)
        SH.activate(None)
    if history:                                  # history Reel in race week: ask who they back this weekend (23 Nov)
        from .captions import FAN_QUESTIONS
        cap = cap.replace(FAN_QUESTIONS[0], FAN_QUESTIONS[1])
    jobs = [(sid, "reel", {"video": video, "cover": video.parent / "cover.jpg", "files": [], "caption": cap})]
    report, failed = publish_jobs(sb, ig, jobs, {"reel": a.reel, "manual": True})
    if ig is not None:
        sb.table("ig_posts").update({"content": f"reel {a.reel}"}).eq("session_id", sid).eq("kind", "reel").execute()
    return finish(report, a.out, failed)



def cmd_news(a) -> int:
    """Post one breaking news story now (Michel, 18 Nov: Piastri's grid penalty). One id per driver, so it never
    posts twice; its content key keeps the hourly news lane from showing him again."""
    from . import news, preview
    from .hourly import TZ, where_are_we
    from ..openf1 import OpenF1
    sb = store.client()
    ig = connect(sb, a.dry_run)
    if a.news.upper().startswith("SPEC:"):       # breaking news or an F1 update from an ig_news row (Michel, 6 Dec)
        nid = a.news.split(":", 1)[1].strip()
        spec = (sb.table("ig_news").select("*").eq("id", nid).limit(1).execute().data or [None])[0]
        if not spec:
            log.error("no ig_news row %s", nid)
            return 1
        if len(spec.get("sources") or []) < 2:
            log.error("news %s: needs two outlets, has %d", nid, len(spec.get("sources") or []))
            return 1
        sid = NEWS_PREFIX + nid.upper()
        row = post_row(sb, sid, "story", "session") if ig is not None else None
        if row and row["status"] == "published":
            log.info("news %s already published", nid)
            return 0
        img = news.breaking_story(spec).save(Path(a.out) / f"news_{nid}.jpg")
        print("NEWS_SPEC_JSON " + json.dumps({k: spec.get(k) for k in ("id", "kicker", "headline", "lines", "sources")}))
        jobs = [(sid, "story", {"video": None, "cover": None, "files": [img], "caption": spec["headline"]})]
        report, failed = publish_jobs(sb, ig, jobs, {"news": nid, "manual": True})
        if ig is not None:
            sb.table("ig_posts").update({"content": f"news {nid}"}).eq("session_id", sid).eq("kind", "story").execute()
            sb.table("ig_news").update({"status": "posted" if not failed else "failed"}).eq("id", nid).execute()
        return finish(report, a.out, failed)
    w = where_are_we(OpenF1(), datetime.now(TZ))
    p = preview.load(w["season"], w["round"])
    preview.set_event(p)
    code = a.news.upper()
    from .gp_facts import SESSION_NEWS
    if code.startswith("FEED:"):                 # a feed carousel of session cards, e.g. FEED:FP2.2+QPRE.1
        from .captions import dot
        from .gp_facts import DRIVERS, SESSION_FEEDS
        g = SESSION_NEWS.get(p.title, {}).get(w["season"], {})
        parts = [(x.split(".")[0], int(x.split(".")[1])) for x in code[5:].split("+")]
        sid = f"{w['season']}_{w['round']:02d}_PREVIEW_FEED_" + "_".join(f"{c}{i}" for c, i in parts)
        row = post_row(sb, sid, "carousel", "session") if ig is not None else None
        if row and row["status"] == "published":
            log.info("feed %s already published", code)
            return 0
        files = [news.session_story(p, g[c][i - 1], story=False).save(Path(a.out) / f"feed_{c}_{i}.jpg") for c, i in parts]
        cap = SESSION_FEEDS[p.title][w["season"]][code[5:]]
        cap = cap.replace("{dot:", "\x00").split("\x00")
        caption = cap[0] + "".join(dot(DRIVERS[x[:3]][2]) + x[4:] for x in cap[1:])
        jobs = [(sid, "carousel", {"video": None, "cover": None, "files": files, "caption": caption})]
        report, failed = publish_jobs(sb, ig, jobs, {"feed": code[5:], "manual": True})
        if ig is not None:
            sb.table("ig_posts").update({"content": f"feed {code[5:]}"}).eq("session_id", sid).eq("kind", "carousel").execute()
        return finish(report, a.out, failed)
    reports = SESSION_NEWS.get(p.title, {}).get(w["season"], {}).get(code)
    if reports:                                  # session report stories: FP1, FP2, FP3, Q, R
        report, failed = [], 0
        for i, it in enumerate(reports, 1):
            sid = f"{w['season']}_{w['round']:02d}_PREVIEW_NEWS_{code}_{i}"
            row = post_row(sb, sid, "story", "session") if ig is not None else None
            if row and row["status"] == "published":
                log.info("%s report %s already published", code, i)
                continue
            img = news.session_story(p, it).save(Path(a.out) / f"news_{code}_{i}.jpg")
            jobs = [(sid, "story", {"video": None, "cover": None, "files": [img], "caption": ""})]
            r, f = publish_jobs(sb, ig, jobs, {"news": f"{code} {i}", "manual": True})
            report += r
            failed += f
            if ig is not None:
                sb.table("ig_posts").update({"content": f"news {code} {i}"}).eq("session_id", sid).eq("kind", "story").execute()
            break                                # one now; the hourly posts the rest, one an hour, first in line
        return finish(report, a.out, failed)
    it = next((x for x in news.facts(p).get("penalties", []) if x.get("code") == code and x.get("story")), None)
    if it is None:
        log.error("no checked penalty story for %s", code)
        return 1
    sid = f"{w['season']}_{w['round']:02d}_PREVIEW_NEWS_PEN_{code}"
    row = post_row(sb, sid, "story", "session") if ig is not None else None
    if row and row["status"] == "published":
        log.info("penalty story %s already published", code)
        return 0
    img = news.penalty_story(p, it).save(Path(a.out) / f"news_penalty_{code}.jpg")
    jobs = [(sid, "story", {"video": None, "cover": None, "files": [img], "caption": ""})]
    report, failed = publish_jobs(sb, ig, jobs, {"news": f"penalty {code}", "manual": True})
    if ig is not None:
        sb.table("ig_posts").update({"content": f"news penalty {code}"}).eq("session_id", sid).eq("kind", "story").execute()
    return finish(report, a.out, failed)


if __name__ == "__main__":
    sys.exit(main())
