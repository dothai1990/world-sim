"""Bộ sinh số ngẫu nhiên cho ensemble (SPEC D16, ENGINE-CONTRACT mục 5).

- Seed của lần chạy i chỉ phụ thuộc hash ảnh chụp, dấu vân tay mô hình và i (không có hash đầu vào),
  nên hai nhánh cùng điểm bắt đầu dùng cùng chuỗi ngẫu nhiên.
- Mỗi cơ chế, ở mỗi bước, có luồng riêng suy ra từ (seed_i, mã cơ chế, bước); việc lấy tham số có luồng riêng
  suy ra từ (seed_i, "params", mã cơ chế, tên tham số). Luồng không có trạng thái chạy dở nên không
  phụ thuộc cơ chế khác đã lấy bao nhiêu số, và chạy tiếp từ điểm dừng cho đúng kết quả chạy liền.
"""
import hashlib

import numpy as np


def derive_seed(snapshot_hash, fingerprint, i):
    """Seed của lần chạy i: hàm của hash ảnh chụp, dấu vân tay mô hình và i."""
    d = hashlib.sha256(f"{snapshot_hash}:{fingerprint}:{i}".encode("utf-8")).digest()
    return int.from_bytes(d[:8], "big")


def _key(name):
    """Mã 32 bit ổn định của một tên (dùng làm khoá con của SeedSequence)."""
    return int.from_bytes(hashlib.sha256(name.encode("utf-8")).digest()[:4], "big")


def _gen(seed, spawn_key):
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy=int(seed), spawn_key=spawn_key)))


class EnsembleRNG:
    """Gọi như numpy nhưng trả mảng có thêm trục đầu = số lần chạy (R, ...).

    Mỗi lần chạy lấy số từ Generator của riêng nó nên kết quả lần chạy i không phụ thuộc số lần chạy R.
    Generator tạo lúc cần dùng lần đầu.
    """

    def __init__(self, seeds, spawn_key):
        self.seeds = list(seeds)
        self.key = tuple(spawn_key)
        self.R = len(self.seeds)
        self._gens = None

    @property
    def gens(self):
        if self._gens is None:
            self._gens = [_gen(s, self.key) for s in self.seeds]
        return self._gens

    def random(self, size):
        return np.stack([g.random(size) for g in self.gens])

    def normal(self, size):
        return np.stack([g.standard_normal(size) for g in self.gens])


class Streams:
    """Phát luồng ngẫu nhiên cho từng (cơ chế, bước) và cho việc lấy tham số."""

    def __init__(self, seeds):
        self.seeds = [int(s) for s in seeds]
        self._mech = {}

    def for_mech(self, mech_id, step):
        k = self._mech.get(mech_id)
        if k is None:
            k = self._mech[mech_id] = _key("mech:" + mech_id)
        return EnsembleRNG(self.seeds, (k, int(step)))

    def param_uniform(self, mech_id, name):
        """Một số U(0,1) cho mỗi lần chạy, riêng cho tham số (mech_id, name): mảng (R,)."""
        key = (_key("params"), _key(mech_id), _key(name))
        return np.array([_gen(s, key).random() for s in self.seeds])
