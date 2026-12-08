"""Tìm tham số trên cửa sổ huấn luyện: Latin hypercube, rồi tìm cục bộ (compass search) từ K điểm tốt nhất.

    python -m calibration.search --lhs 150 --starts 4 --workers 10

Chỉ tìm các tham số C.FREE (dữ liệu nhận dạng được); mọi tham số khác ở giá trị đầu. Tham số cố định (không lấy mẫu), R=8, gốc lăn
@1991/@1993/@1995 chấm tới 1998, vùng + tỉnh, mục tiêu = sai số/giữ nguyên + phạt tiên nghiệm (config.PRIOR_WEIGHT). Khoảng tìm = khoảng low/high của
calibration/priors_v2.json (giá trị gốc từ văn liệu, không phải kết quả của lần hiệu chỉnh trước). Mỗi thử nghiệm ghi một file JSON nguyên tử trong calibration/out/trials/
(khoá = tham số + dấu vân tay mô hình + R), chạy lại cùng lệnh thì dùng lại kết quả và chạy tiếp. Kết quả cuối: calibration/out/fit.json.
"""
import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from . import config as C
from .params_io import load_priors

TRIALS = C.OUT / "trials"
KEYS = [f"{m}|{n}" for m, n in C.FREE]


def _old_load_priors():
    return json.loads((C.ROOT / "calibration" / "priors.json").read_text(encoding="utf-8"))


def _atomic_json(path, obj):
    path = Path(path)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


_EV = None


def _ev():
    global _EV
    if _EV is None:
        from .evaluate import RollingEvaluator
        _EV = RollingEvaluator()
    return _EV


def trial_key(x, fp, runs):
    blob = json.dumps({k: round(float(v), 10) for k, v in sorted(x.items())}, sort_keys=True) + f"|{fp[:12]}|R{runs}|v2"
    return hashlib.sha1(blob.encode()).hexdigest()[:16]


def prior_penalty(x, pri):
    """mean(((x - v0) / sd0)^2), sd0 = (high - low) / 4: giá trị cách v0 hai độ lệch chuẩn (nửa khoảng) bị phạt 4."""
    d = [((x[k] - pri[k]["value"]) / max((pri[k]["high"] - pri[k]["low"]) / 4.0, 1e-12)) ** 2 for k in KEYS]
    return float(np.mean(d))


def evaluate_x(x, runs=C.SEARCH_RUNS):
    """x: {khoá: giá trị}. Trả về dict {J, obj, info, pen}; dùng lại file nếu đã có."""
    ev = _ev()
    pri = load_priors()
    key = trial_key(x, ev.model.fingerprint, runs)
    f = TRIALS / f"{key}.json"
    if f.is_file():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            pass
    ov = {tuple(k.split("|")): v for k, v in x.items()}
    sims = ev.run(ov, runs=runs, sample=False)
    obj, info = ev.objective(sims)
    pen = prior_penalty(x, pri)
    rec = {"x": x, "J": obj + C.PRIOR_WEIGHT * pen, "obj": obj, "pen": pen, "info": info, "runs": runs,
           "fingerprint": ev.model.fingerprint[:12]}
    TRIALS.mkdir(parents=True, exist_ok=True)
    _atomic_json(f, rec)
    return rec


def _task_eval(x):
    return evaluate_x(x)


def lhs(n, seed, pri):
    rng = np.random.default_rng(seed)
    d = len(KEYS)
    u = np.empty((n, d))
    for j in range(d):
        u[:, j] = (rng.permutation(n) + rng.random(n)) / n
    pts = []
    for i in range(n):
        pts.append({k: float(pri[k]["low"] + u[i, j] * (pri[k]["high"] - pri[k]["low"])) for j, k in enumerate(KEYS)})
    return pts


def refine(start, seed, budget=900, step0=0.25, step_min=0.01):
    """Compass search có biên, xác định (seed cố định): chấp nhận ngay bước cải thiện đầu tiên."""
    pri = load_priors()
    rng = np.random.default_rng(seed)
    x = dict(start)
    fx = evaluate_x(x)["J"]
    step, n = step0, 1
    while step > step_min and n < budget:
        improved = False
        for j in rng.permutation(len(KEYS)):
            k = KEYS[j]
            span = pri[k]["high"] - pri[k]["low"]
            for sgn in (+1, -1):
                y = dict(x)
                y[k] = float(np.clip(x[k] + sgn * step * span, pri[k]["low"], pri[k]["high"]))
                if y[k] == x[k]:
                    continue
                fy = evaluate_x(y)["J"]
                n += 1
                if fy < fx - 1e-9:
                    x, fx, improved = y, fy, True
                    break
        if not improved:
            step *= 0.5
    return {"x": x, "J": fx, "evals": n}


def _task_refine(args):
    start, seed, budget = args
    return refine(start, seed, budget)


def all_trials():
    out = []
    for f in TRIALS.glob("*.json"):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except ValueError:
            pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--lhs", type=int, default=150)
    ap.add_argument("--starts", type=int, default=4)
    ap.add_argument("--budget", type=int, default=300)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 2))
    ap.add_argument("--seed", type=int, default=20261207)
    a = ap.parse_args(argv)
    C.OUT.mkdir(parents=True, exist_ok=True)
    TRIALS.mkdir(parents=True, exist_ok=True)
    pri = load_priors()
    t0 = time.time()
    pts = lhs(a.lhs, a.seed, pri)
    pts.append({k: float(pri[k]["value"]) for k in KEYS})       # điểm đầu (giá trị ban đầu) làm mốc so sánh
    with ProcessPoolExecutor(a.workers) as ex:
        res = list(ex.map(_task_eval, pts, chunksize=8))
    res.sort(key=lambda r: r["J"])
    print(f"LHS xong: {len(res)} điểm, {time.time() - t0:.0f}s. Tốt nhất J={res[0]['J']:.4f} {res[0]['info']}")
    base = [r for r in res if all(abs(r['x'][k] - pri[k]['value']) < 1e-12 for k in KEYS)][0]
    print(f"Giá trị ban đầu: J={base['J']:.4f} {base['info']}")
    starts = [r["x"] for r in res[:a.starts]]
    with ProcessPoolExecutor(min(a.workers, a.starts)) as ex:
        fits = list(ex.map(_task_refine, [(s, a.seed + i, a.budget) for i, s in enumerate(starts)]))
    fits.sort(key=lambda r: r["J"])
    best = fits[0]
    final = evaluate_x(best["x"])
    out = {"x": best["x"], "J": final["J"], "info": final["info"], "obj": final["obj"], "pen": final["pen"], "baseline": {"J": base["J"], "info": base["info"]},
           "starts": [{"J": f["J"], "evals": f["evals"]} for f in fits], "lhs": a.lhs, "seed": a.seed,
           "fingerprint": final["fingerprint"], "train": f"origins {C.TRAIN_ORIGINS} to {C.TRAIN_END}", "trials_total": len(all_trials())}
    _atomic_json(C.OUT / "fit.json", out)
    print(f"Xong {time.time() - t0:.0f}s. J={final['J']:.4f} {final['info']}; tổng {out['trials_total']} thử nghiệm. Ghi {C.OUT / 'fit.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
