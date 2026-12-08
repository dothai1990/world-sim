"""data/ref/province_by_year.csv: tỉnh theo mã gazetteer -> tỉnh GADM 4.1 hiện nay, theo năm 1990-2019 (ranh giới là thông tin hành chính, không phải số đo, nên không bị niêm phong).

Quy ước: năm Y là tình trạng ngày 01/01/Y (cùng quy ước với ảnh chụp @Y).
- Gia Lai - Kon Tum tách thành Gia Lai và Kon Tum: gazetteer ghi 1991-08 -> ngày 01/01/1991 còn gộp, từ 01/01/1992 đã tách.  verify
- Đắk Nông tách khỏi Đắk Lắk: gazetteer ghi 2004-01 -> ngày 01/01/2004 đã tách.  verify
- 2005-2019: vùng vẫn 5 tỉnh (Gia Lai, Kon Tum, Đắk Lắk, Đắk Nông, Lâm Đồng), không đổi tên hay ranh giới đáng kể.  verify
Tình trạng cuối năm Y (31/12/Y, dùng cho số liệu thật) = tình trạng 01/01/(Y+1): xem `province_map(Y + 1)`.
"""
from __future__ import annotations

import pandas as pd

from .common import REF, SEAL_LAST, atomic_csv, is_done, mark_done, say

GADM = {  # GID_1 trong GADM 4.1 -> tên
    "VNM.21_1": "Gia Lai",
    "VNM.34_1": "Kon Tum",
    "VNM.15_1": "Đắk Lắk",
    "VNM.16_1": "Đắk Nông",
    "VNM.37_1": "Lâm Đồng",
}
SPLIT_GIA_LAI_KON_TUM = 1992  # năm đầu tiên đã tách tính tại ngày 01/01
SPLIT_DAK_NONG = 2004  # ngày 01/01/2004 đã tách


def province_map(year: int) -> dict[str, list[str]]:
    """province_id (gazetteer) -> các GID_1 của GADM tạo nên tỉnh đó vào năm `year`."""
    m: dict[str, list[str]] = {}
    if year < SPLIT_GIA_LAI_KON_TUM:
        m["VN.GIA_LAI_KON_TUM"] = ["VNM.21_1", "VNM.34_1"]
    else:
        m["VN.GIA_LAI"] = ["VNM.21_1"]
        m["VN.KON_TUM"] = ["VNM.34_1"]
    if year < SPLIT_DAK_NONG:
        m["VN.DAK_LAK"] = ["VNM.15_1", "VNM.16_1"]
    else:
        m["VN.DAK_LAK"] = ["VNM.15_1"]
        m["VN.DAK_NONG"] = ["VNM.16_1"]
    m["VN.LAM_DONG"] = ["VNM.37_1"]
    return m


def gid_to_province(year: int) -> dict[str, str]:
    return {g: p for p, gs in province_map(year).items() for g in gs}


def build() -> None:
    if is_done("ref__province_by_year_v2") and (REF / "province_by_year.csv").exists():
        return
    rows = []
    for y in range(1990, SEAL_LAST + 1):
        for pid, gids in province_map(y).items():
            for g in gids:
                rows.append(dict(province_id=pid, year=y, gadm_gid_1=g, gadm_name_1=GADM[g]))
    df = pd.DataFrame(rows).sort_values(["year", "province_id", "gadm_gid_1"])
    atomic_csv(df, REF / "province_by_year.csv")
    mark_done("ref__province_by_year_v2")
    say("Đã ghi data/ref/province_by_year.csv.")
