"""Dựng tay một thư mục kết quả của engine (summary.json, members.npz, events.parquet) để thử so nhánh với đáp án đã biết."""
import json

import numpy as np
import pandas as pd

PROVS = ["VN.DAK_LAK", "VN.LAM_DONG"]
GROUPS = ["ETH.KINH", "ETH.EDE", "ETH.OTHER"]
SNAP_HASH = "s" * 64
FINGERPRINT = "f" * 64

VARS = {
    "price.coffee": dict(label="Giá cà phê thế giới", unit="USD/kg", kind="lever", level="world", aggregate=None, range=[0, 50], exogenous=False),
    "econ.coffee_income": dict(label="Thu nhập từ cà phê", unit="USD/năm", kind="state", level="cell", aggregate="sum", range=[0, 1e12], exogenous=False),
    "pop.total": dict(label="Số dân", unit="người", kind="state", level="cell", aggregate="sum", range=[0, 1e9], exogenous=False),
    "land.forest_frac": dict(label="Độ che phủ rừng", unit="0–1", kind="state", level="cell", aggregate="mean", range=[0, 1], exogenous=False),
    "event.unrest_hazard": dict(label="Nguy cơ bất ổn mỗi tháng", unit="0–1", kind="state", level="province", aggregate=None, range=[0, 1], exogenous=False),
    "pop.group": dict(label="Số dân từng dân tộc", unit="người", kind="state"),
}


def input_rec(var, step, value, op="scale"):
    return {"step": step, "var": var, "op": op, "target": "WORLD", "value": value, "duration": None}


def write_run(path, *, region=None, province=None, cell=None, world=None, events=None, interventions=(), runs=5,
              stop_step=36, snap_hash=SNAP_HASH, fingerprint=FINGERPRINT, run_id="aaaaaaaaaaaa", snap_id="REG.TEST@2000",
              year=2000, stop_reason="until", ncells=2, params_hash="p" * 64):
    """region: {biến: (T, R)}, province: {biến: (T, R, P)}, cell: {biến: (Ty, R, N)}, world: {biến: (T, R)}, events: DataFrame."""
    path.mkdir(parents=True, exist_ok=True)
    arrays, steps = {}, {}
    T = stop_step + 1
    allsteps = list(range(T))
    for level, d in (("region", region or {}), ("province", province or {}), ("world", world or {})):
        steps[level] = allsteps
        for v, a in d.items():
            arrays[f"{level}|{v}"] = np.asarray(a, dtype=np.float32)
    steps["cell"] = [s for s in allsteps if s % 12 == 0]
    for v, a in (cell or {}).items():
        arrays[f"cell|{v}"] = np.asarray(a, dtype=np.float32)
    meta = {"schema": "wsim-members/0.1", "run_id": run_id, "runs": runs, "stop_step": stop_step, "steps": steps,
            "vars": {v: VARS[v] for v in {k.split("|", 1)[1] for k in arrays}}, "group_ids": GROUPS,
            "unit_ids": {"cell": [f"c{i}" for i in range(ncells)], "province": PROVS, "region": ["REG.TEST"], "world": ["WORLD"]},
            "interventions": list(interventions), "dtype": "float32", "params_hash": params_hash}
    np.savez_compressed(path / "members.npz", **arrays, meta=np.array(json.dumps(meta)))
    summary = {"run_id": run_id, "input_hash": "i" * 64, "runs": runs, "stop_step": stop_step, "stop_reason": stop_reason,
               "stop_message": "", "until": stop_step, "model_fingerprint": fingerprint, "unused_levers": [],
               "snapshot": {"id": snap_id, "hash": snap_hash, "year": year}}
    (path / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    ev = events if events is not None else pd.DataFrame({"run": pd.Series(dtype="int32"), "step": pd.Series(dtype="int32"),
                                                          "unit_id": pd.Series(dtype=object), "kind": pd.Series(dtype=object)})
    ev.to_parquet(path / "events.parquet", index=False)
    return path


def event_frame(rows):
    """rows: [(run, step, tỉnh)] -> DataFrame sự kiện bất ổn."""
    return pd.DataFrame({"run": np.array([r[0] for r in rows], dtype="int32"), "step": np.array([r[1] for r in rows], dtype="int32"),
                         "unit_id": [r[2] for r in rows], "kind": ["unrest"] * len(rows)})
