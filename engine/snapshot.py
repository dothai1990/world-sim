"""Đọc ảnh chụp theo hợp đồng (mục 2) và kiểm tra hash."""
import hashlib
import json
from pathlib import Path

import pandas as pd

from .errors import EngineError


def compute_hash(path):
    """sha256 nội dung các file (trừ meta.json), theo thứ tự tên file."""
    h = hashlib.sha256()
    for f in sorted(p for p in Path(path).iterdir() if p.is_file() and p.name != "meta.json"):
        h.update(f.read_bytes())
    return h.hexdigest()


class Snapshot:
    def __init__(self, path, meta, cells, groups, provinces, world):
        self.path = Path(path)
        self.meta = meta
        self.cells = cells
        self.groups = groups
        self.provinces = provinces
        self.world = world

    @property
    def hash(self):
        return self.meta["hash"]


def load_snapshot(path, verify=True):
    path = Path(path)
    if not path.is_dir():
        raise EngineError(f"Không thấy ảnh chụp '{path.name}', kiểm tra lại thư mục sau --snapshots.")
    try:
        meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
        cells = pd.read_parquet(path / "cells.parquet")
        groups = pd.read_parquet(path / "groups.parquet")
        provinces = pd.read_parquet(path / "provinces.parquet")
        world = json.loads((path / "world.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError) as e:
        raise EngineError(f"Ảnh chụp '{path.name}' thiếu file hoặc file hỏng ({e.__class__.__name__}), hãy tạo lại ảnh chụp.")
    if verify:
        if "hash" not in meta or compute_hash(path) != meta["hash"]:
            raise EngineError(f"Ảnh chụp '{path.name}' không khớp mã kiểm tra, hãy tạo lại ảnh chụp thay vì sửa tay.")
    for col in ("cell_id", "lat", "lon", "area_km2", "province_id"):
        if col not in cells.columns:
            raise EngineError(f"Ảnh chụp thiếu cột '{col}' trong cells, hãy tạo lại ảnh chụp.")
    return Snapshot(path, meta, cells, groups, provinces, world)
