"""Nạp mô-đun biến (engine/vars/*.yaml) và cơ chế (engine/mechanisms/*.py), kiểm tra, xếp thứ tự chạy."""
import hashlib
import importlib.util
from pathlib import Path

import yaml

from . import ENGINE_VERSION
from .errors import EngineError

HERE = Path(__file__).resolve().parent
LEVELS = ("cell", "province", "region", "world")
KINDS = ("state", "hidden", "lever", "static")
VAR_REQUIRED = ("id", "label", "unit", "level", "kind")
MECH_REQUIRED = ("id", "reads", "writes", "params", "cite")
PARAM_REQUIRED = ("value", "source", "calibrated")


class VarSpec:
    def __init__(self, d, fname):
        self.id = d["id"]
        self.label = d["label"]
        self.unit = d["unit"]
        self.level = d["level"]
        self.kind = d["kind"]
        self.range = d.get("range")
        self.default = d.get("default")
        self.written_by = list(d.get("written_by") or [])
        extra = d.get("extra")
        self.extra = extra  # None | "groups" | số nguyên (độ dài trục thứ ba)
        self.aggregate = d.get("aggregate")  # sum | mean | wmean:<biến>
        self.key = bool(d.get("key", False))  # biến chính để xét "ensemble toả quá rộng"
        self.branch_prob = bool(d.get("branch_prob", False))  # xác suất sự kiện 12 tháng tới
        self.exogenous = bool(d.get("exogenous", False))  # nhiễu ngoại sinh (thời tiết...): không chấm điểm (D2)
        self.snapshot_table = d.get("snapshot_table")
        self.file = fname


class Mechanism:
    def __init__(self, mod, path):
        m = mod.MECH
        self.id = m["id"]
        self.reads = list(m["reads"])
        self.writes = list(m["writes"])
        self.reads_prev = list(m.get("reads_prev") or [])
        self.params = m["params"]
        self.cite = m["cite"]
        self.apply = mod.apply
        self.path = Path(path)


class Model:
    def __init__(self, vars_, mechs, order, notes, fingerprint):
        self.vars = vars_
        self.mechs = mechs  # dict id -> Mechanism
        self.order = order  # list id, thứ tự chạy
        self.notes = notes  # ghi chú vòng lặp
        self.fingerprint = fingerprint

    def read_vars(self):
        s = set()
        for m in self.mechs.values():
            s.update(m.reads)
        return s


def _load_vars(vars_dir):
    out = {}
    files = sorted(Path(vars_dir).glob("*.yaml"))
    for f in files:
        try:
            d = yaml.safe_load(f.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            raise EngineError(f"File biến '{f.name}' sai cú pháp YAML, hãy kiểm tra dấu hai chấm và thụt lề.")
        if not isinstance(d, dict):
            raise EngineError(f"File biến '{f.name}' trống hoặc sai dạng, hãy ghi các dòng id, label, unit, level, kind.")
        for k in VAR_REQUIRED:
            if k not in d:
                raise EngineError(f"File biến '{f.name}' thiếu dòng '{k}', hãy thêm vào.")
        if d["level"] not in LEVELS:
            raise EngineError(f"Biến '{d['id']}' có level '{d['level']}' không hợp lệ, chỉ nhận cell, province, region hoặc world.")
        if d["kind"] not in KINDS:
            raise EngineError(f"Biến '{d['id']}' có kind '{d['kind']}' không hợp lệ, chỉ nhận state, hidden, lever hoặc static.")
        if d["kind"] == "hidden" and d.get("default") is None:
            raise EngineError(f"Biến ẩn '{d['id']}' cần giá trị mặc định (default), hãy thêm vào file '{f.name}'.")
        if d["id"] in out:
            raise EngineError(f"Biến '{d['id']}' khai báo hai lần ({out[d['id']].file} và {f.name}), hãy xoá một file.")
        out[d["id"]] = VarSpec(d, f.name)
    return out


def _load_mechs(mech_dir):
    out = {}
    for f in sorted(Path(mech_dir).glob("*.py")):
        if f.name.startswith("_"):
            continue
        spec = importlib.util.spec_from_file_location(f"engine_mech_{f.stem}", f)
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
        except Exception as e:  # noqa: BLE001
            raise EngineError(f"File cơ chế '{f.name}' không đọc được ({e.__class__.__name__}), hãy sửa lỗi trong file.")
        if not hasattr(mod, "MECH") or not callable(getattr(mod, "apply", None)):
            raise EngineError(f"File cơ chế '{f.name}' cần có MECH và hàm apply, hãy thêm vào.")
        m = mod.MECH
        for k in MECH_REQUIRED:
            if k not in m:
                raise EngineError(f"Cơ chế trong '{f.name}' thiếu mục '{k}', hãy thêm vào MECH.")
        for pname, p in m["params"].items():
            for k in PARAM_REQUIRED:
                if k not in p:
                    raise EngineError(f"Tham số '{pname}' của cơ chế '{m['id']}' thiếu '{k}', hãy thêm vào.")
            lo, hi, v = p.get("low", p["value"]), p.get("high", p["value"]), p["value"]
            if not (lo <= v <= hi):
                raise EngineError(f"Tham số '{pname}' của cơ chế '{m['id']}' có value ngoài khoảng low-high, hãy sửa lại.")
        if m["id"] in out:
            raise EngineError(f"Cơ chế '{m['id']}' khai báo hai lần, hãy xoá một file.")
        out[m["id"]] = Mechanism(mod, f)
    return out


def _validate(vars_, mechs):
    writers = {v: set() for v in vars_}
    for mid, m in mechs.items():
        for v in m.reads:
            if v not in vars_:
                raise EngineError(f"Cơ chế '{mid}' đọc biến '{v}' chưa khai báo, hãy thêm file biến trong engine/vars.")
        for v in m.writes:
            if v not in vars_:
                raise EngineError(f"Cơ chế '{mid}' ghi biến '{v}' chưa khai báo, hãy thêm file biến trong engine/vars.")
            if vars_[v].kind in ("lever", "static"):
                raise EngineError(f"Cơ chế '{mid}' ghi vào '{v}' là đòn bẩy hoặc biến cố định, hãy bỏ khỏi writes.")
            writers[v].add(mid)
        for v in m.reads_prev:
            if v not in m.reads:
                raise EngineError(f"Cơ chế '{mid}' ghi '{v}' trong reads_prev nhưng không có trong reads, hãy thêm vào reads.")
    for v, spec in vars_.items():
        if spec.kind in ("state", "hidden") and not writers[v]:
            raise EngineError(f"Biến '{v}' chưa có cơ chế nào ghi vào, hãy thêm cơ chế hoặc đổi kind thành static.")
        if set(spec.written_by) != writers[v]:
            raise EngineError(
                f"Biến '{v}' khai báo written_by khác cơ chế thật ({', '.join(sorted(writers[v])) or 'không có'}), hãy sửa written_by cho khớp.")
        if spec.extra not in (None, "groups") and not isinstance(spec.extra, int):
            raise EngineError(f"Biến '{v}' có extra không hợp lệ, chỉ nhận groups hoặc một số nguyên.")


def _order(vars_, mechs):
    """Thứ tự chạy: người ghi trước người đọc. Cạnh ghi→đọc chỉ tính khi người đọc không tự ghi biến đó
    và biến không nằm trong reads_prev (cố ý dùng giá trị bước trước). Vòng còn lại: chọn nút ít phụ thuộc nhất."""
    ids = sorted(mechs)
    preds = {i: set() for i in ids}
    for v in vars_:
        ws = [i for i in ids if v in mechs[i].writes]
        for r in ids:
            m = mechs[r]
            if v in m.reads and v not in m.writes and v not in m.reads_prev:
                preds[r].update(w for w in ws if w != r)
    done, order, notes = set(), [], []
    remaining = list(ids)
    while remaining:
        ready = [i for i in remaining if not (preds[i] - done)]
        if ready:
            pick = ready[0]
        else:
            pick = min(remaining, key=lambda i: (len(preds[i] - done), i))
            notes.append(f"Vòng lặp chưa khai báo, '{pick}' dùng giá trị bước trước của: {', '.join(sorted(preds[pick] - done))}.")
        order.append(pick)
        done.add(pick)
        remaining.remove(pick)
    return order, notes


def _fingerprint(vars_dir, mech_dir):
    """Dấu vân tay mô hình: sha256 mọi file trong vars và mechanisms (theo thứ tự tên) cùng phiên bản engine."""
    h = hashlib.sha256()
    h.update(f"engine {ENGINE_VERSION}".encode("utf-8"))
    for d in (vars_dir, mech_dir):
        for f in sorted(p for p in Path(d).iterdir() if p.is_file()):
            h.update(f.name.encode("utf-8"))
            h.update(f.read_bytes())
    return h.hexdigest()


def load_model(vars_dir=None, mech_dir=None):
    vars_dir = Path(vars_dir or HERE / "vars")
    mech_dir = Path(mech_dir or HERE / "mechanisms")
    vars_ = _load_vars(vars_dir)
    mechs = _load_mechs(mech_dir)
    _validate(vars_, mechs)
    order, notes = _order(vars_, mechs)
    return Model(vars_, mechs, order, notes, _fingerprint(vars_dir, mech_dir))
