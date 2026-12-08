"""Chạy ensemble theo từng bước (tháng), dừng theo quy tắc D8, ghi kết quả theo hợp đồng mục 5."""
import json
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import ENGINE_VERSION, checkpoint as ckpt, members as mem
from .hashing import input_hash, run_id
from .errors import EngineError
from .labels import month_label, prov_name, var_label
from .levers import LeverPlan, base_values
from .loader import load_model
from .rng import Streams, derive_seed
from .snapshot import load_snapshot
from .state import Context, Layout, Params, init_state, params_hash, sample_params
from .stoprules import branch_check, spread_check

COMPILED_SCHEMA = "wsim-compiled/0.1"


@dataclass
class RunOptions:
    max_spread: float = None     # (p90 - p10) / p50 của đại lượng chính vượt mức này thì dừng (None: 1,0; khi chạy tiếp: giữ giá trị đã lưu)
    branch_lo: float = 0.25      # điểm rẽ nhánh: xác suất 12 tháng tới của một tỉnh vào khoảng này
    branch_hi: float = 0.75
    min_pause_step: int = 12     # không dừng sớm hơn bước này (để hệ ổn định sau khởi tạo)
    sample_params: bool = True   # mỗi lần chạy lấy tham số trong khoảng low-high
    no_pause: bool = False       # backtest: không dừng ở điểm rẽ nhánh, độ toả chỉ ghi cờ (summary.spread_flags), chạy tới --until
    progress: bool = True


DEFAULT_MAX_SPREAD = 1.0
OPTION_KEYS = ("sample_params", "max_spread", "branch_lo", "branch_hi", "min_pause_step", "no_pause")


def effective_options(opts):
    """Các tuỳ chọn làm đổi kết quả (quy tắc dừng, lấy mẫu tham số), dạng dict để lưu và để tính mã lần chạy."""
    d = {"sample_params": bool(opts.sample_params),
         "max_spread": float(DEFAULT_MAX_SPREAD if opts.max_spread is None else opts.max_spread),
         "branch_lo": float(opts.branch_lo), "branch_hi": float(opts.branch_hi), "min_pause_step": int(opts.min_pause_step)}
    if opts.no_pause:   # chỉ ghi khi bật: mã lần chạy và điểm dừng cũ (không có khoá này) giữ nguyên
        d["no_pause"] = True
    return d


def fmt_pct(x):
    return f"{round(100 * x)}%"


def fmt_num(x):
    if abs(x) >= 1000:
        return f"{x:,.0f}".replace(",", ".")
    return f"{x:.3g}".replace(".", ",")


def _check_compiled(c):
    if not isinstance(c, dict) or c.get("schema") != COMPILED_SCHEMA:
        raise EngineError("File đầu vào chưa phải bản đã biên dịch, hãy chạy input-compiler/compile.py trước.")
    for k in ("start", "interventions", "hash"):
        if k not in c:
            raise EngineError(f"File đầu vào đã biên dịch thiếu mục '{k}', hãy biên dịch lại.")
    if c.get("step_unit", "month") != "month":
        raise EngineError("Engine v0 chỉ nhận bước theo tháng, hãy biên dịch lại đầu vào.")
    if input_hash(c) != c["hash"]:
        raise EngineError("File đầu vào đã biên dịch bị sửa tay hoặc hỏng (mã kiểm tra không khớp), hãy biên dịch lại bằng compile.py.")


def _agg(spec, arr, state, layout):
    """Gộp biến cấp ô (R, N) lên tỉnh (R, P) và vùng (R,)."""
    A = layout.area_ha
    M = layout.M
    agg = spec.aggregate
    if agg == "sum":
        return arr @ M, arr.sum(axis=1)
    if agg == "mean":
        w = np.broadcast_to(A, arr.shape)
    elif agg.startswith("wmean:"):
        w = state.v[agg.split(":", 1)[1]]
    else:
        raise EngineError(f"Biến '{spec.id}' có aggregate '{agg}' không hợp lệ, chỉ nhận sum, mean hoặc wmean:<biến>.")
    num, den = (arr * w) @ M, w @ M
    return num / np.maximum(den, 1e-12), (arr * w).sum(axis=1) / np.maximum(w.sum(axis=1), 1e-12)


def _pct(a):
    return np.percentile(a, [10, 50, 90], axis=0)


def _record(sim, model, layout, step):
    rec = {"step": step, "cell": {}, "province": {}, "region": {}, "world": {}}
    state = sim["state"]
    for vid, spec in model.vars.items():
        arr = state.v[vid]
        if spec.extra is not None:
            continue
        if spec.level == "cell":
            rec["cell"][vid] = _pct(arr)
            if spec.aggregate:
                p, r = _agg(spec, arr, state, layout)
                rec["province"][vid] = _pct(p)
                rec["region"][vid] = _pct(r[:, None])
        elif spec.level == "province":
            rec["province"][vid] = _pct(arr)
        elif spec.level == "region":
            rec["region"][vid] = _pct(arr)
        else:
            rec["world"][vid] = _pct(arr)
    return rec


def _member_record(sim, model, layout, step):
    state = sim["state"]
    return mem.build_record(state, model, layout, step, lambda spec, arr: _agg(spec, arr, state, layout))


def _key_aggregates(sim, model, layout):
    out = {}
    for vid, spec in model.vars.items():
        if spec.key and spec.level == "cell" and spec.aggregate:
            out[vid] = _agg(spec, sim["state"].v[vid], sim["state"], layout)[1]
    return out


def _series_frame(records, model, layout):
    cols = {"var": [], "level": [], "unit_id": [], "year_index": [], "step": [], "p10": [], "p50": [], "p90": []}
    parts = []
    for level in ("cell", "province", "region", "world"):
        vids = sorted({v for r in records for v in r[level]})
        ids = layout.unit_ids(level)
        for vid in vids:
            rs = [r for r in records if vid in r[level]]
            steps = np.array([r["step"] for r in rs])
            q = np.stack([r[level][vid] for r in rs])  # (T, 3, n)
            n = len(ids)
            T = len(rs)
            parts.append(pd.DataFrame({
                "var": vid, "level": level,
                "unit_id": np.tile(np.array(ids, dtype=object), T),
                "year_index": np.repeat(steps // 12, n).astype(np.int32),
                "step": np.repeat(steps, n).astype(np.int32),
                "p10": q[:, 0, :].reshape(-1), "p50": q[:, 1, :].reshape(-1), "p90": q[:, 2, :].reshape(-1)}))
    if not parts:
        return pd.DataFrame({k: [] for k in cols})
    return pd.concat(parts, ignore_index=True)


def _events_frame(events, layout):
    rows = {"run": [], "step": [], "year_index": [], "level": [], "unit_id": [], "kind": [],
            "severity": [], "escalated": [], "hazard": []}
    for step, batch in events:
        for e in batch:
            n = len(e["run"])
            rows["run"].append(e["run"])
            rows["step"].append(np.full(n, step))
            rows["year_index"].append(np.full(n, step // 12))
            rows["level"].append(np.array(["province"] * n, dtype=object))
            rows["unit_id"].append(np.array([layout.province_ids[u] for u in e["unit"]], dtype=object))
            rows["kind"].append(np.array([e["kind"]] * n, dtype=object))
            rows["severity"].append(e["severity"])
            rows["escalated"].append(e["escalated"])
            rows["hazard"].append(e["hazard"])
    if not rows["run"]:
        return pd.DataFrame({"run": pd.Series(dtype="int32"), "step": pd.Series(dtype="int32"),
                             "year_index": pd.Series(dtype="int32"), "level": pd.Series(dtype=object),
                             "unit_id": pd.Series(dtype=object), "kind": pd.Series(dtype=object),
                             "severity": pd.Series(dtype=float), "escalated": pd.Series(dtype=bool),
                             "hazard": pd.Series(dtype=float)})
    df = pd.DataFrame({k: np.concatenate(v) for k, v in rows.items()})
    return df.astype({"run": "int32", "step": "int32", "year_index": "int32"})


def _prefix(interventions, step):
    return sorted(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in interventions if r["step"] < step)


def _clip(arr, spec):
    if spec.range:
        lo = -np.inf if spec.range[0] is None else spec.range[0]
        hi = np.inf if spec.range[1] is None else spec.range[1]
        np.clip(arr, lo, hi, out=arr)


def run_simulation(compiled, snapshots_dir, runs=None, until=180, out_dir=None, resume=None,
                   options=None, model=None, log=print, out_root=None):
    """out_dir: thư mục kết quả; nếu để trống mà có out_root thì dùng out_root/<mã gộp của đầu vào, ảnh chụp, mô hình>."""
    opts = options or RunOptions()
    eff = effective_options(opts)
    _check_compiled(compiled)
    model = model or load_model()
    snap_name = compiled["start"]["snapshot"]
    snap = load_snapshot(Path(snapshots_dir) / snap_name)
    layout = Layout(snap)
    start_year = int(snap.meta.get("year", 0))
    notes = []
    if compiled.get("mode") == "explore":
        notes.append("Chế độ khám phá chưa hỗ trợ ở engine v0, đã chạy như chế độ kiểm chứng (thế giới ngoài vùng không dùng dữ liệu thật).")

    if resume is not None:
        ck = ckpt.load(resume)
        if ck["snapshot_hash"] != snap.hash or ck["snapshot"] != snap_name:
            raise EngineError("Điểm dừng được chạy trên ảnh chụp khác với đầu vào mới, hãy dùng đúng ảnh chụp.")
        if ck["fingerprint"] != model.fingerprint:
            raise EngineError("Bộ biến hoặc cơ chế đã đổi so với lúc lưu điểm dừng, hãy chạy lại từ đầu.")
        if runs is not None and runs != ck["runs"]:
            raise EngineError(f"Điểm dừng có {ck['runs']} lần chạy, hãy bỏ --runs hoặc đặt đúng số đó.")
        runs = ck["runs"]
        stored = ck["options"]
        for k in OPTION_KEYS:
            mine = None if (k == "max_spread" and opts.max_spread is None) else eff.get(k, False)
            if mine is not None and mine != stored.get(k, False):
                notes.append(f"Chạy tiếp dùng {k} = {stored.get(k, False)} đã lưu trong điểm dừng, không dùng giá trị mới {mine}.")
        eff = dict(stored)
        if until <= ck["step"]:
            raise EngineError(f"Số bước --until phải lớn hơn bước đã chạy ({ck['step']}), hãy tăng --until.")
        if _prefix(ck["interventions"], ck["step"]) != _prefix(compiled["interventions"], ck["step"]):
            raise EngineError(f"Đầu vào mới đổi phần đã chạy xong, chỉ được thêm hoặc sửa thao tác từ bước {ck['step']} trở đi.")
        streams = Streams(ck["seeds"])
        state = init_state(model, layout, snap, runs)
        for vid, arr in ck["state"].items():
            state.v[vid][...] = arr
        params = {mid: Params(vals) for mid, vals in ck["params"].items()}
        sim = {"state": state, "step": ck["step"], "series": ck["series"], "events": ck["events"],
               "flags": ck["flags"], "spread_limit": ck["spread_limit"], "seeds": ck["seeds"],
               "members": ck["members"], "spread_flags": list(ck.get("spread_flags", []))}
        resumed = {"checkpoint": str(resume), "step": ck["step"], "input_hash": ck["input_hash"]}
    else:
        runs = 50 if runs is None else runs
        seeds = [derive_seed(snap.hash, model.fingerprint, i) for i in range(runs)]
        streams = Streams(seeds)
        params = sample_params(model, streams, runs, sample=eff["sample_params"])
        state = init_state(model, layout, snap, runs)
        sim = {"state": state, "step": 0, "series": [], "events": [],
               "flags": np.zeros(layout.P, bool), "spread_limit": eff["max_spread"], "seeds": seeds,
               "members": [], "spread_flags": []}
        sim["series"].append(_record(sim, model, layout, 0))
        sim["members"].append(_member_record(sim, model, layout, 0))
        resumed = None

    ctx = Context(layout, runs)
    plan = LeverPlan(compiled["interventions"], model, layout, base_values(model, layout, snap))
    branch_vars = [v for v, s in model.vars.items() if s.branch_prob]
    start_step = sim["step"]
    t0 = time.time()
    reason, message, details = "until", "", {}
    no_pause = bool(eff.get("no_pause", False))
    spread_flags = sim["spread_flags"]      # khôi phục từ điểm dừng khi chạy tiếp (cờ của các đoạn trước không mất)

    while True:
        step = sim["step"]
        ctx.step = step
        for var, arr in plan.values_at(step).items():
            state.v[var][...] = arr
        for mid in model.order:
            m = model.mechs[mid]
            m.apply(state.view(m), params[mid], streams.for_mech(mid, step), ctx)
            for w in m.writes:
                a = state.v[w]
                if not np.isfinite(a).all():
                    raise EngineError(f"Cơ chế '{mid}' sinh ra số không hợp lệ ở bước {step}, hãy kiểm tra công thức của cơ chế.")
                _clip(a, model.vars[w])
        ev = ctx.drain_events()
        if ev:
            sim["events"].append((step, ev))
        sim["step"] = s = step + 1
        year_end = s % 12 == 0
        sim["members"].append(_member_record(sim, model, layout, s))
        if year_end:
            sim["series"].append(_record(sim, model, layout, s))
            if opts.progress:
                log(f"  Đã chạy tới tháng {s} ({month_label(s, start_year)}).")

        cands = []
        if branch_vars and not no_pause:
            cands, sim["flags"] = branch_check(state.v[branch_vars[0]], sim["flags"], s, eff["min_pause_step"],
                                               eff["branch_lo"], eff["branch_hi"])
        if cands:
            reason = "branch"
            names = ", ".join(prov_name(layout.province_ids[i]) for i, _ in cands)
            details = {"provinces": [layout.province_ids[i] for i, _ in cands], "p12": [p for _, p in cands]}
            pmax = max(p for _, p in cands)
            message = (f"Tạm dừng ở {month_label(s, start_year)}: xác suất bất ổn trong 12 tháng tới ở {names} "
                       f"đang khoảng {fmt_pct(pmax)}, đây là điểm rẽ nhánh. "
                       "Anh nhập thêm điều kiện rồi chạy tiếp, hoặc chạy tiếp với đầu vào cũ để máy tự bốc ngẫu nhiên.")
            break
        if year_end and s >= eff["min_pause_step"]:
            hit, var, worst = spread_check(_key_aggregates(sim, model, layout), sim["spread_limit"])
            if hit and no_pause:    # backtest: chỉ ghi cờ, không dừng, không nâng ngưỡng
                spread_flags.append({"step": s, "var": var, "spread": float(worst), "limit": float(sim["spread_limit"])})
            elif hit:
                reason = "spread"
                details = {"var": var, "spread": worst, "limit": sim["spread_limit"]}
                sim["spread_limit"] = max(sim["spread_limit"], worst) * 1.5
                message = (f"Tạm dừng ở {month_label(s, start_year)}: các lần chạy toả quá rộng "
                           f"({var_label_of(model, var)} chênh {fmt_pct(worst)} so với trung vị), kết quả xa hơn kém tin cậy. "
                           "Anh nhập thêm điều kiện rồi chạy tiếp, hoặc dừng ở đây.")
                break
        if s >= until:
            reason = "until"
            message = f"Đã chạy tới {month_label(s, start_year)} (bước {s}) như yêu cầu."
            break

    # series chỉ ghi ở đầu mỗi năm (bước chia hết cho 12): dừng giữa năm rồi chạy tiếp cho ra series y hệt chạy liền.
    # Trạng thái lúc dừng nằm trong checkpoint và key_aggregates của summary.

    keyagg = _key_aggregates(sim, model, layout)
    key_p = {}
    for vid, x in keyagg.items():
        p10, p50, p90 = np.percentile(x, [10, 50, 90])
        key_p[vid] = {"label": model.vars[vid].label, "unit": model.vars[vid].unit,
                      "p10": float(p10), "p50": float(p50), "p90": float(p90)}
    unused = plan.unused
    rid = run_id(compiled["hash"], snap.hash, model.fingerprint, runs, eff)
    phash = params_hash(params)
    if out_dir is None and out_root is not None:
        out_dir = Path(out_root) / rid
    summary = {
        "engine_version": ENGINE_VERSION,
        "input_hash": compiled["hash"],
        "intervened_vars": sorted({r["var"] for r in compiled["interventions"] if "var" in r}),
        "model_fingerprint": model.fingerprint,
        "run_id": rid,
        "out_dir": str(out_dir) if out_dir is not None else None,
        "snapshot": {"id": snap_name, "hash": snap.hash, "year": start_year,
                     "cells": layout.N, "provinces": layout.province_ids, "synthetic": bool(snap.meta.get("synthetic", False))},
        "mode": compiled.get("mode"),
        "runs": runs,
        "seeds": sim["seeds"],
        "params_sampled": eff["sample_params"],
        "options": eff,
        "params_hash": phash,
        "start_step": start_step,
        "stop_step": sim["step"],
        "until": until,
        "stop_reason": reason,
        "stop_message": message,
        "stop_details": details,
        "key_aggregates": key_p,
        "unused_levers": unused,
        "spread_flags": spread_flags,
        "notes": notes + list(model.notes) + list(ctx._notes.values()),
        "mechanism_order": list(model.order),
        "resumed_from": resumed,
        "seconds": round(time.time() - t0, 2),
    }
    if out_dir is not None:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        for old in list(out.glob("compare-*")) + list(out.glob("score.*")):   # kết quả cũ của lần chạy cũ trong cùng thư mục
            old.unlink()
        ck = {"input_hash": compiled["hash"], "snapshot": snap_name,
              "snapshot_hash": snap.hash, "fingerprint": model.fingerprint, "runs": runs, "step": sim["step"],
              "state": {k: v for k, v in state.v.items()}, "seeds": sim["seeds"], "members": sim["members"],
              "params": {m: dict(p._v) for m, p in params.items()},
              "series": sim["series"], "events": sim["events"], "flags": sim["flags"],
              "spread_limit": float(sim["spread_limit"]), "interventions": compiled["interventions"], "options": eff,
              "spread_flags": spread_flags}
        ckpt.save(out / "checkpoint.npz", ck)
        mmeta = {"run_id": rid, "input_hash": compiled["hash"], "model_fingerprint": model.fingerprint,
                 "runs": runs, "start_step": start_step, "stop_step": sim["step"],
                 "snapshot": {"id": snap_name, "hash": snap.hash, "year": start_year},
                 "interventions": compiled["interventions"], "params_hash": phash}
        ckpt.atomic_write(out / "members.npz", lambda f: mem.save(f, sim["members"], layout, model, mmeta))
        ckpt.atomic_write(out / "series.parquet", lambda f: _series_frame(sim["series"], model, layout).to_parquet(f, index=False))
        ckpt.atomic_write(out / "events.parquet", lambda f: _events_frame(sim["events"], layout).to_parquet(f, index=False))
        text = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
        ckpt.atomic_write(out / "summary.json", lambda f: f.write(text.encode("utf-8")))  # ghi cuối: dấu hiệu đã xong
    summary["_sim"] = sim
    return summary


def var_label_of(model, var):
    return model.vars[var].label if var in model.vars else var
