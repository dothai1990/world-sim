"""Đọc một lần chạy của engine (summary.json, members.npz, events.parquet) và kiểm tra hai lần chạy có so được không."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import CompareError
from engine import members as mem
from engine.errors import EngineError

SEP = mem.SEP


class Run:
    def __init__(self, path):
        self.path = Path(path)
        f = self.path / "summary.json"
        if not f.is_file():
            raise CompareError(f"Không thấy summary.json trong '{path}', hãy kiểm tra thư mục kết quả.")
        try:
            self.summary = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            raise CompareError(f"summary.json trong '{path}' hỏng, hãy chạy lại engine.")
        m = self.path / "members.npz"
        if not m.is_file():
            raise CompareError(f"Lần chạy '{path}' chưa có members.npz (chạy bằng engine cũ), hãy chạy lại bằng engine mới.")
        try:
            self.meta, self.arrays = mem.load(m)
        except EngineError as e:
            raise CompareError(str(e))
        self._events = None

    @property
    def run_id(self):
        return self.summary["run_id"]

    @property
    def runs(self):
        return int(self.summary["runs"])

    @property
    def stop_step(self):
        return int(self.summary["stop_step"])

    @property
    def start_year(self):
        return int(self.summary["snapshot"]["year"])

    @property
    def events(self):
        if self._events is None:
            f = self.path / "events.parquet"
            self._events = pd.read_parquet(f) if f.is_file() else pd.DataFrame(
                {"run": [], "step": [], "unit_id": [], "kind": []})
        return self._events

    def steps(self, level):
        return list(self.meta["steps"][level])

    def has(self, level, vid):
        return f"{level}{SEP}{vid}" in self.arrays

    def array(self, level, vid, steps):
        """Mảng (len(steps), R, ...) tại các bước đã cho (float64)."""
        a = self.arrays[f"{level}{SEP}{vid}"]
        pos = {s: i for i, s in enumerate(self.meta["steps"][level])}
        return a[[pos[s] for s in steps]].astype(np.float64)

    def var_info(self, vid):
        return self.meta["vars"].get(vid, {})

    def vars_at(self, level):
        return sorted(k.split(SEP, 1)[1] for k in self.arrays if k.startswith(level + SEP))


def check_compatible(base, branch):
    """Ném CompareError (một câu tiếng Việt) nếu hai lần chạy không so được."""
    if base.path.resolve() == branch.path.resolve():
        raise CompareError("Nhánh gốc và nhánh so là cùng một lần chạy, hãy chọn hai nhánh khác nhau.")
    bs, ns = base.summary["snapshot"], branch.summary["snapshot"]
    if bs["hash"] != ns["hash"]:
        raise CompareError("Hai nhánh bắt đầu từ hai ảnh chụp khác nhau (mã ảnh chụp khác), nên không so được.")
    if base.summary["model_fingerprint"] != branch.summary["model_fingerprint"]:
        raise CompareError("Hai nhánh chạy bằng bộ biến và cơ chế khác nhau (dấu vân tay mô hình khác), nên không so được; "
                           "hãy chạy lại cả hai bằng cùng một phiên bản.")
    if base.runs != branch.runs:
        raise CompareError(f"Hai nhánh có số lần chạy khác nhau ({base.runs} và {branch.runs}), nên không ghép cặp được.")
    if bs["id"] != ns["id"] or bs["year"] != ns["year"]:
        raise CompareError(f"Hai nhánh bắt đầu ở hai thời điểm khác nhau ({bs['id']} và {ns['id']}), nên không so được.")
    if base.meta.get("params_hash") != branch.meta.get("params_hash"):
        raise CompareError("Hai nhánh không dùng cùng bộ tham số đã lấy mẫu (khác số lần chạy, --fixed-params hoặc mô hình), "
                           "nên không ghép cặp được; hãy chạy lại cả hai với cùng tuỳ chọn.")


def check_shared_streams(base, branch, last_same_step):
    """Mọi giá trị từng lần chạy, ở mọi bước <= last_same_step (bước nhập của thao tác khác nhau sớm nhất), phải giống hệt từng bit.
    Không thì hai nhánh không dùng cùng chuỗi ngẫu nhiên (hoặc khác ở chỗ khác ngoài đầu vào đã khai), và ghép cặp không còn nghĩa."""
    msg = "Hai nhánh không dùng cùng chuỗi ngẫu nhiên, hãy chạy lại cả hai."
    keys = sorted(set(base.arrays) & set(branch.arrays))
    if not keys:
        raise CompareError(msg)
    for key in keys:
        level = key.split(SEP, 1)[0]
        sb, sn = base.meta["steps"][level], branch.meta["steps"][level]
        common = [s for s in sb if s in set(sn) and s <= last_same_step]
        if not common:
            continue
        pb, pn = {s: i for i, s in enumerate(sb)}, {s: i for i, s in enumerate(sn)}
        a = base.arrays[key][[pb[s] for s in common]]
        b = branch.arrays[key][[pn[s] for s in common]]
        if not np.array_equal(a, b, equal_nan=True):
            raise CompareError(msg)
