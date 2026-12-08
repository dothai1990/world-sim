"""Chạy engine trong tiến trình (ghi đè tham số tại chỗ) và chấm trên số thật huấn luyện.

Mục tiêu = sai số gộp ở cấp vùng + tỉnh (mức thay đổi so với lúc bắt đầu, công thức của scoring/) trên **gốc lăn** (RollingEvaluator:
bắt đầu 1991, 1993, 1995, đều chấm tới 1998), chia cho sai số của cách giữ nguyên. Chỉ đọc số thật qua truthguard: dòng đo được trực tiếp
(không nội suy), nhãn green/yellow, mọi mốc nguồn < TEST_START. Biến không có dòng nào như vậy (số dân, đất canh tác) không có tín hiệu huấn luyện.
"""
import json

import numpy as np
import pandas as pd

from engine.loader import load_model
from engine.runner import RunOptions, run_simulation, effective_options  # noqa: F401
from engine.snapshot import load_snapshot
from scoring import data as D
from scoring import score as S
from scoring.metrics import coverage_flags, qscore  # noqa: F401

from . import config as C
from .truthguard import load_truth_capped


class Evaluator:
    def __init__(self, start_year=C.TRAIN_START, input_path=None, cutoff=C.TEST_START,
                 last_year=C.TRAIN_END, truth_dir=C.TRUTH, vars_=C.TRAIN_VARS, model=None):
        self.start_year = start_year
        input_path = input_path or (C.ROOT / "inputs" / f"backtest-{start_year}.compiled.json")
        self.compiled = json.loads(input_path.read_text(encoding="utf-8"))
        self.until = (last_year - start_year + 1) * 12
        self.years = list(range(start_year, last_year + 1))
        self.model = model or load_model()
        snap_name = self.compiled["start"]["snapshot"]
        self.snap_dir = C.SNAPSHOTS
        self.snap = load_snapshot(C.SNAPSHOTS / snap_name)
        self.meta, self.cells = D.load_start_snapshot(C.SNAPSHOTS, snap_name, self.snap.hash)
        self.region_id = self.meta["region"]
        specs = D.load_var_specs(C.VARS_DIR)
        self.specs = {v: specs[v] for v in vars_}
        self.truth_levels = {}        # (var, group) -> {level: DataFrame}
        self.snap_vals = {}
        self.no_signal = []           # biến không có số thật đủ tiêu chuẩn trong cửa sổ huấn luyện của gốc này
        for v, spec in self.specs.items():
            tdf = load_truth_capped(truth_dir, v, cutoff, measured_only=True, conf=("green", "yellow"))
            if tdf is None or tdf.empty:
                continue
            self.snap_vals[v] = D.snapshot_values(self.cells, v, spec["aggregate"], self.region_id)
            for group, tg in sorted(tdf.groupby("group")):
                lv, _extra = S._build_levels(tg, spec, self.snap_vals[v], self.cells, self.region_id, start_year, [])
                scored = [df[df["year"].between(start_year, last_year)] for df in lv.values()]
                if any((df["year"] == start_year - 1).any() for df in lv.values()) and any(len(d) for d in scored):
                    self.truth_levels[(v, group)] = lv
            if not any(k[0] == v for k in self.truth_levels):
                self.no_signal.append(v)

    # ---- chạy ----
    def run(self, overrides=None, runs=8, sample=False, no_cache_model=False):
        """overrides: {(mã cơ chế, tên tham số): giá trị | (value, low, high)}. Trả về dict sim."""
        model = self.model
        saved = {}
        for (mid, name), val in (overrides or {}).items():
            p = model.mechs[mid].params[name]
            saved[(mid, name)] = dict(p)
            if isinstance(val, (tuple, list)):
                p["value"], p["low"], p["high"] = val
            else:
                p["value"] = float(val)
                p["low"] = min(p.get("low", val), val)
                p["high"] = max(p.get("high", val), val)
        try:
            opts = RunOptions(sample_params=sample, no_pause=True, progress=False)
            s = run_simulation(self.compiled, self.snap_dir, runs=runs, until=self.until, out_dir=None,
                               options=opts, model=model, log=lambda *_: None)
        finally:
            for (mid, name), p in saved.items():
                model.mechs[mid].params[name].clear()
                model.mechs[mid].params[name].update(p)
        return s["_sim"]

    def model_frame(self, sim, level, vid):
        rows = []
        for rec in sim["series"]:
            if rec["step"] == 0 or rec["step"] % 12 != 0:
                continue
            q = rec[level].get(vid)
            if q is None:
                continue
            ids = ["REG.TAY_NGUYEN"] if level == "region" else self._pids()
            for j, u in enumerate(ids):
                rows.append((u, self.start_year + rec["step"] // 12 - 1, q[0, j], q[1, j], q[2, j]))
        return pd.DataFrame(rows, columns=["unit_id", "year", "p10", "p50", "p90"])

    def _pids(self):
        return sorted(set(self.snap.provinces["province_id"]) | set(self.cells["province_id"]))

    # ---- chấm ----
    def rows(self, sim, levels=C.LEVELS):
        """Trả về DataFrame dòng chi tiết {var, group, level, ...} cho mọi (biến, nguồn, mức)."""
        out = []
        for (v, group), lv in self.truth_levels.items():
            relative = not D.is_fraction(self.specs[v])
            for level in levels:
                if level not in lv:
                    continue
                m = self.model_frame(sim, level, v)
                if m.empty:
                    continue
                df, _, _ = S._score_level(lv[level], m, self.snap_vals[v].get(level), self.start_year, self.years, relative)
                if df is None or df.empty:
                    continue
                df = df.copy()
                df["var"], df["group"], df["level"] = v, group, level
                df["den_rel"] = df["snap"].abs() if relative else df["value"].abs()   # phân số: so với mức số thật
                df["lvl_err"] = (df["p50"] - df["value"]).abs()
                out.append(df)
        return pd.concat(out, ignore_index=True) if out else pd.DataFrame()

    @staticmethod
    def summarise(df, by=("var", "group", "level")):
        recs = []
        for key, g in df.groupby(list(by)):
            recs.append({**dict(zip(by, key)), "n": len(g),
                         "q_rel": g["q"].sum() / g["den_rel"].sum(),
                         "persist_rel": g["qp"].sum() / g["den_rel"].sum(),
                         "level_rel": g["lvl_err"].sum() / g["value"].abs().sum(),
                         "coverage": float(g["inside"].mean()), "below": float(g["below"].mean()), "above": float(g["above"].mean())})
        return pd.DataFrame(recs)

    def objective(self, sim, cov_weight=0.0):
        """Sai số tương đối gộp: tổng theo biến (trọng số) của trung bình hai mức vùng/tỉnh; cộng phạt độ phủ nếu cov_weight > 0.
        Biến có hai nguồn thì lấy trung bình các nguồn."""
        df = self.rows(sim)
        if df.empty:
            return 1e9, {}
        s = self.summarise(df)
        per = s.groupby("var").apply(lambda g: g["q_rel"].mean())
        J = float(sum(C.WEIGHTS[v] * per[v] for v in per.index))
        info = {"per_var": {k: float(x) for k, x in per.items()}}
        if cov_weight:
            cov = float(df["inside"].mean())
            J += cov_weight * abs(cov - C.COVERAGE_TARGET)
            info["coverage"] = cov
        return J, info


class RollingEvaluator:
    """Gốc lăn trong giai đoạn huấn luyện: nhiều năm bắt đầu, cùng cuối cửa sổ (TRAIN_END). Dùng chung một mô hình đã nạp."""

    def __init__(self, origins=C.TRAIN_ORIGINS, last_year=C.TRAIN_END, **kw):
        self.model = load_model()
        self.origins = tuple(origins)
        self.evs = {o: Evaluator(start_year=o, last_year=last_year, model=self.model, **kw) for o in self.origins}
        self.vars = C.TRAIN_VARS

    def run(self, overrides=None, runs=8, sample=False):
        return {o: ev.run(overrides, runs=runs, sample=sample) for o, ev in self.evs.items()}

    def rows(self, sims, levels=C.LEVELS):
        out = []
        for o, ev in self.evs.items():
            df = ev.rows(sims[o], levels)
            if len(df):
                df = df.copy()
                df["origin"] = o
                out.append(df)
        return pd.concat(out, ignore_index=True) if out else pd.DataFrame()

    summarise = staticmethod(Evaluator.summarise)

    def per_var(self, df):
        """Sai số gộp mỗi biến: q_rel và persist_rel gộp qua gốc, rồi trung bình hai mức (vùng, tỉnh)."""
        s = self.summarise(df)
        g = s.groupby("var")
        return pd.DataFrame({"q_rel": g["q_rel"].mean(), "persist_rel": g["persist_rel"].mean(), "level_rel": g["level_rel"].mean(),
                             "coverage": g["coverage"].mean()})

    def objective(self, sims):
        """J = tổng theo biến của max(q_rel, sàn) / persist_rel (nhỏ hơn 1 = tốt hơn giữ nguyên). Trả (J, info)."""
        df = self.rows(sims)
        if df.empty:
            return 1e9, {}
        pv = self.per_var(df)
        J, info = 0.0, {}
        for v, r in pv.iterrows():
            ratio = max(r["q_rel"], C.FLOOR_ERR[v]) / max(r["persist_rel"], 1e-9)
            J += C.WEIGHTS[v] * ratio
            info[v] = {"q_rel": float(r["q_rel"]), "persist_rel": float(r["persist_rel"]), "ratio": float(ratio),
                       "level_rel": float(r["level_rel"]), "coverage": float(r["coverage"])}
        return float(J), info
