"""Dữ liệu quả địa cầu: lưới toàn cầu 0,5° cho giao diện 3D (hợp đồng: docs/GLOBE.md, tài liệu dựng lại: docs/GLOBE-DATA.md).

Chạy: python -m pipeline.globe [--force] [--manifest]
Ghi vào ui/static/globe/. Chạy lại cùng lệnh thì bỏ qua đơn vị đã xong (dấu hoàn tất: data/.state/globe__*.done).
Mọi file ghi nguyên tử (ghi file tạm rồi đổi tên).

Niêm phong (bắt buộc): chỉ mở file HYDE năm <= 2009 và lát CHIRPS năm <= 2009; hàm _guard_year chặn mọi năm >= 2010.

Thư viện nặng (geopandas, shapely, netCDF4) có trong .venv của dự án; nếu python hệ thống thiếu thì main() tự chạy lại bằng .venv.
Phần đầu file (giải mã lớp, chỉ số ô, nạp file) chỉ cần numpy để giao diện và test dùng được trên python hệ thống.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
NE_DIR = RAW / "natural_earth"
OUT = ROOT / "ui" / "static" / "globe"
STATE = ROOT / "data" / ".state"
WORK = STATE / "globe"

W, H = 720, 360
RES = 0.5
SEAL_FIRST = 2010
VERSION = 1

HYDE_YEARS = [1970, 1980, 1990] + list(range(2000, 2010))
CHIRPS_YEARS = list(range(1990, 2010))

# Lượng tử hoá lớp (v = min + (b-1)/254*(max-min); log thì min/max là log10)
LAYERS = {
    "pop_density": dict(label="Mật độ dân số", unit="người/km²", scale="log", min=-2.0, max=4.5, years=HYDE_YEARS,
                        source="HYDE 3.2.1", method="popc: tổng người trong ô 0,5° chia diện tích đất theo mặt nạ HYDE", conf="gian_tiep"),
    "cropland_frac": dict(label="Đất canh tác", unit="tỉ lệ diện tích ô", scale="linear", min=0.0, max=1.0, years=HYDE_YEARS,
                          source="HYDE 3.2.1", method="cropland km² chia diện tích ô 0,5°", conf="gian_tiep"),
    "precip_mm": dict(label="Mưa", unit="mm/năm", scale="linear", min=0.0, max=6000.0, years=CHIRPS_YEARS,
                      source="CHIRPS", method="CHIRPS v2.0 annual: trung bình 10×10 điểm 0,05° mỗi ô; chỉ 50°N–50°S", conf="do_duoc"),
}

NE_FILES = [
    ("ne_10m_admin_0_countries.zip", "https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip"),
    ("ne_10m_admin_1_states_provinces.zip", "https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_1_states_provinces.zip"),
    ("ne_10m_populated_places.zip", "https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_populated_places.zip"),
]

RASTER_SCALE = 5          # 5×5 điểm mẫu (0,1°) trong mỗi ô 0,5° cho nước và tỉnh
GREG_SCALE = 10           # 10×10 điểm mẫu (0,05°) trong mỗi ô cho dân tộc
MIN_LAND_SAMPLES = 3      # ô cần >= 3/25 điểm có nước mới tính là đất
MIN_ETHNIC_SAMPLES = 2    # nhóm dân tộc cần >= 2/100 điểm mẫu (2% diện tích ô) mới được ghi
BORDER_TOL = {"borders0": 0.03, "borders1": 0.06}   # độ; Douglas-Peucker
BORDER_ND = 3             # số lẻ thập phân của toạ độ đường biên
EARTH_R_KM = 6371.0088


# ---------------------------------------------------------------- phần chỉ cần numpy (giao diện, test)
def cell_index(lat: float, lon: float) -> int:
    """Chỉ số ô i = row*720 + col của một điểm (hàng 0 là 90°N→89,5°N, cột 0 là −180°→−179,5°)."""
    row = min(H - 1, max(0, int((90.0 - lat) // RES)))
    col = min(W - 1, max(0, int((lon + 180.0) // RES)))
    return row * W + col


def cell_center(i: int) -> tuple[float, float]:
    """(lat, lon) tâm ô."""
    row, col = divmod(int(i), W)
    return 89.75 - 0.5 * row, -179.75 + 0.5 * col


def load_u16(name: str, base: Path = OUT) -> np.ndarray:
    return np.fromfile(base / name, dtype="<u2")


def load_ethnic(base: Path = OUT) -> np.ndarray:
    """(H*W, 3) chỉ số nhóm dân tộc (+1; 0 = trống)."""
    return np.fromfile(base / "ethnic.u16", dtype="<u2").reshape(H * W, 3)


def decode_layer(raw: np.ndarray, spec: dict) -> np.ndarray:
    """Uint8 -> giá trị thật (NaN khi byte = 0). Với log thì trả về giá trị đã luỹ thừa (người/km²)."""
    b = raw.astype(np.float64)
    v = spec["min"] + (b - 1.0) / 254.0 * (spec["max"] - spec["min"])
    if spec["scale"] == "log":
        v = 10.0 ** v
    return np.where(raw == 0, np.nan, v)


def encode_layer(values: np.ndarray, mask: np.ndarray, spec: dict) -> np.ndarray:
    """Giá trị thật -> uint8 (0 khi mask sai). Với log thì values là giá trị thường, ép tối thiểu 10**min."""
    v = np.asarray(values, dtype=np.float64)
    if spec["scale"] == "log":
        v = np.log10(np.maximum(v, 10.0 ** spec["min"]))
    t = (v - spec["min"]) / (spec["max"] - spec["min"])
    b = 1 + np.rint(np.clip(np.nan_to_num(t, nan=0.0), 0.0, 1.0) * 254.0)
    return np.where(mask, b, 0).astype(np.uint8)


def _guard_year(y: int) -> int:
    """Niêm phong: không bao giờ mở dữ liệu năm >= 2010."""
    if int(y) >= SEAL_FIRST:
        raise SystemExit(f"Niêm phong: không được mở dữ liệu năm {y}.")
    return int(y)


# ---------------------------------------------------------------- chạy bằng python hệ thống hay .venv
def _ensure_env() -> None:
    try:
        import geopandas  # noqa: F401
        import netCDF4  # noqa: F401
        import shapely  # noqa: F401
        import zipfile_deflate64  # noqa: F401
        return
    except ImportError:
        pass
    venv = ROOT / ".venv" / "Scripts" / "python.exe"
    if not venv.exists():
        venv = ROOT / ".venv" / "bin" / "python"
    if not venv.exists() or Path(sys.executable).resolve() == venv.resolve():
        raise SystemExit("Thiếu geopandas/shapely/netCDF4. Cài vào .venv của dự án rồi chạy lại.")
    r = subprocess.run([str(venv), "-m", "pipeline.globe", *sys.argv[1:]], cwd=str(ROOT))
    raise SystemExit(r.returncode)


def _C():
    from . import common
    return common


def say(msg: str) -> None:
    print(msg, flush=True)


def _unit_done(name: str, outputs: list[Path], force: bool) -> bool:
    C = _C()
    return (not force) and C.is_done(name) and all(p.exists() for p in outputs)


def _write(path: Path, data: bytes) -> None:
    _C().atomic_write_bytes(path, data)


def _write_json(path: Path, obj, compact: bool = True) -> None:
    txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":") if compact else None, indent=None if compact else 1)
    _write(path, (txt + "\n").encode("utf-8"))


# ---------------------------------------------------------------- 1. tải Natural Earth
def download_natural_earth(force: bool = False) -> None:
    C = _C()
    todo = []
    for fname, url in NE_FILES:
        unit = f"raw__natural_earth__{fname}"
        if (not force) and C.is_done(unit) and (NE_DIR / fname).exists():
            continue
        todo.append((fname, url, unit))
    if not todo:
        return
    s = C.http_get()
    for fname, url, unit in todo:
        dest = NE_DIR / fname
        size = C.head_size(s, url)
        if size is None:
            raise SystemExit(f"Máy chủ không báo dung lượng của {fname}.")
        if not (dest.exists() and dest.stat().st_size == size):
            C.download_file(s, url, dest, expected=size, cap=200 * 1024 ** 2)
        C.mark_done(unit, dict(url=url, size=dest.stat().st_size, sha256=C.sha256_file(dest), source="natural_earth", file=fname))
        say(f"Đã tải {fname} ({dest.stat().st_size} byte).")
    write_sources_section()


def write_sources_section() -> None:
    """Thêm (hoặc thay) mục natural_earth trong data/raw/SOURCES.md."""
    C = _C()
    rows = []
    for fname, _ in NE_FILES:
        p = STATE / f"raw__natural_earth__{fname}.done"
        if p.exists():
            rows.append(json.loads(p.read_text(encoding="utf-8")))
    if not rows:
        return
    block = ["## natural_earth", "",
             "- Trang chính thức: https://www.naturalearthdata.com/about/terms-of-use/ (dữ liệu: https://www.naturalearthdata.com/downloads/10m-cultural-vectors/)",
             "- Giấy phép (theo trang): Public domain: 'All versions of Natural Earth raster + vector map data found on this website are in the public domain. You may use the maps in any manner, including modifying the content and design, electronically, in printing, or digitally.' Không cần xin phép; ghi nguồn là lịch sự nhưng không bắt buộc. Tải từ bản sao S3 chính thức (naturalearth.s3.amazonaws.com), Natural Earth 5.1.1 (admin-0, admin-1) và 5.1.2 (populated places) theo file VERSION trong zip; cột NAME_VI có sẵn.",
             "- Ghi chú: ranh giới theo quan điểm của Natural Earth (nhiều vùng tranh chấp có cách vẽ riêng); chỉ dùng để tô màu và nhận tên vùng.", "",
             "| File | URL | Ngày tải | Dung lượng (byte) | sha256 |", "|---|---|---|---|---|"]
    for d in rows:
        block.append(f"| {d['file']} | {d['url']} | {d['at']} | {d['size']} | {d['sha256']} |")
    block.append("")
    sp = RAW / "SOURCES.md"
    text = sp.read_text(encoding="utf-8") if sp.exists() else "# Nguồn dữ liệu thô\n\n"
    lines = text.split("\n")
    out, skip = [], False
    for ln in lines:
        if ln.startswith("## "):
            skip = ln.strip() == "## natural_earth"
        if not skip:
            out.append(ln)
    # đặt mục mới trước mục "## Bỏ qua" nếu có, nếu không thì cuối file
    new = "\n".join(out).rstrip("\n").split("\n")
    pos = next((k for k, ln in enumerate(new) if ln.strip() == "## Bỏ qua"), len(new))
    new = new[:pos] + block + new[pos:]
    C.atomic_write_text(sp, "\n".join(new).rstrip("\n") + "\n")


# ---------------------------------------------------------------- tiện ích vector
def _read_zip(path: Path):
    import geopandas as gpd
    return gpd.read_file("zip://" + path.as_posix())


def _polys(geom):
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom]
    return [g for g in getattr(geom, "geoms", []) if g.geom_type == "Polygon"]


def _name(row, vi: str, en: str, base: str) -> tuple[str, str]:
    """(name, name_en): tên tiếng Việt (NAME_VI) nếu có và không rỗng, nếu không thì NAME_EN, nếu không thì NAME."""
    def ok(v):
        return isinstance(v, str) and v.strip() != ""
    name_en = row[en] if en in row and ok(row[en]) else (row[base] if ok(row[base]) else "")
    name = row[vi] if vi in row and ok(row[vi]) else name_en
    return str(name).strip(), str(name_en).strip()


def _geom_info(geom) -> dict:
    """centroid (trọng tâm đa giác lớn nhất; nếu nằm ngoài thì điểm đại diện) và bbox của các đa giác >= 10% đa giác lớn nhất."""
    polys = _polys(geom)
    if not polys:
        return {"centroid": None, "bbox": None}
    areas = [p.area for p in polys]
    big = polys[int(np.argmax(areas))]
    c = big.centroid
    if not big.contains(c):
        c = big.representative_point()
    keep = [p for p, a in zip(polys, areas) if a >= 0.1 * max(areas)] or [big]
    xs0 = min(p.bounds[0] for p in keep)
    ys0 = min(p.bounds[1] for p in keep)
    xs1 = max(p.bounds[2] for p in keep)
    ys1 = max(p.bounds[3] for p in keep)
    if xs1 - xs0 > 180:
        # hình bị cắt ở kinh tuyến ±180° (Chukotka, Fiji, ...): tính lại trên kinh độ 0..360 (đa giác phía tây +360);
        # nếu hẹp hơn thì dùng, khi đó đầu tây lớn hơn đầu đông (w > e) và hiểu là băng qua kinh tuyến 180°
        sh = [(p.bounds[0] + 360, p.bounds[2] + 360) if p.bounds[2] <= 0 else (p.bounds[0], p.bounds[2]) for p in keep]
        w2, e2 = min(a for a, _ in sh), max(b for _, b in sh)
        if e2 - w2 < xs1 - xs0:
            xs0 = w2 - 360 if w2 > 180 else w2
            xs1 = e2 - 360 if e2 > 180 else e2
    r = lambda v: round(float(v), 3)  # noqa: E731
    return {"centroid": [r(c.x), r(c.y)], "bbox": [r(xs0), r(ys0), r(xs1), r(ys1)], "rep": (c.x, c.y)}


def rasterize_ids(geoms, ids, scale: int) -> np.ndarray:
    """Tô đa giác lên ảnh nguyên (W*scale)×(H*scale) bằng rasterio.features.rasterize (điểm ảnh = id, 0 = trống).

    Lấy mẫu tại tâm điểm ảnh (all_touched=False), lỗ đa giác được tôn trọng. Đa giác lớn tô trước, nhỏ tô sau (nhỏ đè lên).
    """
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds

    items = []
    for g, gid in zip(geoms, ids):
        for p in _polys(g):
            items.append((p.area, int(gid), p))
    items.sort(key=lambda t: -t[0])
    tr = from_bounds(-180.0, -90.0, 180.0, 90.0, W * scale, H * scale)
    img = rasterize([(p, gid) for _, gid, p in items], out_shape=(H * scale, W * scale), transform=tr, fill=0,
                    all_touched=False, dtype="int32")
    return np.asarray(img, dtype=np.int32)


def _blocks(lab: np.ndarray, s: int) -> np.ndarray:
    """(H*s, W*s) -> (H*W, s*s) theo thứ tự ô i = row*W + col."""
    return lab.reshape(H, s, W, s).transpose(0, 2, 1, 3).reshape(H * W, s * s)


def block_mode(a: np.ndarray):
    """Giá trị khác 0 xuất hiện nhiều nhất mỗi hàng (hoà thì lấy id nhỏ nhất). Trả (giá trị, số lần, số điểm khác 0)."""
    a = np.sort(a, axis=1)
    n = a.shape[1]
    idx = np.arange(n)
    new = np.ones(a.shape, dtype=bool)
    new[:, 1:] = a[:, 1:] != a[:, :-1]
    start = np.maximum.accumulate(np.where(new, idx, 0), axis=1)
    run = idx - start + 1
    run[a == 0] = 0
    j = run.argmax(axis=1)
    rows = np.arange(len(a))
    return a[rows, j], run[rows, j], (a != 0).sum(axis=1)


# ---------------------------------------------------------------- 2. nước, tỉnh, tên
def build_admin(force: bool = False) -> None:
    outs = [OUT / "country.u16", OUT / "admin1.u16", WORK / "names_countries.json", WORK / "names_admin1.json"]
    if _unit_done("globe__admin", outs, force):
        return
    C = _C()
    say("Dựng nước và tỉnh/bang (Natural Earth)...")
    a0 = _read_zip(NE_DIR / "ne_10m_admin_0_countries.zip")
    a1 = _read_zip(NE_DIR / "ne_10m_admin_1_states_provinces.zip")
    import shapely
    a0["geometry"] = shapely.make_valid(a0.geometry.values)
    a1["geometry"] = shapely.make_valid(a1.geometry.values)

    countries = []
    code_to_idx = {}
    rep0 = []
    for k, row in enumerate(a0.to_dict("records")):
        nm, ne = _name(row, "NAME_VI", "NAME_EN", "NAME")
        iso3 = row["ADM0_A3"]
        iso2 = row["ISO_A2_EH"] if row.get("ISO_A2_EH") not in (None, "-99") else row.get("ISO_A2")
        info = _geom_info(a0.geometry.iloc[k])
        rep0.append(info.get("rep"))
        countries.append({"iso3": iso3, "iso2": None if iso2 in (None, "-99") else iso2, "name": nm, "name_en": ne,
                          "centroid": info["centroid"], "bbox": info["bbox"],
                          "continent": row.get("CONTINENT"), "fips": row.get("FIPS_10")})
        code_to_idx[iso3] = k
    ids0 = np.arange(1, len(countries) + 1)

    admin1 = []
    rep1 = []
    for k, row in enumerate(a1.to_dict("records")):
        nm, ne = _name(row, "name_vi", "name_en", "name")
        info = _geom_info(a1.geometry.iloc[k])
        rep1.append(info.get("rep"))
        admin1.append({"name": nm, "name_en": ne, "country": code_to_idx.get(row["adm0_a3"], -1),
                       "centroid": info["centroid"], "bbox": info["bbox"]})
    ids1 = np.arange(1, len(admin1) + 1)
    adm1_country = np.zeros(len(admin1) + 1, dtype=np.int32)       # id tỉnh -> id nước (+1)
    for k, e in enumerate(admin1):
        adm1_country[k + 1] = e["country"] + 1 if e["country"] >= 0 else 0

    lab0 = _blocks(rasterize_ids(a0.geometry.values, ids0, RASTER_SCALE), RASTER_SCALE)
    best0, _cnt, land = block_mode(lab0)
    country = np.where(land >= MIN_LAND_SAMPLES, best0, 0).astype(np.int32)
    # nước nhỏ không chiếm ô nào: đặt vào ô chứa điểm đại diện nếu ô đó đang trống
    for k, rp in enumerate(rep0):
        if rp is not None and not (country == k + 1).any():
            i = cell_index(rp[1], rp[0])
            if country[i] == 0:
                country[i] = k + 1

    lab1 = _blocks(rasterize_ids(a1.geometry.values, ids1, RASTER_SCALE), RASTER_SCALE)
    lab1 = np.where(adm1_country[lab1] == country[:, None], lab1, 0)   # tỉnh phải thuộc nước của ô
    best1, _c1, _l1 = block_mode(lab1)
    admin1_r = np.where(country > 0, best1, 0).astype(np.int32)
    for k, rp in enumerate(rep1):
        if rp is not None and not (admin1_r == k + 1).any():
            i = cell_index(rp[1], rp[0])
            if admin1_r[i] == 0 and country[i] == adm1_country[k + 1]:
                admin1_r[i] = k + 1
    if country.max() > 65535 or admin1_r.max() > 65535:
        raise SystemExit("Chỉ số vượt Uint16.")
    _write(OUT / "country.u16", country.astype("<u2").tobytes())
    _write(OUT / "admin1.u16", admin1_r.astype("<u2").tobytes())
    _write_json(WORK / "names_countries.json", countries)
    _write_json(WORK / "names_admin1.json", admin1)
    C.mark_done("globe__admin", dict(countries=len(countries), admin1=len(admin1),
                                     country_cells=int((country > 0).sum()), admin1_cells=int((admin1_r > 0).sum())))
    say(f"Xong nước ({int((country > 0).sum())} ô đất) và tỉnh ({int((admin1_r > 0).sum())} ô).")


# ---------------------------------------------------------------- 3. dân tộc (GREG)
def build_ethnic(force: bool = False) -> None:
    outs = [OUT / "ethnic.u16", WORK / "names_ethnic.json"]
    if _unit_done("globe__ethnic", outs, force):
        return
    C = _C()
    say("Dựng nhóm dân tộc (GREG)...")
    import shapely
    g = _read_zip(RAW / "greg_eth" / "GREG.zip")
    g = g[g["G1ID"].notna() & g["G1SHORTNAM"].notna()].copy()
    g["geometry"] = shapely.make_valid(g.geometry.values)
    g["G1ID"] = g["G1ID"].astype(np.int64)
    gids = sorted(g["G1ID"].unique())
    pos = {gid: k + 1 for k, gid in enumerate(gids)}        # id GREG -> chỉ số (+1)
    codes = g["G1ID"].map(pos).to_numpy(dtype=np.int64)

    countries = json.loads((WORK / "names_countries.json").read_text(encoding="utf-8"))
    fips = {c["fips"]: i for i, c in enumerate(countries) if c.get("fips") and c["fips"] != "-99"}

    # tên, nước chính (theo diện tích đa giác), toạ độ
    ethnic = []
    geoms = g.geometry.values
    for gid in gids:
        sub = g[g["G1ID"] == gid]
        first = sub.iloc[0]
        nm = str(first["G1SHORTNAM"]).strip()
        ne = str(first["G1LONGNAM"]).strip() if isinstance(first.get("G1LONGNAM"), str) and first["G1LONGNAM"].strip() else nm
        area_by = sub.assign(a=sub.geometry.area).groupby("FIPS_CNTRY")["a"].sum() if "FIPS_CNTRY" in sub else None
        ctry = -1
        if area_by is not None and len(area_by):
            ctry = fips.get(str(area_by.idxmax()), -1)
        merged = shapely.union_all(sub.geometry.values) if len(sub) > 1 else sub.geometry.iloc[0]
        info = _geom_info(merged)
        ethnic.append({"name": VI_ETHNIC.get(nm, nm), "name_en": ne, "greg": nm, "country": ctry,
                       "centroid": info["centroid"], "bbox": info["bbox"]})

    lab = rasterize_ids(geoms, codes, GREG_SCALE)
    n = GREG_SCALE * GREG_SCALE
    flat = _blocks(lab, GREG_SCALE)                                    # (H*W, 100)
    cell = np.repeat(np.arange(H * W, dtype=np.int64), n)
    v = flat.reshape(-1).astype(np.int64)
    keep = v > 0
    key = cell[keep] * 4096 + v[keep]
    uk, cnt = np.unique(key, return_counts=True)
    ucell, ugrp = uk // 4096, uk % 4096
    ok = cnt >= MIN_ETHNIC_SAMPLES
    ucell, ugrp, cnt = ucell[ok], ugrp[ok], cnt[ok]
    order = np.lexsort((ugrp, -cnt, ucell))                            # theo ô, rồi diện tích giảm, rồi id tăng
    ucell, ugrp = ucell[order], ugrp[order]
    first_of = np.r_[0, np.flatnonzero(ucell[1:] != ucell[:-1]) + 1]
    rank = np.arange(len(ucell)) - np.repeat(first_of, np.diff(np.r_[first_of, len(ucell)]))
    out = np.zeros((H * W, 3), dtype=np.uint16)
    sel = rank < 3
    out[ucell[sel], rank[sel]] = ugrp[sel]
    _write(OUT / "ethnic.u16", out.astype("<u2").tobytes())
    _write_json(WORK / "names_ethnic.json", ethnic)
    C.mark_done("globe__ethnic", dict(groups=len(ethnic), cells=int((out[:, 0] > 0).sum())))
    say(f"Xong dân tộc: {len(ethnic)} nhóm, {int((out[:, 0] > 0).sum())} ô có số liệu.")


# tên tiếng Việt của các nhóm GREG ở Việt Nam, Lào, Campuchia mà tên gọi tương ứng rõ ràng (khoá = G1SHORTNAM);
# các nhóm khác giữ tên GREG (tên riêng theo nguồn)
VI_ETHNIC = {
    "Vietnamese": "Kinh", "Ede": "Ê Đê", "Jarai": "Gia Rai", "Mnong and Brao": "M'Nông và Brao", "Banar": "Ba Na",
    "Muong": "Mường", "Cham": "Chăm", "Yao": "Dao", "Miao": "H'Mông", "Tay": "Tày", "Nung and Giai": "Nùng và Giáy",
    "Thai (incl. Thai Nea, Thai Pho)": "Thái", "Khmers": "Khmer", "Lao": "Lào", "Lu": "Lự", "Khmu": "Khơ Mú",
    "Sedang": "Xơ Đăng", "Sre": "Cơ Ho Srê", "Ma": "Mạ", "Stieng": "Xtiêng", "Raglai": "Ra Glai", "Vankieu": "Vân Kiều",
    "Khatu": "Cơ Tu", "Caolan": "Cao Lan", "Cham Re": "Hrê",
}


# ---------------------------------------------------------------- 4. địa danh (thành phố)
def build_places(force: bool = False) -> None:
    outs = [OUT / "places.json"]
    if _unit_done("globe__places", outs, force):
        return
    C = _C()
    say("Dựng danh sách thành phố...")
    import shapely
    pl = _read_zip(NE_DIR / "ne_10m_populated_places.zip")
    a1 = _read_zip(NE_DIR / "ne_10m_admin_1_states_provinces.zip")
    a1["geometry"] = shapely.make_valid(a1.geometry.values)
    countries = json.loads((WORK / "names_countries.json").read_text(encoding="utf-8"))
    admin1 = json.loads((WORK / "names_admin1.json").read_text(encoding="utf-8"))
    cidx = {c["iso3"]: i for i, c in enumerate(countries)}
    pts = shapely.points(pl["LONGITUDE"].to_numpy(), pl["LATITUDE"].to_numpy())
    tree = shapely.STRtree(a1.geometry.values)
    pi, gi = tree.query(pts, predicate="within")
    adm_of = {}
    a1c = [e["country"] for e in admin1]
    for p, a in zip(pi.tolist(), gi.tolist()):
        # nhiều tỉnh chứa điểm (chồng lấn): ưu tiên tỉnh cùng nước với thành phố
        c = cidx.get(pl["ADM0_A3"].iloc[p], -1)
        if p not in adm_of or (a1c[a] == c and a1c[adm_of[p]] != c):
            adm_of[p] = a
    rows = []
    for k, row in enumerate(pl.to_dict("records")):
        nm, ne = _name(row, "NAME_VI", "NAME_EN", "NAME")
        rows.append([nm, ne if ne != nm else "", round(float(row["LONGITUDE"]), 4), round(float(row["LATITUDE"]), 4),
                     int(row["POP_MAX"]) if row["POP_MAX"] == row["POP_MAX"] else 0,
                     cidx.get(row["ADM0_A3"], -1), adm_of.get(k, -1)])
    _write_json(OUT / "places.json", {"fields": ["name", "name_en", "lon", "lat", "pop", "country", "admin1"], "rows": rows})
    C.mark_done("globe__places", dict(n=len(rows)))
    say(f"Xong {len(rows)} thành phố.")


# ---------------------------------------------------------------- 5. đường biên
def _lines(geoms, tol: float):
    import shapely
    geoms = shapely.make_valid(np.asarray(geoms, dtype=object))
    bnd = [b for b in shapely.boundary(geoms) if b is not None and not b.is_empty]
    u = shapely.unary_union(bnd)
    m = shapely.line_merge(u)
    parts = list(m.geoms) if hasattr(m, "geoms") else [m]
    out = []
    for p in parts:
        s = shapely.simplify(p, tol, preserve_topology=False)
        c = np.round(np.asarray(s.coords), BORDER_ND)
        if len(c) >= 2 and not (len(c) == 2 and (c[0] == c[1]).all()):
            out.append([float(x) for x in c.reshape(-1)])
    return out


def build_borders(force: bool = False) -> None:
    C = _C()
    for name, fname in (("borders0", "ne_10m_admin_0_countries.zip"), ("borders1", "ne_10m_admin_1_states_provinces.zip")):
        outs = [OUT / f"{name}.json"]
        unit = f"globe__{name}"
        if _unit_done(unit, outs, force):
            continue
        say(f"Dựng {name}...")
        g = _read_zip(NE_DIR / fname)
        lines = _lines(g.geometry.values, BORDER_TOL[name])
        _write_json(OUT / f"{name}.json", {"lines": lines})
        C.mark_done(unit, dict(lines=len(lines), tol=BORDER_TOL[name]))
        say(f"Xong {name}: {len(lines)} đường, {(OUT / f'{name}.json').stat().st_size} byte.")


# ---------------------------------------------------------------- 6. lớp màu
def cell_area_km2(lat_south: np.ndarray, d_lat: float, d_lon: float) -> np.ndarray:
    """Diện tích (km²) ô lat/lon trên hình cầu bán kính 6371,0088 km, theo vĩ độ cạnh nam."""
    s = np.radians(lat_south)
    n = np.radians(lat_south + d_lat)
    return EARTH_R_KM ** 2 * np.radians(d_lon) * (np.sin(n) - np.sin(s))


def _read_asc(path: Path):
    import pandas as pd
    with open(path, "r", encoding="ascii") as f:
        hdr = {}
        for _ in range(6):
            k, v = f.readline().split()
            hdr[k.lower()] = float(v)
    arr = pd.read_csv(path, skiprows=6, header=None, sep=r"\s+", dtype=np.float32, engine="c").to_numpy()
    return hdr, arr


def _hyde_blocks(kind: str, year: int):
    """Đọc HYDE 5' của năm (chỉ năm <= 2009) và gộp về 0,5°: (tổng giá trị theo ô, số điểm hợp lệ, diện tích đất km² theo mặt nạ HYDE)."""
    _guard_year(year)
    fname = {"pop": f"popc_{year}AD.asc", "crop": f"cropland{year}AD.asc"}[kind]
    hdr, a = _read_asc(RAW / "hyde_321" / fname)
    if a.shape != (2160, 4320) or abs(hdr["cellsize"] - 1 / 12) > 1e-4:
        raise SystemExit(f"{fname}: lưới HYDE không phải 5 phút 4320×2160.")
    nd = hdr.get("nodata_value", -9999.0)
    valid = (a != nd) & np.isfinite(a)
    v = np.where(valid, np.maximum(a, 0.0), 0.0).astype(np.float64)
    lat_s = 90.0 - (np.arange(2160) + 1) * (1 / 12)                 # cạnh nam từng hàng
    sub_area = cell_area_km2(lat_s, 1 / 12, 1 / 12)[:, None] * np.ones((1, 4320))
    f = lambda x: x.reshape(H, 6, W, 6).sum(axis=(1, 3))            # noqa: E731
    return f(v), f(valid.astype(np.int32)), f(np.where(valid, sub_area, 0.0))


def build_hyde_layers(force: bool = False) -> None:
    C = _C()
    lat_s = 90.0 - (np.arange(H) + 1) * RES
    full_area = cell_area_km2(lat_s, RES, RES)[:, None] * np.ones((1, W))
    for var, kind in (("pop_density", "pop"), ("cropland_frac", "crop")):
        for y in LAYERS[var]["years"]:
            out = OUT / "layers" / f"{var}_{y}.u8"
            unit = f"globe__layer__{var}_{y}"
            if _unit_done(unit, [out], force):
                continue
            tot, nvalid, land_area = _hyde_blocks(kind, y)
            has = nvalid > 0
            with np.errstate(invalid="ignore", divide="ignore"):
                if kind == "pop":
                    val = np.where(has, tot / np.maximum(land_area, 1e-9), 0.0)
                else:
                    val = np.clip(tot / full_area, 0.0, 1.0)
            b = encode_layer(val, has, LAYERS[var])
            _write(out, b.reshape(-1).tobytes())
            C.mark_done(unit, dict(cells=int(has.sum())))
            say(f"{var} {y}: {int(has.sum())} ô có số liệu.")


def build_precip_layers(force: bool = False) -> None:
    C = _C()
    var = "precip_mm"
    todo = [y for y in LAYERS[var]["years"] if not _unit_done(f"globe__layer__{var}_{y}", [OUT / "layers" / f"{var}_{y}.u8"], force)]
    if not todo:
        return
    import netCDF4
    ds = netCDF4.Dataset(RAW / "chirps_v2" / "chirps-v2.0.annual.nc")
    lat = np.asarray(ds["latitude"][:])
    lon = np.asarray(ds["longitude"][:])
    tv = ds["time"]
    times = netCDF4.num2date(tv[:], tv.units, only_use_cftime_datetimes=False, only_use_python_datetimes=True)
    yrs = np.array([t.year for t in times])
    if lat.shape != (2000,) or lon.shape != (7200,) or abs(lat[0] + 49.975) > 1e-3 or abs(lon[0] + 179.975) > 1e-3:
        raise SystemExit("Lưới CHIRPS không phải 0,05° 7200×2000 như mong đợi.")
    pvar = ds["precip"]
    for y in todo:
        _guard_year(y)
        k = int(np.flatnonzero(yrs == y)[0])
        if int(yrs[k]) >= SEAL_FIRST:
            raise SystemExit("Niêm phong: lát CHIRPS năm >= 2010.")
        a = np.ma.filled(np.ma.masked_invalid(np.asarray(pvar[k, :, :], dtype=np.float64)), np.nan)
        a[a < 0] = np.nan
        a = a[::-1]                                              # vĩ độ giảm dần: hàng 0 là 50°N
        ok = ~np.isnan(a)
        s = np.where(ok, a, 0.0).reshape(200, 10, W, 10).sum(axis=(1, 3))
        n = ok.reshape(200, 10, W, 10).sum(axis=(1, 3))
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = np.where(n >= 25, s / np.maximum(n, 1), 0.0)
        full = np.zeros((H, W))
        mask = np.zeros((H, W), dtype=bool)
        full[80:280] = mean                                      # 50°N = hàng 80, 50°S = hàng 280
        mask[80:280] = n >= 25
        b = encode_layer(full, mask, LAYERS[var])
        _write(OUT / "layers" / f"{var}_{y}.u8", b.reshape(-1).tobytes())
        C.mark_done(f"globe__layer__{var}_{y}", dict(cells=int(mask.sum())))
        say(f"{var} {y}: {int(mask.sum())} ô có số liệu.")
    ds.close()


# ---------------------------------------------------------------- 7. tên và meta
def build_names_meta(force: bool = False) -> None:
    C = _C()
    countries = json.loads((WORK / "names_countries.json").read_text(encoding="utf-8"))
    admin1 = json.loads((WORK / "names_admin1.json").read_text(encoding="utf-8"))
    ethnic = json.loads((WORK / "names_ethnic.json").read_text(encoding="utf-8"))
    _write_json(OUT / "names.json", {"countries": countries, "admin1": admin1, "ethnic": ethnic})
    layers = {}
    for var, sp in LAYERS.items():
        layers[var] = {k: sp[k] for k in ("label", "unit", "years", "scale", "min", "max", "source", "method", "conf")}
        layers[var]["file"] = f"layers/{var}_{{year}}.u8"
    meta = {
        "version": VERSION,
        "grid": {"w": W, "h": H, "res": RES, "cell_index": "i = row*720 + col", "row0": "90N..89.5N", "col0": "-180..-179.5"},
        "files": {
            "country": {"file": "country.u16", "dtype": "uint16-le", "length": W * H, "note": "chỉ số nước +1 (names.countries); 0 = biển"},
            "admin1": {"file": "admin1.u16", "dtype": "uint16-le", "length": W * H, "note": "chỉ số tỉnh/bang +1 (names.admin1); 0 = không có"},
            "ethnic": {"file": "ethnic.u16", "dtype": "uint16-le", "length": W * H * 3, "note": "3 nhóm GREG lớn nhất mỗi ô, chỉ số +1 (names.ethnic); 0 = trống"},
            "names": {"file": "names.json"}, "borders0": {"file": "borders0.json"}, "borders1": {"file": "borders1.json"},
            "places": {"file": "places.json", "note": "thành phố Natural Earth: [name,name_en,lon,lat,pop,country,admin1]"},
        },
        "layers": layers,
        "sources": [
            {"id": "natural_earth", "what": "nước, tỉnh/bang, thành phố, đường biên", "licence": "Public domain",
             "url": "https://www.naturalearthdata.com/"},
            {"id": "greg", "what": "nhóm dân tộc theo diện tích ô (bản đồ dân tộc thập niên 1960)", "licence": "Trang nguồn không nêu giấy phép; trích dẫn Weidmann, Rød, Cederman 2010, J. Peace Research 47(4)",
             "url": "https://icr.ethz.ch/data/greg/"},
            {"id": "hyde_321", "what": "dân số, đất canh tác (1970, 1980, 1990, 2000–2009)", "licence": "CC0-1.0",
             "url": "https://doi.org/10.17026/dans-25g-gez3"},
            {"id": "chirps_v2", "what": "mưa năm 1990–2009", "licence": "Public domain (CC0)",
             "url": "https://www.chc.ucsb.edu/data/chirps"},
        ],
    }
    for f in meta["files"].values():
        p = OUT / f["file"]
        if p.exists():
            f["bytes"] = p.stat().st_size
    _write_json(OUT / "meta.json", meta, compact=False)
    C.mark_done("globe__names_meta")


# ---------------------------------------------------------------- manifest
def manifest() -> list[dict]:
    rows = []
    for p in sorted(OUT.rglob("*")):
        if p.is_file():
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            rows.append({"file": p.relative_to(OUT).as_posix(), "bytes": p.stat().st_size, "sha256": h})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Dữ liệu quả địa cầu 0,5°")
    ap.add_argument("--force", action="store_true", help="dựng lại mọi đơn vị")
    ap.add_argument("--manifest", action="store_true", help="in danh sách file, dung lượng, sha256 rồi thoát")
    a = ap.parse_args(argv)
    _ensure_env()
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if a.manifest:
        tot = 0
        for r in manifest():
            tot += r["bytes"]
            print(f"{r['file']}\t{r['bytes']}\t{r['sha256']}")
        print(f"TOTAL\t{tot}")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "layers").mkdir(exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    download_natural_earth(a.force)
    write_sources_section()
    build_admin(a.force)
    build_ethnic(a.force)
    build_places(a.force)
    build_borders(a.force)
    build_hyde_layers(a.force)
    build_precip_layers(a.force)
    build_names_meta(a.force)
    total = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    say(f"Xong. Thư mục ui/static/globe: {total / 1e6:.1f} MB.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
