"""Trạng thái: mảng numpy theo cấp (ô, tỉnh, vùng, thế giới), có thêm trục đầu = số lần chạy (R)."""
import hashlib

import numpy as np

from .errors import EngineError


class Layout:
    """Hình dạng thế giới của một ảnh chụp: danh sách ô, tỉnh, nhóm dân tộc và phép ánh xạ ô → tỉnh."""

    def __init__(self, snap):
        c = snap.cells
        if c["cell_id"].duplicated().any():
            raise EngineError("Ảnh chụp có ô trùng mã, hãy tạo lại ảnh chụp.")
        self.cell_ids = list(c["cell_id"])
        self.N = len(self.cell_ids)
        self.province_ids = sorted(set(snap.provinces["province_id"]) | set(c["province_id"]))
        self.P = len(self.province_ids)
        pindex = {p: i for i, p in enumerate(self.province_ids)}
        self.prov_idx = np.array([pindex[p] for p in c["province_id"]], dtype=int)
        self.area_km2 = c["area_km2"].to_numpy(float)
        self.area_ha = self.area_km2 * 100.0
        self.lat = c["lat"].to_numpy(float)
        self.lon = c["lon"].to_numpy(float)
        self.group_ids = sorted(set(snap.groups["ethnic_id"]))
        self.G = len(self.group_ids)
        self.kinh_idx = self.group_ids.index("ETH.KINH") if "ETH.KINH" in self.group_ids else None
        self.M = np.zeros((self.N, self.P))
        self.M[np.arange(self.N), self.prov_idx] = 1.0
        self.region_id = snap.meta.get("region", "REG")

    def size(self, level):
        return {"cell": self.N, "province": self.P, "region": 1, "world": 1}[level]

    def unit_ids(self, level):
        if level == "cell":
            return self.cell_ids
        if level == "province":
            return self.province_ids
        return [self.region_id if level == "region" else "WORLD"]


class Context:
    """Thông tin cho cơ chế. Không có năm lịch: chỉ có số bước và dt (năm mỗi bước) (SPEC D14).
    Năm bắt đầu chỉ runner giữ (biến cục bộ `start_year` trong runner, dùng cho nhãn tháng/năm); Context không mang nó."""

    steps_per_year = 12

    def __init__(self, layout, runs):
        self.layout = layout
        self.dt = 1.0 / self.steps_per_year
        self.step = 0
        self.R = runs
        self.N, self.P, self.G = layout.N, layout.P, layout.G
        self.region = layout.region_id
        self.provinces = layout.province_ids
        self.group_ids = layout.group_ids
        self.kinh_idx = layout.kinh_idx
        self.prov_idx = layout.prov_idx
        self.area_ha = layout.area_ha
        self.area_km2 = layout.area_km2
        self.lat, self.lon = layout.lat, layout.lon
        self._M = layout.M
        self._events = []
        self._notes = {}

    def note(self, key, text):
        """Ghi một ghi chú cho kết quả (mỗi khoá một lần; runner đưa vào summary.notes). Dùng cho điều kiện bất thường nhưng không dừng chạy được."""
        self._notes.setdefault(key, text)

    def to_prov(self, x):
        """Cộng các ô về tỉnh: (R, N) -> (R, P)."""
        return x @ self._M

    def to_cells(self, p):
        """Phát giá trị tỉnh xuống ô: (R, P) -> (R, N)."""
        return p[:, self.prov_idx]

    def emit(self, kind, runs, units, severity=None, escalated=None, hazard=None):
        """Ghi các sự kiện sinh ra (mảng chỉ số lần chạy, chỉ số tỉnh, ...)."""
        runs = np.asarray(runs)
        if runs.size == 0:
            return
        n = runs.size
        self._events.append({
            "kind": kind, "run": runs.astype(int), "unit": np.asarray(units).astype(int),
            "severity": np.full(n, np.nan) if severity is None else np.asarray(severity, float),
            "escalated": np.zeros(n, bool) if escalated is None else np.asarray(escalated, bool),
            "hazard": np.full(n, np.nan) if hazard is None else np.asarray(hazard, float)})

    def drain_events(self):
        ev, self._events = self._events, []
        return ev


class State:
    def __init__(self, model, layout, runs):
        self.model = model
        self.layout = layout
        self.R = runs
        self.v = {}
        for vid, spec in model.vars.items():
            self.v[vid] = np.zeros(self.shape(spec))

    def shape(self, spec):
        n = self.layout.size(spec.level)
        extra = self.layout.G if spec.extra == "groups" else spec.extra
        return (self.R, n) if extra is None else (self.R, n, extra)

    def view(self, mech):
        return StateView(self, mech)


class StateView:
    """Cơ chế chỉ đọc được biến trong reads+writes và chỉ ghi được biến trong writes."""

    def __init__(self, state, mech):
        self._s = state
        self._mid = mech.id
        self._writes = set(mech.writes)
        self._readable = set(mech.reads) | self._writes

    def __getitem__(self, var):
        if var not in self._readable:
            raise EngineError(f"Cơ chế '{self._mid}' đọc biến '{var}' chưa khai báo trong reads, hãy thêm vào.")
        a = self._s.v[var]
        if var in self._writes:
            return a
        r = a.view()
        r.flags.writeable = False
        return r

    def __setitem__(self, var, value):
        if var not in self._writes:
            raise EngineError(f"Cơ chế '{self._mid}' ghi biến '{var}' chưa khai báo trong writes, hãy thêm vào.")
        a = self._s.v[var]
        if value is not a:
            a[...] = value


class Params:
    """Tham số đã lấy mẫu cho từng lần chạy: p['k'] có hình (R, 1)."""

    def __init__(self, values):
        self._v = values

    def __getitem__(self, name):
        return self._v[name]

    def names(self):
        return list(self._v)


def sample_params(model, streams, runs, sample=True):
    """Mỗi lần chạy lấy mỗi tham số theo phân phối tam giác (low, value, high). sample=False thì dùng value.

    Số ngẫu nhiên của tham số (cơ chế, tên) lấy từ luồng riêng suy ra từ (seed_i, "params", cơ chế, tên)."""
    out = {}
    for mid in sorted(model.mechs):
        vals = {}
        for name, p in sorted(model.mechs[mid].params.items()):
            lo, hi, v = p.get("low", p["value"]), p.get("high", p["value"]), p["value"]
            if sample and hi > lo:
                u = streams.param_uniform(mid, name)
                c = (v - lo) / (hi - lo)
                x = np.where(u < c, lo + np.sqrt(u * (hi - lo) * (v - lo)),
                             hi - np.sqrt((1 - u) * (hi - lo) * (hi - v)))
            else:
                x = np.full(runs, float(v))
            vals[name] = x.reshape(runs, 1)
        out[mid] = Params(vals)
    return out


def params_hash(params):
    """Mã băm các mảng tham số đã lấy mẫu (mọi cơ chế, mọi tham số, mọi lần chạy): hai nhánh so được chỉ khi mã này trùng."""
    h = hashlib.sha256()
    for mid in sorted(params):
        for name in sorted(params[mid]._v):
            h.update(f"{mid}|{name}|".encode("utf-8"))
            h.update(np.ascontiguousarray(params[mid]._v[name], dtype=np.float64).tobytes())
    return h.hexdigest()


def init_state(model, layout, snap, runs):
    st = State(model, layout, runs)
    cells, world, prov = snap.cells, snap.world, snap.provinces
    for vid, spec in model.vars.items():
        base = None
        if spec.snapshot_table == "groups":
            g = snap.groups.pivot_table(index="cell_id", columns="ethnic_id", values="pop_share", aggfunc="sum")
            g = g.reindex(index=layout.cell_ids, columns=layout.group_ids)
            # groups.parquet may be sparse: a missing (cell, group) row means share 0.
            # Only a cell with no rows at all is an error.
            if g.isna().all(axis=1).any():
                raise EngineError("Ảnh chụp thiếu số liệu dân tộc cho một số ô, hãy tạo lại ảnh chụp.")
            g = g.fillna(0.0)
            if np.abs(g.sum(axis=1) - 1).max() > 1e-6:
                raise EngineError("Tỷ lệ dân tộc của một số ô không cộng bằng 1, hãy tạo lại ảnh chụp.")
            base = g.to_numpy(float)
        elif spec.level == "cell" and vid in cells.columns:
            base = cells[vid].to_numpy(float)
        elif spec.level == "province" and vid in prov.columns:
            base = prov.set_index("province_id")[vid].reindex(layout.province_ids).to_numpy(float)
        elif spec.level == "world" and vid in world:
            base = np.array([float(world[vid])])
        elif spec.default is not None:
            base = None
            st.v[vid][...] = float(spec.default)
        elif spec.kind in ("state", "static", "lever"):
            raise EngineError(f"Ảnh chụp thiếu biến '{vid}', hãy tạo lại ảnh chụp có biến này.")
        if base is not None:
            if np.isnan(base).any():
                raise EngineError(f"Ảnh chụp có ô trống ở biến '{vid}', hãy tạo lại ảnh chụp.")
            st.v[vid][...] = base[None, ...]
    if layout.kinh_idx is not None and "pop.group_share" in st.v and "pop.kinh_share" in st.v:
        if np.abs(st.v["pop.group_share"][0, :, layout.kinh_idx] - st.v["pop.kinh_share"][0]).max() > 1e-3:
            raise EngineError("Tỷ lệ người Kinh trong cells và groups của ảnh chụp không khớp, hãy tạo lại ảnh chụp.")
    return st
