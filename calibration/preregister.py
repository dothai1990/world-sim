"""Đăng ký trước cho kiểm tra giữ lại: ghi dấu vân tay mô hình, mã băm tham số và mã băm nới dải hiện tại vào calibration/preregister.yaml.

    python -m calibration.preregister            # ghi (hoặc ghi lại, nếu chưa có lần nhìn nào trong cửa sổ đã đăng ký) phần `registered`
    python -m calibration.preregister --show     # chỉ in giá trị hiện tại và so với phần đã đăng ký

Chạy lệnh này SAU khi cấu trúc mô hình, tham số và nới dải đã chốt và TRƯỚC `python -m calibration.peek`. peek.py từ chối chạy nếu dấu vân tay mô hình, mã băm tham số
(giá trị/khoảng của mọi tham số cơ chế), mã băm nới dải hoặc mã băm `window` + `bars` khác với phần đã đăng ký. Không cho đăng ký lại sau khi đã có lần nhìn trong cửa sổ.
Hàm `evaluate` chấm kết quả của lần nhìn theo đúng các ngưỡng đã đăng ký.
"""
import argparse
import hashlib
import json
import math
import re
import sys
import time

from . import config as C

PATH = C.ROOT / "calibration" / "preregister.yaml"
MARK = "# ---- registered (do not edit by hand) ----"


def _sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def load(path=None):
    import yaml
    p = path or PATH
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def bars_hash(cfg):
    return _sha({"window": cfg.get("window"), "bars": cfg.get("bars")})


def params_hash(model):
    """Mã băm tham số khai báo của mọi cơ chế (value, low, high), trước khi lấy mẫu: lấy mẫu phụ thuộc ảnh chụp nên không đăng ký trước được."""
    d = {mid: {name: [float(p["value"]), float(p.get("low", p["value"])), float(p.get("high", p["value"]))] for name, p in sorted(m.params.items())}
         for mid, m in sorted(model.mechs.items())}
    return _sha(d)


def widening_hash(path=None):
    from scoring import widen as W
    art = W.load(path)
    return _sha(art) if art else "none"


WIDENING_PATH = None        # None = calibration/widening.json


def _model():
    from engine.loader import load_model
    return load_model()


def current(model=None, widening_path=None, cfg=None):
    model = model if model is not None else _model()
    cfg = cfg if cfg is not None else load()
    return {"model_fingerprint": model.fingerprint, "params_hash": params_hash(model),
            "widening_hash": widening_hash(widening_path or WIDENING_PATH), "bars_hash": bars_hash(cfg)}


def mismatches(cfg, now):
    """Danh sách lý do (tiếng Việt) peek phải từ chối; rỗng nếu khớp phần đã đăng ký."""
    reg = cfg.get("registered")
    if not reg:
        return ["chưa đăng ký trước: hãy chạy `python -m calibration.preregister` sau khi chốt mô hình, tham số và nới dải"]
    names = {"model_fingerprint": "dấu vân tay mô hình", "params_hash": "mã băm tham số", "widening_hash": "mã băm nới dải", "bars_hash": "mã băm ngưỡng đã đăng ký (window/bars)"}
    return [f"{names[k]} khác với phần đã đăng ký" for k in names if reg.get(k) != now.get(k)]


def wilson(k, n, z=1.96):
    if n <= 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def evaluate(rows, bars):
    """Chấm các dòng của heldout.table theo ngưỡng đã đăng ký. Trả về {"rows": [...], "coverage": {...}, "pass": True|False|None}.

    Chỉ các dòng class == bars.rows_class và level thuộc bars.levels. `pass` = None khi không có dòng nào để chấm (không được gọi là đạt)."""
    band = bars.get("coverage_band", "widened")
    out, k_all, n_all, k_reg, n_reg = [], 0, 0, 0, 0
    for r in rows:
        if r.get("skipped") or r.get("class") != bars["rows_class"] or r.get("level") not in bars["levels"]:
            continue
        err_ok = r["level_rel"] <= bars["level_error_max"]
        sp = None if not r.get("persist_rel") else 1.0 - r["q_rel"] / r["persist_rel"]
        st = None if not r.get("trend_rel") else 1.0 - r["q_rel_trend_subset"] / r["trend_rel"]
        k = r.get("n_inside_widened") if band == "widened" else r.get("n_inside_raw")
        if k is None:           # biến không có dải nới: dùng dải gốc, nói rõ ở cờ band_used
            k, used = r.get("n_inside_raw"), "raw"
        else:
            used = band
        n = r.get("n_pairs", r["n"])
        out.append({"var": r["var"], "group": r["group"], "level": r["level"], "n": int(n), "level_rel": r["level_rel"], "error_ok": bool(err_ok),
                    "skill_persistence": sp, "skill_persistence_ok": bool(sp is not None and sp > bars["skill_persistence_min"]),
                    "skill_trend": st, "skill_trend_ok": None if st is None else bool(st > bars["skill_trend_min"]),
                    "inside": int(k), "band_used": used})
        k_all += int(k)
        n_all += int(n)
        if r["level"] == "region":
            k_reg += int(k)
            n_reg += int(n)
    lo, hi = bars["coverage_range"]
    cov = (k_all / n_all) if n_all else None
    cov_ok = None if cov is None else bool(lo <= cov <= hi)
    cover = {"pooled": cov, "n": n_all, "interval95_all_points": wilson(k_all, n_all),
             "region_only": (k_reg / n_reg) if n_reg else None, "n_region": n_reg, "interval95_region_points": wilson(k_reg, n_reg),
             "range": [lo, hi], "ok": cov_ok, "band": band,
             "note": "các điểm (tỉnh, năm, biến) cùng một đường đi nên không độc lập; khoảng theo toàn bộ điểm hẹp hơn thực tế, khoảng theo điểm cấp vùng thô hơn nhưng trung thực hơn"}
    checks = [c["error_ok"] and c["skill_persistence_ok"] and c["skill_trend_ok"] is not False for c in out]
    ok = None if not out else bool(all(checks) and cov_ok is True)
    return {"rows": out, "coverage": cover, "pass": ok}


def render_verdict(v):
    pct = lambda x: "—" if x is None else f"{100 * x:.1f}%"
    L = ["## Kết quả theo ngưỡng đã đăng ký", "",
         "| Biến | Nguồn | Cấp | n | Sai số mức (<= 5%) | So với giữ nguyên (> 0) | So với xu hướng (> 0) |", "|---|---|---|---|---|---|---|"]
    for r in v["rows"]:
        tr = "không có" if r["skill_trend_ok"] is None else ("đạt" if r["skill_trend_ok"] else "không đạt")
        L.append(f"| {r['var']} | {r['group'].split()[0]} | {r['level']} | {r['n']} | {pct(r['level_rel'])} {'đạt' if r['error_ok'] else 'không đạt'} | "
                 f"{pct(r['skill_persistence'])} {'đạt' if r['skill_persistence_ok'] else 'không đạt'} | {pct(r['skill_trend'])} {tr} |")
    c = v["coverage"]
    iv = c["interval95_all_points"]
    ivr = c["interval95_region_points"]
    L += ["", f"Độ phủ gộp ({c['band']}): {pct(c['pooled'])} trên {c['n']} điểm, khoảng 95% {('—' if not iv else f'{100 * iv[0]:.0f}%–{100 * iv[1]:.0f}%')}; "
              f"chỉ điểm cấp vùng: {pct(c['region_only'])} trên {c['n_region']} điểm, khoảng 95% {('—' if not ivr else f'{100 * ivr[0]:.0f}%–{100 * ivr[1]:.0f}%')}. "
              f"Cần trong {pct(c['range'][0])}–{pct(c['range'][1])}: {('đạt' if c['ok'] else 'không đạt') if c['ok'] is not None else 'không chấm được'}.", c["note"] + ".", "",
          "**Kết luận theo ngưỡng đã đăng ký: " + ("không có dòng nào để chấm" if v["pass"] is None else ("ĐẠT" if v["pass"] else "KHÔNG ĐẠT")) + ".**"]
    return "\n".join(L) + "\n"


def write_registered(now, path=None):
    p = path or PATH
    text = p.read_text(encoding="utf-8")
    head = text.split(MARK)[0].rstrip("\n")
    reg = {**now, "time": time.strftime("%Y-%m-%d %H:%M")}
    block = "registered:\n" + "".join(f"  {k}: {v}\n" for k, v in reg.items())
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(head + "\n" + MARK + "\n" + block, encoding="utf-8", newline="\n")
    tmp.replace(p)


def main(argv=None, path=None, peeks=None):
    ap = argparse.ArgumentParser(description="Đăng ký trước dấu vân tay mô hình, mã băm tham số và nới dải cho kiểm tra giữ lại.")
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args(argv)
    cfg = load(path)
    now = current(cfg=cfg)
    if a.show:
        print(json.dumps({"current": now, "registered": cfg.get("registered"), "mismatches": mismatches(cfg, now)}, ensure_ascii=False, indent=1))
        return 0
    from . import peek as PK
    w = cfg["window"]
    prior = [e for e in PK.read_peeks(peeks) if PK.entry_years(e) & set(range(int(w["start"]), int(w["end"]) + 1)) and e.get("kind") != "retable"]
    if prior:
        print("Không đăng ký lại được: đã có lần nhìn trong cửa sổ đã đăng ký.", file=sys.stderr)
        return 2
    write_registered(now, path)
    print("Đã đăng ký:", json.dumps(now, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
