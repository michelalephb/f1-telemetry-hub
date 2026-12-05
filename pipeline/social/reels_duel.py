"""Qualifying duel, straights against corners (Michel, 5 Dec 2026: compare two drivers' fastest laps, who has more
power on the straights, and where it was won).

Two scenes, one Reel:
1. The longest straight: both speed traces draw themselves against distance, with each car's live speed, then the
   two top speeds.
2. The lap in three bars: time won flat out, time won through braking zones and corners, time won in the last
   part of the lap, with the map painting each zone in the colour of the quicker car. The bars add up to the
   official gap.

The numbers come in ready made (see duel_data): this module only draws."""
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection

from . import preview as P
from .render import FPS, Reel


def _ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def zone_gains(M: np.ndarray, ta: np.ndarray, tb: np.ndarray, zones: list[tuple]) -> list[dict]:
    """Time each zone took for both cars. zones: (name, from m, to m, kind). gain > 0: car a quicker."""
    out = []
    for name, m0, m1, kind in zones:
        i0, i1 = int(np.searchsorted(M, m0)), int(np.searchsorted(M, m1))
        i1 = min(i1, len(M) - 1)
        da, db = float(ta[i1] - ta[i0]), float(tb[i1] - tb[i0])
        out.append({"name": name, "from": float(m0), "to": float(m1), "kind": kind, "a": da, "b": db, "gain": db - da})
    return out


def power_duel(p, D: dict, out: Path, hook: list[str], sub: str,
               src: str = "Lap and sector times: official timing. Speeds and splits: OpenF1 telemetry") -> Path:
    """D: a, b = {"code", "color"}; straight = {"label", "m", "va", "vb", "from", "to"} (speed traces on one distance
    axis, km/h); bars = [{"label", "who", "s", "kind", "note"}] (who gained how many seconds; kind picks the map
    zones it paints); zones = [{"from", "to", "kind", "who"}]; map = {"x", "y", "m"}; official = gap in s; pole = code."""
    P.set_event(p)
    A, B = D["a"], D["b"]
    ca, cb = A["color"], B["color"]
    col = {A["code"]: ca, B["code"]: cb}
    S_ = D["straight"]
    m, va, vb = (np.asarray(S_[k], float) for k in ("m", "va", "vb"))

    c = P.Card(1920, story=True)
    c.header(p)
    for k, s in enumerate(hook):
        c.text(0.5, 0.80 - k * 0.042, s, 44, weight=300)
    c.text(0.5, 0.80 - len(hook) * 0.042 - 0.005, sub.upper(), 15, color=P.CYAN, weight=600, track=True)

    # ---------------------------------------------------------------- scene 1: the straight
    s1 = []                                                         # artists of scene 1, hidden for scene 2
    s1.append(c.text(0.5, 0.655, S_["label"].upper(), 14, color=P.MUTED, weight=600, track=True))
    ax = c.fig.add_axes([0.10, 0.415, 0.80, 0.215])
    lo, hi = S_.get("ylim") or (80.0, float(max(va.max(), vb.max())) + 22)
    ax.set_xlim(m[0], m[-1]), ax.set_ylim(lo, hi)
    ax.axis("off")
    grid_ = S_.get("grid") or (100, 200, 300)
    for gl in grid_:                                                # speed lines, labelled at the right end, clear of the traces
        ax.axhline(gl, color="#1A2130", lw=1, zorder=0)
        left = gl > (lo + hi) / 2                                   # traces start low on the left and end high on the right
        ax.text(m[0] if left else m[-1], gl + (hi - lo) * 0.012, f"{gl}" + (" KM/H" if gl == max(grid_) else ""), color=P.MUTED,
                fontsize=12, family=P.FONT, weight=400, ha="left" if left else "right", va="bottom")
    la, = ax.plot([], [], color=ca, lw=4.5, solid_capstyle="round", zorder=3)
    lb, = ax.plot([], [], color=cb, lw=4.5, solid_capstyle="round", zorder=4)
    da_, = ax.plot([], [], "o", ms=13, color=ca, mec="#0B0E14", mew=2.5, zorder=6)
    db_, = ax.plot([], [], "o", ms=13, color=cb, mec="#0B0E14", mew=2.5, zorder=7)
    s1.append(c.text(0.10, 0.398, S_["from"].upper(), 12, color=P.MUTED, weight=600, ha="left", track=True))
    s1.append(c.text(0.90, 0.398, S_["to"].upper(), 12, color=P.MUTED, weight=600, ha="right", track=True))
    # live speeds, one block per car
    num = {}
    for code, x, cc in ((A["code"], 0.30, ca), (B["code"], 0.70, cb)):
        s1.append(c.text(x, 0.352, code, 30, color=cc, weight=600))
        num[code] = c.text(x, 0.298, "", 78, weight=200)
        s1.append(num[code])
        s1.append(c.text(x, 0.252, "KM/H", 14, color=P.CYAN, weight=600, track=True))
    note1 = c.text(0.5, 0.213, "", 24, weight=300)
    s1.append(note1)

    # ---------------------------------------------------------------- scene 2: map and three bars
    s2 = []
    Mx, My, Mm = (np.asarray(D["map"][k], float) for k in ("x", "y", "m"))
    mp = c.fig.add_axes([0.14, 0.50, 0.72, 0.165])
    mp.set_aspect("equal"), mp.axis("off")
    pad = 0.06 * max(np.ptp(Mx), np.ptp(My))
    mp.set_xlim(Mx.min() - pad, Mx.max() + pad), mp.set_ylim(My.min() - pad, My.max() + pad)
    base, = mp.plot(Mx, My, color=P.BASE, lw=10, solid_capstyle="round", zorder=1)
    pts = np.column_stack([Mx, My])
    zone_art = {}
    for k, bar in enumerate(D["bars"]):
        segs = []
        for z in D["zones"]:
            if z["kind"] != bar["kind"]:
                continue
            sel = np.where((Mm >= z["from"]) & (Mm <= z["to"]))[0]
            if len(sel) > 1:
                segs.append((pts[sel], col[z["who"]]))
        lc = LineCollection([s_ for s_, _ in segs], colors=[c_ for _, c_ in segs], linewidths=9, capstyle="butt", zorder=3 + k)
        lc.set_visible(False)
        mp.add_collection(lc)
        zone_art[k] = lc
    title2 = c.text(0.5, 0.478, f"WHERE THE {D['official']:.3f} S CAME FROM", 14, color=P.MUTED, weight=600, track=True)
    s2.append(title2)
    rows = []
    xmid, span = 0.5, 0.22
    smax = max(b_["s"] for b_ in D["bars"])
    for k, bar in enumerate(D["bars"]):
        y = 0.430 - k * 0.082
        lab = c.text(0.5, y + 0.022, bar["label"].upper(), 13, color=P.TEXT, weight=600, track=True)
        left = bar["who"] == A["code"]                               # car a gains to the left, car b to the right
        rect = plt.Rectangle((xmid, y - 0.017), 0.0, 0.024, transform=c.fig.transFigure, fc=col[bar["who"]], alpha=0.92)
        c.fig.add_artist(rect)
        val = c.text(xmid, y - 0.005, "", 22, color=col[bar["who"]], weight=600, ha="right" if left else "left")
        note = c.text(0.5, y - 0.033, bar.get("note", ""), 13, color=P.MUTED, weight=300)
        rows.append((lab, rect, val, note, left))
        s2 += [lab, rect, val, note]
    for k in range(len(D["bars"])):                                 # centre tick per row (a full axis would cut the labels)
        y = 0.430 - k * 0.082
        tick = plt.Line2D([xmid, xmid], [y - 0.021, y + 0.011], transform=c.fig.transFigure, color=P.GOLD, lw=0.8)
        c.fig.add_artist(tick)
        s2.append(tick)
    fin = c.text(0.5, 0.205, "", 26, color=P.GOLD, weight=400)
    s2.append(fin)
    for a_ in s2 + [mp]:
        a_.set_visible(False)

    c.text(0.5, 0.175, src, 13, color=P.MUTED, weight=300)
    c.text(0.5, 0.158, "Unofficial project, not associated with Formula 1 companies", 11, color="#5D6573", weight=300)
    c.footer()

    dec = int(D.get("dec", 2))                                      # decimals of the bar values: 1 when the splits are good to 0.03 s only
    r = Reel(out)
    # scene 1: the traces draw over 6.5 s
    n = int(6.5 * FPS)
    for i in range(n + 1):
        j = max(2, int(len(m) * i / n))
        la.set_data(m[:j], va[:j]), lb.set_data(m[:j], vb[:j])
        da_.set_data([m[j - 1]], [va[j - 1]]), db_.set_data([m[j - 1]], [vb[j - 1]])
        num[A["code"]].set_text(f"{va[j - 1]:.0f}"), num[B["code"]].set_text(f"{vb[j - 1]:.0f}")
        r.add(c.fig)
    # top speeds
    ia, ib = int(np.argmax(va)), int(np.argmax(vb))
    da_.set_data([m[ia]], [va[ia]]), db_.set_data([m[ib]], [vb[ib]])
    ta_, tb_ = float(va.max()), float(vb.max())
    num[A["code"]].set_text(f"{ta_:.0f}"), num[B["code"]].set_text(f"{tb_:.0f}")
    (num[A["code"]] if ta_ > tb_ else num[B["code"]]).set_color(P.GOLD)
    note1.set_text(S_["note"])
    r.add(c.fig, int(2.6 * FPS))

    # scene 2
    for a_ in s1 + [ax]:
        a_.set_visible(False)
    for a_ in s2 + [mp]:
        a_.set_visible(True)
    for lab, rect, val, note, left in rows:
        lab.set_visible(False), note.set_visible(False)
    r.add(c.fig, int(0.4 * FPS))
    for k, (bar, (lab, rect, val, note, left)) in enumerate(zip(D["bars"], rows)):
        lab.set_visible(True)
        zone_art[k].set_visible(True)
        w = span * round(bar["s"], dec) / round(smax, dec)
        steps = int(0.9 * FPS)
        for i in range(steps + 1):
            e = _ease(i / steps)
            rect.set_width(-w * e if left else w * e)
            val.set_x(xmid - w * e - 0.018 if left else xmid + w * e + 0.018)
            val.set_text(f"{bar['who']} {round(bar['s'], dec) * e:.{dec}f} s")
            r.add(c.fig)
        note.set_visible(True)
        r.add(c.fig, int(1.3 * FPS))
    fin.set_text(f"{D['pole']} on pole by {D['official']:.3f} s")
    r.add(c.fig, int(3.2 * FPS))
    plt.close(c.fig)
    return r.close()
