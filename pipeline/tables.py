"""Bảng số liệu nhỏ: giá cà phê (Pink Sheet) và diện tích, sản lượng cà phê quốc gia (FAOSTAT).

Quy tắc niêm phong: data/ref/ chỉ giữ FAOSTAT tới TRAIN_LAST (2009); FAOSTAT từ 2010 chỉ vào data/sealed (xem pipeline/sealed.py).
Giá cà phê là đòn bẩy ngoại sinh (người dùng đưa vào làm đầu vào), không phải mục tiêu bị che: giữ cả chuỗi tới 2019."""
from __future__ import annotations

import zipfile_deflate64 as zipfile

import openpyxl
import pandas as pd

from .common import RAW, REF, SEAL_LAST, TRAIN_LAST, atomic_csv, is_done, mark_done, say

PS = RAW / "worldbank_pinksheet" / "CMO-Historical-Data-Monthly.xlsx"
FAO = RAW / "faostat_qcl" / "Production_Crops_Livestock_E_All_Data_(Normalized).zip"


def coffee_price_yearly() -> pd.DataFrame:
    """Giá tháng -> trung bình năm (USD/kg), cột robusta và arabica."""
    wb = openpyxl.load_workbook(PS, read_only=True, data_only=True)
    rows = list(wb["Monthly Prices"].iter_rows(values_only=True))
    hdr = next(i for i, r in enumerate(rows[:15]) if r and any(isinstance(c, str) and c.strip() == "Coffee, Robusta" for c in r))
    ar = next(j for j, c in enumerate(rows[hdr]) if isinstance(c, str) and c.strip() == "Coffee, Arabica")
    ro = next(j for j, c in enumerate(rows[hdr]) if isinstance(c, str) and c.strip() == "Coffee, Robusta")
    unit_a, unit_r = str(rows[hdr + 1][ar]).strip(), str(rows[hdr + 1][ro]).strip()
    if unit_a != "($/kg)" or unit_r != "($/kg)":
        raise SystemExit("Đơn vị giá cà phê không phải USD/kg; hãy kiểm tra lại file Pink Sheet.")
    recs = []
    for r in rows[hdr + 2:]:
        if r[0] and isinstance(r[0], str) and "M" in r[0]:
            y, m = r[0].split("M")
            a, b = r[ar], r[ro]
            recs.append(dict(year=int(y), month=int(m),
                             arabica=pd.to_numeric(a, errors="coerce"), robusta=pd.to_numeric(b, errors="coerce")))
    df = pd.DataFrame(recs)
    g = df.groupby("year").agg(arabica_usd_kg=("arabica", "mean"), robusta_usd_kg=("robusta", "mean"),
                               n_months=("robusta", "count")).reset_index()
    return g


def faostat_coffee(element: str, unit: str) -> pd.DataFrame:
    """Chuỗi FAOSTAT cà phê xanh của Việt Nam, đủ mọi năm có trong file (kể cả >= 2010: CHỈ dùng bởi pipeline/sealed.py).
    element: 'Area harvested' (ha) hoặc 'Production' (t)."""
    with zipfile.ZipFile(FAO) as z:
        name = next(n for n in z.namelist() if n.endswith("(Normalized).csv"))
        with z.open(name) as f:
            df = pd.read_csv(f, encoding="latin-1", usecols=["Area", "Item", "Element", "Year", "Unit", "Value", "Flag"],
                             low_memory=False)
    df = df[(df.Area == "Viet Nam") & (df.Item == "Coffee, green") & (df.Element == element)]
    if df.empty:
        raise SystemExit(f"Không thấy {element} cà phê Việt Nam trong FAOSTAT; hãy tải lại data/raw/faostat_qcl.")
    if set(df.Unit) != {unit}:
        raise SystemExit(f"Đơn vị FAOSTAT {element} không phải {unit}; hãy kiểm tra lại file.")
    out = df[["Year", "Value", "Flag"]].rename(columns={"Year": "year", "Value": "value", "Flag": "flag"})
    return out.sort_values("year").reset_index(drop=True)


def faostat_coffee_area() -> pd.DataFrame:
    """Diện tích thu hoạch cà phê xanh của Việt Nam (ha), theo năm, chỉ tới TRAIN_LAST."""
    d = faostat_coffee("Area harvested", "ha").rename(columns={"value": "area_ha"})
    return d[d.year <= TRAIN_LAST].reset_index(drop=True)


def faostat_coffee_prod() -> pd.DataFrame:
    """Sản lượng cà phê xanh của Việt Nam (tấn), theo năm, chỉ tới TRAIN_LAST."""
    d = faostat_coffee("Production", "t").rename(columns={"value": "prod_t"})
    return d[d.year <= TRAIN_LAST].reset_index(drop=True)


def build() -> None:
    if not (is_done("ref__coffee_price_yearly_v2") and (REF / "coffee_price_yearly.csv").exists()):
        p = coffee_price_yearly()
        atomic_csv(p[p.year <= SEAL_LAST].round(4), REF / "coffee_price_yearly.csv")
        mark_done("ref__coffee_price_yearly_v2")
        say("Đã ghi data/ref/coffee_price_yearly.csv.")
    if not (is_done("ref__faostat_coffee_v2") and (REF / "faostat_coffee_area_vn.csv").exists()
            and (REF / "faostat_coffee_prod_vn.csv").exists()):
        atomic_csv(faostat_coffee_area(), REF / "faostat_coffee_area_vn.csv")
        atomic_csv(faostat_coffee_prod(), REF / "faostat_coffee_prod_vn.csv")
        mark_done("ref__faostat_coffee_v2")
        say(f"Đã ghi data/ref/faostat_coffee_area_vn.csv và faostat_coffee_prod_vn.csv (tới {TRAIN_LAST}).")
