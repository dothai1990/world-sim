"""Phép tính thuần số cho so nhánh: chênh lệch theo cặp, quy tắc "rõ ràng", chuỗi lan truyền, gộp nhóm nhỏ, chênh lệch đầu vào."""
import json
from collections import Counter

import numpy as np

EPS = 1e-9


# ---------- chênh lệch theo cặp ----------

def paired(base, branch):
    """base, branch: (T, R) cùng lần chạy i ở cùng cột. Trả về các mảng (T,):
    base_p50, branch_p50, d_p10, d_p50, d_p90 (phân vị của branch_i - base_i) và same
    (số lần chạy có chênh lệch cùng dấu với trung vị; 0 nếu trung vị bằng 0)."""
    base = np.asarray(base, dtype=np.float64)
    branch = np.asarray(branch, dtype=np.float64)
    d = branch - base
    q = np.percentile(d, [10, 50, 90], axis=1)
    sign = np.sign(q[1])[:, None]
    same = ((np.sign(d) == sign) & (sign != 0)).sum(axis=1)
    return {"base_p50": np.median(base, axis=1), "branch_p50": np.median(branch, axis=1),
            "d_p10": q[0], "d_p50": q[1], "d_p90": q[2], "same": same.astype(int), "n": d.shape[1]}


def bands(x):
    """x: (T, R) -> p10, p50, p90 theo từng bước."""
    q = np.percentile(np.asarray(x, dtype=np.float64), [10, 50, 90], axis=1)
    return {"p10": q[0], "p50": q[1], "p90": q[2]}


def var_kind(info, vid=None, cfg=None):
    """'probability' nếu biến là xác suất sự kiện (khai ở thresholds.yaml), 'fraction' nếu có thang 0-1,
    ngược lại 'count' (số đếm, tiền, diện tích, tốc độ...)."""
    if cfg is not None and vid in (cfg.get("probability_vars") or []):
        return "probability"
    rng = (info or {}).get("range")
    if rng and len(rng) == 2 and rng[0] == 0 and rng[1] == 1:
        return "fraction"
    unit = str((info or {}).get("unit", ""))
    return "fraction" if unit.startswith(("0–1", "0-1")) else "count"


def size_floor(kind, base_p50, cfg, vid=None):
    """Mức tối thiểu để một chênh lệch là "đáng kể" (mảng (T,), theo cỡ của biến, không phải nhiễu ngẫu nhiên:
    hai nhánh dùng cùng chuỗi ngẫu nhiên nên chênh lệch nhỏ vẫn có thể ổn định).
    - tỷ lệ và xác suất: max(mức tuyệt đối, tỷ lệ x |giá trị nhánh gốc|);
    - số đếm: max(tỷ lệ x |giá trị nhánh gốc|, thang tuyệt đối của biến). Biến không có thang riêng trong
      size.count_abs dùng scale_share x giá trị lớn nhất của |nhánh gốc| trên cả chuỗi."""
    base = np.abs(np.asarray(base_p50, dtype=np.float64))
    sz = cfg["size"]
    if kind in ("fraction", "probability"):
        c = sz[kind]
        return np.maximum(float(c["abs"]), float(c["rel"]) * base)
    c = sz["count"]
    scale = (sz.get("count_abs") or {}).get(vid)
    if scale is None:
        scale = float(c["scale_share"]) * float(base.max() if base.size else 0.0)
    return np.maximum(np.maximum(float(c["rel"]) * base, float(scale)), EPS)


def annotate(pr, kind, cfg, vid=None):
    """Thêm vào kết quả paired(): floor, consistent (đủ tỷ lệ lần chạy cùng chiều), significant (đáng kể về cỡ), clear (cả hai)."""
    pr["floor"] = size_floor(kind, pr["base_p50"], cfg, vid)
    pr["consistent"] = (pr["same"] / pr["n"]) >= float(cfg["same_sign_min"]) - 1e-12
    pr["significant"] = np.abs(pr["d_p50"]) > pr["floor"]
    pr["clear"] = pr["consistent"] & pr["significant"]
    return pr


def is_clear(pr, kind, cfg, vid=None):
    """Mảng bool (T,): vừa nhất quán (>= same_sign_min lần chạy cùng chiều) vừa đáng kể (lớn hơn mức tối thiểu của cỡ biến)."""
    return annotate(dict(pr), kind, cfg, vid)["clear"]


def first_clear(clear, steps, persist):
    """Bước đầu tiên của một đoạn >= persist bước liên tiếp đều rõ ràng; None nếu không có."""
    clear = np.asarray(clear, dtype=bool)
    steps = list(steps)
    run = 0
    for i, c in enumerate(clear):
        if c and (run == 0 or steps[i] == steps[i - 1] + 1):
            run += 1
        else:
            run = 1 if c else 0
        if run >= persist:
            return int(steps[i - persist + 1])
    return None


# ---------- chuỗi lan truyền ----------

class Graph:
    """Đồ thị đọc/ghi của cơ chế. edges: (nguồn, đích, cơ chế, qua reads_prev). writer_pos: vị trí sớm nhất (trong thứ tự chạy)
    của cơ chế ghi mỗi biến; biến không ai ghi (đòn bẩy) coi như -1, tức trước mọi cơ chế."""

    def __init__(self, edges, writer_pos, mech_pos):
        self.edges, self.writer_pos, self.mech_pos = edges, writer_pos, mech_pos

    def rank(self, var):
        return self.writer_pos.get(var, -1)


def graph_edges(mechs, order=None):
    """mechs: {id: có .reads, .writes, tuỳ chọn .reads_prev}; order: thứ tự chạy các cơ chế (mặc định theo tên)."""
    order = list(order) if order is not None else sorted(mechs)
    mech_pos = {m: i for i, m in enumerate(order)}
    writer_pos = {}
    edges = set()
    for mid, m in mechs.items():
        for w in m.writes:
            writer_pos[w] = min(writer_pos.get(w, mech_pos[mid]), mech_pos[mid])
        prev = set(getattr(m, "reads_prev", None) or [])
        for r in m.reads:
            for w in m.writes:
                if r != w:
                    edges.add((r, w, mid, r in prev))
    return Graph(sorted(edges), writer_pos, mech_pos)


def chain(first, graph):
    """first: {biến: tháng bắt đầu lệch rõ} (gồm cả đòn bẩy đã đổi, ở bước nhập). graph: Graph.
    Giữ cạnh giữa hai biến cùng có mặt trong first khi:
    - nguồn lệch sớm hơn đích; hoặc
    - cùng tháng, và cơ chế ghi nguồn chạy trước cơ chế nối hai biến trong thứ tự chạy, và cạnh không qua reads_prev
      (đọc giá trị bước trước thì tác động phải tới bước sau).
    Thứ tự biến: (tháng, vị trí cơ chế ghi, mã biến), tức hoà thì theo thứ tự chạy của cơ chế, không theo tên.
    Cha của một biến = nguồn đứng sau cùng trong thứ tự đó, nên mọi biến đều có đường về một gốc (không bị rơi mất khi có cạnh hai chiều).
    Trả về (nodes, cạnh [{from, to, lag}], cha {biến: biến nguồn hoặc None})."""
    nodes = sorted(first, key=lambda v: (first[v], graph.rank(v), v))
    idx = {v: i for i, v in enumerate(nodes)}
    kept = {}
    for a, b, mid, prev in graph.edges:
        if a not in first or b not in first or a == b:
            continue
        if first[a] < first[b]:
            ok = True
        elif first[a] == first[b]:
            ok = (not prev) and graph.rank(a) < graph.mech_pos[mid]
        else:
            ok = False
        if ok and idx[a] < idx[b]:
            kept[(a, b)] = int(first[b] - first[a])
    order = sorted(kept, key=lambda e: (idx[e[1]], idx[e[0]]))
    out_edges = [{"from": a, "to": b, "lag": kept[(a, b)]} for a, b in order]
    parent = {v: None for v in nodes}
    for a, b in order:
        parent[b] = a if parent[b] is None or idx[a] > idx[parent[b]] else parent[b]
    return nodes, out_edges, parent


# ---------- nhóm dân tộc (D7) ----------

def pool_groups(group_ids, start_pop, below):
    """start_pop: số dân từng nhóm lúc bắt đầu (G,). Trả về (nhóm giữ riêng theo thứ tự cũ, nhóm gộp)."""
    start_pop = np.asarray(start_pop, dtype=np.float64)
    share = start_pop / max(start_pop.sum(), EPS)
    keep = [g for g, s in zip(group_ids, share) if s >= below]
    pooled = [g for g, s in zip(group_ids, share) if s < below]
    return keep, pooled


def group_columns(arr, group_ids, keep, pooled):
    """arr: (T, R, G) hoặc (T, R, P, G) -> dict {tên cột: mảng (T, R) hoặc (T, R, P)}; nhóm gộp cộng lại theo từng lần chạy."""
    idx = {g: i for i, g in enumerate(group_ids)}
    cols = {g: arr[..., idx[g]].astype(np.float64) for g in keep}
    if pooled:
        cols["OTHER"] = sum(arr[..., idx[g]].astype(np.float64) for g in pooled)
    return cols


# ---------- chênh lệch đầu vào ----------

def canon(rec):
    return json.dumps(rec, sort_keys=True, ensure_ascii=False)


def diff_interventions(base, branch):
    """base, branch: danh sách thao tác đã biên dịch. Trả về (thêm, bỏ): thao tác chỉ có ở nhánh, thao tác chỉ có ở gốc
    (so theo nội dung, mỗi bản trùng được ghép một lần). Giữ thứ tự gốc, xếp theo bước."""
    cb, cn = Counter(canon(r) for r in base), Counter(canon(r) for r in branch)
    added, removed = [], []
    left = cb.copy()
    for r in branch:
        k = canon(r)
        if left[k] > 0:
            left[k] -= 1
        else:
            added.append(r)
    left = cn.copy()
    for r in base:
        k = canon(r)
        if left[k] > 0:
            left[k] -= 1
        else:
            removed.append(r)
    key = lambda r: (r["step"], r.get("var", ""))  # noqa: E731
    return sorted(added, key=key), sorted(removed, key=key)


def lever_roots(added, removed):
    """{biến đòn bẩy bị đổi: bước nhập sớm nhất trong các thao tác khác nhau}."""
    roots = {}
    for r in list(added) + list(removed):
        v = r.get("var")
        if v is not None:
            roots[v] = min(roots.get(v, r["step"]), r["step"])
    return roots


# ---------- rủi ro bất ổn ----------

def unrest_runs(events, runs, province, lo, hi, kind="unrest"):
    """Mảng bool (R,): lần chạy nào có ít nhất một sự kiện `kind` ở tỉnh trong các bước [lo, hi). province=None: bất kỳ tỉnh nào."""
    has = np.zeros(runs, dtype=bool)
    if len(events) == 0:
        return has
    e = events[(events["kind"] == kind) & (events["step"] >= lo) & (events["step"] < hi)]
    if province is not None:
        e = e[e["unit_id"] == province]
    has[np.unique(e["run"].to_numpy(dtype=int))] = True
    return has


def unrest_share(events, runs, province, lo, hi, kind="unrest"):
    """Tỷ lệ lần chạy có ít nhất một sự kiện `kind` ở tỉnh trong các bước [lo, hi)."""
    return float(unrest_runs(events, runs, province, lo, hi, kind).mean())


def unrest_pair(has_base, has_branch):
    """(số lần chạy thêm có bất ổn ở nhánh này, số lần chạy bớt có bất ổn) khi ghép từng lần chạy."""
    return int((has_branch & ~has_base).sum()), int((has_base & ~has_branch).sum())
