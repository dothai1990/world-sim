"""Tính biến theo ô 0,1° từ dữ liệu thô. Mỗi (nguồn, năm) là một đơn vị có dấu hoàn tất và file kết quả riêng
trong data/.state/features/, nên chạy lại chỉ làm phần chưa xong."""
from __future__ import annotations

import numpy as np
import pandas as pd

import re

from .common import RAW, SEAL_FIRST, SEALED_WORK, STATE, YEARS, atomic_parquet, is_done, mark_done, say
from .grid import aggregate_array, aggregate_raster, cell_area_km2, pick

FEAT = STATE / "features"
FEAT_SEALED = SEALED_WORK / "features"  # đặc trưng theo ô của năm >= 2010 nằm trong data/sealed, không nằm ở data/.state
HYDE_YEARS = [1970, 1980, 1990, 2000, 2001, 2002, 2003, 2004, 2005, 2006, 2007, 2008, 2009]  # mốc dùng được cho ảnh chụp và số huấn luyện
HYDE_SEALED_YEARS = list(range(2010, 2018))  # HYDE 3.2.1 có từng năm tới 2017; chỉ vào data/sealed
HYDE_CELL = 1 / 12  # 5 phút cung
SUB = 10  # mỗi ô HYDE chia 10x10 để khớp ô 0,1° (12 điểm con)


def _is_sealed(name: str) -> bool:
    """Đơn vị nào đụng tới năm >= 2010 thì file kết quả nằm trong data/sealed/.work (không để giá trị niêm phong ở nơi khác)."""
    return any(int(t) >= SEAL_FIRST for t in re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", name))


def _cache(name: str):
    return (FEAT_SEALED if _is_sealed(name) else FEAT) / f"{name}.parquet"


def _unit(name: str, compute, cells: pd.DataFrame, msg: str = "") -> pd.DataFrame:
    p = _cache(name)
    if is_done(f"feat__{name}") and p.exists():
        return pd.read_parquet(p)
    if msg:
        say(msg)
    df = compute()
    df.insert(0, "cell_id", cells.cell_id.values)
    atomic_parquet(df, p)
    mark_done(f"feat__{name}")
    return df


# ---------- rừng: JRC TMF AnnualChange ----------
def tmf_forest(cells: pd.DataFrame, year: int) -> pd.DataFrame:
    import rasterio

    def compute():
        path = RAW / "jrc_tmf" / f"AnnualChange_{year}.tif"
        with rasterio.open(path) as src:
            def ind(a):
                return {
                    "forest": np.isin(a, (1, 2, 4)),   # nguyên sinh + suy thoái + tái sinh
                    "undist": a == 1,
                    "valid": (a >= 1) & (a <= 6),
                }
            out, i0, j0 = aggregate_raster(src, cells, ind)
        valid = pick(out["valid"], cells, i0, j0)
        with np.errstate(invalid="ignore", divide="ignore"):
            forest = np.where(valid > 0, pick(out["forest"], cells, i0, j0) / valid, np.nan)
            undist = np.where(valid > 0, pick(out["undist"], cells, i0, j0) / valid, np.nan)
        return pd.DataFrame({"tmf_forest_frac": forest, "tmf_undisturbed_frac": undist, "tmf_valid_px": valid})

    return _unit(f"tmf_{year}", compute, cells, f"Rừng TMF {year}.")


# ---------- mưa: CHIRPS ----------
def chirps_annual(cells: pd.DataFrame, y0: int = 1981, y1: int = 2005) -> pd.DataFrame:
    """Mưa năm (mm) y0..y1 theo ô: cột p<y0>..p<y1>. Mỗi khoảng năm là một đơn vị riêng (khoảng có năm >= 2010 nằm ở data/sealed/.work)."""
    import netCDF4

    def compute():
        ds = netCDF4.Dataset(RAW / "chirps_v2" / "chirps-v2.0.annual.nc")
        names = {k.lower(): k for k in ds.variables}
        latn = names.get("latitude") or names["lat"]
        lonn = names.get("longitude") or names["lon"]
        lat = np.asarray(ds[latn][:])
        lon = np.asarray(ds[lonn][:])
        tvar = ds[names["time"]]
        import netCDF4 as nc

        times = nc.num2date(tvar[:], tvar.units, only_use_cftime_datetimes=False, only_use_python_datetimes=True)
        yrs = np.array([t.year for t in times])
        pvar = ds[names.get("precip") or names["precipitation"]]
        # cắt cửa sổ quanh vùng
        i0, i1 = int(cells.lat_idx.min()), int(cells.lat_idx.max())
        j0, j1 = int(cells.lon_idx.min()), int(cells.lon_idx.max())
        la = (lat >= i0 / 10 - 90) & (lat < (i1 + 1) / 10 - 90)
        lo = (lon >= j0 / 10 - 180) & (lon < (j1 + 1) / 10 - 180)
        li, loi = np.flatnonzero(la), np.flatnonzero(lo)
        cols = {}
        for y in range(y0, y1 + 1):
            k = int(np.flatnonzero(yrs == y)[0])
            a = np.asarray(pvar[k, li.min():li.max() + 1, loi.min():loi.max() + 1], dtype=np.float64)
            a = np.ma.filled(np.ma.masked_invalid(a), np.nan)
            a[a < 0] = np.nan
            out, ii0, jj0 = aggregate_array(a, lat[li], lon[loi], cells,
                                            lambda x: {"s": np.nan_to_num(x), "n": ~np.isnan(x)})
            n = pick(out["n"], cells, ii0, jj0)
            with np.errstate(invalid="ignore", divide="ignore"):
                cols[f"p{y}"] = np.where(n > 0, pick(out["s"], cells, ii0, jj0) / n, np.nan)
        ds.close()
        return pd.DataFrame(cols)

    return _unit(f"chirps_{y0}_{y1}", compute, cells, f"Mưa CHIRPS {y0}-{y1}.")


# ---------- độ cao: SRTM 90 m ----------
def srtm_elevation(cells: pd.DataFrame) -> pd.DataFrame:
    import rasterio

    def compute():
        tot = None
        cnt = None
        for tile in ("srtm_58_09", "srtm_58_10"):
            path = RAW / "srtm_cgiar_90m" / f"{tile}.zip"
            with rasterio.open(f"zip://{path.as_posix()}!/{tile}.tif") as src:
                def ind(a):
                    v = (a > -500) & (a < 9000)
                    return {"s": np.where(v, a, 0), "n": v}
                out, i0, j0 = aggregate_raster(src, cells, ind, chunk_rows=2400)
            tot = out["s"] if tot is None else tot + out["s"]
            cnt = out["n"] if cnt is None else cnt + out["n"]
        n = pick(cnt, cells, i0, j0)
        with np.errstate(invalid="ignore", divide="ignore"):
            elev = np.where(n > 0, pick(tot, cells, i0, j0) / n, np.nan)
        return pd.DataFrame({"elev_m": elev})

    return _unit("srtm_elev", compute, cells, "Độ cao SRTM.")


# ---------- HYDE: dân số và đất canh tác ----------
def _read_asc(path):
    with open(path, "r", encoding="ascii") as f:
        hdr = {}
        for _ in range(6):
            k, v = f.readline().split()
            hdr[k.lower()] = float(v)
        arr = np.loadtxt(f, dtype=np.float32)
    return hdr, arr


def hyde_year(cells: pd.DataFrame, year: int) -> pd.DataFrame:
    def compute():
        res = {}
        for kind, fname in (("crop", f"cropland{year}AD.asc"), ("pop", f"popc_{year}AD.asc")):
            hdr, a = _read_asc(RAW / "hyde_321" / fname)
            cs = hdr["cellsize"]
            nrows = int(hdr["nrows"])
            if abs(cs - HYDE_CELL) > 1e-4:
                raise SystemExit("Ô HYDE không phải 5 phút; hãy kiểm tra file data/raw/hyde_321.")
            nd = hdr.get("nodata_value", -9999.0)
            a = np.where(a == nd, 0.0, a)
            a = np.where(a < 0, 0.0, a)
            # cửa sổ quanh vùng (dư 1 ô mỗi phía)
            i0, i1 = int(cells.lat_idx.min()), int(cells.lat_idx.max())
            j0, j1 = int(cells.lon_idx.min()), int(cells.lon_idx.max())
            south, north = i0 / 10 - 90 - 0.2, (i1 + 1) / 10 - 90 + 0.2
            west, east = j0 / 10 - 180 - 0.2, (j1 + 1) / 10 - 180 + 0.2
            r_lo, r_hi = int((90 - north) / cs), int(np.ceil((90 - south) / cs))
            c_lo, c_hi = int((west + 180) / cs), int(np.ceil((east + 180) / cs))
            sub = a[r_lo:r_hi, c_lo:c_hi]
            lat_top = 90 - np.arange(r_lo, r_hi) * cs  # cạnh trên từng hàng
            if kind == "crop":
                lat_c = lat_top - cs / 2
                # km2 trên ô -> tỷ lệ theo diện tích mặt cầu của ô đó
                area = cell_area_km2(lat_top - cs, cs, cs)
                val = np.clip(sub / area[:, None], 0, 1)
                rep = np.repeat(np.repeat(val, SUB, 0), SUB, 1)
            else:
                rep = np.repeat(np.repeat(sub / (SUB * SUB), SUB, 0), SUB, 1)  # đếm người chia đều cho 100 điểm con
            fine = cs / SUB
            row_lat = np.repeat(lat_top, SUB) - (np.tile(np.arange(SUB), len(lat_top)) + 0.5) * fine
            col_lon = np.repeat(-180 + np.arange(c_lo, c_hi) * cs, SUB) + (np.tile(np.arange(SUB), c_hi - c_lo) + 0.5) * fine
            out, ii0, jj0 = aggregate_array(rep, row_lat, col_lon, cells, lambda x: {"s": x})
            s = pick(out["s"], cells, ii0, jj0)
            res[kind] = s / 144 if kind == "crop" else s  # đất canh tác: trung bình 144 điểm con; dân số: tổng
        return pd.DataFrame({"crop_frac": np.clip(res["crop"], 0, 1), "pop": res["pop"]})

    return _unit(f"hyde_{year}", compute, cells, f"HYDE {year}.")


def hyde_all_years(cells: pd.DataFrame) -> dict[int, pd.DataFrame]:
    """CHỈ DÙNG CHO SỐ LIỆU THẬT HUẤN LUYỆN (data/truth): HYDE có 1990 rồi từng năm 2000-2009; 1991-1999 nội suy tuyến tính theo ô
    giữa 1990 và 2000 (mốc 2000 < 2010, không vượt đường niêm phong). Năm >= 2010 không có ở đây (xem hyde_sealed_years).
    Ảnh chụp không được dùng hàm này (xem hyde_for_snapshot)."""
    base = {y: hyde_year(cells, y) for y in [1990] + list(range(2000, SEAL_FIRST))}
    out = dict(base)
    for y in range(1991, 2000):
        w = (y - 1990) / 10
        d = base[1990][["crop_frac", "pop"]] * (1 - w) + base[2000][["crop_frac", "pop"]] * w
        d.insert(0, "cell_id", cells.cell_id.values)
        out[y] = d
    return out


def hyde_sealed_years(cells: pd.DataFrame) -> dict[int, pd.DataFrame]:
    """HYDE 2010-2017 (từng năm), chỉ cho data/sealed. Mỗi năm là một đơn vị riêng (file nháp ở data/sealed/.work)."""
    return {y: hyde_year(cells, y) for y in HYDE_SEALED_YEARS}


def hyde_for_snapshot(cells: pd.DataFrame, year: int) -> tuple[pd.DataFrame, int, bool]:
    """Dân số và đất canh tác cho ảnh chụp @year (01/01/year): chỉ dùng mốc HYDE <= year-1.
    s = mốc HYDE mới nhất <= year-1. Nếu s < year-1 thì ngoại suy tuyến tính tới year-1 từ hai mốc cuối (p, s) trong quá khứ.
    Trả về (bảng, năm nguồn s, có ngoại suy không)."""
    last = year - 1
    pts = [y for y in HYDE_YEARS if y <= last]
    s = pts[-1]
    cur = hyde_year(cells, s)[["crop_frac", "pop"]]
    if s == last:
        return cur.copy(), s, False
    p = pts[-2]
    prev = hyde_year(cells, p)[["crop_frac", "pop"]]
    ext = cur + (cur - prev) * ((last - s) / (s - p))
    ext["crop_frac"] = ext.crop_frac.clip(0, 1)
    ext["pop"] = ext["pop"].clip(lower=0)
    return ext, s, True


# ---------- WorldPop 1 km (2000-2019): nguồn số dân thật chính từ 2000 ----------
def worldpop_year(cells: pd.DataFrame, year: int) -> pd.DataFrame:
    import rasterio

    def compute():
        with rasterio.open(RAW / "worldpop_vnm_1km" / f"vnm_ppp_{year}_1km_Aggregated.tif") as src:
            out, i0, j0 = aggregate_raster(src, cells, lambda a: {"s": np.where(a > 0, a, 0)})
        return pd.DataFrame({"pop_worldpop": pick(out["s"], cells, i0, j0)})

    return _unit(f"worldpop_{year}", compute, cells, f"WorldPop {year}.")


# ---------- ESA CCI land cover (1992-2019): đất canh tác theo ô, thay thế cho HYDE ----------
# Trọng số đất canh tác theo lớp LCCS: lớp cây trồng thuần (10, 11, 12, 20) = 1; khảm >50% cây trồng (30) = 0,75;
# khảm <50% cây trồng (40) = 0,25 (trung điểm khoảng định nghĩa của lớp; verify). Mẫu số = mọi điểm ảnh có dữ liệu (lớp != 0), kể cả mặt nước.
ESA_CROP_WEIGHT = {10: 1.0, 11: 1.0, 12: 1.0, 20: 1.0, 30: 0.75, 40: 0.25}


def esa_crop_year(cells: pd.DataFrame, year: int) -> pd.DataFrame:
    import rasterio

    def compute():
        w = np.zeros(256)
        for k, v in ESA_CROP_WEIGHT.items():
            w[k] = v

        def ind(a):
            return {"crop": w[a], "valid": (a != 0)}
        with rasterio.open(RAW / "esa_cci_lc" / f"lccs_class_{year}.tif") as src:
            out, i0, j0 = aggregate_raster(src, cells, ind)
        valid = pick(out["valid"], cells, i0, j0)
        with np.errstate(invalid="ignore", divide="ignore"):
            frac = np.where(valid > 0, pick(out["crop"], cells, i0, j0) / valid, np.nan)
        return pd.DataFrame({"esa_crop_frac": frac, "esa_valid_px": valid})

    return _unit(f"esa_crop_{year}", compute, cells, f"Đất canh tác ESA CCI {year}.")
