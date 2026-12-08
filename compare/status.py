"""Hiện trạng trước khi nhập gì: chỉ số chính của ảnh chụp, cấp vùng và tỉnh, kèm nhãn tin cậy.

    python -m compare.status data/snapshots/<VÙNG>@<NĂM> [--base runs/<mã>] [--out status/<tên>/status.json]

Ghi status.json (không ghi vào thư mục ảnh chụp vì mã kiểm tra của ảnh chụp tính trên mọi file trong đó) và in bảng ngắn.
--base thêm dải dự báo của nhánh gốc ở mốc năm cuối ("nếu không ai làm gì").
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import STATUS_SCHEMA, CompareError
from . import core
from scoring import widen as W
from .diff import atomic_write, load_indicators, node_names, r6
from .report import fmt_val, table, vn
from engine.errors import EngineError
from engine.labels import prov_name
from engine.loader import load_model
from engine.snapshot import load_snapshot

CONF_RANK = {"grey": 0, "yellow": 1, "green": 2}
CONF_LABEL = {"green": "đo được", "yellow": "gián tiếp", "grey": "suy luận"}


def lowest_conf(series):
    vals = [c for c in series if c in CONF_RANK]
    return min(vals, key=CONF_RANK.get) if vals else None


def _agg_cells(spec, cells, mask):
    """Gộp biến cấp ô lên một nhóm ô (mask) theo phép gộp của engine: sum | mean (theo diện tích) | wmean:<biến>."""
    sub = cells[mask]
    x = sub[spec.id].to_numpy(float)
    agg = spec.aggregate
    if agg == "sum":
        return float(x.sum())
    if agg == "mean":
        w = sub["area_km2"].to_numpy(float)
    elif agg and agg.startswith("wmean:"):
        w = sub[agg.split(":", 1)[1]].to_numpy(float)
    else:
        return None
    return float((x * w).sum() / max(w.sum(), core.EPS))


def snapshot_status(snap, model, indicators):
    cells, provs = snap.cells, snap.provinces
    pids = sorted(set(cells["province_id"]) | set(provs["province_id"]))
    out, missing = [], []
    for ind in indicators:
        vid = ind["var"]
        spec = model.vars.get(vid)
        if spec is None or spec.level != "cell" or vid not in cells.columns:
            missing.append(vid)
            continue
        conf_col = f"{vid}__conf"
        kind = core.var_kind({"range": spec.range, "unit": spec.unit}, vid)
        allm = np.ones(len(cells), dtype=bool)
        row = {"var": vid, "label": spec.label, "unit": spec.unit, "kind": kind,
               "region": {"value": r6(_agg_cells(spec, cells, allm)), "conf": lowest_conf(cells[conf_col]) if conf_col in cells else None},
               "provinces": {}}
        for p in pids:
            m = (cells["province_id"] == p).to_numpy()
            if not m.any():
                continue
            row["provinces"][p] = {"value": r6(_agg_cells(spec, cells, m)),
                                   "conf": lowest_conf(cells.loc[m, conf_col]) if conf_col in cells else None}
        out.append(row)
    return out, missing


def base_band(run_dir, snap, region_id, fingerprint=None):
    """Dải dự báo của nhánh gốc ở mốc năm cuối của lần chạy: {biến: {unit_id: (p10, p50, p90)}}, bước, năm."""
    d = Path(run_dir)
    try:
        summary = json.loads((d / "summary.json").read_text(encoding="utf-8"))
        series = pd.read_parquet(d / "series.parquet")
    except (OSError, ValueError):
        raise CompareError(f"Không đọc được kết quả nhánh gốc trong '{run_dir}', hãy kiểm tra thư mục.")
    if summary["snapshot"]["hash"] != snap.hash:
        raise CompareError("Nhánh gốc chạy từ một ảnh chụp khác với ảnh chụp đang xem, hãy chọn đúng nhánh gốc.")
    if fingerprint is not None and summary.get("model_fingerprint") != fingerprint:
        raise CompareError("Nhánh gốc chạy bằng bộ biến và cơ chế khác với mô hình hiện tại (dấu vân tay mô hình khác), hãy chạy lại nhánh gốc.")
    steps = sorted(s for s in series["step"].unique() if s % 12 == 0 and s > 0)
    if not steps:
        raise CompareError("Nhánh gốc chưa chạy trọn một năm, nên chưa có dải dự báo.")
    last = int(steps[-1])
    s = series[series["step"] == last]
    res = {}
    for r in s.itertuples():
        res.setdefault(r.var, {})[(r.level, r.unit_id)] = (r6(r.p10), r6(r.p50), r6(r.p90))
    return res, last, int(summary["snapshot"]["year"]) + last // 12 - 1, summary["run_id"]


def build_status(snap_dir, base_dir=None, indicators=None, model=None, widen=True):
    snap = load_snapshot(snap_dir)
    model = model or load_model()
    indicators = indicators or load_indicators()
    rows, missing = snapshot_status(snap, model, indicators)
    region_id = snap.meta.get("region", "REG")
    res = {"schema": STATUS_SCHEMA,
           "snapshot": {"id": Path(snap_dir).name, "hash": snap.hash, "year": int(snap.meta.get("year", 0)), "region": region_id},
           "indicators": rows, "missing": [{"var": v, "label": model.vars[v].label if v in model.vars else v} for v in missing]}
    if base_dir is not None:
        band, last, year, rid = base_band(base_dir, snap, region_id, model.fingerprint)
        art = W.load() if widen else None
        shown = [r["var"] for r in rows]
        # Mỗi biến một cờ: chỉ biến có w đã huấn luyện (calibration/widening.json) mới được nới; biến khác giữ dải gốc của máy (không có mức mặc định).
        widened_by_var = {v: bool(W.trained(art, v)) for v in shown}
        if art:      # dải hiện trạng: nới theo chân trời từ phần dư huấn luyện (scoring/widen.py); p50 giữ nguyên
            lead = last // 12
            band = {v: ({k: tuple(float(x) for x in W.apply(b[0], b[1], b[2], v, lead, art)) for k, b in d.items()} if widened_by_var.get(v) else d)
                    for v, d in band.items()}
        # `widened` giữ để tương thích: true chỉ khi MỌI biến đang hiện đều được nới; cờ từng biến ở `widened_by_var`
        res["base"] = {"run_id": rid, "step": last, "year_end": year, "widened": bool(shown) and all(widened_by_var.values()),
                       "widened_by_var": widened_by_var}
        for row in rows:
            b = band.get(row["var"], {})
            row["region"]["base_band"] = b.get(("region", region_id))
            for p, e in row["provinces"].items():
                e["base_band"] = b.get(("province", p))
    return res


def render_text(res):
    snap = res["snapshot"]
    has_base = "base" in res
    head = ["Chỉ số", "Cấp", "Hiện trạng", "Độ tin cậy"] + ([f"Nếu không ai làm gì, cuối năm {res['base']['year_end']} (khoảng 10–90%)"] if has_base else [])
    rows = []

    def band_text(e, kind):
        b = e.get("base_band")
        return "—" if not b else f"{fmt_val(b[1], kind)} ({fmt_val(b[0], kind)} – {fmt_val(b[2], kind)})"

    for r in res["indicators"]:
        for level, e in [("Cả vùng", r["region"])] + [(prov_name(p), x) for p, x in sorted(r["provinces"].items())]:
            row = [r["label"] if level == "Cả vùng" else "", level, fmt_val(e["value"], r["kind"]), CONF_LABEL.get(e["conf"], "—")]
            if has_base:
                row.append(band_text(e, r["kind"]))
            rows.append(row)
    L = [f"Hiện trạng đầu năm {snap['year']}, {node_names('REG.').get(snap['region'], snap['region'])}.", ""] + table(head, rows)
    if has_base:
        raw = [r["label"] for r in res["indicators"] if not res["base"].get("widened_by_var", {}).get(r["var"])]
        if raw:
            L += ["", "Khoảng 10–90% của các chỉ số này chưa được hiệu chỉnh bằng số thật (dải gốc của máy, thường quá hẹp): " + ", ".join(raw) + "."]
    if res["missing"]:
        L += ["", "Chưa có ở ảnh chụp, máy tự tính khi chạy: " + ", ".join(m["label"] for m in res["missing"]) + "."]
    return "\n".join(L)


def build_parser():
    ap = argparse.ArgumentParser(prog="python -m compare.status", description="Hiện trạng của một ảnh chụp trước khi nhập gì.")
    ap.add_argument("snapshot", help="thư mục ảnh chụp, vd data/snapshots/REG.TAY_NGUYEN@1991")
    ap.add_argument("--base", default=None, help="thư mục kết quả của nhánh gốc, thêm dải dự báo 'nếu không ai làm gì'")
    ap.add_argument("--out", default=None, help="file status.json (mặc định status/<tên ảnh chụp>/status.json)")
    ap.add_argument("--no-widen", action="store_true", help="không nới dải dự báo theo calibration/widening.json")
    return ap


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    a = build_parser().parse_args(argv)
    try:
        res = build_status(a.snapshot, a.base, widen=not a.no_widen)
    except (CompareError, EngineError) as e:
        print(str(e), file=sys.stderr)
        return 1
    out = Path(a.out) if a.out else Path("status") / Path(a.snapshot).name / "status.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    js = json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    atomic_write(out, lambda f: f.write(js.encode("utf-8")))
    print(render_text(res))
    print(f"Đã ghi {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
