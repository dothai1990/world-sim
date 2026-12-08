"""Lưới 0,1° của vùng Tây Nguyên và các hàm gom raster về ô."""
from __future__ import annotations

import json
import math
import zipfile_deflate64 as zipfile

import numpy as np
import pandas as pd

from .common import RAW

R_KM = 6371.0088


def cell_area_km2(lat_sw: np.ndarray | float, dlat: float = 0.1, dlon: float = 0.1):
    """Diện tích mặt cầu của ô có góc tây-nam ở lat_sw."""
    lat1 = np.radians(lat_sw)
    lat2 = np.radians(np.asarray(lat_sw) + dlat)
    return R_KM**2 * np.radians(dlon) * (np.sin(lat2) - np.sin(lat1))


def cell_id(lat_idx: int, lon_idx: int) -> str:
    return f"c{int(lat_idx)}_{int(lon_idx)}"


def load_gadm_provinces():
    """Đọc GADM cấp 1 (chỉ 5 tỉnh Tây Nguyên): trả về {GID_1: shapely geometry}."""
    import shapely
    from shapely.geometry import shape

    want = {"VNM.21_1", "VNM.34_1", "VNM.15_1", "VNM.16_1", "VNM.37_1"}
    with zipfile.ZipFile(RAW / "gadm41_vnm" / "gadm41_VNM_1.json.zip") as z:
        gj = json.loads(z.read("gadm41_VNM_1.json"))
    out = {}
    for f in gj["features"]:
        g = f["properties"]["GID_1"]
        if g in want:
            out[g] = shape(f["geometry"]).buffer(0)
    if set(out) != want:
        raise SystemExit("Thiếu tỉnh trong GADM; hãy tải lại data/raw/gadm41_vnm.")
    return out


def build_cells() -> pd.DataFrame:
    """Ô có tâm nằm trong ranh giới vùng (hợp 5 tỉnh GADM hiện nay = vùng ở mọi năm 1990-2005)."""
    import shapely

    prov = load_gadm_provinces()
    minx = min(g.bounds[0] for g in prov.values())
    miny = min(g.bounds[1] for g in prov.values())
    maxx = max(g.bounds[2] for g in prov.values())
    maxy = max(g.bounds[3] for g in prov.values())
    i0, i1 = math.floor((miny + 90) * 10 + 1e-9), math.floor((maxy + 90) * 10 + 1e-9)
    j0, j1 = math.floor((minx + 180) * 10 + 1e-9), math.floor((maxx + 180) * 10 + 1e-9)
    ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing="ij")
    ii, jj = ii.ravel(), jj.ravel()
    lat = np.round(ii / 10 - 90, 1)
    lon = np.round(jj / 10 - 180, 1)
    cx, cy = lon + 0.05, lat + 0.05
    gid = np.full(len(ii), "", dtype=object)
    for g, geom in prov.items():
        inside = shapely.contains_xy(geom, cx, cy)
        gid[inside & (gid == "")] = g
    keep = gid != ""
    df = pd.DataFrame(
        dict(lat_idx=ii[keep], lon_idx=jj[keep], lat=lat[keep], lon=lon[keep], gadm_gid_1=gid[keep])
    )
    df["cell_id"] = [cell_id(a, b) for a, b in zip(df.lat_idx, df.lon_idx)]
    df["area_km2"] = np.round(cell_area_km2(df.lat.values), 3)
    return df.sort_values(["lat_idx", "lon_idx"]).reset_index(drop=True)


def _bounds(idx: np.ndarray):
    """Vị trí bắt đầu từng nhóm liên tiếp của một mảng chỉ số ô."""
    return np.concatenate(([0], np.flatnonzero(idx[1:] != idx[:-1]) + 1))


def aggregate_raster(src, cells: pd.DataFrame, indicators, *, chunk_rows: int = 1024):
    """Gom raster về ô 0,1° bằng cách gán mỗi điểm ảnh cho ô chứa tâm điểm ảnh.

    src: rasterio dataset (bắc lên trên, không xoay).
    indicators(arr) -> dict tên -> mảng số (cùng hình dạng arr) cần cộng theo ô.
    Trả về dict tên -> mảng 2D [lat_idx - i0, lon_idx - j0] cùng với (i0, j0).
    """
    t = src.transform
    dx, dy = t.a, -t.e
    i0, i1 = int(cells.lat_idx.min()), int(cells.lat_idx.max())
    j0, j1 = int(cells.lon_idx.min()), int(cells.lon_idx.max())
    west, south = j0 / 10 - 180, i0 / 10 - 90
    east, north = (j1 + 1) / 10 - 180, (i1 + 1) / 10 - 90
    c_lo = max(0, int(math.floor((west - t.c) / dx)))
    c_hi = min(src.width, int(math.ceil((east - t.c) / dx)))
    r_lo = max(0, int(math.floor((t.f - north) / dy)))
    r_hi = min(src.height, int(math.ceil((t.f - south) / dy)))
    ncols = c_hi - c_lo
    col_lon = t.c + (np.arange(c_lo, c_hi) + 0.5) * dx
    col_idx = np.floor((col_lon + 180) * 10).astype(np.int64)
    cb = _bounds(col_idx)
    col_cells = col_idx[cb] - j0
    ok_col = (col_cells >= 0) & (col_cells <= j1 - j0)
    out: dict[str, np.ndarray] = {}
    from rasterio.windows import Window

    for r in range(r_lo, r_hi, chunk_rows):
        h = min(chunk_rows, r_hi - r)
        arr = src.read(1, window=Window(c_lo, r, ncols, h))
        row_lat = t.f - (np.arange(r, r + h) + 0.5) * dy
        row_idx = np.floor((row_lat + 90) * 10).astype(np.int64)
        rb = _bounds(row_idx)
        row_cells = row_idx[rb] - i0
        for name, x in indicators(arr).items():
            x = x.astype(np.float64)
            a = np.add.reduceat(x, rb, axis=0)
            a = np.add.reduceat(a, cb, axis=1)
            if name not in out:
                out[name] = np.zeros((i1 - i0 + 1, j1 - j0 + 1))
            for k, rc in enumerate(row_cells):
                if 0 <= rc <= i1 - i0:
                    out[name][rc, col_cells[ok_col]] += a[k, ok_col]
    return out, i0, j0


def pick(arr2d: np.ndarray, cells: pd.DataFrame, i0: int, j0: int) -> np.ndarray:
    return arr2d[cells.lat_idx.values - i0, cells.lon_idx.values - j0]


def aggregate_array(arr: np.ndarray, row_lat: np.ndarray, col_lon: np.ndarray, cells: pd.DataFrame, indicators):
    """Như aggregate_raster nhưng cho mảng đã đọc sẵn: row_lat/col_lon là tọa độ tâm điểm ảnh (độ)."""
    i0, i1 = int(cells.lat_idx.min()), int(cells.lat_idx.max())
    j0, j1 = int(cells.lon_idx.min()), int(cells.lon_idx.max())
    row_idx = np.floor((row_lat + 90) * 10 + 1e-9).astype(np.int64)
    col_idx = np.floor((col_lon + 180) * 10 + 1e-9).astype(np.int64)
    # sắp xếp để các nhóm liên tiếp
    ro, co = np.argsort(row_idx, kind="stable"), np.argsort(col_idx, kind="stable")
    arr = arr[np.ix_(ro, co)]
    row_idx, col_idx = row_idx[ro], col_idx[co]
    rb, cb = _bounds(row_idx), _bounds(col_idx)
    rc, cc = row_idx[rb] - i0, col_idx[cb] - j0
    rok, cok = (rc >= 0) & (rc <= i1 - i0), (cc >= 0) & (cc <= j1 - j0)
    out = {}
    for name, x in indicators(arr).items():
        a = np.add.reduceat(x.astype(np.float64), rb, axis=0)
        a = np.add.reduceat(a, cb, axis=1)
        o = np.zeros((i1 - i0 + 1, j1 - j0 + 1))
        o[np.ix_(rc[rok], cc[cok])] = a[np.ix_(rok, cok)]
        out[name] = o
    return out, i0, j0
