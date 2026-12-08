"""Đòn bẩy: đổi các thao tác đã biên dịch (set/scale/add/series, step|linear, duration) thành giá trị theo từng bước.

Quy tắc ghép: với mỗi đơn vị, bắt đầu từ giá trị gốc, rồi áp lần lượt (theo bước bắt đầu, rồi theo thứ tự trong file)
mọi thao tác đang có hiệu lực ở bước đó. set/series gán đè, scale nhân, add cộng. Hết duration thì thao tác
ngừng có hiệu lực (giá trị quay về những gì các thao tác còn lại cho ra). Kết quả bị cắt vào khoảng range của biến.
"""
import numpy as np

REASON_NO_VAR = "engine v0 chưa có biến này"
REASON_NO_MECH = "chưa có cơ chế nào đọc biến này"
REASON_EDGE = "đòn bẩy dạng dòng chảy giữa hai nơi, engine v0 chưa dùng"
REASON_ETHNIC = "đích là dân tộc, engine v0 chỉ nhận tỉnh, vùng hoặc nước"
REASON_OUTSIDE = "nơi tác động nằm ngoài vùng đang mô phỏng"
REASON_PROV_MISSING = "một số tỉnh của vùng không có trong ảnh chụp nên không nhận tác động"
REASON_PROV_EXTRA = "ảnh chụp có tỉnh không thuộc danh sách tỉnh của vùng trong đầu vào nên không nhận tác động"


def series_value(series, interp, step):
    """Giá trị chuỗi tại một bước; None nếu chưa tới mốc đầu."""
    if step < series[0][0]:
        return None
    i = 0
    for k, (s, _) in enumerate(series):
        if s <= step:
            i = k
    s0, v0 = series[i]
    if interp == "linear" and i + 1 < len(series):
        s1, v1 = series[i + 1]
        return v0 + (v1 - v0) * (step - s0) / (s1 - s0)
    return v0


def _units_for(rec, level, layout):
    tgt = rec.get("target")
    if level in ("world", "region"):
        return [0] if tgt in ("WORLD", None) or tgt == layout.region_id or tgt.startswith("REG.") else []
    if tgt is None or tgt == "WORLD":
        return []
    pids = layout.province_ids
    if tgt.startswith("REG."):
        provs = set(rec.get("provinces") or [])
        return [i for i, p in enumerate(pids) if p in provs]
    if tgt in pids:
        return [pids.index(tgt)]
    if "." not in tgt:  # mã nước, vd VN: mọi tỉnh có mã bắt đầu bằng "VN."
        return [i for i, p in enumerate(pids) if p.startswith(tgt + ".")]
    return []


class LeverPlan:
    def __init__(self, interventions, model, layout, base):
        """base: {biến lever: mảng giá trị gốc (n,)}."""
        self.model = model
        self.base = {v: np.asarray(a, float).copy() for v, a in base.items()}
        self.ops = {v: [] for v in self.base}
        self.unused = []
        read = model.read_vars()
        for idx, rec in enumerate(interventions):
            var = rec["var"]
            spec = model.vars.get(var)
            reason = None
            if "edges" in rec:
                reason = REASON_EDGE
            elif spec is None or spec.kind != "lever":
                reason = REASON_NO_VAR
            elif var not in read:
                reason = REASON_NO_MECH
            else:
                tgt = rec.get("target") or ""
                if tgt.startswith("ETH."):
                    reason = REASON_ETHNIC
                else:
                    units = _units_for(rec, spec.level, layout)
                    if not units:
                        reason = REASON_OUTSIDE
            if reason:
                self.unused.append({"var": var, "step": rec["step"], "op": rec["op"],
                                    "target": rec.get("target") or [f"{a}>{b}" for a, b in rec.get("edges", [])][:3],
                                    "reason": reason})
                continue
            if (rec.get("target") or "").startswith("REG."):
                listed = set(rec.get("provinces") or [])
                present = set(layout.province_ids)
                missing = sorted(listed - present)
                extra = sorted(present - listed) if rec["target"] == layout.region_id else []
                for why, names in ((REASON_PROV_MISSING, missing), (REASON_PROV_EXTRA, extra)):
                    if names:
                        self.unused.append({"var": var, "step": rec["step"], "op": rec["op"], "target": names,
                                            "reason": why, "partial": True})
            self.ops[var].append({"order": idx, "step": rec["step"], "op": rec["op"], "units": units,
                                  "value": rec.get("value"), "series": rec.get("series"),
                                  "interp": rec.get("interp", "step"), "duration": rec.get("duration")})
        for v in self.ops:
            self.ops[v].sort(key=lambda o: (o["step"], o["order"]))

    def values_at(self, step):
        out = {}
        for var, base in self.base.items():
            arr = base.copy()
            for o in self.ops[var]:
                if step < o["step"]:
                    continue
                if o["duration"] is not None and step >= o["step"] + o["duration"]:
                    continue
                u = o["units"]
                if o["op"] == "series":
                    x = series_value(o["series"], o["interp"], step)
                    if x is None:
                        continue
                    arr[u] = x
                elif o["op"] == "set":
                    arr[u] = o["value"]
                elif o["op"] == "scale":
                    arr[u] = arr[u] * o["value"]
                elif o["op"] == "add":
                    arr[u] = arr[u] + o["value"]
            rng = self.model.vars[var].range
            if rng:
                arr = np.clip(arr, rng[0], rng[1])
            out[var] = arr
        return out


def base_values(model, layout, snap):
    """Giá trị gốc của đòn bẩy: từ ảnh chụp (nếu có) hoặc default của biến."""
    base = {}
    for vid, spec in model.vars.items():
        if spec.kind != "lever":
            continue
        n = layout.size(spec.level)
        if spec.level == "world" and vid in snap.world:
            base[vid] = np.full(n, float(snap.world[vid]))
        elif spec.level == "province" and vid in snap.provinces.columns:
            base[vid] = snap.provinces.set_index("province_id")[vid].reindex(layout.province_ids).to_numpy(float)
        elif spec.default is not None:
            base[vid] = np.full(n, float(spec.default))
        else:
            from .errors import EngineError
            raise EngineError(f"Đòn bẩy '{vid}' không có giá trị gốc, hãy thêm default vào file biến.")
    return base
