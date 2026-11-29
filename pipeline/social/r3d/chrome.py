"""House chrome for a 3D Reel: background, header, hook, sub, footer. Usage: chrome.py out.png "line1|line2" "sub" "src"."""
import sys
import types

sys.path.insert(0, "/home/claude/f1-telemetry-hub")
from pipeline.social import preview as P  # noqa: E402
from pipeline.social import reels_tel as rt  # noqa: E402
from pipeline.social.gp_facts import DRIVERS  # noqa: E402

out, hook, sub, src = sys.argv[1], sys.argv[2].split("|"), sys.argv[3], sys.argv[4]
p = types.SimpleNamespace(title="LUSAIL", event="Qatar Grand Prix", season=2026, round=22, country="Qatar",
                          gp="Qatar Grand Prix", colors={c: "#" + v[2] for c, v in DRIVERS.items()}, flag=None)
P.set_event(p)
c = rt._card(p)
rt._hook(c, hook, sub, y0=0.83)
rt._foot(c, src)
c.fig.savefig(out, dpi=c.fig.dpi)
print(out, c.fig.get_size_inches() * c.fig.dpi)
