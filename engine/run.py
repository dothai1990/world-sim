"""Chạy engine từ dòng lệnh.

    python -m engine.run inputs/x.compiled.json --snapshots data/snapshots --runs 50 --until 180 --out runs/<mã>/
    python -m engine.run inputs/nhanh-moi.compiled.json --snapshots data/snapshots --resume runs/<mã>/checkpoint.npz --until 240
"""
import argparse
import json
import sys
from pathlib import Path

from .errors import EngineError
from .labels import month_label, var_label
from .runner import RunOptions, fmt_num, run_simulation


def _setup_out():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except AttributeError:
            pass


def build_parser():
    ap = argparse.ArgumentParser(prog="python -m engine.run", description="Chạy mô phỏng World-Sim (engine v0).")
    ap.add_argument("compiled", help="file đầu vào đã biên dịch (.compiled.json)")
    ap.add_argument("--snapshots", required=True, help="thư mục chứa các ảnh chụp")
    ap.add_argument("--runs", type=int, default=None, help="số lần chạy trong ensemble (mặc định 50)")
    ap.add_argument("--until", type=int, default=180, help="chạy tới bước này, mỗi bước là một tháng (mặc định 180)")
    ap.add_argument("--out", default=None, help="thư mục kết quả (mặc định runs/<mã gộp của đầu vào, ảnh chụp và mô hình>)")
    ap.add_argument("--resume", default=None, help="điểm dừng checkpoint.npz để chạy tiếp một nhánh")
    ap.add_argument("--max-spread", type=float, default=None, help="mức toả tối đa của ensemble trước khi dừng (mặc định 1,0; khi chạy tiếp thì giữ giá trị đã lưu)")
    ap.add_argument("--fixed-params", action="store_true", help="dùng giá trị giữa của tham số, không lấy mẫu trong khoảng")
    ap.add_argument("--no-pause", action="store_true", help="backtest: không dừng ở điểm rẽ nhánh, độ toả chỉ ghi cờ vào summary.json (spread_flags); chạy tới --until")
    ap.add_argument("--quiet", action="store_true", help="không in tiến độ")
    return ap


def main(argv=None):
    _setup_out()
    a = build_parser().parse_args(argv)
    try:
        try:
            compiled = json.loads(Path(a.compiled).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise EngineError("Không đọc được file đầu vào, hãy kiểm tra đường dẫn và biên dịch lại bằng compile.py.")
        if a.runs is not None and a.runs < 1:
            raise EngineError("Số lần chạy --runs phải từ 1 trở lên.")
        if a.until < 1:
            raise EngineError("Số bước --until phải từ 1 trở lên.")
        opts = RunOptions(max_spread=a.max_spread, sample_params=not a.fixed_params, no_pause=a.no_pause, progress=not a.quiet)
        if not a.quiet:
            print("Đang chạy mô phỏng.")
        s = run_simulation(compiled, a.snapshots, runs=a.runs, until=a.until, out_dir=a.out, out_root="runs", resume=a.resume, options=opts)
    except EngineError as e:
        print(str(e), file=sys.stderr)
        return 1
    out = s["out_dir"]
    year = s["snapshot"]["year"]
    print(f"Đã chạy {s['runs']} lần, từ bước {s['start_step']} tới bước {s['stop_step']} ({month_label(s['stop_step'], year)}).")
    print(s["stop_message"])
    for vid, k in s["key_aggregates"].items():
        print(f"  {k['label']}: {fmt_num(k['p50'])} (p10 {fmt_num(k['p10'])}, p90 {fmt_num(k['p90'])}) {k['unit']}")
    if s["unused_levers"]:
        names = sorted({var_label(u["var"]) for u in s["unused_levers"]})
        print(f"Chưa dùng {len(s['unused_levers'])} thao tác vì engine v0 chưa có cơ chế cho: {', '.join(names)}.")
    for n in s["notes"]:
        print(n)
    print(f"Kết quả ở: {out}")
    if s["stop_reason"] != "until":
        print(f"Chạy tiếp: python -m engine.run <đầu vào> --snapshots {a.snapshots} --resume {Path(out) / 'checkpoint.npz'} --until <bước>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
