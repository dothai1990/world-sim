"""Chấm xác suất sự kiện bất ổn bằng điểm Brier theo (tỉnh, năm)."""
from pathlib import Path

import numpy as np
import pandas as pd

from .metrics import brier, skill

KIND = "unrest"
NO_TRUTH_MSG = "Chưa có dữ liệu sự kiện thật để chấm"


def _year_of(date):
    s = str(date).strip()
    return int(s[:4]) if len(s) >= 4 and s[:4].isdigit() else None


def load_province_gid(ref_dir):
    """Bảng ranh giới tỉnh theo năm (data/ref/province_by_year.csv): {(province_id, năm): {gid}} và {(gid, năm): province_id}."""
    f = Path(ref_dir) / "province_by_year.csv" if ref_dir else None
    if f is None or not f.is_file():
        return {}, {}
    df = pd.read_csv(f, encoding="utf-8")
    by_prov, by_gid = {}, {}
    for r in df.itertuples(index=False):
        by_prov.setdefault((r.province_id, int(r.year)), set()).add(r.gadm_gid_1)
        by_gid[(r.gadm_gid_1, int(r.year))] = r.province_id
    return by_prov, by_gid


def map_province(pid, year, run_provinces, start_year, ref):
    """Đưa mã tỉnh trong sự kiện thật về các mã tỉnh của lần chạy (ranh giới ảnh chụp bắt đầu).

    Trả về danh sách (thường một phần tử; nhiều phần tử khi tỉnh cũ sau này tách thành nhiều tỉnh); rỗng nếu không khớp.
    """
    if pid in run_provinces:
        return [pid]
    by_prov, by_gid = ref
    gids = by_prov.get((pid, year), set())
    hits = {by_gid.get((g, start_year)) for g in gids} - {None}
    return sorted(hits & set(run_provinces))


def score_events(run_events, truth_events, runs, provinces, start_year, years, ref=None, coverage=None):
    """run_events: events.parquet của lần chạy. years: các năm trọn vẹn đã chạy (số nguyên).

    coverage: (từ năm, tới năm) mà file sự kiện thật đã mã hóa đầy đủ (events_meta.json). Chỉ chấm các năm trong khoảng này;
    trong khoảng đó, tỉnh-năm không có sự kiện là quan sát 0. Không có khoảng (None, hoặc coverage_from rỗng) thì chưa chấm được.
    Dự báo p = tỷ lệ số lần chạy có ít nhất một sự kiện 'unrest' trong (tỉnh, năm). Mức cơ sở (khí hậu) = tần suất
    (tỉnh, năm) có sự kiện thật trong [coverage_from, năm bắt đầu - 1]; không có khoảng đó thì không có mức cơ sở.
    """
    ref = ref or ({}, {})
    provinces = list(provinces)
    c_from, c_to = (coverage or (None, None))
    if c_from is None:
        return {"status": "no_truth", "message": NO_TRUTH_MSG}
    c_from = int(c_from)
    c_to = int(c_to) if c_to is not None else max(list(years) + [c_from])
    scored_years = sorted(y for y in years if c_from <= y <= c_to)
    if not scored_years:
        return {"status": "no_truth_in_range", "message": NO_TRUTH_MSG + " trong các năm đã chạy",
                "coverage": [c_from, c_to]}
    te = truth_events.copy()
    if "kind" in te.columns:
        te = te[te["kind"] == KIND]
    pairs, unmatched, multi = set(), 0, 0
    for r in te.itertuples(index=False):
        y = _year_of(r.date)
        if y is None or not (c_from <= y <= c_to):
            continue
        ps = map_province(r.province_id, y, provinces, start_year, ref)
        if len(ps) > 1 and y >= start_year:
            ps = []                      # sau năm bắt đầu mà không gán được vào đúng một tỉnh của lần chạy: bỏ, không đoán
        if not ps:
            unmatched += 1
            continue
        if len(ps) > 1:
            multi += 1                   # trước năm bắt đầu: tính cho từng tỉnh con
        pairs.update((p, y) for p in ps)
    scored = [(p, y) for p in provinces for y in scored_years]
    ev = run_events[run_events["kind"] == KIND] if len(run_events) else run_events
    counts = {}
    if len(ev):
        ev = ev.assign(year=start_year + ev["year_index"].astype(int))
        for (p, y), g in ev.groupby(["unit_id", "year"]):
            counts[(p, int(y))] = g["run"].nunique()
    prob = np.array([counts.get(k, 0) / runs for k in scored])
    obs = np.array([1.0 if k in pairs else 0.0 for k in scored])
    b = brier(prob, obs)
    out = {"status": "ok", "kind": KIND, "n": len(scored), "years": [int(scored_years[0]), int(scored_years[-1])],
           "coverage": [c_from, c_to], "mean_forecast": float(prob.mean()), "observed_rate": float(obs.mean()),
           "brier": b, "brier_climatology": None, "skill_climatology": None, "climatology_rate": None,
           "events_in_coverage": int(len(te)), "unmatched": unmatched, "multi_mapped": multi}
    if c_from > start_year - 1:
        out["climatology_note"] = "Khoảng đã mã hóa sự kiện thật không có năm nào trước năm bắt đầu nên không có mức cơ sở."
        return out
    n_years = start_year - c_from
    rate = len({k for k in pairs if k[1] < start_year}) / (len(provinces) * n_years)
    bc = brier(np.full(len(scored), rate), obs)
    out.update({"climatology_rate": float(rate), "brier_climatology": bc, "skill_climatology": skill(b, bc),
                "climatology_years": [c_from, int(start_year - 1)]})
    return out
