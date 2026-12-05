import json, sys
import numpy as np
d = json.load(open(sys.argv[1]))
x, y = np.array(d["x"]), np.array(d["y"])
x, y = x - (x.max() + x.min()) / 2, y - (y.max() + y.min()) / 2
sm = lambda a, k=5: np.convolve(np.pad(np.array(a), k // 2, mode="edge"), np.ones(k) / k, mode="valid")
out = {"x": x.round(1).tolist(), "y": y.round(1).tolist(), "len_m": d["len_m"],
       "drivers": [{"code": d["a"], "color": d["color_a"], "t": d["ta"], "speed": sm(d["va"]).round(1).tolist(), "lap_s": d["lap_a"]},
                   {"code": d["b"], "color": d["color_b"], "t": d["tb"], "speed": sm(d["vb"]).round(1).tolist(), "lap_s": d["lap_b"]}],
       "gap": d["gap"], "gap_final": d["gap_final"], "mini": d["mini"], "tops": d["tops"], "zones": d.get("zones", []), "key": d.get("key", [])}
json.dump(out, open(sys.argv[2], "w"))
print("ok", len(out["x"]), "w", round(x.max()-x.min()), "h", round(y.max()-y.min()))
