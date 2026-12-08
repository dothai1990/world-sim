"""data/sealed/: số thật 2010-2019 của các biến nội sinh, NIÊM PHONG cho cửa sổ kiểm tra mù.

Quy tắc (xem data/sealed/README.md): chỉ `calibration/peek.py` được đọc thư mục này. Pipeline chỉ GHI.
Không ai (kể cả người dựng) được in, ghi log, vẽ hay tóm tắt GIÁ TRỊ của năm >= 2010. Mọi thông báo ở đây chỉ gồm
số dòng, khoảng năm, tên cột, số ô rỗng, số phép kiểm đạt/không đạt và sha256.

Cùng lược đồ với data/truth (level, unit_id, year, value, source, conf, anchor_lo, anchor_hi); anchor_lo = anchor_hi = year
cho mọi dòng (đo trực tiếp từng năm), nên không dòng huấn luyện nào mang mốc >= 2010 và không có nội suy nào vượt đường niêm phong.
Đặc trưng theo ô trung gian của năm >= 2010 nằm ở data/sealed/.work (dựng lại được; cũng chỉ peek.py được đọc).
"""
from __future__ import annotations

import datetime as _dt
import json

import numpy as np
import pandas as pd

from . import features, tables
from .common import (SEAL_FIRST, SEAL_LAST, SEAL_YEARS, SEALED, STATE, atomic_write_json, atomic_write_text, done_path, is_done, mark_done,
                     now_iso, say, sha256_file)
from .truth import COLS, ESA_SRC, FAO_AREA_SRC, FAO_PROD_SRC, HYDE_SRC, WP_SRC, _levels, finish, national_rows

TRUTH_DIR = SEALED / "truth"
VARS = ["land.forest_frac", "land.crop_frac", "clim.precip_anom", "pop.total", "land.coffee_ha", "econ.coffee_prod_t"]
FRACTION_VARS = {"land.forest_frac", "land.crop_frac"}
NONNEG_VARS = {"pop.total", "land.coffee_ha", "econ.coffee_prod_t"}
CONF = {"green", "yellow", "grey"}
MANIFEST = SEALED / "MANIFEST.json"
README = SEALED / "README.md"


def _marker(var: str) -> str:
    return f"sealed__{var}"


def all_done() -> bool:
    return (all(is_done(_marker(v)) and (TRUTH_DIR / f"{v}.parquet").exists() for v in VARS)
            and MANIFEST.exists() and README.exists())


def reset() -> None:
    for v in VARS:
        done_path(_marker(v)).unlink(missing_ok=True)


def _compute(var: str, ctx: dict) -> list[pd.DataFrame]:
    cells = ctx["cells"]
    parts: list[pd.DataFrame] = []
    if var == "land.forest_frac":
        for y in SEAL_YEARS:
            parts += _levels(cells, y, features.tmf_forest(cells, y).tmf_forest_frac.to_numpy(), "mean",
                             "JRC TMF AnnualChange (v1_2025)", "green")
    elif var == "land.crop_frac":
        for y in features.HYDE_SEALED_YEARS:
            parts += _levels(cells, y, features.hyde_year(cells, y).crop_frac.to_numpy(), "mean", "HYDE 3.2.1 cropland", "yellow")
        for y in SEAL_YEARS:
            parts += _levels(cells, y, features.esa_crop_year(cells, y).esa_crop_frac.to_numpy(), "mean", ESA_SRC, "yellow")
    elif var == "clim.precip_anom":
        ch = features.chirps_annual(cells, SEAL_FIRST, SEAL_LAST)
        for y in SEAL_YEARS:   # khí hậu nền 1981-2005 như số huấn luyện
            a = (ch[f"p{y}"].to_numpy() - ctx["precip_mean"]) / ctx["precip_sd"]
            parts += _levels(cells, y, a, "mean", "CHIRPS v2 mưa năm", "green")
    elif var == "pop.total":
        for y in features.HYDE_SEALED_YEARS:
            parts += _levels(cells, y, features.hyde_year(cells, y)["pop"].to_numpy(), "sum", HYDE_SRC, "yellow")
        for y in SEAL_YEARS:   # WorldPop: nguồn số dân chính
            parts += _levels(cells, y, features.worldpop_year(cells, y).pop_worldpop.to_numpy(), "sum", WP_SRC, "yellow")
    elif var == "land.coffee_ha":
        d = tables.faostat_coffee("Area harvested", "ha")
        parts.append(national_rows(d, "value", "VN", FAO_AREA_SRC, SEAL_FIRST, SEAL_LAST))
    elif var == "econ.coffee_prod_t":
        d = tables.faostat_coffee("Production", "t")
        parts.append(national_rows(d, "value", "VN", FAO_PROD_SRC, SEAL_FIRST, SEAL_LAST))
    else:
        raise ValueError(var)
    return parts


def validate(var: str) -> dict:
    """Kiểm tra mà chỉ trả về số đạt/không đạt (không bao giờ trả giá trị)."""
    df = pd.read_parquet(TRUTH_DIR / f"{var}.parquet")
    v = df["value"].to_numpy(dtype=float)
    checks = {
        "cột đúng lược đồ": list(df.columns) == COLS,
        "không có giá trị rỗng": int(df.isna().sum().sum()) == 0,
        "mọi giá trị hữu hạn": bool(np.isfinite(v).all()),
        "năm trong 2010-2019": bool(df.year.between(SEAL_FIRST, SEAL_LAST).all()),
        "anchor_lo = anchor_hi = năm": bool(((df.anchor_lo == df.year) & (df.anchor_hi == df.year)).all()),
        "nhãn conf hợp lệ": set(df.conf) <= CONF,
        "mức hợp lệ": set(df.level) <= {"cell", "province", "region"},
        "không trùng dòng": not df.duplicated(["level", "unit_id", "year", "source"]).any(),
        "có dòng cấp vùng mỗi (nguồn, năm)": bool(df[df.level.isin(["region"])].groupby(["source", "year"]).size().ge(1).all()),
        "kiểu dữ liệu": str(df.year.dtype).startswith("int") and str(df.value.dtype) == "float64",
    }
    if var in FRACTION_VARS:
        checks["0 <= phân số <= 1"] = bool(((v >= 0) & (v <= 1)).all())
    if var in NONNEG_VARS:
        checks["giá trị >= 0"] = bool((v >= 0).all())
    ok = sum(bool(x) for x in checks.values())
    return dict(n_checks=len(checks), n_pass=ok, n_fail=len(checks) - ok, failed=[k for k, x in checks.items() if not x])


def _file_info(var: str) -> dict:
    p = TRUTH_DIR / f"{var}.parquet"
    df = pd.read_parquet(p)
    return {
        "sha256": sha256_file(p), "bytes": p.stat().st_size, "rows": int(len(df)), "columns": list(df.columns),
        "year_min": int(df.year.min()), "year_max": int(df.year.max()),
        "nulls": {c: int(df[c].isna().sum()) for c in df.columns},
        "rows_by_level": {k: int(n) for k, n in df.groupby("level").size().items()},
        "sources": {s: {"rows": int(len(g)), "year_min": int(g.year.min()), "year_max": int(g.year.max())} for s, g in df.groupby("source")},
        "validation": validate(var),
    }


README_TEXT = """# data/sealed: số thật 2010-2019 bị niêm phong

**Chỉ `calibration/peek.py` được đọc thư mục này.** Không ai khác (người, agent, notebook, test, script vẽ hình) được mở file ở đây,
in, ghi log, vẽ hay tóm tắt bất kỳ giá trị nào của năm >= 2010. Cửa sổ 2010-2019 là phần kiểm tra mù của lần hiệu chỉnh kế tiếp.
Pipeline chỉ ghi vào đây; kiểm tra chỉ được báo số dòng, khoảng năm, tên cột, số ô rỗng, số phép kiểm đạt/không đạt và sha256.

Dựng ngày (UTC): {built}. Dựng lại: `.venv\\Scripts\\python -m pipeline.build` (tiếp tục được sau khi bị ngắt); dựng lại riêng phần này: thêm `--force-sealed`.

## Có gì ở đây

`truth/<biến>.parquet`: cùng lược đồ với `data/truth` (`level, unit_id, year, value, source, conf, anchor_lo, anchor_hi`), mọi dòng `anchor_lo = anchor_hi = year`
(đo trực tiếp từng năm, không nội suy), truth năm Y = trạng thái cuối năm Y, tỉnh theo ranh giới 31/12/Y. Mã sha256, số dòng, khoảng năm, số ô rỗng và số phép kiểm: `MANIFEST.json`.

{table}

`.work/features/*.parquet`: đặc trưng theo ô trung gian của năm >= 2010 (TMF, CHIRPS, HYDE, WorldPop, ESA CCI). Bản nháp dựng lại được; cùng quy tắc "chỉ peek.py được đọc", không nằm trong MANIFEST.

## Không có ở đây

- Ảnh chụp @2011..@2019: không dựng, vì cần dữ liệu >= 2010. Chỉ có @2010 (dữ liệu tới 2009) ở `data/snapshots`.
- `price.coffee` 2010-2019: nằm ở `data/truth/price.coffee.parquet`, vì giá là đòn bẩy ngoại sinh do người dùng đưa vào làm đầu vào, không phải mục tiêu bị che.
- Số liệu tỉnh của cà phê (chưa có; xem docs/DATA.md "Người dùng còn phải cung cấp").

## Quy tắc niêm phong khi dựng

1. Không nội suy dòng huấn luyện tới mốc >= 2010. Dòng nào thiếu mốc thì giữ giá trị cũ hoặc ngoại suy từ mốc <= 2009 và gắn nhãn yellow/grey kèm `anchor_hi <= 2009` (lần dựng này không cần dòng nào như vậy: mọi nguồn đều có từng năm tới 2009).
2. Khí hậu nền của mưa chuẩn hóa là 1981-2005 cho mọi năm, kể cả năm niêm phong.
3. File thô `data/raw/*` của năm >= 2010 là đầu vào của pipeline, không mở ra xem.
"""


def write_docs() -> None:
    files = {f"truth/{v}.parquet": _file_info(v) for v in VARS}
    old = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    same = old.get("files") == files
    built = old.get("built_utc") if same else now_iso()
    manifest = {
        "schema": "wsim-sealed/0.1",
        "built_utc": built,
        "rule": "chỉ calibration/peek.py được đọc; không in, ghi log, vẽ hay tóm tắt giá trị năm >= 2010",
        "seal_years": [SEAL_FIRST, SEAL_LAST],
        "files": files,
    }
    atomic_write_json(MANIFEST, manifest)
    rows = ["| File | Số dòng | Năm | Nguồn (số dòng, năm) | sha256 (8 ký tự đầu) |", "|---|---|---|---|---|"]
    for name, i in files.items():
        src = "; ".join(f"{s} ({d['rows']}, {d['year_min']}-{d['year_max']})" for s, d in i["sources"].items())
        rows.append(f"| {name} | {i['rows']} | {i['year_min']}-{i['year_max']} | {src} | {i['sha256'][:8]} |")
    atomic_write_text(README, README_TEXT.format(built=built, table="\n".join(rows)))


def build(ctx: dict) -> None:
    if all_done():
        return
    TRUTH_DIR.mkdir(parents=True, exist_ok=True)
    for var in VARS:
        if is_done(_marker(var)) and (TRUTH_DIR / f"{var}.parquet").exists():
            continue
        say(f"Số niêm phong {var}.")
        finish(var, _compute(var, ctx), TRUTH_DIR)
        v = validate(var)
        say(f"  phép kiểm: {v['n_pass']}/{v['n_checks']} đạt, {v['n_fail']} không đạt.")
        mark_done(_marker(var), dict(rows=int(len(pd.read_parquet(TRUTH_DIR / f"{var}.parquet")))))
    write_docs()
    say("Đã ghi data/sealed/ (README.md, MANIFEST.json). Chỉ calibration/peek.py được đọc.")
