"""Dựng ảnh chụp data/snapshots/REG.TAY_NGUYEN@<năm>/ đúng hợp đồng docs/ENGINE-CONTRACT.md."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from .common import (REGION, SNAP, YEARS, atomic_write_json, atomic_write_text, is_done, mark_done, now_iso, say)
from .ref import gid_to_province, province_map

GRID_DEG = 0.1
TN_SHARE = 0.75        # tỷ lệ diện tích cà phê cả nước nằm ở Tây Nguyên (giả định, verify)
COFFEE_OF_CROP = 0.8   # cà phê tối đa 80% diện tích đất canh tác của ô (hợp đồng: cà phê <= đất canh tác)
CLIM_START = 1981      # khí hậu nền CHIRPS bắt đầu 1981 và kết thúc ở năm Y-1
SUIT_RAIN_END = 1989   # mưa dùng cho độ thích hợp (tĩnh): TB 1981-1989, kết thúc trước ảnh chụp đầu tiên
GREG_YEAR = 1964       # bản đồ Atlas Narodov Mira (GREG)
YOUNG_WINDOW = 3       # cà phê vối cho trái sau ~3 năm: diện tích "đang lớn" = tăng của diện tích thu hoạch trong 3 năm tới
YOUNG_MAX_RATIO = 1.0  # trần tỷ lệ cà phê chưa cho trái / đang cho trái (không có số để biện minh tỷ lệ lớn hơn; verify)

def natural_increase_for(year: int) -> tuple[float, int, str]:
    """Tăng tự nhiên (1/năm) cho ảnh chụp @year: mốc gần nhất có anchor_hi <= year-1 trong data/ref/natural_increase_tay_nguyen.csv
    (giữ giá trị gần nhất, KHÔNG nội suy tới mốc sau; anchor_lo/anchor_hi = năm các mốc đo được mà dòng dựa vào, mốc nào dựa vào số
    sau Y-1 thì không được dùng). Trả về (giá trị, năm mốc, ghi chú nguồn)."""
    import pandas as pd
    from .common import REF
    t = pd.read_csv(REF / "natural_increase_tay_nguyen.csv")
    t = t[t.anchor_hi <= year - 1].sort_values("anchor_year")
    if t.empty:
        raise SystemExit(f"Không có mốc tăng tự nhiên nào có anchor_hi <= {year - 1} trong data/ref/natural_increase_tay_nguyen.csv.")
    r = t.iloc[-1]
    return float(r.nir), int(r.anchor_year), str(r.source)


def young_ratio(fao_area, last: int) -> float:
    """Tỷ lệ cà phê chưa cho trái / đang cho trái tại 01/01/(last+1), từ diện tích thu hoạch FAOSTAT các năm <= last.
    Cây trồng trong 36 tháng gần nhất cho trái sau đó, nên diện tích chưa cho trái ~ tăng của diện tích thu hoạch trong 3 năm tới.
    Ước lượng bằng cách giữ nguyên tốc độ tăng gộp của (last-3 .. last): r = H(last)/H(last-3) - 1, chặn trong [0, YOUNG_MAX_RATIO]."""
    h1, h0 = float(fao_area[last]), float(fao_area[last - YOUNG_WINDOW])
    return float(min(max(h1 / h0 - 1.0, 0.0), YOUNG_MAX_RATIO))


def variables_meta(year: int, info: dict) -> dict:
    """Mô tả biến cho meta.json của ảnh chụp @year; info chứa năm nguồn và nhãn thay đổi theo năm."""
    last = year - 1
    v = {
        "pop.total": dict(unit="người", level="cell", conf=info["pop_conf"], source_year=info["hyde_year"],
                          anchor_lo=info["hyde_lo"], anchor_hi=info["hyde_year"],
                          source="HYDE 3.2.1 popc 5 phút chia lại về ô 0,1°; mốc HYDE mới nhất <= Y-1" + ("; ngoại suy tuyến tính từ hai mốc quá khứ tới Y-1" if info["hyde_extrap"] else ""),
                          also_in=["provinces"]),
        "pop.kinh_share": dict(unit="0-1", level="cell", conf="grey", source_year=info["kinh_year"],
                               source="GREG (bản đồ Liên Xô thập niên 1960) theo diện tích" + ("; kéo theo điều tra dân số" if info["kinh_year"] != GREG_YEAR else "; chưa hiệu chỉnh bằng điều tra")),
        "land.forest_frac": dict(unit="0-1", level="cell", conf=info["forest_conf"], source_year=last,
                                 source=("JRC TMF AnnualChange, trạng thái cuối năm Y-1 (lớp 1, 2, 4)" if year > 1990 else
                                         "TMF chưa có 1989: ngoại suy lùi từ xu hướng TMF 1990-1995 (dùng số liệu sau năm ảnh chụp, được phép riêng cho @1990)")),
        "land.crop_frac": dict(unit="0-1", level="cell", conf=info["pop_conf"], source_year=info["hyde_year"],
                               anchor_lo=info["hyde_lo"], anchor_hi=info["hyde_year"],
                               source="HYDE 3.2.1 cropland; mốc <= Y-1, ngoại suy từ quá khứ nếu cần; giới hạn để rừng + đất canh tác <= 1"),
        "land.coffee_ha": dict(unit="ha", level="cell", conf="grey", source_year=last, also_in=["provinces"],
                               source="FAOSTAT diện tích cà phê cả nước năm Y-1 x tỷ lệ Tây Nguyên, phân bổ theo độ thích hợp và đất canh tác; <= đất canh tác của ô"),
        "land.coffee_young_ha": dict(unit="ha", level="cell", conf="grey", source_year=last,
                                     source=("Cà phê chưa cho trái (trồng trong 36 tháng gần nhất): land.coffee_ha x (H(Y-1)/H(Y-4) - 1), "
                                             "H = FAOSTAT diện tích thu hoạch cả nước, chặn [0, 1]; xem pipeline/snapshot.py:young_ratio; ước lượng, chưa kiểm chứng")),
        "pop.natural_growth_rate": dict(unit="1/năm", level="province", conf="grey", source_year=info["nir_year"],
                                        anchor_lo=info["nir_year"], anchor_hi=info["nir_year"],
                                        source="data/ref/natural_increase_tay_nguyen.csv, mốc gần nhất <= Y-1 giữ nguyên (không nội suy tới mốc sau); " + info["nir_source"]),
        "land.coffee_suit": dict(unit="0-1", level="cell", conf="yellow", source_year=SUIT_RAIN_END,
                                 source="Quy tắc độ cao (SRTM 90 m, tĩnh) x mưa năm TB 1981-1989 (CHIRPS); tĩnh"),
        "clim.precip_anom": dict(unit="độ lệch chuẩn", level="cell", conf="green", source_year=last,
                                 source=f"CHIRPS v2 mưa năm Y-1 so với TB và độ lệch chuẩn {CLIM_START}-{last} của ô"),
        "price.coffee": dict(unit="USD/kg", level="world", conf="green", source_year=last,
                             source="World Bank Pink Sheet, Robusta, trung bình năm Y-1, giá danh nghĩa"),
    }
    return v


CELL_VARS = ["pop.total", "pop.kinh_share", "land.forest_frac", "land.crop_frac", "land.coffee_ha", "land.coffee_suit", "clim.precip_anom",
             "land.coffee_young_ha"]


def snap_dir(year: int) -> Path:
    return SNAP / f"{REGION}@{year}"


def hash_dir(d: Path) -> str:
    """sha256 nội dung các file khác (theo thứ tự tên), không gồm meta.json."""
    h = hashlib.sha256()
    for f in sorted(d.iterdir(), key=lambda p: p.name):
        if f.name == "meta.json" or not f.is_file():
            continue
        h.update(f.read_bytes())
    return h.hexdigest()


# ---------- độ thích hợp cà phê (tĩnh) ----------
def suitability(elev_m: np.ndarray, rain_mm: np.ndarray) -> np.ndarray:
    """Quy tắc đơn giản, xem docs/DATA.md.
    Độ cao: 0 dưới 150 m, tăng tới 1 ở 400 m, giữ 1 tới 1300 m (Robusta 400-800, Arabica 1000-1500), giảm về 0 ở 1700 m.
    Mưa năm (TB 1981-1989, kết thúc trước ảnh chụp đầu tiên): 0 dưới 800 mm, 1 từ 1400 tới 2800 mm, giảm về 0,3 ở 4000 mm.
    Độ thích hợp = tích hai điểm."""
    e = np.interp(elev_m, [150, 400, 1300, 1700], [0, 1, 1, 0])
    r = np.interp(rain_mm, [800, 1400, 2800, 4000], [0, 1, 1, 0.3])
    return np.round(e * r, 4)


def allocate_coffee(total_ha: float, area_km2: np.ndarray, suit: np.ndarray, crop: np.ndarray) -> np.ndarray:
    """Phân bổ diện tích cà phê xuống ô: trọng số = đất canh tác (ha) x suit^2; trần 80% đất canh tác của ô.
    Nếu tổng trần nhỏ hơn mục tiêu thì phần dư bị bỏ (không vượt đất canh tác)."""
    crop_ha = crop * area_km2 * 100
    w = crop_ha * suit**2
    cap = COFFEE_OF_CROP * crop_ha
    x = np.zeros_like(w)
    free = w > 0
    remaining = total_ha
    for _ in range(50):
        if remaining < 1e-6 or not free.any():
            break
        add = remaining * w * free / (w * free).sum()
        new = np.minimum(x + add, cap)
        remaining -= (new - x).sum()
        x = new
        free = free & (x < cap - 1e-9)
    return x


def province_aggregate(df: pd.DataFrame, pop_conf: str, nir: float = None) -> pd.DataFrame:
    g = df.groupby("province_id")
    out = pd.DataFrame({
        "province_id": list(g.groups.keys()),
        "pop.total": g["pop.total"].sum().values,
        "land.coffee_ha": g["land.coffee_ha"].sum().values,
    })
    out["pop.total__conf"] = pop_conf
    out["land.coffee_ha__conf"] = "grey"
    if nir is not None:
        out["pop.natural_growth_rate"] = float(nir)
        out["pop.natural_growth_rate__conf"] = "grey"
    return out.sort_values("province_id").reset_index(drop=True)


def build_year(year: int, ctx: dict) -> None:
    """Ảnh chụp @year = trạng thái 01/01/year, chỉ dùng dữ liệu tới hết year-1 (xem docs/ENGINE-CONTRACT.md §1)."""
    name = f"snapshot__{year}"
    d = snap_dir(year)
    if is_done(name) and (d / "meta.json").exists():
        return
    last = year - 1
    cells = ctx["cells"]
    g2p = gid_to_province(year)  # ranh giới tỉnh ngày 01/01/year
    df = pd.DataFrame({"cell_id": cells.cell_id, "lat": cells.lat, "lon": cells.lon, "area_km2": cells.area_km2,
                       "province_id": cells.gadm_gid_1.map(g2p)})
    # rừng: TMF cuối năm Y-1; @1990 ngoại suy lùi từ xu hướng 1990-1995
    if year > 1990:
        forest = ctx["tmf"][last]["tmf_forest_frac"].to_numpy()
        forest_conf = "green"
    else:
        f90, f95 = ctx["tmf"][1990]["tmf_forest_frac"].to_numpy(), ctx["tmf"][1995]["tmf_forest_frac"].to_numpy()
        forest = np.clip(f90 + (f90 - f95) / 5, 0, 1)
        forest_conf = "yellow"
    hy, hyde_year, extrap = ctx["hyde_snapshot"](year)
    pop = hy["pop"].to_numpy()
    crop = np.minimum(hy["crop_frac"].to_numpy(), 1 - forest)  # rừng + đất canh tác <= 1 (TMF đo được nên giữ rừng)
    pop_conf = "grey" if extrap else "yellow"
    suit = ctx["suit"]
    nat = float(ctx["fao"].set_index("year").area_ha[last])
    coffee = allocate_coffee(nat * TN_SHARE, df.area_km2.to_numpy(), suit, crop)
    fao_s = ctx["fao"].set_index("year").area_ha
    ratio = young_ratio(fao_s, last)
    crop_ha = crop * df.area_km2.to_numpy() * 100
    young = np.minimum(coffee * ratio, np.maximum(crop_ha - coffee, 0.0))   # cà phê + chưa cho trái <= đất canh tác của ô
    nir, nir_year, nir_src = natural_increase_for(year)
    groups = ctx["groups_by_year"](year, pop, df.province_id.to_numpy())
    kinh = groups[groups.ethnic_id == "ETH.KINH"].set_index("cell_id").pop_share.reindex(df.cell_id).fillna(0).to_numpy()
    # mưa: năm Y-1 so với khí hậu nền CLIM_START..Y-1
    P, py = ctx["precip_mat"], ctx["precip_years"]
    use = (py >= CLIM_START) & (py <= last)
    base = P[:, use]
    anom = (P[:, py == last][:, 0] - base.mean(axis=1)) / base.std(axis=1)
    vals = {
        "pop.total": pop, "pop.kinh_share": kinh, "land.forest_frac": forest, "land.crop_frac": crop,
        "land.coffee_ha": coffee, "land.coffee_suit": suit, "clim.precip_anom": anom, "land.coffee_young_ha": young,
    }
    from .features import HYDE_YEARS
    pts = [y for y in HYDE_YEARS if y <= last]
    hyde_lo = int(pts[-2]) if extrap else int(hyde_year)     # mốc HYDE thứ hai dùng để ngoại suy (<= Y-1)
    meta_vars = variables_meta(year, dict(pop_conf=pop_conf, hyde_year=int(hyde_year), hyde_lo=hyde_lo, hyde_extrap=extrap,
                                          forest_conf=forest_conf, kinh_year=ctx["kinh_year"](year), nir_year=nir_year, nir_source=nir_src))
    for v in CELL_VARS:
        df[v] = np.asarray(vals[v], dtype=np.float64)
        df[f"{v}__conf"] = meta_vars[v]["conf"]
    prov = province_aggregate(df, pop_conf, nir)
    price = float(ctx["price"].set_index("year").robusta_usd_kg[last])
    world = {"price.coffee": round(price, 4)}

    tmp = d.with_name(d.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    df.to_parquet(tmp / "cells.parquet", index=False, compression="zstd")
    groups.to_parquet(tmp / "groups.parquet", index=False, compression="zstd")
    prov.to_parquet(tmp / "provinces.parquet", index=False, compression="zstd")
    (tmp / "world.json").write_text(json.dumps(world, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    meta = dict(region=REGION, year=year, grid_deg=GRID_DEG, created=now_iso(), as_of=f"{year}-01-01", variables=meta_vars, hash=hash_dir(tmp))
    (tmp / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if d.exists():
        shutil.rmtree(d)
    tmp.rename(d)
    mark_done(name, dict(hash=meta["hash"], cells=len(df)))
    say(f"Đã dựng ảnh chụp {year} ({len(df)} ô).")
