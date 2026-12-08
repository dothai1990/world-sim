"""Dựng các bảng markdown cho docs/CALIBRATION.md từ engine/mechanisms (tham số thật đang dùng) và calibration/out/*.json (không tính lại gì).

    python -m calibration.make_doc_tables > calibration/out/doc_tables.txt
"""
import json
import sys
from pathlib import Path

from engine.loader import load_model

OUT = Path(__file__).resolve().parent / "out"
ROOT = OUT.parents[1]
NAMES = {"pop.total": "Số dân", "land.forest_frac": "Độ che phủ rừng", "land.crop_frac": "Đất canh tác", "land.coffee_ha": "Diện tích cà phê"}
PARAM_MECHS = ("pop.natural_growth", "pop.migration", "land.conversion", "land.coffee_expansion", "econ.coffee_income")


def params():
    m = load_model()
    pri = json.loads((ROOT / "calibration" / "priors_v2.json").read_text(encoding="utf-8"))
    L = ["| Tham số | Giá trị | low–high | Hiệu chỉnh? | Nguồn / lý do |", "|---|---|---|---|---|"]
    for mid in PARAM_MECHS:
        for name, p in sorted(m.mechs[mid].params.items()):
            if name in ("shock_rho", "shock_w_reg") and mid != "pop.natural_growth":
                continue
            src = p["source"]
            src = src if len(src) < 230 else src[:227] + "..."
            L.append(f"| {mid}.{name} | {p['value']:.4g} | {p.get('low', p['value']):.4g}–{p.get('high', p['value']):.4g} | "
                     f"{'có' if p['calibrated'] else 'không (cố định)'} | {src} |")
    return "\n".join(L)


def results(name, levels=("region", "province", "cell")):
    t = json.loads((OUT / name).read_text(encoding="utf-8"))
    L = ["| Biến | Nguồn | Mức | Loại | n (nội suy) | Sai số thay đổi | Sai số mức | Giữ nguyên | Trong 80% thô | Sau nới | Xuất phát nội suy |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in t["rows"]:
        if r.get("skipped") or r["class"] == "all" or r["level"] not in levels:
            continue
        cw = "-" if r.get("coverage_widened") is None else f"{100 * r['coverage_widened']:.0f}%"
        L.append(f"| {NAMES[r['var']]} | {r['group'].split()[0]} | {r['level']} | {r['class']} | {r['n']} ({r.get('n_interpolated', 0)}) | {100 * r['q_rel']:.1f}% | "
                 f"{100 * r['level_rel']:.1f}% | {100 * r['persist_rel']:.1f}% | {100 * r['coverage']:.0f}% | {cw} | {'có' if r.get('baseline_interpolated') else 'không'} |")
    return "\n".join(L)


if __name__ == "__main__":
    for s in (sys.stdout,):
        s.reconfigure(encoding="utf-8")
    print("PARAMS\n" + params())
    for f in sorted(OUT.glob("*_table.json")):
        print(f"\n{f.name}\n" + results(f.name))
