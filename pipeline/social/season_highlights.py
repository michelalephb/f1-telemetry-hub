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
    (1, 13, 'duel_lap_50_ANT_RUS', 'Masterclass', None, None, None, None),
    (2, 20, 'lap_chart', 'Comeback', ['21st on the grid.', 'Follow the Red Bull.'], 'Interlagos 2026. A 30 place grid penalty for new engine parts and no Q2 lap left Verstappen 21st on the grid. 71 laps later he was second, 14.602 s behind Norris, with no safety car to help.', 'Penalty, grid and gap: RacingNews365 and NL Times; official classification.', None),
    (3, 19, 'replay_71_71', 'Champion', ['Lap 71 in Mexico City.', 'Watch the car in P3.'], "Mexico City 2026. Antonelli crossed the line third and became Formula 1's youngest world champion at 20 years and 68 days, younger than Vettel in 2010 (23 years, 134 days), and the first Italian champion since Alberto Ascari in 1953.", 'Age, records and result: Al Jazeera and GPblog; finishing order: official classification.', None),
    (4, 13, 'board_q', 'First pole', ['Alpine on pole at Monza?', 'Watch the last lap.'], 'Monza 2026 qualifying. Pierre Gasly took the first pole of his career, 1:21.786, by 0.060 s from Russell and 0.180 s from Piastri, at the track where he won his first Grand Prix in 2020.', 'Times and gaps: formula1.com and Sky Sports; official qualifying classification.', None),
    (5, 15, 'duel_lap_51_RUS_VER', 'Closest finish', None, None, None, None),
    (6, 14, 'tyre_stints', 'New circuit', ['Norris led from pole.', 'Then came the VSC.'], "Madring 2026, the first Grand Prix at Madrid's new circuit. Norris led from pole until a virtual safety car for Stroll's stopped Aston Martin came out just as he passed the pit entrance; the cars behind stopped under it. Antonelli won by 4.3 s from Verstappen, Norris third.", 'VSC and margin: PlanetF1 and RACER race reports; official classification.', 'VSC lap differs between outlets (PlanetF1 lap 15, RACER end of lap 13): no lap number on screen or in the caption'),
    (7, 19, 'delta_q_ham_rus', 'First Ferrari pole', ['0.009 s.', 'Hamilton or Russell?'], "Mexico City 2026 qualifying. Lewis Hamilton's first pole for Ferrari and the 105th of his career, 1:16.514, by 0.009 s from Russell, his first pole since Hungary 2023.", 'Time, gap and pole count: formula1.com, RACER and The Race; first since Hungary 2023: formula1.com and The Irish News; official qualifying classification.', None),
    (8, 1, 'replay_1_1', 'A new era', ['The first lap', 'of the new rules.'], "Melbourne 2026, the first race of the new rules. Russell started from pole but launched with a low battery: Leclerc went from fourth to first at Turn 1 and Hamilton from seventh to third by the end of lap 1. Russell came back to win by 2.974 s from Antonelli.", 'Start and lap 1: formula1.com, FIA and The Race; margin: formula1.com and The Race; lap 1 order: official timing.', None),
    (9, 7, 'race_trace_ham', 'Best win', ['Barcelona.', 'Watch the gap to Hamilton.'], "Barcelona 2026. Hamilton won his first Grand Prix as a Ferrari driver, 19.561 s ahead of Russell, with Norris third. Antonelli, the championship leader, retired with a mechanical problem on lap 62 of 66, and Mercedes' unbeaten start to the season ended after six wins.", 'Result, margin and retirement: FIA and formula1.com; Mercedes streak: FIA and PlanetF1; official classification.', None),
    (10, 5, 'duel_lap_62_HAM_VER', 'Best overtake', None, None, None, None),
    (11, 6, 'lap_dna_q', 'Five in a row', ['Monaco pole lap.', 'Every metre of it.'], "Monaco 2026 qualifying. Antonelli took pole on his final attempt, 1:12.051, by 0.043 s from Verstappen and 0.228 s from Hamilton. A day later he won the race from pole, 6.271 s ahead of Hamilton: his fifth win in a row, and at 19 he became the youngest winner of the Monaco Grand Prix.", 'Pole and gaps: FIA and formula1.com; race, margin and streak: FIA and Sky Sports; youngest winner: formula1.com and Sky Sports; official classification.', None),
    (12, 20, 'overtakes_race', 'Comeback', ['He gained 19 places.', 'Watch the blue dots.'], "Interlagos 2026. Verstappen started 21st after a 30 place engine penalty and finished second, 14.602 s behind Norris: 19 places gained in a race without a safety car. He was past Hamilton, Piastri and Albon by lap 5, and took second on lap 38, when Red Bull told Hadjar to let him through.", 'Penalty: F1 Fansite and RacingNews365; grid and no safety car: F1 Fansite and BigDataF1; margin: Silverstone.co.uk and Grande Prêmio; early passes and team order: Grande Prêmio and F1 Fansite; official classification. The lap 38 swap with Hadjar is in our count.', None),
    (13, 17, 'race_pace_duel_ver_lec', 'Perfect weekend', ['Sprint win. Pole. Win.', 'How big was the gap?'], "Singapore 2026. Verstappen won the Sprint from pole on Saturday, then took pole for the Grand Prix, 1:31.373, by 0.054 s from Leclerc. On Sunday he won by 7.335 s: his first Grand Prix win at Marina Bay. He stopped once, at the end of lap 32. Leclerc stopped twice, the second time under the virtual safety car on lap 39.", 'Sprint: Silverstone.co.uk and Flashscore; pole and gap: formula1.com and myKhel; margin and first Singapore win: Flashscore and Kuwait Times; stops: Silverstone.co.uk and Flashscore; lap 39 virtual safety car: Silverstone.co.uk and PlanetF1; official classification.', None),
    (14, 21, 'duel_lap_50_VER_NOR', 'Close finish', None, None, None, None),
    (15, 2, 'race_trace_ant', 'First win', ['Shanghai.', 'The first of ten.'], "Shanghai 2026. A day after becoming Formula 1's youngest polesitter, 19 year old Antonelli lost the lead to Hamilton at the start and took it back at the Turn 14 hairpin. He was never headed again and won by 5.515 s from Russell, with Hamilton third on his first Ferrari podium. It was the first of his ten wins of 2026.", 'Pole record and age: formula1.com and Al Jazeera; start, Turn 14 pass and margin: formula1.com, FIA and The Race; ten wins: formula1.com and Crash.net; official classification.', 'Lap of the Turn 14 pass differs between outlets (formula1.com before the end of lap 2, The Race lap 3; our timing has ANT ahead at the end of lap 2): no lap number on screen or in the caption'),
    (16, 15, 'topspeed_race', 'Top speed', ['The longest flat out run.', 'Who was fastest?'], None, None, 'lead at build: speed trap from our data, Baku straight length (formula1.com)'),
    (17, 11, 'replay_1_1', 'Lap 1', ['Hungaroring, lap 1.', 'Watch Turn 3.'], None, None, 'lead at build: PIA around NOR at Turn 3 (PlanetF1 + one more)'),
    (18, 12, 'ribbon_q', 'Pole lap', ['Zandvoort pole lap.', "Every corner's speed."], None, None, 'lead at build: NOR pole and win (two outlets)'),
    (19, 9, 'race_trace_lec', 'Best win', ['Silverstone.', 'Leclerc from the front.'], None, None, 'lead at build: LEC win, finish behind the safety car (Crash.net, Al Jazeera)'),
    (20, 10, 'overtakes_race', 'Spa passes', ['Spa.', 'Every pass, lap by lap.'], None, None, 'lead at build: pass count from our data, HAD 21st to 6th (two outlets)'),
    (21, 18, 'ghost_q', 'Pole lap', ['Austin pole.', 'Two laps, one track.'], None, None, 'lead at build: ANT pole and 9th win (GPblog + one more)'),
    (22, 8, 'race_pace_duel_rus_ver', 'Race pace', ['Red Bull Ring.', 'Russell against Verstappen.'], None, None, 'lead at build: RUS win from pole, VER P2 (two outlets)'),
    (23, 7, 'tyre_stints', 'Winning strategy', ['Three stops. One VSC.', "Hamilton's winning call."], None, None, 'lead at build: HAM stopped three times, end of laps 11, 27 and 41, the last under the VSC (FIA, PlanetF1); OpenF1 stints checked against both reports 14 Dec, they match'),
    (24, 3, 'lap_dna_r', 'Youngest leader', ['Suzuka.', 'The lap of a leader.'], None, None, 'lead at build: youngest championship leader (Al Jazeera, SI)'),
    (25, 16, 'duel_lap_53_HAM_HAD', 'Podium pass', ['Lap 53 at Sepang.', 'Hamilton hunts Hadjar.'], None, None, 'lead at build: HAM passes HAD at Turn 1 on lap 53 for P3 (Motorsport.com + one more); check the corner where our data places the pass; Sepang 2026 OpenF1 stints were corrupt, so check positions and the pass against the reports first'),
    (26, 12, 'race_trace_nor', 'Pole to win', ['Zandvoort.', 'Norris from the front.'], None, None, 'lead at build: NOR win (two outlets)'),
    (27, 4, 'strengths_q', 'Three in a row', ['Miami qualifying.', 'Where was Mercedes quickest?'], None, None, 'lead at build: ANT pole, third straight win (GPblog + one more)'),
    (28, 1, 'overtakes_race', 'A new era', ['The first race of the new rules.', 'Every pass on the map.'], None, None, 'lead at build: RUS win, Mercedes 1 2, pass count from our data (formula1.com, FIA)'),
    (29, 18, 'race_pace_duel_ant_lec', 'Race pace', ['Austin.', 'Antonelli against Leclerc.'], None, None, 'lead at build: ANT 9th win, LEC P2 (GPblog + one more)'),
    (30, 2, 'board_q', 'Pole lap', ['Shanghai qualifying.', 'Where it all started.'], None, None, 'lead at build: ANT pole in China (two outlets)'),
]

PLAN = [{"day": d, "date": _d(d), "round": r, "kind": k, "category": c, "hook": h, "lead": ld, "src": s,
         "check": ck, "family": family(k)} for d, r, k, c, h, ld, s, ck in _P]

# overtakes_race days that follow one driver: his passes in his colour, everyone else's in grey
FOCUS = {12: "VER"}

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


def focus() -> str | None:
    """The driver the active overtakes map follows, if any."""
    return FOCUS.get(ACTIVE["day"]) if ACTIVE else None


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


NAMES = {"Ferrari", "Spa"}                       # proper names in a category keep their capital


def category_text(e: dict) -> str:
    return " ".join(w if w in NAMES else w.lower() for w in e["category"].split())


def caption(cap: str) -> str:
    """The moment first, under the series line; one season question; #F1Highlights."""
    e = ACTIVE
    if not e:
        return cap
    body = [ln for ln in cap.split("\n") if not ln.startswith("💬 ")]
    head = [f"🏆 2026 season highlights, {e['number']} of {TOTAL}: {category_text(e)}."]
    if e.get("lead"):
        head.append(e["lead"])
    out = "\n\n".join(head) + "\n\n" + "\n".join(body).strip()
    out = re.sub(r"\n{3,}", "\n\n", out)
    parts = out.split("\n\n")
    # sources and the question sit right above the footer block (link, data note, tags)
    at = next((i for i, x in enumerate(parts) if x.startswith("🔗") or x.startswith("#")), len(parts))
    if e.get("src"):
        k = next((i for i, x in enumerate(parts) if x.startswith("📐 ")), None)
        if k is not None:
            parts[k] = f"📐 {e['src']} " + parts[k][2:].lstrip()
        else:
            parts.insert(at, f"📐 {e['src']}")
            at += 1
    parts.insert(at, QUESTION)
    from .captions import clean
    return clean("\n\n".join(parts).replace("#RaceWeek", TAG))


def consecutive_clashes(plan: list[dict] = PLAN) -> list[tuple[int, int]]:
    """Days whose Reel has the same look alike family as the day before."""
    s = sorted(plan, key=lambda e: e["day"])
    return [(a["day"], b["day"]) for a, b in zip(s, s[1:]) if a["family"] == b["family"]]
