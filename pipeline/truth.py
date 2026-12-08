"""data/truth/: số liệu thật theo năm, chỉ để chấm điểm (engine không đọc).

Truth năm Y = trạng thái CUỐI năm Y (31/12/Y); engine so nó với ảnh chụp @(Y+1). Tỉnh theo ranh giới 31/12/Y.

NIÊM PHONG: file này chỉ ghi các năm <= TRAIN_LAST (2009), trừ price.coffee (đòn bẩy ngoại sinh do người dùng đưa vào, giữ tới 2019).
Số thật 2010-2019 của mọi biến khác nằm ở data/sealed/truth/ (pipeline/sealed.py)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .common import REGION, SEAL_LAST, TRAIN_LAST, TRUTH, atomic_parquet, atomic_write_text, is_done, mark_done, say
from .ref import gid_to_province

COLS = ["level", "unit_id", "year", "value", "source", "conf", "anchor_lo", "anchor_hi"]
# anchor_lo/anchor_hi = năm của các mốc đo được mà giá trị của dòng này dựa vào. Dòng đo được: cả hai = year.
# Dòng nội suy (HYDE 1991-1999): hai mốc nguồn (1990, 2000), nên giá trị năm 1991-1999 mang thông tin của mốc 2000.
# calibration/truthguard.py bỏ mọi dòng có anchor_hi >= năm bắt đầu cửa sổ kiểm tra.
HYDE_ANCHORS = (1990, 2000)
DONE = "truth__v2"   # v2: số thật tới 2009 (+ ESA CCI, WorldPop 2006-2009, sản lượng cà phê, giá tới 2019)
TRAIN_YEARS = list(range(1990, TRAIN_LAST + 1))
HYDE_SRC = "HYDE 3.2.1 popc"
ESA_SRC = "ESA CCI land cover cropland (LCCS 10/11/12/20 = 1; 30 = 0,75; 40 = 0,25)"
WP_SRC = "WorldPop 1 km"
FAO_AREA_SRC = "FAOSTAT diện tích thu hoạch cà phê xanh, cả nước"
FAO_PROD_SRC = "FAOSTAT sản lượng cà phê xanh, cả nước"
PRICE_SRC = "World Bank Pink Sheet, Robusta"


def national_rows(df: pd.DataFrame, col: str, unit_id: str, source: str, y0: int, y1: int, level: str = "region") -> pd.DataFrame:
    d = df[(df.year >= y0) & (df.year <= y1)]
    return pd.DataFrame(dict(level=level, unit_id=unit_id, year=d.year.astype(int).to_numpy(), value=d[col].astype(float).to_numpy(),
                             source=source, conf="green", anchor_lo=d.year.astype(int).to_numpy(), anchor_hi=d.year.astype(int).to_numpy()))


def _levels(cells: pd.DataFrame, year: int, vals: np.ndarray, how: str, source: str, conf: str,
            anchors: tuple[int, int] | None = None) -> list[pd.DataFrame]:
    """Một biến theo ô -> ba mức: ô, tỉnh (theo ranh giới năm đó), vùng. how: 'mean' (theo diện tích) hoặc 'sum'."""
    prov = cells.gadm_gid_1.map(gid_to_province(year + 1)).to_numpy()  # cuối năm Y = ranh giới ngày 01/01/(Y+1)
    w = cells.area_km2.to_numpy()
    lo, hi = anchors if anchors else (year, year)
    out = [pd.DataFrame(dict(level="cell", unit_id=cells.cell_id.to_numpy(), year=year, value=vals, source=source, conf=conf,
                             anchor_lo=lo, anchor_hi=hi))]
    d = pd.DataFrame(dict(p=prov, v=vals, w=w))
    if how == "sum":
        g = d.groupby("p").v.sum()
        reg = float(vals.sum())
    else:
        g = d.groupby("p").apply(lambda x: float(np.average(x.v, weights=x.w)))
        reg = float(np.average(vals, weights=w))
    out.append(pd.DataFrame(dict(level="province", unit_id=g.index.to_numpy(), year=year, value=g.values, source=source, conf=conf,
                                 anchor_lo=lo, anchor_hi=hi)))
    out.append(pd.DataFrame(dict(level="region", unit_id=[REGION], year=year, value=[reg], source=source, conf=conf,
                                 anchor_lo=lo, anchor_hi=hi)))
    return out


def finish(var: str, parts: list[pd.DataFrame], out_dir) -> None:
    df = pd.concat(parts, ignore_index=True)[COLS]
    df["year"] = df["year"].astype("int64")
    df["anchor_lo"] = df["anchor_lo"].astype("int64")
    df["anchor_hi"] = df["anchor_hi"].astype("int64")
    df["value"] = df["value"].astype("float64")
    atomic_parquet(df, out_dir / f"{var}.parquet")


def build(ctx: dict) -> None:
    if is_done(DONE) and (TRUTH / "events.csv").exists():
        return
    cells = ctx["cells"]
    tables: dict[str, list[pd.DataFrame]] = {k: [] for k in
                                             ["land.forest_frac", "land.crop_frac", "clim.precip_anom", "pop.total", "land.coffee_ha",
                                              "econ.coffee_prod_t", "price.coffee"]}
    for y in TRAIN_YEARS:
        tables["land.forest_frac"] += _levels(cells, y, ctx["tmf"][y].tmf_forest_frac.to_numpy(), "mean",
                                              "JRC TMF AnnualChange (v1_2025)", "green")
        interp = HYDE_ANCHORS[0] < y < HYDE_ANCHORS[1]
        anc = HYDE_ANCHORS if interp else None
        tables["land.crop_frac"] += _levels(cells, y, ctx["hyde"][y].crop_frac.to_numpy(), "mean",
                                            "HYDE 3.2.1 cropland" + (" (nội suy)" if interp else ""), "grey" if interp else "yellow", anc)
        if y in ctx["esa"]:
            tables["land.crop_frac"] += _levels(cells, y, ctx["esa"][y].esa_crop_frac.to_numpy(), "mean", ESA_SRC, "yellow")
        tables["clim.precip_anom"] += _levels(cells, y, ctx["precip_anom"][y], "mean", "CHIRPS v2 mưa năm", "green")
        tables["pop.total"] += _levels(cells, y, ctx["hyde"][y]["pop"].to_numpy(), "sum",
                                       HYDE_SRC + (" (nội suy)" if interp else ""), "grey" if interp else "yellow", anc)
        if y in ctx["worldpop"]:   # nguồn số dân chính từ 2000 (HYDE là nguồn phụ)
            tables["pop.total"] += _levels(cells, y, ctx["worldpop"][y].pop_worldpop.to_numpy(), "sum", WP_SRC, "yellow")
    tables["land.coffee_ha"].append(national_rows(ctx["fao"].rename(columns={"area_ha": "v"}), "v", "VN", FAO_AREA_SRC, 1986, TRAIN_LAST))
    tables["econ.coffee_prod_t"].append(national_rows(ctx["prod"], "prod_t", "VN", FAO_PROD_SRC, 1986, TRAIN_LAST))
    # giá cà phê là đòn bẩy ngoại sinh: giữ chuỗi đầy đủ tới 2019 (không phải mục tiêu bị che)
    tables["price.coffee"].append(national_rows(ctx["price"], "robusta_usd_kg", "WORLD", PRICE_SRC, 1986, SEAL_LAST))
    for var, parts in tables.items():
        finish(var, parts, TRUTH)
    if not (TRUTH / "events.csv").exists():  # mã hóa tay về sau; không ghi đè
        atomic_write_text(TRUTH / "events.csv", "date,province_id,kind,severity,source_url\n")
    mark_done(DONE)
    say("Đã ghi data/truth/ (tới 2009; giá cà phê tới 2019).")
