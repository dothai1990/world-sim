"""Tải các nguồn mở (không cần tài khoản). Mỗi nguồn một thư mục data/raw/<nguồn>/.

Chạy lại lệnh thì bỏ qua file đã xong (dấu hoàn tất trong data/.state).
Ghi mọi file vào data/raw/SOURCES.md.
"""
from __future__ import annotations

import json
import os
import zipfile_deflate64 as zipfile
from pathlib import Path

from .common import (
    MAX_FILE_BYTES,
    MAX_TOTAL_BYTES,
    RAW,
    SEAL_LAST,
    STATE,
    RangeFile,
    atomic_write_bytes,
    atomic_write_text,
    done_path,
    download_file,
    fail,
    head_size,
    http_get,
    is_done,
    mark_done,
    now_iso,
    say,
    sha256_file,
)

TMF_BASE = "https://data.source.coop/epoch/jrc-tmf/v1_2025/N20_E100"  # ô 10-20N, 100-110E (đã kiểm bằng STAC)
HYDE_URL = "https://archaeology.datastations.nl/api/access/datafile/5490328"  # HYDE 3.2.1 baseline.zip (5,3 GB)
HYDE_YEARS = [1970, 1980, 1990] + list(range(2000, 2018))  # mốc 10 năm tới 2000, rồi từng năm tới 2017 (HYDE 3.2.1 dừng ở 2017); 1970 và 1980 để ngoại suy cho ảnh chụp @1990. Năm >= 2010 chỉ vào data/sealed

SOURCES: list[dict] = [
    dict(
        id="worldbank_pinksheet",
        page="https://www.worldbank.org/en/research/commodity-markets",
        licence="Trang chính thức dẫn tới 'Data Access and Licensing' (#cc-by); không nêu phiên bản CC BY trên trang. verify",
        files=[("CMO-Historical-Data-Monthly.xlsx", "https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx")],
        unknown_size_cap=100 * 1024**2,
    ),
    dict(
        id="gadm41_vnm",
        page="https://gadm.org/license.html",
        licence="GADM: dùng miễn phí cho học thuật và phi thương mại; không tái phân phối nếu chưa xin phép (theo trang giấy phép)",
        files=[("gadm41_VNM_1.json.zip", "https://geodata.ucdavis.edu/gadm/gadm4.1/json/gadm41_VNM_1.json.zip")],
    ),
    dict(
        id="jrc_tmf",
        page="https://forobs.jrc.ec.europa.eu/TMF (bản sao COG: https://source.coop/epoch/jrc-tmf)",
        licence="Bản sao source.coop ghi 'Copernicus / JRC open data: free of charge, without restriction of use', cần trích dẫn JRC",
        files=[(f"AnnualChange_{y}.tif", f"{TMF_BASE}/AnnualChange_{y}.tif") for y in range(1990, SEAL_LAST + 1)],
    ),
    dict(
        id="hyde_321",
        page="https://doi.org/10.17026/dans-25g-gez3 (HYDE 3.2.1; HYDE 3.3 bị chặn bot)",
        licence="CC0-1.0 (theo bản ghi DANS của HYDE 3.2.1)",
        zip_members=dict(
            url=HYDE_URL,
            members=[f"baseline/asc/{y}AD_lu/cropland{y}AD.asc" for y in HYDE_YEARS]
            + [f"baseline/asc/{y}AD_pop/popc_{y}AD.asc" for y in HYDE_YEARS],
        ),
    ),
    dict(
        id="chirps_v2",
        page="https://www.chc.ucsb.edu/data/chirps",
        licence="Trang ghi: 'CHIRPS data is in the public domain as registered with Creative Commons' (CC0)",
        files=[("chirps-v2.0.annual.nc", "https://data.chc.ucsb.edu/products/CHIRPS/v2.0/global_annual/netcdf/chirps-v2.0.annual.nc")],
    ),
    dict(
        id="srtm_cgiar_90m",
        page="https://srtm.csi.cgiar.org/",
        licence="Trang chỉ nói dữ liệu NASA/USGS phát miễn phí, điều khoản ở trang Disclaimer chưa đọc được. verify",
        files=[("srtm_58_09.zip", "https://srtm.csi.cgiar.org/wp-content/uploads/files/srtm_5x5/TIFF/srtm_58_09.zip"),
               ("srtm_58_10.zip", "https://srtm.csi.cgiar.org/wp-content/uploads/files/srtm_5x5/TIFF/srtm_58_10.zip")],
    ),
    dict(
        id="greg_eth",
        page="https://icr.ethz.ch/data/greg/",
        licence="Trang không nêu giấy phép; yêu cầu trích dẫn Weidmann, Rød, Cederman 2010, J. Peace Research 47(4)",
        files=[("GREG.zip", "https://icr.ethz.ch/data/greg/GREG.zip")],
    ),
    dict(
        id="faostat_qcl",
        page="https://www.fao.org/faostat/",
        licence="CC BY 4.0 (theo trang điều khoản dữ liệu FAO: https://www.fao.org/contact-us/terms/db-terms-of-use/en/)",
        files=[("Production_Crops_Livestock_E_All_Data_(Normalized).zip",
                "https://bulks-faostat.fao.org/production/Production_Crops_Livestock_E_All_Data_(Normalized).zip")],
    ),
    dict(
        id="esa_cci_lc",
        page="https://planetarycomputer.microsoft.com/dataset/esa-cci-lc (bản gốc: https://cds.climate.copernicus.eu/datasets/satellite-land-cover)",
        licence=("ESA CCI Land Cover: miễn phí, cần trích dẫn ESA Climate Change Initiative Land Cover project (STAC của Planetary Computer ghi 'proprietary'). "
                 "Không cần tài khoản CDS: đọc COG từ kho Azure công khai của Planetary Computer bằng token ẩn danh. verify"),
        files=[],
        custom="esa",
    ),
    dict(
        id="worldpop_vnm_1km",
        page="https://www.worldpop.org",
        licence="CC BY 4.0 (theo WorldPop; chưa đọc lại trên trang trong phiên này). verify",
        files=[(f"vnm_ppp_{y}_1km_Aggregated.tif",
                f"https://data.worldpop.org/GIS/Population/Global_2000_2020_1km/{y}/VNM/vnm_ppp_{y}_1km_Aggregated.tif")
               for y in range(2000, SEAL_LAST + 1)],
    ),
]


def unit_name(src: str, fname: str) -> str:
    return f"raw__{src}__{fname}"


def _plan(session) -> list[dict]:
    """Kiểm dung lượng trước khi tải. Trả về danh sách việc cần làm kèm cỡ."""
    plan = []
    for src in SOURCES:
        folder = RAW / src["id"]
        for fname, url in src.get("files", []):
            if is_done(unit_name(src["id"], fname)) and (folder / fname).exists():
                continue
            size = head_size(session, url)
            if size is None:
                size = src.get("unknown_size_cap", 0)
                if not size:
                    fail(f"Máy chủ không báo dung lượng của {fname}; hãy kiểm tra nguồn rồi chạy lại.")
            plan.append(dict(src=src, kind="file", fname=fname, url=url, size=size))
        zm = src.get("zip_members")
        if zm:
            todo = [m for m in zm["members"] if not (is_done(unit_name(src["id"], Path(m).name)) and (folder / Path(m).name).exists())]
            if todo:
                rf = RangeFile(session, zm["url"])
                with zipfile.ZipFile(rf) as z:
                    infos = {i.filename: i for i in z.infolist()}
                for m in todo:
                    if m not in infos:
                        fail(f"Không thấy {m} trong file HYDE; hãy kiểm tra lại nguồn.")
                    plan.append(dict(src=src, kind="member", fname=Path(m).name, member=m, url=zm["url"],
                                     size=infos[m].compress_size, whole=rf.size))
    return plan


ESA_YEARS = list(range(1992, SEAL_LAST + 1))
ESA_BBOX = (106.9, 10.6, 109.3, 15.8)  # rộng hơn vùng để phủ mọi ô
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"


def _retry(fn, tries: int = 5):
    import time
    for k in range(tries):
        try:
            return fn()
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(5 * (k + 1))


def download_esa(session) -> None:
    """ESA CCI land cover lccs_class 1992-2019: cắt cửa sổ quanh vùng từ COG 300 m trên Planetary Computer (không cần tài khoản).
    Mỗi năm là một đơn vị có dấu hoàn tất. v2.0.7cds (1992-2015), v2.1.1 (2016-2019)."""
    import rasterio
    from rasterio.windows import from_bounds

    todo = [y for y in ESA_YEARS if not (is_done(unit_name("esa_cci_lc", f"lccs_class_{y}.tif")) and (RAW / "esa_cci_lc" / f"lccs_class_{y}.tif").exists())]
    if not todo:
        return
    say(f"ESA CCI land cover: {len(todo)} năm cần tải.")
    def _search():
        r = session.get(f"{STAC}/search", params={"collections": "esa-cci-lc", "bbox": "108.0,13.0,108.1,13.1", "limit": 100}, timeout=90)
        r.raise_for_status()
        return r
    r = _retry(_search)
    hrefs = {}
    for f in r.json()["features"]:
        y = int(f["id"].split("-P1Y-")[1][:4])
        hrefs[y] = f["assets"]["lccs_class"]["href"]
    for y in todo:
        if y not in hrefs:
            fail(f"Không thấy ESA CCI {y} trên Planetary Computer; hãy xem hướng dẫn tải tay trong docs/DATA.md.")
        tok = _retry(lambda: session.get("https://planetarycomputer.microsoft.com/api/sas/v1/token/landcoverdata/esa-cci-lc", timeout=60).json()["token"])
        say(f"ESA CCI {y}.")
        dest = RAW / "esa_cci_lc" / f"lccs_class_{y}.tif"
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        full = RAW / "esa_cci_lc" / "_full" / f"full_{y}.tif"   # GDAL /vsicurl không chạy được ở đây: tải cả ô 45° (~35 MB) rồi cắt
        _retry(lambda: download_file(session, f"{hrefs[y]}?{tok}", full))

        def _read():
            with rasterio.open(full) as src:
                win = from_bounds(*ESA_BBOX, transform=src.transform).round_offsets().round_lengths()
                arr = src.read(1, window=win)
                return arr, dict(driver="GTiff", dtype="uint8", count=1, width=arr.shape[1], height=arr.shape[0], crs=src.crs,
                                 transform=src.window_transform(win), compress="lzw", tiled=True, blockxsize=256, blockysize=256, nodata=0)
        arr, prof = _retry(_read)
        with rasterio.open(tmp, "w", **prof) as dst:
            dst.write(arr, 1)
        os.replace(tmp, dest)
        full.unlink(missing_ok=True)
        mark_done(unit_name("esa_cci_lc", dest.name), dict(url=hrefs[y] + " (cắt cửa sổ quanh vùng)", size=dest.stat().st_size,
                                                          sha256=sha256_file(dest), source="esa_cci_lc", file=dest.name))


def run() -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    session = http_get()
    say("Kiểm dung lượng các nguồn trước khi tải.")
    plan = _plan(session)
    total = sum(p["size"] for p in plan)
    existing = sum(f.stat().st_size for f in RAW.rglob("*") if f.is_file() and f.suffix not in (".md",)) if RAW.exists() else 0
    if existing + total > MAX_TOTAL_BYTES:
        fail(f"Tổng dung lượng sẽ vượt 15 GB ({(existing + total) / 1024**3:.1f} GB); hãy bỏ bớt nguồn rồi chạy lại.")
    for p in plan:
        if p["size"] > MAX_FILE_BYTES:
            fail(f"File {p['fname']} lớn hơn 3 GB; hãy bỏ qua file này.")
    say(f"Cần tải {total / 1024**2:.0f} MB ({len(plan)} file).")

    for i, p in enumerate(plan, 1):
        src, fname = p["src"], p["fname"]
        dest = RAW / src["id"] / fname
        say(f"[{i}/{len(plan)}] {src['id']}: {fname}")
        if p["kind"] == "file":
            n = download_file(session, p["url"], dest, expected=None if p["size"] == src.get("unknown_size_cap") else p["size"],
                              cap=max(MAX_FILE_BYTES, 0))
            url = p["url"]
        else:
            rf = RangeFile(session, p["url"])
            with zipfile.ZipFile(rf) as z:
                data = z.read(p["member"])  # giải nén trong bộ nhớ, chỉ phần tử này
            atomic_write_bytes(dest, data)
            n = len(data)
            url = f"{p['url']} :: {p['member']}"
        mark_done(unit_name(src["id"], fname), dict(url=url, size=n, sha256=sha256_file(dest), source=src["id"], file=fname))
    download_esa(session)
    write_sources_md()
    say("Tải xong. Danh sách nguồn ở data/raw/SOURCES.md.")


def foreign_sections(existing: str, own_ids: set[str]) -> list[str]:
    """Các mục `## <id>` trong SOURCES.md cũ do pipeline khác sở hữu (vd natural_earth do pipeline.globe ghi): giữ nguyên chữ.

    Mục của mình (id trong own_ids) và mục "## Bỏ qua" được dựng lại; mọi mục khác được giữ, theo thứ tự cũ.
    """
    blocks, cur = [], None
    for ln in existing.split("\n"):
        if ln.startswith("## "):
            cur = None if ln[3:].strip() in own_ids | {"Bỏ qua"} else [ln]
            if cur is not None:
                blocks.append(cur)
        elif cur is not None:
            cur.append(ln)
    return ["\n".join(b).rstrip("\n") + "\n" for b in blocks]


def write_sources_md(raw: Path | None = None, state: Path | None = None) -> None:
    raw = raw or RAW
    state = state or STATE
    by_src: dict[str, list[dict]] = {}
    for f in sorted(state.glob("raw__*.done")):
        d = json.loads(f.read_text(encoding="utf-8"))
        by_src.setdefault(d["source"], []).append(d)
    lines = ["# Nguồn dữ liệu thô", "",
             "Mọi file tải bằng `python -m pipeline.build`, riêng Natural Earth (nước, tỉnh, thành phố) bằng `python -m pipeline.globe` (không đăng nhập). Ngày là ngày tải (UTC).", "",
             "**Niêm phong:** file thô của năm >= 2010 (TMF 2010-2019, HYDE 2010-2017, WorldPop 2010-2019, ESA CCI 2010-2019, CHIRPS và FAOSTAT sau 2009) "
             "là đầu vào của pipeline cho `data/sealed/`; không mở ra xem. Danh sách này chỉ ghi tên, dung lượng và sha256. Xem `data/sealed/README.md`.", "",
             "Phủ năm: TMF 1990-2019 (v1_2025); HYDE 3.2.1 1970, 1980, 1990, 2000-2017 (từng năm); WorldPop 1 km 2000-2019; ESA CCI land cover 1992-2019 "
             "(v2.0.7cds tới 2015, v2.1.1 từ 2016: có thể gãy chuỗi ở 2016); CHIRPS v2 annual 1981-2025 (một file, chỉ dùng 1981-2019); "
             "FAOSTAT QCL tới 2024 (chỉ dùng tới 2019); Pink Sheet tháng tới 2026 (chỉ dùng tới 2019).", ""]
    for src in SOURCES:
        rows = by_src.get(src["id"], [])
        lines += [f"## {src['id']}", "", f"- Trang chính thức: {src['page']}", f"- Giấy phép (theo trang): {src['licence']}", ""]
        if rows:
            lines += ["| File | URL | Ngày tải | Dung lượng (byte) | sha256 |", "|---|---|---|---|---|"]
            for d in rows:
                lines.append(f"| {d['file']} | {d['url']} | {d['at']} | {d['size']} | {d['sha256']} |")
            lines.append("")
    spath = raw / "SOURCES.md"
    old_text = spath.read_text(encoding="utf-8") if spath.exists() else ""
    for blk in foreign_sections(old_text, {x["id"] for x in SOURCES}):
        lines += blk.split("\n")
    lines += ["## Bỏ qua", "",
              "- HYDE 3.3: máy chủ geo.public.data.uu.nl đòi vượt bài kiểm tra bot; không giải bài kiểm tra, dùng HYDE 3.2.1 (DANS). File baseline.zip nặng 5,3 GB (hơn giới hạn 3 GB) nên không tải nguyên file; chỉ lấy 18 phần tử cần dùng bằng HTTP Range (khoảng 160 MB).",
              "- JRC TMF tải trực tiếp từ forobs.jrc.ec.europa.eu: lỗi chứng chỉ TLS; dùng bản sao COG (do Epoch đăng trên source.coop, trang mô tả nói giá trị điểm ảnh khớp JRC).",
              "- GPW v4 (cần tài khoản NASA Earthdata), IPUMS (cần đăng ký), Niên giám thống kê (PDF, tải tay): chưa lấy.",
              "- ESA CCI land cover qua CDS (cần tài khoản và khóa API): bỏ; dùng bản COG công khai trên Planetary Computer (token ẩn danh), cắt cửa sổ quanh vùng. Nếu muốn tải tay từ CDS: xem docs/DATA.md.",
              "- HYDE 2018-2019: HYDE 3.2.1 dừng ở 2017, không có số cho 2018-2019.", ""]
    atomic_write_text(spath, "\n".join(lines))


if __name__ == "__main__":
    run()
