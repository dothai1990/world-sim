"""Khoá tham số sau tìm kiếm, chỉnh độ rộng nhiễu từ phần dư huấn luyện, và lập artefact nới dải (conformal) theo chân trời.

    python -m calibration.finalize            # đọc out/fit.json, sửa engine/mechanisms, ghi out/finalize.json và calibration/widening.json
    python -m calibration.finalize --dry-run  # chỉ tính, không sửa file
    python -m calibration.finalize --widening-only  # chỉ lập lại widening.json từ phần dư huấn luyện với tham số hiện có (không tìm nhiễu, không sửa engine/mechanisms)

Các bước (chỉ dùng số thật huấn luyện qua truthguard; gốc lăn 1991/1993/1995 -> 1998):
 1. Tham số tự do (config.FREE): ghi giá trị tìm được, khoảng = giá trị +- 1 độ lệch chuẩn tiên nghiệm ((high - low) / 4, cắt trong khoảng đầu).
    Mọi tham số khác ở giá trị đầu (calibrated=False), khoảng đầu giữ nguyên.
 2. Nhiễu bền AR(1): hai kênh có tín hiệu trong số huấn luyện (mở đất canh tác, trồng cà phê) nhân chung một hệ số c lên sd đầu; c chọn trên lưới để độ phủ
    p10-p90 gộp (R=30, lấy mẫu tham số) gần 0,8. Hai kênh dân số (tăng tự nhiên, nhập cư) KHÔNG có tín hiệu huấn luyện: giữ sd đầu (đã nêu ở docs/CALIBRATION.md).
 3. Nới dải theo chân trời (kiểu conformal, cộng thêm): với mỗi biến, khớp trơn w(h) = a x h^b trên MỌI phần dư r = |số thật - p50 của thay đổi| / |p50| của biến (gộp qua chân trời):
    b = hệ số góc hồi quy log r theo log h (cắt ở [0, 2]), a chọn để đúng 80% phần dư nằm dưới a x h^b. Biến có ít hơn MIN_RESIDUALS (8) phần dư thì KHÔNG nới
    ("chưa đủ số để nới dải"); không có mức mặc định cho biến không có số huấn luyện. Báo số phần dư theo từng chân trời. Dải nới = nửa độ rộng tối thiểu w(h) x |p50| mỗi phía
    (scoring/widen.py). Ghi calibration/widening.json (schema 0.3) và phần dư huấn luyện ở calibration/out/train_residuals.csv.
"""
import argparse
import json
import sys

import numpy as np

from . import config as C
from . import params_io as P
from .params_io import load_priors
from .search import _atomic_json

GRID = C.NOISE_GRID        # lưới c nằm ở config (đã nới để c không dính trần; xem docs/CALIBRATION.md mục 6)
NOISE_FIT = [("land.conversion", "shock_sd"), ("land.coffee_expansion", "shock_sd")]
QUANTILE = 0.8
MIN_RESIDUALS = 8          # ít hơn ngần này phần dư của một biến: không nới dải biến đó
B_MAX = 2.0


def free_ranges(x, pri):
    out = {}
    for k, v in x.items():
        lo, hi = pri[k]["low"], pri[k]["high"]
        hw = (hi - lo) / 4.0
        out[k] = (v, max(lo, v - hw), min(hi, v + hw))
    return out


def coverage(ev, ov, runs=30):
    sims = ev.run(ov, runs=runs, sample=True)
    df = ev.rows(sims)
    per = df.groupby("var")["inside"].mean()
    return float(per.mean()), {k: float(v) for k, v in per.items()}, df


def fit_power(h, rel, quantile=QUANTILE, min_n=MIN_RESIDUALS):
    """Khớp w(h) = a x h^b trên mọi phần dư (h >= 1, rel >= 0) của một biến.

    b = hệ số góc OLS của log(rel) theo log(h), cắt vào [0, B_MAX] (dải không hẹp đi theo chân trời); a chọn để đúng `quantile` phần dư nằm dưới a x h^b.
    Trả về {"a", "b", "n", "n_by_h"} hoặc {"n", "n_by_h", "unwidened": "chưa đủ số để nới dải"} khi n < min_n."""
    h = np.asarray(h, float)
    rel = np.asarray(rel, float)
    ok = np.isfinite(h) & np.isfinite(rel) & (h >= 1)
    h, rel = h[ok], rel[ok]
    n_by_h = {str(int(k)): int((h == k).sum()) for k in sorted(set(h))}
    if len(h) < min_n:
        return {"n": int(len(h)), "n_by_h": n_by_h, "unwidened": "chưa đủ số để nới dải"}
    lr = np.log(np.maximum(rel, 1e-6))
    lh = np.log(h)
    b = float(np.polyfit(lh, lr, 1)[0]) if len(set(h)) > 1 else 0.0
    b = min(max(b, 0.0), B_MAX)
    a = float(np.exp(np.quantile(lr - b * lh, quantile)))
    return {"a": round(a, 6), "b": round(b, 4), "n": int(len(h)), "n_by_h": n_by_h}


def widening_table(df, quantile=QUANTILE, min_n=MIN_RESIDUALS):
    """df: dòng chi tiết của RollingEvaluator.rows (cột lead, snap, p10, p50, p90, dy, var). Trả {biến: kết quả fit_power}, df có cột rel (phần dư tương đối)."""
    d = df.copy()
    mid = d["p50"] - d["snap"]
    d["rel"] = (d["dy"] - mid).abs() / np.maximum(d["p50"].abs(), 1e-12)
    per_var = {v: fit_power(g["lead"], g["rel"], quantile, min_n) for v, g in d.groupby("var")}
    return per_var, d


def build_artefact(per_var, quantile=QUANTILE):
    return {"schema": "wsim-widening/0.3",
            "method": "w(h) = a * h^b per variable, fitted on all training residuals pooled across horizons (b = OLS slope of log r on log h clipped to [0, 2], "
                      "a = the 0.8 quantile of r / h^b); r = |dy - (p50 - snap)| / |p50|; half-width each side >= w(h) * |p50|; w(0) = 0; no default; "
                      "variables with fewer than 8 residuals are not widened",
            "trained_on": f"rolling origins {list(C.TRAIN_ORIGINS)} to {C.TRAIN_END}, vars {list(C.TRAIN_VARS)}, region+province, R=30 sampled params",
            "quantile": quantile, "min_residuals": MIN_RESIDUALS,
            "w": {v: r for v, r in per_var.items() if "a" in r},
            "unwidened": {v: r["unwidened"] for v, r in per_var.items() if "unwidened" in r},
            "n_by_h": {v: r["n_by_h"] for v, r in per_var.items()},
            "note": "biến không có trong 'w' (số dân, đất canh tác: không có số huấn luyện; hoặc chưa đủ số) không được nới dải"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--widening-only", action="store_true", dest="widening_only",
                    help="chỉ lập lại calibration/widening.json từ phần dư huấn luyện với tham số engine hiện có (không đụng engine/mechanisms)")
    a = ap.parse_args(argv)
    if a.widening_only:
        return widening_only(a.dry_run)
    fit = json.loads((C.OUT / "fit.json").read_text(encoding="utf-8"))
    pri = load_priors()
    rng = free_ranges(fit["x"], pri)
    files = P.mech_files()
    if not a.dry_run:
        for k, (v, lo, hi) in rng.items():
            mid, name = k.split("|")
            P.set_param(mid, name, v, lo, hi, calibrated=True, files=files)
    from .evaluate import RollingEvaluator
    ev = RollingEvaluator()
    # ---- bước 2: nhiễu ----
    grid_rows = []
    for c in GRID:
        ov = {}
        for mid, name in NOISE_FIT:
            base = pri[f"{mid}|{name}"]
            ov[(mid, name)] = (c * base["value"], 0.0, max(base["high"], c * base["value"]))
        cov, per, _ = coverage(ev, ov)
        grid_rows.append({"c": c, "coverage": cov, "per_var": per})
        print(f"c={c:4.2f} coverage={cov:.3f} {per}", flush=True)
    best = min(grid_rows, key=lambda r: (abs(r["coverage"] - C.COVERAGE_TARGET), r["c"]))
    c = best["c"]
    print(f"Chọn c={c} (độ phủ huấn luyện {best['coverage']:.3f})")
    noise = {}
    for mid, name in NOISE_FIT:
        base = pri[f"{mid}|{name}"]
        noise[f"{mid}|{name}"] = (c * base["value"], 0.0, max(base["high"], c * base["value"]))
        if not a.dry_run:
            P.set_param(mid, name, *noise[f"{mid}|{name}"], calibrated=True, files=files)
    # ---- bước 3: nới dải ----
    ev2 = RollingEvaluator() if not a.dry_run else ev
    ov2 = {tuple(k.split("|")): v for k, v in noise.items()} if a.dry_run else {}
    cov, per, df = coverage(ev2, ov2)
    per_var, scored = widening_table(df)
    art = build_artefact(per_var)
    wid_inside = in_sample_widened_coverage(scored, art)
    out = {"free": {k: {"value": v, "low": lo, "high": hi} for k, (v, lo, hi) in rng.items()}, "noise_c": c, "noise_grid": grid_rows,
           "noise_params": {k: dict(zip(("value", "low", "high"), v)) for k, v in noise.items()},
           "coverage_train_before_widening": cov, "coverage_per_var": per, "coverage_train_after_widening_in_sample": wid_inside,
           "widening_w": per_var, "fit_J": fit["J"], "fit_info": fit["info"]}
    _atomic_json(C.OUT / "finalize.json", out)
    if not a.dry_run:
        _atomic_json(C.ROOT / "calibration" / "widening.json", art)
        save_residuals(scored)
    print(f"Độ phủ huấn luyện: trước nới {cov:.3f} {per}; sau nới (trong mẫu) {wid_inside:.3f}")
    print("w theo biến:", per_var)
    return 0


def in_sample_widened_coverage(scored, art):
    """Độ phủ trong mẫu sau nới (cùng dữ liệu dùng để khớp w): chỉ để kiểm tra mã, không phải bằng chứng."""
    from scoring import widen as W
    ins = []
    for v, h, p10, p50, p90, snap, dy in zip(scored["var"], scored["lead"], scored["p10"], scored["p50"], scored["p90"], scored["snap"], scored["dy"]):
        a10, _, a90 = W.apply(p10, p50, p90, v, int(h), art)
        ins.append(bool(a10 - snap <= dy <= a90 - snap))
    return float(np.mean(ins))


def save_residuals(scored):
    cols = [c for c in ("var", "level", "unit_id", "origin", "year", "lead", "snap", "p10", "p50", "p90", "dy", "rel") if c in scored.columns]
    tmp = C.OUT / "train_residuals.csv.tmp"
    scored[cols].to_csv(tmp, index=False)
    tmp.replace(C.OUT / "train_residuals.csv")


def widening_only(dry_run=False):
    """Lập lại widening.json từ phần dư huấn luyện với tham số engine hiện có (R=30, lấy mẫu tham số). Chỉ dùng số thật huấn luyện (truthguard)."""
    from .evaluate import RollingEvaluator
    ev = RollingEvaluator()
    cov, per, df = coverage(ev, {})
    per_var, scored = widening_table(df)
    art = build_artefact(per_var)
    wid_inside = in_sample_widened_coverage(scored, art)
    print(f"Độ phủ huấn luyện: trước nới {cov:.3f} {per}; sau nới (trong mẫu) {wid_inside:.3f}")
    for v, r in per_var.items():
        print(v, r)
    if dry_run:
        return 0
    _atomic_json(C.ROOT / "calibration" / "widening.json", art)
    save_residuals(scored)
    fin = C.OUT / "finalize.json"
    old = json.loads(fin.read_text(encoding="utf-8")) if fin.is_file() else {}
    old.update({"coverage_train_before_widening": cov, "coverage_per_var": per, "coverage_train_after_widening_in_sample": wid_inside,
                "widening_w": per_var, "widening_regenerated_only": True})
    old.pop("widening_default", None)
    _atomic_json(fin, old)
    return 0


if __name__ == "__main__":
    sys.exit(main())
