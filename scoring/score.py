"""Chấm điểm một lần chạy backtest.

    python -m scoring.score runs/<mã> [--truth data/truth] [--snapshots data/snapshots]

Ghi runs/<mã>/score.json và runs/<mã>/score.md, in bảng ngắn. Chỉ chấm phần nội sinh (SPEC D2).
"""
import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import SCORE_SCHEMA, ScoreError
from . import data as D
from .events import load_province_gid, score_events
from .metrics import coverage_flags, qscore, skill
from . import widen as W

ROOT = Path(__file__).resolve().parents[1]
MAIN_CONF = ("green", "yellow")
REASONS = {
    "lever": "Đòn bẩy đầu vào, do người dùng đặt",
    "static": "Biến cố định, không đổi theo thời gian",
    "exogenous": "Nhiễu ngoại sinh (thời tiết), mô hình không dự báo",
    "intervened": "Lần chạy này đã tác động trực tiếp vào biến này",
    "hidden": "Biến ẩn, không có số thật để so",
    "no_truth": "Chưa có số thật để so",
    "no_years": "Không có năm nào vừa có số thật vừa có kết quả chạy",
    "no_series": "Lần chạy không ghi kết quả của biến này",
    "no_snapshot": "Chưa có số ở ảnh chụp bắt đầu",
    "no_anchor": "Nguồn này không có số năm trước khi bắt đầu",
    "agg": "Cách gộp theo trọng số chưa hỗ trợ ở bộ chấm điểm",
}


# ---------- đọc lần chạy ----------

def load_summary(run_dir):
    f = Path(run_dir) / "summary.json"
    if not f.is_file():
        raise ScoreError(f"Không thấy summary.json trong '{run_dir}', hãy kiểm tra thư mục kết quả.")
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        raise ScoreError("summary.json hỏng hoặc không phải UTF-8, hãy chạy lại engine.")


def check_not_synthetic(summary, snapshots_dir):
    snap = summary.get("snapshot", {})
    if snap.get("synthetic") or "snapshots_synth" in Path(str(snapshots_dir)).parts \
            or "snapshots_synth" in str(snap.get("id", "")):
        raise ScoreError("Lần chạy này dùng ảnh chụp giả lập (synthetic), không so được với số liệu thật. "
                         "Hãy chạy lại trên ảnh chụp thật trong data/snapshots.")


def intervened_vars(summary, input_path=None, search_dirs=()):
    """Các biến mà đầu vào đã tác động vào: ưu tiên summary.json; lần chạy cũ thì tìm file đầu vào theo mã."""
    if "intervened_vars" in summary:
        return set(summary["intervened_vars"])
    cands = [Path(input_path)] if input_path else []
    for d in search_dirs:
        cands += sorted(Path(d).glob("*.compiled.json"))
    for f in cands:
        try:
            c = json.loads(Path(f).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if c.get("hash") == summary.get("input_hash"):
            return {r["var"] for r in c.get("interventions", []) if "var" in r}
    raise ScoreError("Không biết lần chạy đã tác động vào biến nào: summary.json không ghi, và không thấy file đầu vào "
                     "đã biên dịch có đúng mã. Hãy thêm --input <file .compiled.json>.")


def month_label(step, start_year):
    year = start_year + step // 12
    return f"tháng {step % 12 + 1} năm {year}"


# ---------- chấm một biến ----------

MIN_UNITS_SKILL = 3      # theo số năm: chỉ hiện "so với..." khi có ít nhất ngần này đơn vị
FLOOR = 0.01             # mức cơ sở nhỏ hơn 1% mức thay đổi trung bình của số thật thì không tính "so với..."
GAP_REL, GAP_ABS = 0.05, 0.02


def _r(x, nd=6):
    return None if x is None or not np.isfinite(x) else round(float(x), nd)


def _skill(q_mean, base_mean, dy_scale):
    if base_mean < FLOOR * dy_scale:
        return None
    return skill(q_mean, base_mean)


def _summarise(df, relative, dy_scale, allow_skill=True):
    """Sai số của số tương đối là tỷ lệ gộp: tổng sai số / tổng |số lúc bắt đầu| (không lấy trung bình các tỷ lệ từng đơn vị)."""
    n = len(df)
    den = df["den"].sum() if relative else n
    d = {"n": int(n), "units": int(df["unit_id"].nunique()),
         "qscore": _r(df["q"].sum() / den), "coverage": _r(df["inside"].mean()),
         "below": _r(df["below"].mean()), "above": _r(df["above"].mean()),
         "qscore_persistence": _r(df["qp"].sum() / den)}
    # Hai dải, đặt tên rõ: `qscore`/`coverage` (= `*_raw`) tính trên dải GỐC của máy; `*_widened` tính trên dải đã nới theo calibration/widening.json (None nếu không nới).
    d["qscore_raw"], d["coverage_raw"] = d["qscore"], d["coverage"]
    wid = "qw" in df and bool(df["qw"].notna().any())
    d["qscore_widened"] = _r(df["qw"].sum() / den) if wid else None
    d["coverage_widened"] = _r(df["inside_w"].mean()) if wid else None
    d["below_widened"] = _r(df["below_w"].mean()) if wid else None
    d["above_widened"] = _r(df["above_w"].mean()) if wid else None
    # nội suy xuyên cửa sổ chấm (truth có anchor_hi sau ngày bắt đầu): số dòng và có điểm xuất phát bị nội suy không
    iw = df["interp_window"] if "interp_window" in df else None
    d["n_interpolated"] = int(iw.sum()) if iw is not None else 0
    d["baseline_interpolated"] = bool(df["baseline_interp"].any()) if "baseline_interp" in df else False
    d["interpolated_through_window"] = bool(d["n_interpolated"] or d["baseline_interpolated"])
    d["skill_persistence"] = _r(_skill(df["q"].mean(), df["qp"].mean(), dy_scale)) if allow_skill else None
    d["skill_persistence_widened"] = _r(_skill(df["qw"].mean(), df["qp"].mean(), dy_scale)) if (allow_skill and wid) else None
    tr = df[df["qt"].notna()]
    if len(tr):
        tden = tr["den"].sum() if relative else len(tr)
        d["qscore_trend"] = _r(tr["qt"].sum() / tden)
        d["skill_trend"] = _r(_skill(tr["q"].mean(), tr["qt"].mean(), dy_scale)) if allow_skill else None
        d["skill_trend_widened"] = _r(_skill(tr["qw"].mean(), tr["qt"].mean(), dy_scale)) if (allow_skill and wid) else None
    else:
        d["qscore_trend"] = d["skill_trend"] = d["skill_trend_widened"] = None
    if not allow_skill:
        d["skill_suppressed"] = "ít hơn 3 đơn vị"
    return d


def _score_level(truth, model, snap, start_year, years, relative):
    """So MỨC THAY ĐỔI so với lúc bắt đầu, không so mức nền.

    Máy: giá trị mô hình - giá trị ảnh chụp. Số thật: số năm Y - số thật năm (bắt đầu - 1) của cùng nguồn.
    Giữ nguyên = thay đổi 0. Xu hướng = đường thẳng khớp trên số thật các năm trước năm bắt đầu của cùng nguồn.
    model: unit_id, year, p10, p50, p90 (tuỳ chọn: p10w, p90w = dải đã nới). truth: unit_id, year, value, conf. snap: Series unit_id -> giá trị ảnh chụp. Trả về (DataFrame từng dòng, có xu hướng?, khoảng lệch mức).
    """
    anchor_rows = truth[truth["year"] == start_year - 1].drop_duplicates("unit_id").set_index("unit_id")
    anchor = anchor_rows["value"]
    anchor_hi_base = anchor_rows["anchor_hi"] if "anchor_hi" in anchor_rows else None
    t = truth[truth["year"].isin(years)]
    m = model[model["year"].isin(years)]
    df = t.merge(m, on=["unit_id", "year"], how="inner")
    df["snap"] = df["unit_id"].map(snap)
    df["anchor"] = df["unit_id"].map(anchor)
    df = df[df["snap"].notna() & df["anchor"].notna()].copy()
    if df.empty:
        return df, False, None
    df["dy"] = df["value"] - df["anchor"]
    # nội suy xuyên cửa sổ chấm: giá trị mang thông tin của mốc ở cuối khoảng nội suy (anchor_hi) nằm sau ngày bắt đầu (start - 1)
    if "anchor_hi" in df.columns and "anchor_lo" in df.columns:
        df["interp_window"] = ((df["anchor_lo"] < df["anchor_hi"]) & (df["anchor_hi"] > start_year - 1)).astype(bool)
    else:
        df["interp_window"] = False
    base_hi = df["unit_id"].map(anchor_hi_base) if anchor_hi_base is not None else df["anchor"] * 0 + (start_year - 1)
    df["baseline_interp"] = (base_hi > start_year - 1).fillna(False).astype(bool)
    p10, p50, p90 = (df[c] - df["snap"] for c in ("p10", "p50", "p90"))
    df["q"] = qscore(df["dy"], p10, p50, p90)
    df["below"], df["above"], df["inside"] = coverage_flags(df["dy"], p10, p90)
    if "p10w" in df.columns:        # dải đã nới (cùng p50): chấm song song với dải gốc
        p10w, p90w = df["p10w"] - df["snap"], df["p90w"] - df["snap"]
        df["qw"] = qscore(df["dy"], p10w, p50, p90w)
        df["below_w"], df["above_w"], df["inside_w"] = coverage_flags(df["dy"], p10w, p90w)
    df["lead"] = df["year"] - start_year + 1
    df["qp"] = df["dy"].abs()
    coefs = {}
    for u, g in truth[truth["year"] <= start_year - 1].groupby("unit_id"):
        c = D.linear_trend(g["year"], g["value"])
        if c:
            coefs[u] = c
    df["qt"] = np.nan
    if coefs:
        a = df["unit_id"].map(lambda u: coefs.get(u, (np.nan, np.nan))[0])
        b = df["unit_id"].map(lambda u: coefs.get(u, (np.nan, np.nan))[1])
        df["qt"] = (df["dy"] - ((a * df["year"] + b) - df["anchor"])).abs()
    df["den"] = df["snap"].abs() if relative else 1.0
    gap = (df.drop_duplicates("unit_id").assign(g=lambda x: (x["anchor"] - x["snap"]).abs()))
    gap_abs = float(gap["g"].mean())
    gap_rel = float(gap["g"].sum() / gap["snap"].abs().sum()) if gap["snap"].abs().sum() > 0 else None
    return df, bool(coefs), {"abs": gap_abs, "rel": gap_rel}


def _by_class(df, relative):
    """{'main'|'reference': {'overall': {...}, 'by_lead': {lead: {...}}}} cho một mức."""
    out = {}
    for cls, sub in (("main", df[df["conf"].isin(MAIN_CONF)]), ("reference", df[~df["conf"].isin(MAIN_CONF)])):
        if sub.empty:
            continue
        scale = float(sub["dy"].abs().mean())
        out[cls] = {"overall": _summarise(sub, relative, scale),
                    "by_lead": {str(int(k)): _summarise(g, relative, scale, allow_skill=g["unit_id"].nunique() >= MIN_UNITS_SKILL)
                                for k, g in sorted(sub.groupby("lead"), key=lambda kv: kv[0])}}
    return out


def _build_levels(tg, spec, snap_vals, cells, region_id, start_year, notes):
    """Số thật của một nguồn theo ba mức. Trả về (levels, extra)."""
    agg = spec.get("aggregate")
    if (tg["level"] == "cell").any():
        cell_rows = tg[tg["level"] == "cell"][["unit_id", "year", "value", "conf", "anchor_lo", "anchor_hi"]]
        return D.aggregate_cells(cell_rows, cells, agg, region_id), {}
    levels, extra = {}, {}
    prov = tg[tg["level"] == "province"]
    if not prov.empty and "province" in snap_vals:
        levels["province"] = prov[["unit_id", "year", "value", "conf", "anchor_lo", "anchor_hi"]].drop_duplicates(["unit_id", "year"])
    reg = D.pick_region_rows(tg[tg["level"] == "region"], region_id)
    if not reg.empty and "region" in snap_vals:
        unit0 = reg["unit_id"].iloc[0]
        vals = reg.set_index("year")["value"]
        conf = reg.set_index("year")["conf"]
        ok = True
        if unit0 != region_id:
            # số thật cấp cả nước: quy về vùng bằng tỷ lệ vùng/cả nước ở năm ngay trước năm bắt đầu
            anchor = vals.get(start_year - 1)
            if anchor is None or anchor <= 0:
                ok = False
            else:
                ratio = float(snap_vals["region"].iloc[0] / anchor)
                vals = vals * ratio
                conf = pd.Series("grey", index=conf.index)  # giả định tỷ lệ không đổi chưa kiểm chứng: chỉ để tham khảo
                extra = {"scaled_from": str(unit0), "region_share": round(ratio, 6)}
                rs = f"{ratio:.2f}".replace(".", ",")
                notes.append(f"Số thật của {spec['label'].lower()} chỉ có cấp cả nước; đã quy về vùng theo tỷ lệ {rs} "
                             f"ở năm {start_year - 1} (giả định tỷ lệ không đổi, chưa kiểm chứng), nên chỉ để tham khảo.")
        if ok:
            alo = reg.set_index("year")["anchor_lo"].reindex(vals.index).to_numpy()
            ahi = reg.set_index("year")["anchor_hi"].reindex(vals.index).to_numpy()
            levels["region"] = pd.DataFrame({"unit_id": region_id, "year": vals.index.astype(int),
                                             "value": vals.to_numpy(float), "conf": conf.to_numpy(),
                                             "anchor_lo": alo, "anchor_hi": ahi})
    return levels, extra


def score_variable(spec, truth_df, series, snap_cells, meta, start_year, years, widening=None):
    """Trả về (kết quả theo nguồn, ghi chú, các nguồn bị bỏ [(nguồn, mã lý do)]) hoặc (None, mã lý do, [])."""
    region_id = meta["region"]
    agg = spec.get("aggregate")
    relative = not D.is_fraction(spec)
    if spec["id"] not in snap_cells.columns:
        return None, "no_snapshot", []
    if agg not in ("sum", "mean"):
        return None, "agg", []
    snap_vals = D.snapshot_values(snap_cells, spec["id"], agg, region_id)
    results, notes, skips = [], [], []
    for group, tg in sorted(truth_df.groupby("group")):
        levels, extra = _build_levels(tg, spec, snap_vals, snap_cells, region_id, start_year, notes)
        if not any((df["year"] == start_year - 1).any() for df in levels.values()):
            skips.append((group, "no_anchor"))
            continue
        res_levels, flags, gaps = {}, {}, {}
        for level in D.LEVELS:
            if level not in levels:
                continue
            m = series[(series["level"] == level) & (series["step"] % 12 == 0) & (series["step"] >= 12)].copy()
            if m.empty:
                continue
            m["year"] = start_year + m["step"] // 12 - 1
            cols = ["unit_id", "year", "p10", "p50", "p90"]
            if widening and level in ("region", "province") and W.trained(widening, spec["id"]):
                # dải nới theo chân trời (calibration/widening.json) chấm SONG SONG với dải gốc; p50 giữ nguyên. Cấp ô không nới (độ rộng huấn luyện ở vùng/tỉnh).
                m["p10w"], _, m["p90w"] = W.apply(m["p10"], m["p50"], m["p90"], spec["id"], m["year"] - start_year + 1, widening)
                cols += ["p10w", "p90w"]
            df, has_trend, gap = _score_level(levels[level], m[cols], snap_vals.get(level), start_year, years, relative)
            if df is None or df.empty:
                continue
            flags[level], gaps[level] = has_trend, gap
            cls = _by_class(df, relative)
            if cls:
                res_levels[level] = cls
        if not res_levels:
            continue
        gl = next(lv for lv in D.LEVELS if lv in gaps)       # mức cao nhất có số liệu: vùng, rồi tỉnh, rồi ô
        gap = gaps[gl]
        flag = (gap["rel"] is not None and gap["rel"] > GAP_REL) if relative else gap["abs"] > GAP_ABS
        short = D.source_short(group)
        if flag:
            how = f"{round(100 * gap['rel'])}%".replace(".", ",") if relative else f"{gap['abs']:.3f}".replace(".", ",")
            notes.append(f"Số thật {spec['label'].lower()} nguồn {short} ở năm {start_year - 1} lệch {how} so với ảnh chụp bắt đầu. "
                         "Bộ chấm so theo mức thay đổi từ lúc bắt đầu nên độ lệch này không làm sai điểm, nhưng hai nguồn không cùng mặt bằng.")
        interp = [(lv, cls, c["overall"]) for lv, cl in res_levels.items() for cls, c in cl.items()
                  if c["overall"].get("interpolated_through_window")]
        if interp:
            n_i = max(o["n_interpolated"] for _, _, o in interp)
            base_i = any(o["baseline_interpolated"] for _, _, o in interp)
            notes.append(f"Số thật {spec['label'].lower()} nguồn {short} nội suy xuyên cửa sổ chấm: "
                         f"{'điểm xuất phát (năm ' + str(start_year - 1) + ') là số nội suy' if base_i else 'có dòng nội suy'} "
                         f"và tối đa {n_i} dòng ở mỗi mức dùng mốc nguồn sau ngày bắt đầu (anchor_hi > {start_year - 1}); "
                         "số thật này không đo được độc lập với giai đoạn chấm, đừng đọc như kiểm chứng.")
        results.append({"var": spec["id"], "label": spec["label"], "unit": spec["unit"], "source": group,
                        "interpolated_through_window": bool(interp),
                        "error_kind": "relative" if relative else "absolute",
                        "trend_available": any(flags.values()),
                        "level_gap": {"level": gl, "abs": _r(gap["abs"]), "rel": _r(gap["rel"]), "flagged": bool(flag)},
                        "levels": res_levels, **extra})
    if not results and not skips:
        return None, "no_years", []
    return results, notes, skips


# ---------- toàn bộ lần chạy ----------

def score_run(run_dir, truth_dir=None, snapshots_dir=None, input_path=None, vars_dir=None, ref_dir=None, widen=True, widen_path=None):
    run_dir = Path(run_dir)
    truth_dir = Path(truth_dir) if truth_dir else ROOT / "data" / "truth"
    snapshots_dir = Path(snapshots_dir) if snapshots_dir else ROOT / "data" / "snapshots"
    vars_dir = Path(vars_dir) if vars_dir else ROOT / "engine" / "vars"
    ref_dir = Path(ref_dir) if ref_dir else truth_dir.parent / "ref"
    summary = load_summary(run_dir)
    check_not_synthetic(summary, snapshots_dir)
    snap = summary["snapshot"]
    start_year = int(snap["year"])
    meta, cells = D.load_start_snapshot(snapshots_dir, snap["id"], snap.get("hash"))
    specs = D.load_var_specs(vars_dir)
    intervened = intervened_vars(summary, input_path, [ROOT / "inputs", run_dir.parent.parent / "inputs"])
    try:
        series = pd.read_parquet(run_dir / "series.parquet")
        run_events = pd.read_parquet(run_dir / "events.parquet")
    except (OSError, ValueError):
        raise ScoreError("Không đọc được series.parquet hoặc events.parquet của lần chạy, hãy chạy lại engine.")
    stop_step = int(summary["stop_step"])
    recorded = sorted({int(s) for s in series["step"].unique() if s % 12 == 0 and s >= 12 and s <= stop_step})
    years = [start_year + s // 12 - 1 for s in recorded]  # truth năm Y = trạng thái 31/12/Y = bước (Y - start + 1) * 12
    if not years:
        raise ScoreError("Lần chạy chưa tới cuối năm nào (dưới 12 bước), chưa có gì để chấm. Hãy chạy lâu hơn.")

    locked_from = D.holdout_start()
    if locked_from is not None and max(years) >= locked_from:
        raise ScoreError(f"Không chấm được các năm từ {locked_from} trở đi vì số thật của các năm này được niêm phong cho kiểm tra giữ lại; hãy chạy ngắn hơn hoặc dùng `python -m calibration.peek`.")
    widening = W.load(widen_path) if widen else None
    variables, skipped, notes = [], [], []
    for vid in sorted(specs):
        spec = specs[vid]
        reason = None
        if spec["kind"] in ("lever", "static"):
            reason = spec["kind"]
        elif spec["exogenous"]:
            reason = "exogenous"
        elif vid in intervened:
            reason = "intervened"
        elif spec["kind"] == "hidden":
            reason = "hidden"
        if reason is None:
            truth = D.load_truth(truth_dir, vid)
            if truth is None:
                reason = "no_truth"
            else:
                sub = series[series["var"] == vid]
                if sub.empty:
                    reason = "no_series"
                else:
                    res, info, skips = score_variable(spec, truth, sub, cells, meta, start_year, years, widening)
                    if res is None:
                        reason = info
                    else:
                        variables.extend(res)
                        notes.extend(info)
                        multi = len(res) + len(skips) > 1
                        for group, code in skips:
                            lab = f"{spec['label']} ({D.source_short(group)})" if multi else spec["label"]
                            skipped.append({"var": vid, "label": lab, "reason_code": code, "reason": REASONS[code]})
                        if not res:
                            continue
        if reason:
            skipped.append({"var": vid, "label": spec["label"], "reason_code": reason, "reason": REASONS[reason]})

    runs = int(summary["runs"])
    meta_ev = D.load_events_meta(truth_dir)
    coverage = (meta_ev.get("coverage_from"), meta_ev.get("coverage_to"))
    ev = score_events(run_events, D.load_truth_events(truth_dir), runs, snap["provinces"], start_year, years,
                      load_province_gid(ref_dir), coverage)
    stop_reason = summary.get("stop_reason")
    out = {
        "schema": SCORE_SCHEMA,
        "run": {"run_id": summary.get("run_id"), "input_hash": summary.get("input_hash"), "snapshot": snap["id"],
                "start_year": start_year, "runs": runs, "stop_step": stop_step, "stop_reason": stop_reason,
                "until": summary.get("until"), "scored_years": years,
                "stop_label": month_label(stop_step, start_year)},
        "variables": variables,
        "events": ev,
        "skipped": skipped,
        "notes": notes,
        "widening": ({"applied": True, "trained_on": widening.get("trained_on"), "method": widening.get("method"),
                      "widened_vars": sorted(widening.get("w", {})), "unwidened_vars": widening.get("unwidened", {})} if widening else {"applied": False}),
    }
    if widening:
        out["notes"] = list(out["notes"]) + ["Sai số và độ phủ ở bảng chính tính trên dải GỐC của máy (`qscore_raw`, `coverage_raw` trong score.json); score.json có thêm cùng hai số trên dải đã nới theo chân trời từ phần dư huấn luyện (`qscore_widened`, `coverage_widened`, chỉ biến có w đã huấn luyện, chỉ cấp vùng và tỉnh; calibration/widening.json); p50 giữ nguyên. Dùng --no-widen để không tính dải nới."]
    return out


# ---------- ghi file ----------

def atomic_write_text(path, text):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def write_outputs(run_dir, result):
    from .report import render_md
    run_dir = Path(run_dir)
    atomic_write_text(run_dir / "score.json", json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    md = render_md(result)
    atomic_write_text(run_dir / "score.md", md)
    return md


def build_parser():
    ap = argparse.ArgumentParser(prog="python -m scoring.score", description="Chấm điểm backtest của một lần chạy.")
    ap.add_argument("run", help="thư mục kết quả của engine, vd runs/<mã>")
    ap.add_argument("--truth", default=None, help="thư mục số liệu thật (mặc định data/truth)")
    ap.add_argument("--snapshots", default=None, help="thư mục ảnh chụp (mặc định data/snapshots)")
    ap.add_argument("--input", default=None, help="file đầu vào đã biên dịch (chỉ cần với lần chạy cũ không ghi biến bị tác động)")
    ap.add_argument("--vars", default=None, help="thư mục khai báo biến (mặc định engine/vars)")
    ap.add_argument("--no-widen", action="store_true", help="không nới dải p10-p90 theo calibration/widening.json (mặc định có nới nếu file tồn tại)")
    return ap


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    a = build_parser().parse_args(argv)
    try:
        result = score_run(a.run, a.truth, a.snapshots, a.input, a.vars, widen=not a.no_widen)
        md = write_outputs(a.run, result)
    except ScoreError as e:
        print(str(e), file=sys.stderr)
        return 1
    from .report import short_table
    print(short_table(result))
    print(f"Đã ghi {Path(a.run) / 'score.md'} và {Path(a.run) / 'score.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
