"""Thành phần dân tộc theo ô từ GREG (bản đồ tộc người thập niên 1960).

Phương pháp: tỷ lệ diện tích mỗi nhóm GREG trong ô 0,1° (phần ô không có đa giác thì chia theo phần có đa giác;
ô không có đa giác nào thì lấy nhóm gần nhất). Đây là địa lý thập niên 1960, chưa phản ánh di dân sau đó.
Nếu có file data/ref/kinh_share_anchors.csv (do người dùng cung cấp từ điều tra dân số) thì tỷ lệ Kinh
được kéo về số đó theo tỉnh GADM, nội suy giữa các mốc có năm < năm ảnh chụp (không bao giờ dùng mốc từ năm ảnh chụp trở đi).
"""
from __future__ import annotations

import zipfile_deflate64 as zipfile

import numpy as np
import pandas as pd

from .common import RAW, REF, STATE, atomic_parquet, is_done, mark_done, say

GROUP_MAP = {  # tên ngắn trong GREG -> mã trong input-compiler/gazetteer.yaml
    "Vietnamese": "ETH.KINH",
    "Ede": "ETH.EDE",
    "Jarai": "ETH.JRAI",
    "Mnong and Brao": "ETH.MNONG",
    "Banar": "ETH.BAHNAR",
}
OTHER = "ETH.OTHER"  # các nhóm GREG chưa có mã trong gazetteer (Ma, Sedang, Cham, Raglai, Sre...)


def greg_weights(cells: pd.DataFrame) -> pd.DataFrame:
    """Cột cell_id + một cột cho mỗi mã dân tộc (tổng mỗi hàng = 1)."""
    p = STATE / "features" / "greg_weights.parquet"
    if is_done("feat__greg_weights") and p.exists():
        return pd.read_parquet(p)
    import geopandas as gpd
    import shapely
    from shapely.geometry import box

    d = STATE / "greg"
    d.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(RAW / "greg_eth" / "GREG.zip") as z:
        for n in ("GREG.shp", "GREG.shx", "GREG.dbf", "GREG.prj"):
            (d / n).write_bytes(z.read(n))
    g = gpd.read_file(d / "GREG.shp", bbox=(106.5, 10.2, 109.7, 16.2))
    g["eth"] = g.G1SHORTNAM.map(GROUP_MAP).fillna(OTHER)
    g = g.dissolve(by="eth").reset_index()
    ids = sorted(g.eth.unique())
    rows = np.zeros((len(cells), len(ids)))
    for k, c in enumerate(cells.itertuples()):
        sq = box(c.lon, c.lat, c.lon + 0.1, c.lat + 0.1)
        a = np.array([gm.intersection(sq).area for gm in g.geometry])
        if a.sum() < 1e-9:
            pt = shapely.Point(c.lon + 0.05, c.lat + 0.05)
            a = np.zeros(len(g))
            a[int(np.argmin([gm.distance(pt) for gm in g.geometry]))] = 1.0
        rows[k] = a / a.sum()
    out = pd.DataFrame(rows, columns=ids)
    out.insert(0, "cell_id", cells.cell_id.values)
    atomic_parquet(out, p)
    mark_done("feat__greg_weights")
    say("Đã tính thành phần dân tộc từ GREG.")
    return out


def _anchor_table():
    p = REF / "kinh_share_anchors.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p)
    need = {"gadm_gid_1", "year", "kinh_share"}
    if not need <= set(df.columns):
        raise SystemExit("File data/ref/kinh_share_anchors.csv cần các cột gadm_gid_1, year, kinh_share.")
    return df


def _target(anchors: pd.DataFrame, gid: str, year: int):
    """Chỉ dùng mốc điều tra có năm < year (ảnh chụp @year chỉ dựng từ dữ liệu tới hết year-1); giữ mốc gần nhất."""
    a = anchors[(anchors.gadm_gid_1 == gid) & (anchors.year < year)].sort_values("year")
    if a.empty:
        return None
    return float(np.interp(year, a.year.values, a.kinh_share.values))


def anchor_source_year(year: int):
    """Năm điều tra mới nhất (< year) được dùng cho ảnh chụp @year; None nếu không có anchor."""
    a = _anchor_table()
    if a is None:
        return None
    a = a[a.year < year]
    return int(a.year.max()) if len(a) else None


def make_groups_fn(cells: pd.DataFrame):
    """Trả về hàm groups(year, pop, province_ids) -> bảng (cell_id, ethnic_id, pop_share)."""
    w = greg_weights(cells)
    ids = [c for c in w.columns if c != "cell_id"]
    base = w[ids].to_numpy()
    kin_col = ids.index("ETH.KINH") if "ETH.KINH" in ids else None
    anchors = _anchor_table()
    gids = cells.gadm_gid_1.to_numpy()

    def groups(year: int, pop: np.ndarray, province_ids: np.ndarray) -> pd.DataFrame:
        sh = base.copy()
        if anchors is not None and kin_col is not None:
            for gid in np.unique(gids):
                tgt = _target(anchors, gid, year)
                m = gids == gid
                if tgt is None or pop[m].sum() <= 0:
                    continue
                k0 = np.clip(sh[m, kin_col], 0.005, 0.995)
                wt = pop[m] / pop[m].sum()
                lo, hi = -12.0, 12.0
                for _ in range(60):  # tìm hệ số odds để trung bình theo dân số = mục tiêu
                    mid = (lo + hi) / 2
                    odds = k0 / (1 - k0) * np.exp(mid)
                    if (wt * odds / (1 + odds)).sum() < tgt:
                        lo = mid
                    else:
                        hi = mid
                odds = k0 / (1 - k0) * np.exp((lo + hi) / 2)
                k1 = odds / (1 + odds)
                rest = sh[m].copy()
                rest[:, kin_col] = 0
                s = rest.sum(axis=1, keepdims=True)
                other_col = ids.index(OTHER) if OTHER in ids else None
                for r in range(len(rest)):
                    if s[r, 0] <= 0 and other_col is not None:
                        rest[r, other_col], s[r, 0] = 1.0, 1.0
                sh[m] = rest / s * (1 - k1[:, None])
                sh[m, kin_col] = k1
        sh = sh / sh.sum(axis=1, keepdims=True)
        rows = [(cid, eid, float(sh[i, j])) for i, cid in enumerate(w.cell_id) for j, eid in enumerate(ids) if sh[i, j] > 1e-9]
        df = pd.DataFrame(rows, columns=["cell_id", "ethnic_id", "pop_share"])
        df["pop_share"] = df.pop_share / df.groupby("cell_id").pop_share.transform("sum")
        return df

    return groups
