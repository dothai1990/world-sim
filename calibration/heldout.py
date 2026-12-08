"""Chạy backtest cuối (CLI engine R=30, --no-pause) và lập bảng sai số: huấn luyện (gốc lăn @1991/@1993/@1995) hoặc kiểm tra giữ lại (@1999).

    python -m calibration.heldout --which train --start 1991 --runs 30
    python -m calibration.peek                      # KIỂM TRA GIỮ LẠI: chỉ dùng peek.py (chặn trùng năm, đăng ký trước, ghi nhật ký); `--which test` ở đây bị từ chối

Chỉ chạy sau khi tham số đã khoá (finalize). Bảng huấn luyện đọc số thật qua `truthguard` với cutoff = TEST_START (bỏ cả dòng nội suy có mốc từ TEST_START trở đi),
nên người phát triển không thấy số của cửa sổ kiểm tra. Chỉ peek.py được truyền hàm đọc số thật riêng (`truth_loader`) vào `table()`.
Mỗi dòng có thêm: số dòng đo trực tiếp và nội suy, điểm xuất phát có bị nội suy không (anchor), độ phủ trước và sau khi nới dải (calibration/widening.json).
Hai thước đo: (1) q_rel = tổng qscore của MỨC THAY ĐỔI / tổng mức nền (đếm: số ảnh chụp bắt đầu, như scoring; tỷ lệ 0-1: mức số thật),
(2) level_rel = tổng |p50 - số thật| / tổng số thật, trên MỨC. persist_rel = giữ nguyên trạng thái bắt đầu, cùng thước đo (1).
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

from scoring import data as D
from scoring import score as S
from scoring import widen as W

from . import config as C
from .search import _atomic_json
from .truthguard import load_truth_capped

LEVELS = ("region", "province", "cell")
MAIN = ("green", "yellow")


def run_cli(which, runs, start=None, last=None, score=True):
    start = start or (C.TEST_START if which == "test" else C.TRAIN_START)
    inp = C.ROOT / "inputs" / f"backtest-{start}.compiled.json"
    last = last or (C.TEST_END if which == "test" else C.TRAIN_END)
    until = (last - start + 1) * 12
    cmd = [sys.executable, "-m", "engine.run", str(inp), "--snapshots", str(C.SNAPSHOTS), "--runs", str(runs),
           "--until", str(until), "--no-pause", "--quiet"]
    r = subprocess.run(cmd, cwd=C.ROOT, capture_output=True, text=True, encoding="utf-8", env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    if r.returncode:
        raise RuntimeError(r.stderr)
    m = re.search(r"Kết quả ở: (.+)", r.stdout)
    run_dir = Path(m.group(1).strip())
    run_dir = run_dir if run_dir.is_absolute() else C.ROOT / run_dir
    if not score:
        return run_dir
    s = subprocess.run([sys.executable, "-m", "scoring.score", str(run_dir)], cwd=C.ROOT, capture_output=True, text=True,
                       encoding="utf-8", env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    if s.returncode:
        raise RuntimeError(s.stderr)
    return run_dir


def default_truth_loader(var):
    """Số thật huấn luyện: qua truthguard với cutoff = TEST_START (bỏ dòng có mốc nguồn từ TEST_START trở đi, kể cả dòng nội suy năm < TEST_START)."""
    return load_truth_capped(C.TRUTH, var, C.TEST_START)


def table(run_dir, vars_=C.TARGET_VARS, widening=True, truth_loader=None):
    """Bảng sai số của một thư mục kết quả. truth_loader(var) -> DataFrame số thật; mặc định `default_truth_loader` (có chặn anchor, dùng cho bảng huấn luyện)."""
    truth_loader = truth_loader or default_truth_loader
    run_dir = Path(run_dir)
    summ = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    snap = summ["snapshot"]
    start = int(snap["year"])
    meta, cells = D.load_start_snapshot(C.SNAPSHOTS, snap["id"], snap.get("hash"))
    region_id = meta["region"]
    series = pd.read_parquet(run_dir / "series.parquet")
    stop = int(summ["stop_step"])
    years = [start + s // 12 - 1 for s in sorted({int(s) for s in series["step"].unique() if s % 12 == 0 and 12 <= s <= stop})]
    specs = D.load_var_specs(C.VARS_DIR)
    art = W.load() if widening else None
    rows = []
    for v in vars_:
        spec = specs[v]
        relative = not D.is_fraction(spec)
        tdf = truth_loader(v)
        if tdf is None:
            continue
        sv = D.snapshot_values(cells, v, spec["aggregate"], region_id)
        sub = series[series["var"] == v]
        for group, tg in sorted(tdf.groupby("group")):
            notes = []
            lv, extra = S._build_levels(tg, spec, sv, cells, region_id, start, notes)
            if not any((df["year"] == start - 1).any() for df in lv.values()):
                rows.append({"var": v, "group": group, "level": "-", "class": "-", "skipped": "nguồn không có số năm trước khi bắt đầu"})
                continue
            for level in LEVELS:
                if level not in lv:
                    continue
                m = sub[(sub["level"] == level) & (sub["step"] % 12 == 0) & (sub["step"] >= 12)].copy()
                if m.empty:
                    continue
                m["year"] = start + m["step"] // 12 - 1
                cols = ["unit_id", "year", "p10", "p50", "p90"]
                m_in = m[cols].copy()
                if art and level in ("region", "province") and W.trained(art, v):
                    # dải nới theo chân trời (p50 giữ nguyên nên sai số mức không đổi); biến chưa huấn luyện và cấp ô không nới
                    m_in["p10w"], _, m_in["p90w"] = W.apply(m_in["p10"], m_in["p50"], m_in["p90"], v, (m_in["year"] - start + 1).to_numpy(), art)
                df, _, gap = S._score_level(lv[level], m_in, sv.get(level), start, years, relative)
                if df is None or df.empty:
                    continue
                df["den_rel"] = df["snap"].abs() if relative else df["value"].abs()
                df["lvl_err"] = (df["p50"] - df["value"]).abs()
                # main = green/yellow VÀ không nội suy xuyên cửa sổ (điểm xuất phát và giá trị đều đo được); còn lại = reference
                okmask = df["conf"].isin(MAIN) & ~df["interp_window"] & ~df["baseline_interp"]
                for cls, g in (("main", df[okmask]), ("reference", df[~okmask]), ("all", df)):
                    if g.empty:
                        continue
                    rec = {"var": v, "group": group, "level": level, "class": cls, "n": int(len(g)), "units": int(g["unit_id"].nunique()),
                           "years": sorted(int(y) for y in g["year"].unique()),
                           "q_rel": float(g["q"].sum() / g["den_rel"].sum()), "persist_rel": float(g["qp"].sum() / g["den_rel"].sum()),
                           "level_rel": float(g["lvl_err"].sum() / g["value"].abs().sum()),
                           "coverage": float(g["inside"].mean()), "below": float(g["below"].mean()), "above": float(g["above"].mean()),
                           "level_gap_rel": None if gap["rel"] is None else float(gap["rel"]),
                           "n_interpolated": int(g["interp_window"].sum()), "baseline_interpolated": bool(g["baseline_interp"].any()),
                           "n_measured": int((~g["interp_window"]).sum()),
                           "coverage_widened": float(g["inside_w"].mean()) if "inside_w" in g else None,
                           "q_rel_widened": float(g["qw"].sum() / g["den_rel"].sum()) if "qw" in g else None}
                    tr = g[g["qt"].notna()]
                    rec["trend_rel"] = float(tr["qt"].sum() / tr["den_rel"].sum()) if len(tr) else None
                    rec["q_rel_trend_subset"] = float(tr["q"].sum() / tr["den_rel"].sum()) if len(tr) else None
                    rec["n_pairs"] = int(len(g))
                    rec["n_inside_raw"] = int(g["inside"].sum())
                    rec["n_inside_widened"] = int(g["inside_w"].sum()) if "inside_w" in g else None
                    if extra:
                        rec["scaled_from"] = extra.get("scaled_from")
                    if level == "region" and cls == "all":
                        rec["by_year"] = {int(r.year): {"truth": float(r.value), "p50": float(r.p50), "p10": float(r.p10), "p90": float(r.p90),
                                                       "snap": float(r.snap), "anchor": float(r.anchor), "conf": r.conf}
                                          for r in g.itertuples()}
                    rows.append(rec)
    return {"run_dir": str(run_dir), "run_id": summ["run_id"], "start": start, "years": years, "runs": summ["runs"],
            "stop_reason": summ["stop_reason"], "options": summ["options"], "spread_flags": summ.get("spread_flags", []), "rows": rows}


def render_md(t, title):
    pct = lambda x: f"{100 * x:.1f}%"
    L = [f"## {title}", "", f"Chạy {t['runs']} lần, bắt đầu @{t['start']}, chấm năm {t['years'][0]}–{t['years'][-1]}, dừng: {t['stop_reason']}, cờ toả: {len(t['spread_flags'])}.", "",
         "| Biến | Nguồn | Mức | Loại | n (nội suy) | q_rel (thay đổi) | giữ nguyên | level_rel (mức) | trong 80% thô | trong 80% sau nới | xuất phát nội suy |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in t["rows"]:
        if r.get("skipped"):
            L.append(f"| {r['var']} | {r['group'].split()[0]} | - | - | - | không chấm: {r['skipped']} | | | |")
            continue
        if r["class"] == "all":
            continue
        cw = "-" if r.get("coverage_widened") is None else pct(r["coverage_widened"])
        L.append(f"| {r['var']} | {r['group'].split()[0]} | {r['level']} | {r['class']} | {r['n']} ({r.get('n_interpolated', 0)}) | {pct(r['q_rel'])} | {pct(r['persist_rel'])} | {pct(r['level_rel'])} | {pct(r['coverage'])} | {cw} | {'có' if r.get('baseline_interpolated') else 'không'} |")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--which", choices=["test", "train"], required=True)
    ap.add_argument("--start", type=int, default=None, help="năm bắt đầu (train: 1991/1993/1995)")
    ap.add_argument("--runs", type=int, default=30)
    ap.add_argument("--label", default="")
    ap.add_argument("--run-dir", default=None, help="chấm lại một thư mục đã chạy (không tính là lần chạy mới)")
    a = ap.parse_args(argv)
    if a.which == "test":
        print("Kiểm tra giữ lại chỉ chạy và chấm bằng `python -m calibration.peek` (chặn trùng năm, đăng ký trước, ghi nhật ký).", file=sys.stderr)
        return 2
    run_dir = Path(a.run_dir) if a.run_dir else run_cli(a.which, a.runs, a.start)
    t = table(run_dir)
    tag = a.label.replace(" ", "_") or (f"start{a.start}" if a.start else "final")
    _atomic_json(C.OUT / f"{a.which}_{tag}_table.json", t)
    md = render_md(t, f"{a.which} {a.label}")
    (C.OUT / f"{a.which}_{tag}_table.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
