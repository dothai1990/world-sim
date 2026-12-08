"""Nhìn kiểm tra giữ lại: chạy engine cho một cửa sổ kiểm tra, chấm điểm theo ngưỡng đã đăng ký trước, và GHI NHẬT KÝ. Đây là mã DUY NHẤT được đọc kho số thật niêm phong.

    python -m calibration.preregister                     # trước: đăng ký dấu vân tay mô hình, mã băm tham số, nới dải (calibration/preregister.yaml)
    python -m calibration.peek --start 2010 --end 2019    # nhìn một lần; --label "..." tuỳ chọn
    python -m calibration.peek --start 2010 --end 2019 --run-dir runs/<mã>   # chấm lại thư mục đã chạy (lần chạy dở dang hoặc lập lại bảng sau khi sửa mã chấm)

Quy ước:
- Nhật ký calibration/out/peeks.jsonl, mỗi lần nhìn ghi HAI dòng: "intent" (TRƯỚC khi chạy engine: dấu vân tay mô hình, mã băm tham số, mã băm nới dải, mã băm và nội dung ngưỡng)
  rồi "result" (sau khi chấm: run_id, kết luận theo ngưỡng). Dòng cũ không có "kind" là một lần nhìn đã xong. Dòng "retable" (chấm lại thư mục đã xem) không tính là nhìn mới.
- Chặn theo CÁC NĂM CHẤM, không theo khoá nào của dòng nhật ký: nếu các năm chấm của lần này giao với các năm chấm của BẤT KỲ dòng nào trước đó (mọi bản hiệu chỉnh, kể cả dòng bản đầu không có
  khoá "calib" và các dòng chỉ có "intent" chưa có "result") thì từ chối (mã thoát 2). Không còn cờ bỏ qua.
- Từ chối nếu chưa đăng ký trước, nếu dấu vân tay/mã băm hiện tại khác phần đã đăng ký, hoặc các năm chấm nằm ngoài cửa sổ đã đăng ký (calibration/preregister.yaml).
- Số thật các năm từ `sealed_from` (calibration/sealed.yaml) trở đi đọc từ data/sealed/truth/, các năm trước đó từ data/truth/. Không mã nào khác được đọc hoặc nhắc tới kho này (có test).
- Ngoài bảng thường, thêm bảng "mốc đo đầu tiên" (so số đo với số đo) cho nguồn mà số thật năm (bắt đầu - 1) là nội suy.
"""
import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

import numpy as np
import pandas as pd

from engine import members as mem
from scoring import data as D
from scoring import score as S
from scoring.metrics import qscore

from . import config as C
from . import heldout as H
from . import preregister as PR
from .search import _atomic_json
from .truthguard import load_truth_capped

CALIB = "v2"
PEEKS = C.OUT / "peeks.jsonl"
SEALED_TRUTH = C.ROOT / "data" / "sealed" / "truth"
LEGACY_WINDOW = (1999, 2005)        # dòng nhật ký cũ không ghi năm chấm: cùng cửa sổ 1999-2005 (docs/CALIBRATION.md mục 9)


def read_peeks(path=None):
    p = Path(path) if path else PEEKS
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def entry_years(e):
    """Tập năm chấm của một dòng nhật ký. Dòng cũ: không có năm thì coi là cửa sổ 1999-2005 (có `start` thì từ `start` tới 2005)."""
    if e.get("scored_years"):
        return {int(y) for y in e["scored_years"]}
    if e.get("start") is not None:
        end = int(e["end"]) if e.get("end") is not None else LEGACY_WINDOW[1]
        return set(range(int(e["start"]), end + 1))
    return set(range(LEGACY_WINDOW[0], LEGACY_WINDOW[1] + 1))


def looks(entries):
    """Các dòng tính là một lần nhìn (intent, result, dòng cũ): mọi dòng trừ 'retable'."""
    return [e for e in entries if e.get("kind") != "retable"]


def overlapping(years, entries, ignore_intent=None):
    ys = set(years)
    skip = lambda e: ignore_intent is not None and ignore_intent in (e.get("id"), e.get("intent"))
    return [e for e in looks(entries) if not skip(e) and entry_years(e) & ys]


def open_intents(entries):
    done = {e.get("intent") for e in entries if e.get("kind") == "result"}
    return [e for e in entries if e.get("kind") == "intent" and e["id"] not in done]


def append_line(rec, path=None):
    p = Path(path) if path else PEEKS
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def sealed_config():
    """(sealed_from, sealed_to) từ calibration/sealed.yaml."""
    import yaml
    cfg = yaml.safe_load(D.HOLDOUT_CONFIG.read_text(encoding="utf-8")) or {}
    return int(cfg["sealed_from"]), int(cfg.get("sealed_to", cfg["sealed_from"]))


def make_truth_loader(sealed_dir=None, sealed_from=None):
    """Số thật cho kiểm tra: các năm < sealed_from từ data/truth, các năm >= sealed_from CHỈ từ kho niêm phong (không lẫn dòng nào từ data/truth)."""
    sealed_dir = Path(sealed_dir) if sealed_dir else SEALED_TRUTH
    sealed_from = sealed_from if sealed_from is not None else D.holdout_start()

    def load(var):
        base = load_truth_capped(C.TRUTH, var, None)
        if sealed_from is None:
            return base
        parts = []
        if base is not None:
            parts.append(base[base["year"] < sealed_from])
        sd = D.load_truth(sealed_dir, var)
        if sd is not None:
            parts.append(sd[sd["year"] >= sealed_from])
        return pd.concat(parts, ignore_index=True) if parts else None
    return load


def measured_baseline_table(run_dir, vars_=("pop.total", "land.crop_frac"), truth_loader=None):
    """Bảng 'mốc đo đầu tiên' cho biến có số thật năm (bắt đầu - 1) là nội suy. Trả về danh sách dòng."""
    run_dir = Path(run_dir)
    summ = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    start = int(summ["snapshot"]["year"])
    meta, cells = D.load_start_snapshot(C.SNAPSHOTS, summ["snapshot"]["id"], summ["snapshot"].get("hash"))
    region_id = meta["region"]
    mm, arrs = mem.load(run_dir / "members.npz")
    specs = D.load_var_specs(C.VARS_DIR)
    out = []
    for v in vars_:
        spec = specs[v]
        relative = not D.is_fraction(spec)
        tdf = truth_loader(v) if truth_loader else load_truth_capped(C.TRUTH, v, None)
        if tdf is None:
            continue
        sv = D.snapshot_values(cells, v, spec["aggregate"], region_id)
        for group, tg in sorted(tdf.groupby("group")):
            lv, _ = S._build_levels(tg, spec, sv, cells, region_id, start, [])
            for level in ("region", "province"):
                if level not in lv:
                    continue
                t = lv[level]
                base_row = t[t["year"] == start - 1]
                if base_row.empty or (base_row["anchor_lo"] == base_row["anchor_hi"]).all():
                    continue                        # điểm xuất phát đã là số đo: bảng thường đã đủ
                meas = t[(t["anchor_lo"] == t["anchor_hi"]) & (t["year"] >= start)]
                if meas.empty:
                    continue
                B = int(meas["year"].min())
                key = f"{level}|{v}"
                if key not in arrs:
                    continue
                a = arrs[key]                       # (T, R) hoặc (T, R, P)
                steps = mm["steps"][level]
                units = [region_id] if level == "region" else mm["unit_ids"]["province"]
                if a.ndim == 2:
                    a = a[:, :, None]
                sidx = {s: i for i, s in enumerate(steps)}
                sB = (B - start + 1) * 12
                recs = []
                for Y in sorted(int(y) for y in meas["year"].unique() if y > B):
                    sY = (Y - start + 1) * 12
                    if sY not in sidx or sB not in sidx:
                        continue
                    d = a[sidx[sY]] - a[sidx[sB]]            # (R, P)
                    for j, u in enumerate(units):
                        tr = meas[(meas["unit_id"] == u)]
                        yv, bv = tr.loc[tr["year"] == Y, "value"], tr.loc[tr["year"] == B, "value"]
                        if yv.empty or bv.empty:
                            continue
                        dy = float(yv.iloc[0] - bv.iloc[0])
                        p10, p50, p90 = np.percentile(d[:, j], [10, 50, 90])
                        # qscore chuẩn của scoring (pinball ở 0,1/0,5/0,9)
                        qv = float(qscore(dy, p10, p50, p90))
                        base_level = abs(float(bv.iloc[0]))
                        recs.append({"unit": u, "year": Y, "dy": dy, "p10": float(p10), "p50": float(p50), "p90": float(p90), "q": qv,
                                     "qp": abs(dy), "base": base_level, "inside": bool(p10 <= dy <= p90)})
                if not recs:
                    continue
                r = pd.DataFrame(recs)
                den = r["base"].sum() if relative else len(r)
                out.append({"var": v, "group": group, "level": level, "baseline_year": B, "years": sorted(int(y) for y in r["year"].unique()),
                            "n": int(len(r)), "q_rel": float(r["q"].sum() / den), "persist_rel": float(r["qp"].sum() / den),
                            "coverage": float(r["inside"].mean()),
                            "by_year": ({int(y): {"truth_change": float(g["dy"].iloc[0]), "p10": float(g["p10"].iloc[0]),
                                                  "p50": float(g["p50"].iloc[0]), "p90": float(g["p90"].iloc[0]), "base": float(g["base"].iloc[0])}
                                         for y, g in r.groupby("year")} if level == "region" else None)})
    return out


def render_measured_md(rows):
    pct = lambda x: f"{100 * x:.1f}%"
    L = ["## Mốc đo đầu tiên (chỉ so số đo được với nhau)", "",
         "| Biến | Nguồn | Mức | Mốc xuất phát | Năm chấm | n | Sai số thay đổi | Giữ nguyên | Trong 80% (thô) |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['var']} | {r['group'].split()[0]} | {r['level']} | {r['baseline_year']} | {r['years'][0]}–{r['years'][-1]} | {r['n']} | "
                 f"{pct(r['q_rel'])} | {pct(r['persist_rel'])} | {pct(r['coverage'])} |")
    return "\n".join(L) + "\n"


def main(argv=None, loader=None):
    ap = argparse.ArgumentParser(description="Nhìn kiểm tra giữ lại (chặn trùng năm với mọi lần nhìn trước, đăng ký trước, ghi nhật ký).")
    ap.add_argument("--start", type=int, default=None, help="năm bắt đầu (mặc định: đầu cửa sổ đã đăng ký)")
    ap.add_argument("--end", type=int, default=None, help="năm cuối được chấm (mặc định: cuối cửa sổ đã đăng ký)")
    ap.add_argument("--runs", type=int, default=30)
    ap.add_argument("--label", default="")
    ap.add_argument("--run-dir", default=None, help="chấm lại thư mục đã chạy: hoàn tất một lần nhìn dở dang (có dòng intent, chưa có result) hoặc lập lại bảng của lần đã xong")
    a = ap.parse_args(argv)
    cfg = PR.load()
    win = cfg.get("window", {})
    start = a.start if a.start is not None else int(win.get("start", C.TEST_START))
    end = a.end if a.end is not None else int(win.get("end", start))
    if start < C.TEST_START:
        print(f"Năm bắt đầu kiểm tra phải >= {C.TEST_START}.", file=sys.stderr)
        return 2
    if end < start:
        print("Năm cuối phải không nhỏ hơn năm bắt đầu.", file=sys.stderr)
        return 2
    years = list(range(start, end + 1))
    entries = read_peeks()
    resume = retable = None
    summ_prev = None
    if a.run_dir:
        summ_prev = json.loads((Path(a.run_dir) / "summary.json").read_text(encoding="utf-8"))
        rid = summ_prev["run_id"]
        done = [e for e in entries if e.get("kind") == "result" and e.get("run_id") == rid] or [e for e in entries if e.get("kind") is None and e.get("run_id") == rid]
        if done:
            retable = done[-1]
        else:
            cand = [e for e in open_intents(entries) if e.get("start") == start and e.get("end") == end]
            if not cand:
                print("Từ chối: thư mục này không thuộc lần nhìn nào đã xong hay đang dở dang (không có dòng intent khớp năm chấm).", file=sys.stderr)
                return 2
            resume = cand[-1]
            if summ_prev.get("model_fingerprint") != resume.get("model_fingerprint"):
                print("Từ chối: dấu vân tay mô hình của thư mục này khác với dòng intent đã ghi.", file=sys.stderr)
                return 2
    prev = overlapping(years, entries, ignore_intent=resume["id"] if resume else None)
    if prev and not retable:
        runs_ = ", ".join(sorted({str(p.get("run_id") or p.get("id")) for p in prev}))
        print(f"Từ chối: các năm chấm {start}-{end} trùng với các năm chấm của {len(prev)} lần nhìn trước (run/mã {runs_}). "
              "Nhìn lại cùng năm làm số kiểm tra hết giá trị; cửa sổ mới phải không giao với mọi lần nhìn trước.", file=sys.stderr)
        return 2
    now = PR.current(cfg=cfg)
    if not retable:
        bad = PR.mismatches(cfg, now)
        w0, w1 = win.get("start"), win.get("end")
        if w0 is None or start < int(w0) or end > int(w1):
            bad.append(f"các năm chấm {start}-{end} nằm ngoài cửa sổ đã đăng ký ({w0}-{w1})")
        if bad:
            print("Từ chối: " + "; ".join(bad) + ".", file=sys.stderr)
            return 2
    sealed_from, _ = sealed_config()
    loader = loader or make_truth_loader(sealed_from=sealed_from)
    label = a.label or f"peek {len(looks(entries)) + 1}"
    if retable:
        run_dir = Path(a.run_dir)
        intent_id = retable.get("intent") or retable.get("id")
    elif resume:
        run_dir, intent_id = Path(a.run_dir), resume["id"]
        if end < sealed_from:
            H_score(run_dir)
    else:
        intent_id = uuid.uuid4().hex[:12]
        # DÒNG INTENT ghi và đồng bộ ra đĩa TRƯỚC khi chạy engine: nếu engine hoặc khâu chấm lỗi giữa chừng thì lần nhìn vẫn được tính.
        append_line({"kind": "intent", "id": intent_id, "time": time.strftime("%Y-%m-%d %H:%M"), "calib": CALIB, "start": start, "end": end, "scored_years": years,
                     "label": label, "runs": a.runs, **now, "bars": cfg["bars"], "window": cfg["window"]})
        run_dir = Path(a.run_dir) if a.run_dir else H.run_cli("test", a.runs, start, last=end, score=end < sealed_from)
    t = H.table(run_dir, truth_loader=loader)
    summ = json.loads((Path(run_dir) / "summary.json").read_text(encoding="utf-8"))
    mb = measured_baseline_table(run_dir, truth_loader=loader)
    verdict = PR.evaluate(t["rows"], cfg["bars"])
    t["measured_baseline"], t["verdict"] = mb, verdict
    tag = f"peek_{start}" + (f"_{a.label.replace(' ', '_')}" if a.label else "") + ("_retable" if retable else "")
    _atomic_json(C.OUT / f"{tag}_table.json", t)
    md = H.render_md(t, f"kiểm tra giữ lại @{start} ({a.label or 'peek'})") + "\n" + (render_measured_md(mb) if mb else "") + "\n" + PR.render_verdict(verdict)
    (C.OUT / f"{tag}_table.md").write_text(md, encoding="utf-8")
    prereg_ok = summ.get("model_fingerprint") == now["model_fingerprint"]
    append_line({"kind": "retable" if retable else "result", "intent": intent_id, "time": time.strftime("%Y-%m-%d %H:%M"), "calib": CALIB, "start": start, "end": end,
                 "scored_years": years, "label": label, "run_id": t["run_id"], "runs": t["runs"], "params_hash": summ.get("params_hash"),
                 "model_fingerprint": summ.get("model_fingerprint"), "prereg_match": bool(prereg_ok), "pass": verdict["pass"]})
    print(md)
    if not prereg_ok:
        print("CẢNH BÁO: dấu vân tay mô hình của lần chạy khác với phần đã đăng ký.", file=sys.stderr)
    print(f"Đã ghi {C.OUT / (tag + '_table.md')} và dòng nhật ký trong {PEEKS}")
    return 0


def H_score(run_dir):
    import subprocess
    subprocess.run([sys.executable, "-m", "scoring.score", str(run_dir)], cwd=C.ROOT, check=True, capture_output=True)


if __name__ == "__main__":
    sys.exit(main())
