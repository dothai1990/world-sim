"""So hai nhánh cùng điểm bắt đầu.

    python -m compare.diff runs/<gốc> runs/<nhánh>

Ghi runs/<nhánh>/compare-<mã gốc>.json, .md và compare-<mã gốc>-map.parquet (nguyên tử, cùng đầu vào ra cùng file).
"""
import argparse
import functools
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from . import COMPARE_SCHEMA, CompareError
from . import core
from scoring import widen as W
from .load import Run, check_compatible, check_shared_streams

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
GAZETTEER = ROOT / "input-compiler" / "gazetteer.yaml"
OTHER_ID = "OTHER"
OTHER_LABEL = "Nhóm khác"
RESIDUAL_GROUP = "ETH.OTHER"   # nhóm "dân tộc khác" của ảnh chụp: luôn nằm trong Nhóm khác


# ---------- cấu hình ----------

def load_config(path=None):
    return yaml.safe_load(Path(path or HERE / "thresholds.yaml").read_text(encoding="utf-8"))


def load_indicators(path=None):
    d = yaml.safe_load(Path(path or HERE / "indicators.yaml").read_text(encoding="utf-8"))
    return list(d["indicators"])


def node_names(prefix):
    """Tên hiển thị (tên đầu tiên trong gazetteer) của các nút có mã bắt đầu bằng prefix, vd 'ETH.' hoặc 'REG.'."""
    try:
        g = yaml.safe_load(GAZETTEER.read_text(encoding="utf-8"))["nodes"]
        return {k: v["names"][0] for k, v in g.items() if k.startswith(prefix)}
    except (OSError, KeyError, yaml.YAMLError):
        return {}


def group_names():
    return node_names("ETH.")


@functools.lru_cache(maxsize=1)
def current_model():
    """Mô hình hiện tại (đọc engine/vars và engine/mechanisms một lần), dùng để lấy đồ thị đọc/ghi của cơ chế."""
    from engine.loader import load_model
    return load_model()


def r6(x):
    """Làm tròn 6 chữ số có nghĩa để file json gọn và ổn định."""
    if x is None:
        return None
    x = float(x)
    return float(f"{x:.6g}") if np.isfinite(x) else None


def lst(a):
    return [r6(x) for x in np.asarray(a, dtype=float).tolist()]


# ---------- lấy chuỗi giá trị ----------

def agg_provinces(run, spec, arr, steps):
    """arr (T,R,P) -> (T,R) theo spec: sum | mean | max | wmean:<biến>."""
    if spec == "sum":
        return arr.sum(axis=2)
    if spec == "max":
        return arr.max(axis=2)
    if spec == "mean":
        return arr.mean(axis=2)
    if spec.startswith("wmean:"):
        w = run.array("province", spec.split(":", 1)[1], steps)
        return (arr * w).sum(axis=2) / np.maximum(w.sum(axis=2), core.EPS)
    raise CompareError(f"Cách gộp '{spec}' trong indicators.yaml không hợp lệ, chỉ nhận sum, mean, max hoặc wmean:<biến>.")


def region_values(run, vid, spec, steps):
    """Chuỗi cả vùng (T,R) của biến, hoặc None nếu lần chạy không có."""
    if run.has("region", vid):
        return run.array("region", vid, steps)
    if run.has("province", vid):
        return agg_provinces(run, spec, run.array("province", vid, steps), steps)
    return None


# ---------- thẻ ----------

LEVER_RECORD_OFFSET = 1   # bản ghi bước s = trạng thái sau bước engine s-1: thao tác nhập ở bước k hiện ra ở bản ghi k+1


def entry(pr, i):
    """Một dòng của thẻ ở vị trí i; pr đã qua core.annotate."""
    return {"base_p50": r6(pr["base_p50"][i]), "branch_p50": r6(pr["branch_p50"][i]),
            "d_p10": r6(pr["d_p10"][i]), "d_p50": r6(pr["d_p50"][i]), "d_p90": r6(pr["d_p90"][i]),
            "same": int(pr["same"][i]), "n": int(pr["n"]),
            "consistent": bool(pr["consistent"][i]), "significant": bool(pr["significant"][i]),
            "clear": bool(pr["clear"][i]), "floor": r6(pr["floor"][i])}


def card_block(pr, pos, last, bounds):
    return {"last": entry(pr, pos[last]),
            "years": [dict(entry(pr, pos[b]), step=b, year_index=b // 12) for b in bounds]}


def mark_label(rec, start_year, vlabel, names):
    from engine.labels import month_label, prov_name
    op, v = rec["op"], rec.get("value")
    num = lambda x: f"{x:g}".replace(".", ",")  # noqa: E731
    if op == "scale":
        what = f"nhân {num(v)}"
    elif op == "add":
        what = f"cộng {num(v)}"
    elif op == "set":
        what = f"đặt bằng {num(v)}"
    else:
        what = f"theo chuỗi {len(rec.get('series') or [])} mốc"
    tgt = rec.get("target")
    where = ""
    if tgt and tgt != "WORLD":
        where = " ở cả vùng" if tgt.startswith("REG.") else f" ở {prov_name(tgt)}"
    elif rec.get("edges"):
        where = " (dòng chảy giữa hai nơi)"
    dur = rec.get("duration")
    last = "" if dur is None else f", kéo dài {dur} tháng"
    return f"{vlabel(rec['var'])}: {what}{where} từ tháng {rec['step']} ({month_label(rec['step'], start_year)}){last}"


def targeted_provinces(recs, provs):
    """Tỉnh mà các thao tác khác nhau nhắm riêng tới (đích là một tỉnh, hoặc vùng kèm danh sách tỉnh nhỏ hơn cả vùng)."""
    out = set()
    for r in recs:
        tgt = r.get("target") or ""
        if tgt in provs:
            out.add(tgt)
        elif tgt.startswith("REG.") and r.get("provinces") and set(r["provinces"]) < set(provs):
            out.update(p for p in r["provinces"] if p in provs)
    return sorted(out)


# ---------- chuỗi lan truyền ----------

def _lever_sign(base, branch, vid, spec, steps, start, pj=None):
    """Chiều thay đổi của đòn bẩy: dấu của trung vị chênh lệch ở bước đầu tiên từ `start` mà chênh lệch khác 0
    (pj: chỉ số tỉnh, nếu đang xét chuỗi của một tỉnh)."""
    levels = ("province", "world") if pj is not None else ("world", "region", "province")
    for level in levels:
        if base.has(level, vid) and branch.has(level, vid):
            a, b = base.array(level, vid, steps), branch.array(level, vid, steps)
            if a.ndim == 3:
                if pj is not None:
                    a, b = a[:, :, pj], b[:, :, pj]
                else:
                    a, b = agg_provinces(base, spec, a, steps), agg_provinces(base, spec, b, steps)
            d = np.median(b - a, axis=1)
            for i, s in enumerate(steps):
                if s >= start and d[i] != 0:
                    return int(np.sign(d[i]))
    return 0


def build_chain(base, branch, vids, get, kinds, roots, root_sign, graph, steps_all, pos, cfg, vlabel, vinfo):
    """Chuỗi lan truyền của một đơn vị (cả vùng hoặc một tỉnh). get(run, vid) -> (T,R) hoặc None;
    roots {đòn bẩy: bước bản ghi đầu tiên có tác động}; root_sign(vid, step) -> chiều (0 nếu không thấy thay đổi)."""
    persist = int(cfg["persist_steps"])
    first, sign = {}, {}
    for vid in vids:
        rb, rn = get(base, vid), get(branch, vid)
        if rb is None or rn is None:
            continue
        pr = core.paired(rb, rn)
        core.annotate(pr, kinds(vid), cfg, vid)
        fc = core.first_clear(pr["clear"], steps_all, persist)
        if fc is not None:
            first[vid] = fc
            sign[vid] = int(np.sign(pr["d_p50"][pos[fc]]))
    root_set = set()
    for vid, st in roots.items():
        sg = root_sign(vid, st)
        if sg is None:
            continue
        first[vid] = int(st)
        root_set.add(vid)
        sign[vid] = sg
    nodes, kept, parent = core.chain(first, graph)
    return {
        "order": [{"var": v, "label": vlabel(v), "step": first[v], "direction": sign.get(v, 0), "root": v in root_set,
                   "internal": vinfo(v).get("kind") == "hidden", "parent": parent[v]} for v in nodes],
        "edges": [dict(e, from_label=vlabel(e["from"]), to_label=vlabel(e["to"])) for e in kept],
        "persist_steps": persist,
    }


# ---------- tính toán chính ----------

def compare_runs(base, branch, cfg=None, indicators=None, model=None, widen=False):
    """Trả về (kết quả dict để ghi json, bảng bản đồ pandas)."""
    cfg = cfg or load_config()
    indicators = indicators or load_indicators()
    check_compatible(base, branch)
    R = base.runs
    common = min(base.stop_step, branch.stop_step)
    steps_all = [s for s in sorted(set(base.steps("region")) & set(branch.steps("region"))) if s <= common]
    bounds = [s for s in steps_all if s % 12 == 0 and s > 0]
    if not bounds:
        raise CompareError("Hai nhánh chưa cùng chạy được trọn một năm, nên chưa so được; hãy chạy thêm.")
    last = bounds[-1]
    start_year = base.start_year
    gnames = group_names()
    model = model or current_model()
    art = W.load() if widen else None      # TẮT mặc định: hiệu theo cặp cùng chuỗi ngẫu nhiên không cần nới; chỉ nới dải từng nhánh trong timeline

    def widened(b, vid):
        """b: {p10,p50,p90 -> mảng theo bước trong steps_all}; nới theo chân trời (năm kể từ lúc bắt đầu) khi --widen."""
        if not art:
            return b
        lead = np.ceil(np.asarray(steps_all) / 12.0)       # bước 0 có chân trời 0: dải bằng 0 ở t=0 không bị nới (w(0) = 0)
        lo, _, hi = W.apply(b["p10"], b["p50"], b["p90"], vid, lead, art)
        return {**b, "p10": lo, "p90": hi}

    def vinfo(vid):
        return branch.var_info(vid) or base.var_info(vid)

    def vlabel(vid):
        return vinfo(vid).get("label", vid)

    def kind_of(vid):
        return core.var_kind(vinfo(vid), vid, cfg)

    from engine.labels import prov_name
    provs = base.meta["unit_ids"]["province"]
    spec_of = {i["var"]: i["aggregation"] for i in indicators}

    def agg_for(vid):
        a = spec_of.get(vid)
        return cfg["province_default_aggregation"] if a in (None, "engine") else a

    pos = {s: i for i, s in enumerate(steps_all)}

    # --- thao tác khác nhau giữa hai đầu vào ---
    added, removed = core.diff_interventions(base.meta["interventions"], branch.meta["interventions"])
    changed = sorted([r["step"] for r in added + removed])
    check_shared_streams(base, branch, changed[0] if changed else common)
    unused = {(u["var"], u["step"], u["op"]) for u in branch.summary.get("unused_levers", [])}
    marks = []
    for side, recs in (("them", added), ("bo", removed)):
        for r in recs:
            marks.append({"step": r["step"], "var": r["var"], "side": side, "label": mark_label(r, start_year, vlabel, gnames),
                          "used": (r["var"], r["step"], r["op"]) not in unused})
    marks.sort(key=lambda m: (m["step"], m["var"], m["side"]))
    roots = {v: k + LEVER_RECORD_OFFSET for v, k in core.lever_roots(added, removed).items()}
    targeted = targeted_provinces(added + removed, provs)

    # --- thẻ tác động + dòng thời gian ---
    cards, timeline, skipped = [], [], []
    for ind in indicators:
        vid = ind["var"]
        rb = region_values(base, vid, ind["aggregation"], steps_all)
        rn = region_values(branch, vid, ind["aggregation"], steps_all)
        if rb is None or rn is None:
            skipped.append(vid)
            continue
        info = vinfo(vid)
        kind = kind_of(vid)
        label_prov = info.get("label", vid) + ind.get("suffix", "")
        label = label_prov + ind.get("region_suffix", "")
        pr = core.annotate(core.paired(rb, rn), kind, cfg, vid)
        card = {"var": vid, "label": label, "label_province": label_prov, "internal": info.get("kind") == "hidden",
                "unit": info.get("unit", ""), "kind": kind, "aggregation": ind["aggregation"], "native_level": ind["level"],
                "region_suffix": ind.get("region_suffix", ""), "region": card_block(pr, pos, last, bounds), "provinces": {}}
        tl = {"var": vid, "label": label, "steps": steps_all,
              "region": {"base": {k: lst(v) for k, v in widened(core.bands(rb), vid).items()},
                         "branch": {k: lst(v) for k, v in widened(core.bands(rn), vid).items()}}, "provinces": {}}
        if base.has("province", vid) and branch.has("province", vid):
            pb, pn = base.array("province", vid, steps_all), branch.array("province", vid, steps_all)
            for j, p in enumerate(provs):
                ppr = core.annotate(core.paired(pb[:, :, j], pn[:, :, j]), kind, cfg, vid)
                card["provinces"][p] = card_block(ppr, pos, last, bounds)
                tl["provinces"][p] = {"base": {k: lst(v) for k, v in widened(core.bands(pb[:, :, j]), vid).items()},
                                      "branch": {k: lst(v) for k, v in widened(core.bands(pn[:, :, j]), vid).items()}}
        cards.append(card)
        timeline.append(tl)

    # --- chuỗi lan truyền (cả vùng và từng tỉnh) ---
    graph = core.graph_edges(model.mechs, model.order)
    reg_pool = sorted((set(base.vars_at("region")) | set(base.vars_at("province"))) - {"pop.group"})
    chain = build_chain(
        base, branch, reg_pool, lambda run, v: region_values(run, v, agg_for(v), steps_all), kind_of, roots,
        lambda v, st: _lever_sign(base, branch, v, agg_for(v), steps_all, st), graph, steps_all, pos, cfg, vlabel, vinfo)
    prov_pool = sorted(set(base.vars_at("province")) - {"pop.group"})
    chain_provinces = {}
    for j, p in enumerate(provs):
        def pget(run, v, j=j):
            return run.array("province", v, steps_all)[:, :, j] if run.has("province", v) else None

        def psign(v, st, j=j):
            lever_has_province = base.has("province", v)
            sg = _lever_sign(base, branch, v, agg_for(v), steps_all, st, pj=j)
            return None if (sg == 0 and lever_has_province) else sg
        chain_provinces[p] = build_chain(base, branch, prov_pool, pget, kind_of, roots, psign, graph, steps_all, pos, cfg, vlabel, vinfo)
    top_province = _top_province(cards, provs)

    # --- theo dân tộc ---
    groups = _groups(base, branch, steps_all, bounds, pos, last, cfg, gnames, provs)

    # --- rủi ro bất ổn ---
    unrest = _unrest(base, branch, steps_all, pos, bounds, common, cfg, provs)

    # --- bản đồ ---
    map_df = _map(base, branch, bounds)

    notes = _notes(base, branch, common, cards, model, skipped, marks)

    res = {
        "schema": COMPARE_SCHEMA,
        "base": _side(base), "branch": _side(branch),
        "runs": R, "start_year": start_year, "common_step": common, "last_year_step": last,
        "last_year": start_year + last // 12 - 1, "year_steps": bounds,
        "thresholds": cfg, "marks": marks, "targeted_provinces": targeted, "top_province": top_province,
        "indicators": cards, "timeline": timeline, "chain": chain, "chain_provinces": chain_provinces,
        "groups": groups, "unrest": unrest, "widened_bands": bool(art),
        "notes": notes, "map_file": f"compare-{base.run_id}-map.parquet",
    }
    return res, map_df


def _top_province(cards, provs):
    """Tỉnh có thay đổi tương đối lớn nhất (|chênh lệch giữa| / max(|nhánh gốc|, mức tối thiểu đáng kể)) trong các chỉ số."""
    best, name = -1.0, None
    for p in provs:
        score = 0.0
        for c in cards:
            e = (c["provinces"].get(p) or {}).get("last")
            if e is None or e["base_p50"] is None:
                continue
            score = max(score, abs(e["d_p50"]) / max(abs(e["base_p50"]), e["floor"] or 0, core.EPS))
        if score > best:
            best, name = score, p
    return name


def _side(run):
    s = run.summary
    return {"run_id": s["run_id"], "input_hash": s["input_hash"], "dir": run.path.as_posix(), "stop_step": run.stop_step,
            "stop_reason": s.get("stop_reason"), "stop_message": s.get("stop_message", ""), "until": s.get("until")}


def _unrest(base, branch, steps, pos, bounds, common, cfg, provs):
    """Rủi ro bất ổn theo cặp: với mỗi tỉnh và mỗi năm, số lần chạy thêm / bớt có bất ổn, và thay đổi trung vị của
    nguy cơ mỗi tháng trung bình 12 tháng (event.unrest_hazard). Tỷ lệ riêng của từng nhánh giữ trong json."""
    R, W = base.runs, int(cfg["unrest_window_months"])
    has_h = base.has("province", "event.unrest_hazard") and branch.has("province", "event.unrest_hazard")
    if has_h:
        hb, hn = base.array("province", "event.unrest_hazard", steps), branch.array("province", "event.unrest_hazard", steps)
    out = {"window_months": W, "years": [], "units": provs, "region_label": "Cả vùng", "has_hazard": has_h}
    for b in sorted(set(bounds) | ({0} if 0 in steps else set())):
        if b + W > common:
            continue
        row = {"step": b, "year_index": b // 12, "base": {}, "branch": {}, "diff": {}, "more": {}, "fewer": {}, "hazard": {}}
        # sự kiện ở bước e dùng nguy cơ tính ở bước e, nằm trong bản ghi e+1
        win = [pos[s] for s in range(b + 1, b + W + 1)]
        for j, u in enumerate([None] + provs):
            k = "REGION" if u is None else u
            xb = core.unrest_runs(base.events, R, u, b, b + W)
            xn = core.unrest_runs(branch.events, R, u, b, b + W)
            row["base"][k], row["branch"][k] = r6(xb.mean()), r6(xn.mean())
            row["diff"][k] = r6(xn.mean() - xb.mean())
            row["more"][k], row["fewer"][k] = core.unrest_pair(xb, xn)
            if has_h:
                if u is None:
                    mb = (1.0 - np.prod(1.0 - hb[win], axis=2)).mean(axis=0)
                    mn = (1.0 - np.prod(1.0 - hn[win], axis=2)).mean(axis=0)
                else:
                    mb, mn = hb[win][:, :, j - 1].mean(axis=0), hn[win][:, :, j - 1].mean(axis=0)
                pr = core.paired(mb[None, :], mn[None, :])
                row["hazard"][k] = {"base_p50": r6(pr["base_p50"][0]), "branch_p50": r6(pr["branch_p50"][0]), "d_p50": r6(pr["d_p50"][0]),
                                    "same": int(pr["same"][0]), "n": int(pr["n"])}
        out["years"].append(row)
    return out


def _groups(base, branch, steps, bounds, pos, last, cfg, gnames, provs):
    gids = base.meta["group_ids"]
    if not (base.has("region", "pop.group") and branch.has("region", "pop.group")):
        return None
    reg_b, reg_n = base.array("region", "pop.group", steps), branch.array("region", "pop.group", steps)
    keep, pooled = core.pool_groups(gids, reg_b[0].mean(axis=0), float(cfg["pool_below_share"]))
    below = list(pooled)
    keep = [g for g in keep if g != RESIDUAL_GROUP]
    if RESIDUAL_GROUP in gids and RESIDUAL_GROUP not in pooled:
        pooled = pooled + [RESIDUAL_GROUP]
    cb, cn = core.group_columns(reg_b, gids, keep, pooled), core.group_columns(reg_n, gids, keep, pooled)
    prov_b = prov_n = None
    if base.has("province", "pop.group") and branch.has("province", "pop.group"):
        prov_b = core.group_columns(base.array("province", "pop.group", steps), gids, keep, pooled)
        prov_n = core.group_columns(branch.array("province", "pop.group", steps), gids, keep, pooled)
    out = {"threshold": float(cfg["pool_below_share"]), "pooled": pooled, "pooled_below": below,
           "pooled_labels": {x: gnames.get(x, x) for x in pooled}, "other_label": OTHER_LABEL, "items": []}
    for g in list(keep) + (["OTHER"] if pooled else []):
        pr = core.annotate(core.paired(cb[g], cn[g]), "count", cfg, "pop.group")
        start_share = float(cb[g][0].mean() / max(sum(cb[k][0].mean() for k in cb), core.EPS))
        it = {"id": OTHER_ID if g == "OTHER" else g, "label": OTHER_LABEL if g == "OTHER" else gnames.get(g, g),
              "start_share": r6(start_share), "region": card_block(pr, pos, last, bounds), "provinces": {}}
        if prov_b is not None:
            for j, p in enumerate(provs):
                ppr = core.annotate(core.paired(prov_b[g][:, :, j], prov_n[g][:, :, j]), "count", cfg, "pop.group")
                it["provinces"][p] = entry(ppr, pos[last])
        out["items"].append(it)
    return out


def _map(base, branch, bounds):
    cells = base.meta["unit_ids"]["cell"]
    frames = []
    for vid in base.vars_at("cell"):
        info = base.var_info(vid)
        if info.get("kind") != "state" or not branch.has("cell", vid):
            continue
        a, b = base.array("cell", vid, bounds), branch.array("cell", vid, bounds)   # (T, R, N)
        d = b - a
        med = np.median(d, axis=1)
        sg = np.sign(med)[:, None, :]
        share = ((np.sign(d) == sg) & (sg != 0)).sum(axis=1) / d.shape[1]
        T = len(bounds)
        frames.append(pd.DataFrame({
            "var": pd.Categorical([vid] * (T * len(cells))),
            "cell_id": np.tile(np.array(cells, dtype=object), T),
            "step": np.repeat(np.array(bounds, dtype=np.int16), len(cells)),
            "diff_p50": med.reshape(-1).astype(np.float32),
            "same_sign": share.reshape(-1).astype(np.float32)}))
    if not frames:
        return pd.DataFrame({"var": [], "cell_id": [], "step": [], "diff_p50": [], "same_sign": []})
    df = pd.concat(frames, ignore_index=True)
    df["var"] = df["var"].astype(str)
    return df


STOP_WHY = {"branch": "gặp điểm rẽ nhánh (rủi ro bất ổn ở mức khó đoán)", "spread": "các lần chạy toả quá rộng"}


def _notes(base, branch, common, cards, model, skipped, marks):
    from engine.labels import month_label
    notes = []
    for tag, run in (("gốc", base), ("này", branch)):
        reason = run.summary.get("stop_reason")
        if reason not in (None, "until"):
            notes.append(f"Nhánh {tag} dừng ở {month_label(run.stop_step, run.start_year)} (bước {run.stop_step}) "
                         f"vì {STOP_WHY.get(reason, 'đã tới điểm dừng')}.")
    if base.stop_step != branch.stop_step:
        notes.append(f"Hai nhánh dừng ở hai bước khác nhau ({base.stop_step} và {branch.stop_step}), nên chỉ so tới bước {common}; "
                     f"mốc năm cuối cùng chung là cuối năm {base.start_year + (common // 12) - 1}.")
    unclear = [c["label"] for c in cards if not c["region"]["last"]["clear"]]
    if unclear:
        notes.append("Chênh lệch chưa vừa nhất quán vừa đáng kể ở: " + "; ".join(unclear) + ". Chưa nên kết luận.")
    if any(c.get("region_suffix") for c in cards):
        notes.append("Với chỉ số ghi \"tỉnh cao nhất\", tỉnh đứng đầu có thể khác nhau giữa hai nhánh, nên chênh lệch là của tỉnh đứng đầu ở mỗi nhánh.")
    bad = [m["label"] for m in marks if not m["used"]]
    if bad:
        notes.append("Engine chưa có cơ chế dùng thao tác này nên nó chưa tác động: " + "; ".join(bad) + ".")
    if model.fingerprint != base.summary["model_fingerprint"]:
        notes.append("Mô hình hiện tại khác lúc chạy, chuỗi lan truyền dùng quan hệ đọc/ghi của mô hình hiện tại.")
    if skipped:
        notes.append("Lần chạy không ghi các chỉ số: " + ", ".join(skipped) + ".")
    return notes


# ---------- ghi file ----------

def atomic_write(path, writer):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "wb") as f:
            writer(f)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def write_outputs(branch_dir, res, map_df, md):
    d = Path(branch_dir)
    rid = res["base"]["run_id"]
    for old in list(d.glob(f"compare-{rid}.*")) + list(d.glob(f"compare-{rid}-map.*")):   # bản cũ của cùng nhánh gốc
        old.unlink()
    js = json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    atomic_write(d / f"compare-{rid}.json", lambda f: f.write(js.encode("utf-8")))
    atomic_write(d / f"compare-{rid}.md", lambda f: f.write(md.encode("utf-8")))
    atomic_write(d / res["map_file"], lambda f: map_df.to_parquet(f, index=False))
    return d / f"compare-{rid}.json", d / f"compare-{rid}.md", d / res["map_file"]


def build_parser():
    ap = argparse.ArgumentParser(prog="python -m compare.diff", description="So hai nhánh cùng điểm bắt đầu.")
    ap.add_argument("base", help="thư mục kết quả của nhánh gốc, vd runs/<mã>")
    ap.add_argument("branch", help="thư mục kết quả của nhánh cần so, vd runs/<mã>")
    ap.add_argument("--widen", action="store_true", help="nới dải p10-p90 của từng nhánh trong timeline theo calibration/widening.json (mặc định tắt; hiệu theo cặp không đổi)")
    return ap


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    a = build_parser().parse_args(argv)
    try:
        from .report import render_md, short_text
        base, branch = Run(a.base), Run(a.branch)
        res, map_df = compare_runs(base, branch, widen=a.widen)
        md = render_md(res)
        j, m, p = write_outputs(a.branch, res, map_df, md)
    except CompareError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(short_text(res))
    print(f"Đã ghi {j}, {m} và {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
