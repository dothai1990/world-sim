"""Lệnh chính: python -m pipeline.build

Tải nguồn mở -> bảng tham chiếu -> biến theo ô -> ảnh chụp @1990..@2010 -> số thật huấn luyện (data/truth, tới 2009)
-> số thật niêm phong 2010-2019 (data/sealed/truth, chỉ calibration/peek.py được đọc).
Chạy lại cùng lệnh thì bỏ qua phần đã xong (dấu hoàn tất trong data/.state), kể cả sau khi máy bị tắt giữa chừng.
Tuỳ chọn: --skip-download (không tải), --force-snapshots (dựng lại ảnh chụp và số liệu thật huấn luyện; số niêm phong chỉ dựng lại khi thêm --force-sealed).
Không bao giờ dựng ảnh chụp @2011..@2019 (cần dữ liệu >= 2010, đã niêm phong).
"""
from __future__ import annotations

import argparse
import shutil

import numpy as np
import pandas as pd

from . import download, features, ref, sealed, snapshot, tables, truth
from .common import REF, SNAP, STATE, TRAIN_LAST, TRUTH, YEARS, done_path, fail, is_done, say
from .ethnic import anchor_source_year, make_groups_fn
from .grid import build_cells


def _all_done() -> bool:
    return (all(is_done(f"snapshot__{y}") and (snapshot.snap_dir(y) / "meta.json").exists() for y in YEARS)
            and is_done(truth.DONE) and (TRUTH / "events.csv").exists() and sealed.all_done())


BASE_END = 2005  # khí hậu nền của số thật mưa: 1981-2005 (cố định cho mọi năm, kể cả năm niêm phong; không dùng dữ liệu sau 2005)
TRAIN_YEARS = list(range(1990, TRAIN_LAST + 1))


def make_ctx() -> dict:
    cells = build_cells()
    say(f"Lưới có {len(cells)} ô 0,1°.")
    tmf = {y: features.tmf_forest(cells, y) for y in TRAIN_YEARS}   # chỉ tới 2009: TMF 2010+ chỉ dựng trong sealed.py
    chirps = features.chirps_annual(cells, 1981, 2005)
    chirps2 = features.chirps_annual(cells, 2006, TRAIN_LAST)
    elev = features.srtm_elevation(cells)
    hyde = features.hyde_all_years(cells)
    worldpop = {y: features.worldpop_year(cells, y) for y in range(2000, TRAIN_LAST + 1)}
    esa = {y: features.esa_crop_year(cells, y) for y in range(1992, TRAIN_LAST + 1)}
    pcols = [f"p{y}" for y in range(1981, BASE_END + 1)]
    P0 = chirps[pcols].to_numpy()
    P = np.concatenate([P0, chirps2[[f"p{y}" for y in range(BASE_END + 1, TRAIN_LAST + 1)]].to_numpy()], axis=1)
    if np.isnan(P).any():
        fail("Mưa CHIRPS thiếu giá trị ở một số ô; hãy tải lại data/raw/chirps_v2.")
    mean, sd = P0.mean(axis=1), P0.std(axis=1, ddof=0)
    anom = {y: (P[:, y - 1981] - mean) / sd for y in TRAIN_YEARS}  # chỉ cho số liệu thật (khí hậu nền 1981-2005)
    pyears = np.arange(1981, TRAIN_LAST + 1)
    # độ thích hợp (tĩnh) chỉ dùng mưa TB 1981-1989, kết thúc trước ảnh chụp đầu tiên
    mean_pre = P[:, pyears <= snapshot.SUIT_RAIN_END].mean(axis=1)
    suit = snapshot.suitability(elev.elev_m.to_numpy(), mean_pre)
    hcache = {}

    def hyde_snapshot(y):
        if y not in hcache:
            hcache[y] = features.hyde_for_snapshot(cells, y)
        return hcache[y]

    def kinh_year(y):
        return anchor_source_year(y) or snapshot.GREG_YEAR
    fao = pd.read_csv(REF / "faostat_coffee_area_vn.csv")
    prod = pd.read_csv(REF / "faostat_coffee_prod_vn.csv")
    price = pd.read_csv(REF / "coffee_price_yearly.csv")
    return dict(cells=cells, tmf=tmf, hyde=hyde, worldpop=worldpop, esa=esa, precip_anom=anom, suit=suit, fao=fao, prod=prod, price=price,
                elev=elev.elev_m.to_numpy(), precip_mean=mean, precip_sd=sd, groups_by_year=make_groups_fn(cells),
                hyde_snapshot=hyde_snapshot, precip_mat=P, precip_years=pyears, kinh_year=kinh_year)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m pipeline.build")
    ap.add_argument("--skip-download", action="store_true", help="không tải, chỉ dựng từ file đã có")
    ap.add_argument("--force-snapshots", action="store_true", help="dựng lại mọi ảnh chụp và số liệu thật huấn luyện")
    ap.add_argument("--force-sealed", action="store_true", help="dựng lại số liệu thật niêm phong (data/sealed)")
    a = ap.parse_args(argv)
    STATE.mkdir(parents=True, exist_ok=True)
    if not a.skip_download:
        download.run()
    else:
        download.write_sources_md()
    for t in SNAP.glob("*.tmp"):  # dư lại từ lần chạy bị ngắt
        shutil.rmtree(t, ignore_errors=True)
    ref.build()
    tables.build()
    if a.force_snapshots:
        for y in YEARS:
            done_path(f"snapshot__{y}").unlink(missing_ok=True)
        done_path(truth.DONE).unlink(missing_ok=True)
    if a.force_sealed:
        sealed.reset()
    if _all_done():
        say("Mọi ảnh chụp và số liệu thật đã dựng xong; không có gì để làm.")
        return
    ctx = make_ctx()
    for y in YEARS:
        snapshot.build_year(y, ctx)
    truth.build(ctx)
    sealed.build(ctx)
    say("Xong. Chạy kiểm tra bằng: .venv\\Scripts\\python -m pytest pipeline\\tests")


if __name__ == "__main__":
    main()
