"""2026 season highlights (Michel, 8 Dec 2026): one Reel a day for 30 days, the season's top moments replayed.

"They are all the same. Create different designs, different ways of demonstrating those Reels, and make it clear
that they are part of the 2026 highlights. 1 Reel per day. I don't want the same post coming out every day."

So every Reel in PLAN
  * carries a champagne "2026 SEASON HIGHLIGHTS  ·  NN / 30" banner above the header (Card.header draws it while
    the Reel is active), on every frame and on the cover;
  * uses a different format family from the day before (duel lap, race replay, lap chart, gap to the winner,
    tyre strategy, qualifying lap, top speed): FAMILY and the test keep it that way;
  * tells the moment first in the caption with its sources, asks the season question, tags #F1Highlights.

Only 2026 data. Qatar (round 22) stays out (Michel, 1 Dec: never post a 2026_22 id) and Abu Dhabi (round 23) was
covered during its weekend. A day's Reel still needs Michel's approval row before it posts.
"""
from __future__ import annotations

import re
from datetime import date

SEASON = 2026
TOTAL = 30
BANNER = "2026 SEASON HIGHLIGHTS"
QUESTION = "💬 Who was your driver of the 2026 season?"
TAG = "#F1Highlights"

# kind prefix -> look alike family; two Reels of one family never post on consecutive days
FAMILY = (("duel_lap_", "duel"), ("battle_", "duel"), ("replay", "replay"), ("overtakes_race", "replay"),
          ("lap_chart", "lines"), ("race_trace", "lines"), ("race_pace_duel_", "lines"), ("pace_story_", "lines"),
          ("tyre_stints", "strategy"), ("board_q", "quali"), ("ghost_q", "quali"), ("delta_q", "quali"),
          ("ribbon_q", "quali"), ("strengths_q", "quali"), ("lap_dna_", "quali"), ("topspeed_race", "speed"),
          ("story_", "story"))


def family(kind: str) -> str:
    return next((f for p, f in FAMILY if kind.startswith(p)), kind)


def _d(day: int) -> str:
    return date.fromordinal(date(2026, 12, 9).toordinal() + day - 1).isoformat()


# day, round, kind, category, hook (two lines, anticipation), lead (the moment, told first), sources.
# hook/lead None: the Reel has its own (the four duel laps carry theirs in reels_tel.TOP_MOMENTS).
# Facts marked in "check" are checked against two outlets when the preview is built, before Michel sees it.
_P = [
    (1, 13, "duel_lap_50_ANT_RUS", "Masterclass", None, None, None, None),
    (2, 16, "tyre_stints", "Race of the year", ["Rain at Sepang.", "Who called the tyres right?"],
     "Sepang 2026, the Bahrain Grand Prix held in Malaysia, voted race of the year by Yahoo Sports. A downpour "
     "and a red flag on the formation lap held the start for 93 minutes, only 9 cars started on intermediates, "
     "and Verstappen took his first win of the season by 2.307 s from Antonelli.",
     "Delays, tyres and margin: Motorsport.com race report. Race of the year: Yahoo Sports season awards. "
     "First win of his season: Flashscore.", None),
    (3, 19, "replay_71_71", "Champion", ["Lap 71 in Mexico City.", "Watch the car in P3."],
     "Mexico City 2026. Antonelli crossed the line third and became Formula 1's youngest world champion at "
     "20 years and 68 days, younger than Vettel in 2010 (23 years, 134 days), and the first Italian champion "
     "since Alberto Ascari in 1953.",
     "Age, records and result: Al Jazeera and GPblog; finishing order: official classification.", None),
    (4, 13, "board_q", "First pole", ["Alpine on pole at Monza?", "Watch the last lap."],
     "Monza 2026 qualifying. Pierre Gasly took the first pole of his career, 1:21.786, by 0.060 s from Russell "
     "and 0.180 s from Piastri, at the track where he won his first Grand Prix in 2020.",
     "Times and gaps: formula1.com and Sky Sports; official qualifying classification.", None),
    (5, 15, "duel_lap_51_RUS_VER", "Closest finish", None, None, None, None),
    (6, 20, "lap_chart", "Comeback", ["21st on the grid.", "Follow the Red Bull."],
     "Interlagos 2026. A 30 place grid penalty for new engine parts and no Q2 lap left Verstappen 21st on the "
     "grid. 71 laps later he was second, 14.602 s behind Norris, with no safety car to help.",
     "Penalty, grid and gap: RacingNews365 and NL Times; official classification.", None),
    (7, 19, "delta_q_ham_rus", "First Ferrari pole", ["0.009 s.", "Hamilton or Russell?"],
     "Mexico City 2026 qualifying. Lewis Hamilton's first pole for Ferrari and the 105th of his career, "
     "1:16.514, by 0.009 s from Russell, his first pole since Hungary 2023.",
     "Times and records: formula1.com and RACER; official qualifying classification.", None),
    (8, 1, "replay_1_1", "A new era", ["The first lap", "of the new rules."], None, None,
     "lead and sources at build: Melbourne lap 1, RUS from pole, Mercedes 1-2 (formula1.com, FIA)"),
    (9, 7, "race_trace_ham", "Best win", ["Lap 28. One stop.", "Watch Hamilton's line."],
     "Barcelona 2026. Ferrari stopped Hamilton on lap 28 of 66, a virtual safety car for Alonso's Aston Martin "
     "let him rejoin on fresher tyres, and he won by 20 s from Russell: his first Grand Prix win as a Ferrari "
     "driver.", "Laps, margin and strategy: PlanetF1 and GPblog; official classification.", "margin to the 0.1 s"),
    (10, 5, "duel_lap_62_HAM_VER", "Best overtake", None, None, None, None),
    (11, 6, "lap_dna_q", "Five in a row", ["Monaco pole lap.", "Every metre of it."], None, None,
     "lead at build: ANT pole, 5th straight win (GPblog + one more)"),
    (12, 16, "overtakes_race", "Wet race passes", ["Sepang in the rain.", "Every pass, lap by lap."], None, None,
     "lead at build: pass count from our data, Hamilton on Hadjar lap 53 (Motorsport.com)"),
    (13, 17, "race_pace_duel_ver_lec", "Perfect weekend", ["Sprint win. Pole. Win.", "How big was the gap?"],
     None, None, "lead at build: VER sprint and GP (Flashscore, Silverstone.co.uk)"),
    (14, 21, "duel_lap_50_VER_NOR", "Close finish", None, None, None, None),
    (15, 2, "race_trace_ant", "First win", ["Shanghai.", "The first of ten."], None, None,
     "lead at build: ANT maiden win (formula1.com, Sky Sports)"),
    (16, 15, "topspeed_race", "Top speed", ["The longest flat out run.", "Who was fastest?"], None, None,
     "lead at build: speed trap from our data, Baku straight length (formula1.com)"),
    (17, 11, "replay_1_1", "Lap 1", ["Hungaroring, lap 1.", "Watch Turn 3."], None, None,
     "lead at build: PIA around NOR at Turn 3 (PlanetF1 + one more)"),
    (18, 12, "ribbon_q", "Pole lap", ["Zandvoort pole lap.", "Every corner's speed."], None, None,
     "lead at build: NOR pole and win (two outlets)"),
    (19, 9, "race_trace_lec", "Best win", ["Silverstone.", "Leclerc from the front."], None, None,
     "lead at build: LEC win, finish behind the safety car (Crash.net, Al Jazeera)"),
    (20, 10, "overtakes_race", "Spa passes", ["Spa.", "Every pass, lap by lap."], None, None,
     "lead at build: pass count from our data, HAD 21st to 6th (two outlets)"),
    (21, 18, "ghost_q", "Pole lap", ["Austin pole.", "Two laps, one track."], None, None,
     "lead at build: ANT pole and 9th win (GPblog + one more)"),
    (22, 8, "race_pace_duel_rus_ver", "Race pace", ["Red Bull Ring.", "Russell against Verstappen."], None, None,
     "lead at build: RUS win from pole, VER P2 (two outlets)"),
    (23, 14, "tyre_stints", "New circuit", ["The first race at Madring.", "Every strategy."], None, None,
     "lead at build: ANT win at the new Madrid track (two outlets)"),
    (24, 3, "lap_dna_r", "Youngest leader", ["Suzuka.", "The lap of a leader."], None, None,
     "lead at build: youngest championship leader (Al Jazeera, SI)"),
    (25, 16, "duel_lap_53_HAM_HAD", "Podium pass", ["Lap 53 at Sepang.", "Hamilton hunts Hadjar."],
     None, None, "lead at build: HAM passes HAD at Turn 1 on lap 53 for P3 (Motorsport.com + one more); "
     "check the corner where our data places the pass"),
    (26, 12, "race_trace_nor", "Pole to win", ["Zandvoort.", "Norris from the front."], None, None,
     "lead at build: NOR win (two outlets)"),
    (27, 4, "strengths_q", "Three in a row", ["Miami qualifying.", "Where was Mercedes quickest?"], None, None,
     "lead at build: ANT pole, third straight win (GPblog + one more)"),
    (28, 20, "overtakes_race", "Comeback", ["19 places.", "Every pass on the map."], None, None,
     "lead at build: VER 21st to P2, pass count from our data"),
    (29, 18, "race_pace_duel_ant_lec", "Race pace", ["Austin.", "Antonelli against Leclerc."], None, None,
     "lead at build: ANT 9th win, LEC P2 (GPblog + one more)"),
    (30, 2, "board_q", "Pole lap", ["Shanghai qualifying.", "Where it all started."], None, None,
     "lead at build: ANT pole in China (two outlets)"),
]

PLAN = [{"day": d, "date": _d(d), "round": r, "kind": k, "category": c, "hook": h, "lead": ld, "src": s,
         "check": ck, "family": family(k)} for d, r, k, c, h, ld, s, ck in _P]

ACTIVE: dict | None = None                       # the plan entry of the Reel being built, with its number


def session_id(e: dict) -> str:
    return f"{SEASON}_{e['round']:02d}_PREVIEW_REEL_{e['kind'].upper()}"


def lookup(season: int, round_: int, kind: str) -> dict | None:
    if season != SEASON:
        return None
    return next((e for e in PLAN if e["round"] == round_ and e["kind"] == kind), None)


def activate(e: dict | None, number: int | None = None) -> None:
    global ACTIVE
    ACTIVE = dict(e, number=number or e["day"]) if e else None


def hook(lines):
    """The plan's hook for the active Reel, else the Reel's own."""
    return ACTIVE["hook"] if ACTIVE and ACTIVE.get("hook") else lines


def banner_text(e: dict | None = None) -> str:
    e = e or ACTIVE
    return f"{BANNER}  ·  {e['number']:02d} / {TOTAL}"


def banner(card) -> None:
    """Champagne pill above the header: the series name and the day number, on every frame and the cover."""
    from matplotlib.patches import FancyBboxPatch
    from . import preview as P
    y = card.top + 0.040
    card.fig.add_artist(FancyBboxPatch((0.20, y - 0.0145), 0.60, 0.029, boxstyle="round,pad=0,rounding_size=0.0145",
                                       transform=card.fig.transFigure, fc=P.GOLD, ec="none", zorder=20))
    card.text(0.5, y, banner_text(), 17, color="#0B0B0C", weight=700, track=True, zorder=21)


def caption(cap: str) -> str:
    """The moment first, under the series line; one season question; #F1Highlights."""
    e = ACTIVE
    if not e:
        return cap
    body = [ln for ln in cap.split("\n") if not ln.startswith("💬 ")]
    head = [f"🏆 2026 season highlights, {e['number']} of {TOTAL}: {e['category'].lower()}."]
    if e.get("lead"):
        head.append(e["lead"])
    out = "\n\n".join(head) + "\n\n" + "\n".join(body).strip()
    if e.get("src"):
        out = out.replace("\n\n📐 ", f"\n\n📐 {e['src']} ", 1) if "\n\n📐 " in out else out + f"\n\n📐 {e['src']}"
    out = re.sub(r"\n{3,}", "\n\n", out)
    # the question sits right above the footer block, where the Reel's own question was
    parts = out.split("\n\n")
    at = next((i for i, x in enumerate(parts) if x.startswith("🔗") or x.startswith("#")), len(parts))
    parts.insert(at, QUESTION)
    from .captions import clean
    return clean("\n\n".join(parts).replace("#RaceWeek", TAG))


def consecutive_clashes(plan: list[dict] = PLAN) -> list[tuple[int, int]]:
    """Days whose Reel has the same look alike family as the day before."""
    s = sorted(plan, key=lambda e: e["day"])
    return [(a["day"], b["day"]) for a, b in zip(s, s[1:]) if a["family"] == b["family"]]
