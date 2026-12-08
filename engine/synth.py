"""Tạo ảnh chụp giả lập đúng hợp đồng: data/snapshots_synth/REG.TAY_NGUYEN@1990.

Chỉ để chạy thử engine trong lúc kho dữ liệu thật chưa xong. Số liệu hợp lý về cỡ nhưng KHÔNG phải số thật.
Xác định: cùng seed thì từng byte giống nhau.

    python -m engine.synth [--out data/snapshots_synth]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .snapshot import compute_hash

NAME = "REG.TAY_NGUYEN@1990"
ETH = ["ETH.KINH", "ETH.EDE", "ETH.JRAI", "ETH.MNONG", "ETH.BAHNAR"]

# ranh giới tây / đông thô của vùng theo vĩ độ (độ kinh)
_W = ([10.9, 11.8, 12.3, 13.0, 14.0, 14.8, 15.5], [107.3, 107.3, 107.4, 107.4, 107.4, 107.3, 107.5])
_E = ([10.9, 11.4, 12.5, 13.5, 14.3, 15.0, 15.5], [108.4, 108.7, 108.95, 108.9, 108.7, 108.5, 108.3])
PROV_POP = {"VN.GIA_LAI_KON_TUM": 800_000, "VN.DAK_LAK": 850_000, "VN.LAM_DONG": 550_000}
PROV_KINH = {"VN.GIA_LAI_KON_TUM": 0.45, "VN.DAK_LAK": 0.60, "VN.LAM_DONG": 0.78}
PROV_FOREST = {"VN.GIA_LAI_KON_TUM": 0.58, "VN.DAK_LAK": 0.58, "VN.LAM_DONG": 0.66}
PROV_COFFEE_HA = {"VN.GIA_LAI_KON_TUM": 5_000, "VN.DAK_LAK": 55_000, "VN.LAM_DONG": 14_000}

# (vĩ độ, kinh độ, biên độ, độ rộng) của các vùng đất đỏ bazan / thị trấn
_SUIT_CENTRES = [(12.67, 108.05, 1.0, 0.60), (11.60, 107.95, 0.9, 0.45), (13.98, 108.00, 0.8, 0.45), (14.35, 108.00, 0.45, 0.35)]
_TOWNS = [(12.67, 108.05, 3.0), (13.98, 108.00, 2.2), (11.94, 108.44, 2.5), (14.35, 107.99, 1.6), (11.55, 107.80, 1.5)]
_ETH_CENTRES = {"ETH.EDE": (12.8, 108.2, 0.5), "ETH.MNONG": (12.2, 107.7, 0.4),
                "ETH.JRAI": (13.8, 108.2, 0.55), "ETH.BAHNAR": (14.3, 108.4, 0.5)}


def _province(lat):
    if lat >= 13.5:
        return "VN.GIA_LAI_KON_TUM"
    return "VN.DAK_LAK" if lat >= 12.15 else "VN.LAM_DONG"


def _gauss(lat, lon, c_lat, c_lon, s):
    return np.exp(-((lat - c_lat) ** 2 + (lon - c_lon) ** 2) / (2 * s * s))


def build(seed=1990):
    rng = np.random.default_rng(seed)
    rows = []
    for li in range(1009, 1055):           # vĩ độ tây-nam từ 10,9 tới 15,4
        for lo in range(2872, 2890):       # kinh độ tây-nam từ 107,2 tới 108,9
            lat, lon = li / 10 - 90, lo / 10 - 180
            clat, clon = lat + 0.05, lon + 0.05
            if np.interp(clat, *_W) <= clon <= np.interp(clat, *_E):
                rows.append((li, lo, round(lat, 1), round(lon, 1), clat, clon))
    n = len(rows)
    li, lo, lat, lon, clat, clon = (np.array(x) for x in zip(*rows))
    area = np.round(111.32 * np.cos(np.radians(clat)) * 0.1 * 111.0 * 0.1, 3)
    prov = np.array([_province(x) for x in clat])

    suit = 0.15 + sum(a * _gauss(clat, clon, la, lo_, s) for la, lo_, a, s in _SUIT_CENTRES)
    suit = np.clip(suit + rng.normal(0, 0.06, n), 0.0, 1.0)
    town = sum(a * _gauss(clat, clon, la, lo_, 0.12) for la, lo_, a in _TOWNS)
    dens = (4 + 45 * suit ** 1.5) * (1 + town) * np.exp(rng.normal(0, 0.25, n))
    pop = np.zeros(n)
    for p, tot in PROV_POP.items():
        m = prov == p
        w = dens[m] * area[m]
        pop[m] = w / w.sum() * tot
    pop = np.round(pop)
    dnorm = np.clip(dens / np.percentile(dens, 95), 0, 1)

    kinh = np.array([PROV_KINH[p] for p in prov]) + 0.15 * np.clip(town, 0, 1) + rng.normal(0, 0.07, n)
    kinh = np.round(np.clip(kinh, 0.05, 0.97), 6)

    forest = np.array([PROV_FOREST[p] for p in prov]) * (1 - 0.55 * dnorm) + rng.normal(0, 0.03, n)
    forest = np.clip(forest, 0.02, 0.9)
    crop = np.clip(0.10 + 0.40 * dnorm + rng.normal(0, 0.03, n), 0.02, 0.95 - forest)
    forest, crop = np.round(forest, 4), np.round(crop, 4)

    coffee = np.zeros(n)
    for p, tot in PROV_COFFEE_HA.items():
        m = prov == p
        w = suit[m] ** 3 * crop[m] * area[m]
        coffee[m] = w / w.sum() * tot
    coffee = np.round(np.minimum(coffee, 0.6 * crop * area * 100), 1)

    anom = np.round(np.clip(0.3 * rng.normal(size=1) + rng.normal(0, 0.9, n), -3, 3), 3)

    cells = pd.DataFrame({
        "cell_id": [f"c{a}_{b}" for a, b in zip(li, lo)], "lat": lat, "lon": lon, "area_km2": area, "province_id": prov,
        "pop.total": pop, "pop.total__conf": "green",
        "pop.kinh_share": kinh, "pop.kinh_share__conf": "yellow",
        "land.forest_frac": forest, "land.forest_frac__conf": "yellow",
        "land.crop_frac": crop, "land.crop_frac__conf": "yellow",
        "land.coffee_ha": coffee, "land.coffee_ha__conf": "yellow",
        "land.coffee_suit": np.round(suit, 4), "land.coffee_suit__conf": "yellow",
        "clim.precip_anom": anom, "clim.precip_anom__conf": "green",
    })

    # dân tộc thiểu số: các Gaussian quanh vùng cư trú tập quán + nền nhỏ, chuẩn hoá về (1 - Kinh)
    w = np.stack([0.03 + _gauss(clat, clon, *_ETH_CENTRES[e]) for e in ETH[1:]], axis=1)
    w = w / w.sum(axis=1, keepdims=True) * (1 - kinh)[:, None]
    w = np.round(w, 6)
    w[:, -1] = np.round(1 - kinh - w[:, :-1].sum(axis=1), 6)
    shares = np.concatenate([kinh[:, None], w], axis=1)
    groups = pd.DataFrame({
        "cell_id": np.repeat(cells["cell_id"].to_numpy(), len(ETH)),
        "ethnic_id": np.tile(ETH, n), "pop_share": shares.reshape(-1)})
    provinces = pd.DataFrame({"province_id": sorted(PROV_POP)})
    return cells, groups, provinces


def make_snapshot(out_root="data/snapshots_synth", seed=1990):
    cells, groups, provinces = build(seed)
    d = Path(out_root) / NAME
    d.mkdir(parents=True, exist_ok=True)
    cells.to_parquet(d / "cells.parquet", index=False)
    groups.to_parquet(d / "groups.parquet", index=False)
    provinces.to_parquet(d / "provinces.parquet", index=False)
    (d / "world.json").write_text(json.dumps({"price.coffee": 1.5}, indent=2) + "\n", encoding="utf-8")
    conf = {"pop.total": "green", "pop.kinh_share": "yellow", "land.forest_frac": "yellow", "land.crop_frac": "yellow",
            "land.coffee_ha": "yellow", "land.coffee_suit": "yellow", "clim.precip_anom": "green", "price.coffee": "green"}
    meta = {
        "region": "REG.TAY_NGUYEN", "year": 1990, "grid_deg": 0.1, "created": "2026-12-07", "synthetic": True,
        "variables": {
            "pop.total": {"unit": "người", "level": "cell"}, "pop.kinh_share": {"unit": "0–1", "level": "cell"},
            "land.forest_frac": {"unit": "0–1", "level": "cell"}, "land.crop_frac": {"unit": "0–1", "level": "cell"},
            "land.coffee_ha": {"unit": "ha", "level": "cell"}, "land.coffee_suit": {"unit": "0–1", "level": "cell"},
            "clim.precip_anom": {"unit": "độ lệch chuẩn", "level": "cell"}, "price.coffee": {"unit": "USD/kg", "level": "world"}},
    }
    for k, v in meta["variables"].items():
        v["source"] = "Số liệu giả lập (engine/synth.py), không phải số thật"
        v["conf"] = conf[k]
    meta["hash"] = compute_hash(d)
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return d


def main(argv=None):
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(description="Tạo ảnh chụp giả lập Tây Nguyên 1990.")
    ap.add_argument("--out", default="data/snapshots_synth")
    ap.add_argument("--seed", type=int, default=1990)
    a = ap.parse_args(argv)
    d = make_snapshot(a.out, a.seed)
    print(f"Đã tạo ảnh chụp giả lập: {d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
