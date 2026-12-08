"""Sàng lọc độ nhạy một-tham-số-một-lần (OAT): tham số nào làm đổi mục tiêu huấn luyện đủ lớn thì dữ liệu mới có thể nhận dạng được.

    python -m calibration.screen

Chạy gốc lăn (RollingEvaluator) ở giá trị đầu, rồi đặt từng ứng viên ở low và high của khoảng đầu (priors_v2.json), giữ các tham số khác.
Ghi calibration/out/screen.json: thay đổi của tỷ lệ sai số rừng/cà phê (so với cách giữ nguyên) theo từng tham số.
Tham số có độ nhạy < SENS_MIN ở cả hai biến bị CỐ ĐỊNH ở giá trị đầu (không nhận dạng được); các cặp gần như trùng chức năng chọn một đại diện bằng tay (ghi ở docs/CALIBRATION.md).
"""
import json
import sys
import time

from . import config as C
from .evaluate import RollingEvaluator
from .params_io import load_priors
from .search import _atomic_json

SENS_MIN = 0.03
EXCLUDE = ("shock_sd", "shock_rho", "shock_w_reg", "noise_sd", "fp_eff")


def candidates(pri):
    out = []
    for k in sorted(pri):
        mid, name = k.split("|")
        if mid in ("land.conversion", "land.coffee_expansion", "econ.coffee_income", "pop.migration", "pop.natural_growth") and name not in EXCLUDE:
            if pri[k]["high"] > pri[k]["low"]:
                out.append(k)
    return out


def main():
    pri = load_priors()
    ev = RollingEvaluator()
    t0 = time.time()
    J0, info0 = ev.objective(ev.run({}, runs=C.SEARCH_RUNS))
    print(f"base J={J0:.4f} {json.dumps({v: round(i['ratio'], 3) for v, i in info0.items()})}  ({time.time() - t0:.0f}s)", flush=True)
    res = {"base": {"J": J0, "info": info0}, "params": {}}
    for k in candidates(pri):
        mid, name = k.split("|")
        row = {}
        for side in ("low", "high"):
            x = pri[k][side]
            J, info = ev.objective(ev.run({(mid, name): float(x)}, runs=C.SEARCH_RUNS))
            row[side] = {"x": x, "J": J, **{v: i["ratio"] for v, i in info.items()}}
        sens = {v: max(abs(row[s].get(v, 0) - info0[v]["ratio"]) for s in ("low", "high")) for v in info0}
        row["sens"] = sens
        res["params"][k] = row
        print(f"{k:45s} " + " ".join(f"{v.split('.')[-1]}:{s:.3f}" for v, s in sens.items()) +
              ("" if max(sens.values()) >= SENS_MIN else "  <- không nhận dạng được"), flush=True)
    _atomic_json(C.OUT / "screen.json", res)
    print(f"xong {time.time() - t0:.0f}s")


if __name__ == "__main__":
    sys.exit(main())
