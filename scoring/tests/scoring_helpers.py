"""Hàm và hằng dùng chung cho test chấm điểm (tên riêng để không đụng conftest.py của gói khác)."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REGION = "REG.TEST"
START = 2000

CELLS = pd.DataFrame({
    "cell_id": ["c1", "c2", "c3", "c4"],
    "province_id": ["P_A", "P_A", "P_B", "P_B"],
    "area_km2": [100.0, 100.0, 100.0, 300.0],
    "pop.total": [100.0, 200.0, 300.0, 400.0],
    "land.forest_frac": [0.5, 0.5, 0.2, 0.4],
    "land.crop_frac": [0.1, 0.1, 0.1, 0.1],
    "land.coffee_ha": [10.0, 10.0, 10.0, 10.0],
})

VARS = {
    "pop.total": dict(label="Số dân", unit="người", level="cell", kind="state", range="[0, 1000000000.0]", aggregate="sum"),
    "land.forest_frac": dict(label="Độ che phủ rừng", unit="0–1", level="cell", kind="state", range="[0, 1]", aggregate="mean"),
    "land.crop_frac": dict(label="Đất canh tác", unit="0–1", level="cell", kind="state", range="[0, 1]", aggregate="mean"),
    "land.coffee_ha": dict(label="Diện tích cà phê", unit="ha", level="cell", kind="state", range="[0, 1000000000.0]", aggregate="sum"),
    "price.coffee": dict(label="Giá cà phê", unit="USD/kg", level="world", kind="lever"),
    "clim.precip_anom": dict(label="Mưa", unit="độ lệch chuẩn", level="cell", kind="state", aggregate="mean", exogenous="true"),
    "land.coffee_suit": dict(label="Độ thích hợp", unit="0–1", level="cell", kind="static"),
    "hidden.tension": dict(label="Căng thẳng", unit="0–1", level="province", kind="hidden"),
    "econ.income": dict(label="Thu nhập", unit="USD", level="cell", kind="state", aggregate="sum"),
}


def write_vars(vdir, specs=VARS):
    vdir = Path(vdir)
    vdir.mkdir(parents=True, exist_ok=True)
    for vid, d in specs.items():
        lines = [f"id: {vid}"] + [f"{k}: {v}" for k, v in d.items()]
        (vdir / (vid.replace(".", "_") + ".yaml")).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return vdir


def write_snapshot(root, cells=CELLS, year=START, synthetic=False, sid=None, h="hash1"):
    sid = sid or f"{REGION}@{year}"
    d = Path(root) / sid
    d.mkdir(parents=True, exist_ok=True)
    cells.to_parquet(d / "cells.parquet", index=False)
    meta = {"region": REGION, "year": year, "hash": h}
    if synthetic:
        meta["synthetic"] = True
    (d / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return sid


def agg_levels(per_cell, cells, agg):
    """Giá trị từng ô -> {'cell':{id:v}, 'province':{id:v}, 'region':{REGION:v}} (cài độc lập với mã chấm điểm)."""
    out = {"cell": dict(zip(cells.cell_id, per_cell)), "province": {}, "region": {}}
    df = cells.assign(v=list(per_cell))
    for pid, g in df.groupby("province_id"):
        out["province"][pid] = g.v.sum() if agg == "sum" else float((g.v * g.area_km2).sum() / g.area_km2.sum())
    out["region"][REGION] = df.v.sum() if agg == "sum" else float((df.v * df.area_km2).sum() / df.area_km2.sum())
    return out


def make_series(var, fn, agg="sum", cells=CELLS, steps=(0, 12, 24, 36, 48, 60), spread=0.0):
    """fn(cell_index, step) -> giá trị p50 của ô; p10/p90 = p50 -/+ spread (ở mọi mức)."""
    rows = []
    for s in steps:
        lv = agg_levels([fn(i, s) for i in range(len(cells))], cells, agg)
        for level, units in lv.items():
            for u, v in units.items():
                rows.append({"var": var, "level": level, "unit_id": u, "year_index": s // 12, "step": s,
                             "p10": v - spread, "p50": v, "p90": v + spread})
    return pd.DataFrame(rows)


def make_truth(var, fn, years, agg="sum", cells=CELLS, conf="yellow", source="Nguon A", conf_by_year=None):
    """fn(cell_index, year) -> số thật của ô; kèm dòng tỉnh/vùng 'rác' để chắc chắn bộ chấm không dùng chúng."""
    rows = []
    for y in years:
        c = (conf_by_year or {}).get(y, conf)
        lv = agg_levels([fn(i, y) for i in range(len(cells))], cells, agg)
        for u, v in lv["cell"].items():
            rows.append({"level": "cell", "unit_id": u, "year": y, "value": v, "source": source, "conf": c})
        rows.append({"level": "province", "unit_id": "P_RAC", "year": y, "value": -999.0, "source": source, "conf": c})
        rows.append({"level": "region", "unit_id": REGION, "year": y, "value": -999.0, "source": source, "conf": c})
    return pd.DataFrame(rows)


def empty_events():
    return pd.DataFrame({"run": pd.Series(dtype="int32"), "step": pd.Series(dtype="int32"),
                         "year_index": pd.Series(dtype="int32"), "level": pd.Series(dtype=object),
                         "unit_id": pd.Series(dtype=object), "kind": pd.Series(dtype=object),
                         "severity": pd.Series(dtype=float), "escalated": pd.Series(dtype=bool),
                         "hazard": pd.Series(dtype=float)})


class World:
    """Một thế giới thử nghiệm trong thư mục tạm: ảnh chụp, khai báo biến, số thật và một lần chạy."""

    def __init__(self, root):
        self.root = Path(root)
        self.snaps = self.root / "snapshots"
        self.truth = self.root / "truth"
        self.vars = write_vars(self.root / "vars")
        self.run = self.root / "run"
        self.run.mkdir()
        self.truth.mkdir()
        write_snapshot(self.snaps)
        (self.truth / "events.csv").write_text("date,province_id,kind,severity,source_url\n", encoding="utf-8")

    def put_truth(self, var, df):
        df.to_parquet(self.truth / f"{var}.parquet", index=False)

    def put_run(self, series, events=None, stop_step=36, intervened=(), synthetic=False, runs=4, until=60):
        series.to_parquet(self.run / "series.parquet", index=False)
        (events if events is not None else empty_events()).to_parquet(self.run / "events.parquet", index=False)
        summary = {"run_id": "test", "input_hash": "ih", "runs": runs, "stop_step": stop_step, "until": until,
                   "stop_reason": "until" if stop_step >= until else "branch", "intervened_vars": list(intervened),
                   "snapshot": {"id": f"{REGION}@{START}", "hash": "hash1", "year": START, "synthetic": synthetic,
                                "provinces": ["P_A", "P_B"]}}
        (self.run / "summary.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")

    def score(self, **kw):
        from scoring.score import score_run
        return score_run(self.run, self.truth, self.snaps, vars_dir=self.vars, **kw)
