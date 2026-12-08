"""Giá trị từng lần chạy (không chỉ phân vị), để so hai nhánh theo cặp (SPEC D16). Hợp đồng: ENGINE-CONTRACT mục 5.

Một bản ghi theo bước: {"step", "cell", "province", "region", "world"} mỗi mức là {biến: mảng float32 (R, ...)}.
- Cấp vùng, tỉnh, thế giới: ghi ở mọi bước. Cấp ô: chỉ ở các bước chia hết cho 12.
- Số dân từng nhóm dân tộc ("pop.group" = pop.total x pop.group_share) ở cấp tỉnh (R, P, G) và vùng (R, G).
- File members.npz là npz nén, không dùng pickle: mảng số và một chuỗi JSON `meta`.
"""
import json

import numpy as np

from .errors import EngineError

MEMBERS_SCHEMA = "wsim-members/0.1"
SEP = "|"
LEVELS = ("cell", "province", "region", "world")
GROUP_VAR = "pop.group"
CELL_EVERY = 12


def build_record(state, model, layout, step, agg):
    """Chụp giá trị từng lần chạy ở bước `step`. agg(spec, arr) -> (tỉnh (R,P), vùng (R,)) cho biến cấp ô."""
    rec = {"step": step, "cell": {}, "province": {}, "region": {}, "world": {}}
    cells = step % CELL_EVERY == 0
    f32 = np.float32
    for vid, spec in model.vars.items():
        if spec.extra is not None or spec.kind == "static":
            continue
        arr = state.v[vid]
        if spec.level == "cell":
            if cells:
                rec["cell"][vid] = arr.astype(f32)
            if spec.aggregate:
                p, r = agg(spec, arr)
                rec["province"][vid] = p.astype(f32)
                rec["region"][vid] = r.astype(f32)
        elif spec.level == "province":
            rec["province"][vid] = arr.astype(f32)
        elif spec.level == "region":
            rec["region"][vid] = arr[:, 0].astype(f32)
        else:
            rec["world"][vid] = arr[:, 0].astype(f32)
    if "pop.total" in state.v and "pop.group_share" in state.v:
        gp = state.v["pop.total"][:, :, None] * state.v["pop.group_share"]  # (R, N, G)
        prov = np.einsum("rng,np->rpg", gp, layout.M)
        rec["province"][GROUP_VAR] = prov.astype(f32)
        rec["region"][GROUP_VAR] = prov.sum(axis=1).astype(f32)
    return rec


def pack(records):
    """Danh sách bản ghi -> (mảng {khoá: (T, R, ...)}, {mức: [bước]})."""
    arrays, steps = {}, {}
    for level in LEVELS:
        recs = [r for r in records if r[level]]
        steps[level] = [r["step"] for r in recs]
        for vid in sorted({v for r in recs for v in r[level]}):
            arrays[f"{level}{SEP}{vid}"] = np.stack([r[level][vid] for r in recs if vid in r[level]])
    return arrays, steps


def unpack(arrays, steps):
    """Ngược lại của pack: dựng lại danh sách bản ghi theo thứ tự bước."""
    by_step = {}
    for key, a in arrays.items():
        level, vid = key.split(SEP, 1)
        for t, s in enumerate(steps[level]):
            by_step.setdefault(s, {"step": s, "cell": {}, "province": {}, "region": {}, "world": {}})[level][vid] = a[t]
    return [by_step[s] for s in sorted(by_step)]


def save(path_or_file, records, layout, model, meta_extra):
    """Ghi members.npz (nén). meta_extra: run_id, input_hash, interventions, snapshot, ... (các trường thường)."""
    arrays, steps = pack(records)
    vars_meta = {}
    for key in arrays:
        level, vid = key.split(SEP, 1)
        if vid == GROUP_VAR:
            vars_meta[vid] = {"label": "Số dân từng dân tộc", "unit": "người", "kind": "state"}
            continue
        sp = model.vars[vid]
        vars_meta.setdefault(vid, {"label": sp.label, "unit": sp.unit, "kind": sp.kind,
                                   "level": sp.level, "aggregate": sp.aggregate, "range": sp.range,
                                   "exogenous": sp.exogenous})
    meta = dict(meta_extra)
    meta.update({
        "schema": MEMBERS_SCHEMA, "steps": steps, "vars": vars_meta, "group_ids": list(layout.group_ids),
        "unit_ids": {lv: layout.unit_ids(lv) for lv in LEVELS}, "dtype": "float32",
    })
    out = dict(arrays)
    out["meta"] = np.array(json.dumps(meta, ensure_ascii=False))
    np.savez_compressed(path_or_file, **out)


def load(path):
    """Đọc members.npz -> (meta, {khoá 'mức|biến': mảng (T, R, ...)})."""
    try:
        z = np.load(path, allow_pickle=False)
        meta = json.loads(str(z["meta"]))
        arrays = {k: z[k] for k in z.files if k != "meta"}
    except Exception:  # noqa: BLE001
        raise EngineError("Không đọc được members.npz, hãy chạy lại bằng engine mới.")
    if meta.get("schema") != MEMBERS_SCHEMA:
        raise EngineError("members.npz thuộc phiên bản khác, hãy chạy lại bằng engine mới.")
    return meta, arrays
