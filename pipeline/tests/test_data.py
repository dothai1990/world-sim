"""Kiểm tra ảnh chụp và số liệu thật theo docs/ENGINE-CONTRACT.md.

Chạy: .venv\\Scripts\\python -m pytest pipeline\\tests
"""
import hashlib
import json
import math
import re
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
SNAP = ROOT / "data" / "snapshots"
TRUTH = ROOT / "data" / "truth"
REGION = "REG.TAY_NGUYEN"
YEARS = list(range(1990, 2011))   # ảnh chụp @1990..@2010 (@2010 dùng dữ liệu tới 2009); không có @2011..@2019
SEAL_FIRST = 2010
TRAIN_LAST = 2009
CONF = {"green", "yellow", "grey"}
CELL_VARS = ["pop.total", "pop.kinh_share", "land.forest_frac", "land.crop_frac",
             "land.coffee_ha", "land.coffee_suit", "clim.precip_anom", "land.coffee_young_ha"]
FRACTIONS = ["pop.kinh_share", "land.forest_frac", "land.crop_frac", "land.coffee_suit"]
TRUTH_VARS = ["land.forest_frac", "land.crop_frac", "clim.precip_anom", "pop.total", "land.coffee_ha", "econ.coffee_prod_t", "price.coffee"]
SEALED_DIR = ROOT / "data" / "sealed"
SEALED_VARS = ["land.forest_frac", "land.crop_frac", "clim.precip_anom", "pop.total", "land.coffee_ha", "econ.coffee_prod_t"]


def sdir(y):
    return SNAP / f"{REGION}@{y}"


def gazetteer_ids(prefix):
    g = ROOT / "input-compiler" / "gazetteer.yaml"
    if not g.exists():
        pytest.skip("không có gazetteer")
    return set(re.findall(rf"^\s+({re.escape(prefix)}[A-Z_]+):", g.read_text(encoding="utf-8"), flags=re.M))


@pytest.fixture(scope="module")
def cells_by_year():
    return {y: pd.read_parquet(sdir(y) / "cells.parquet") for y in YEARS}


def test_all_years_exist():
    for y in YEARS:
        for f in ["cells.parquet", "groups.parquet", "provinces.parquet", "world.json", "meta.json"]:
            assert (sdir(y) / f).exists(), f"thiếu {f} năm {y}"


@pytest.mark.parametrize("y", YEARS)
def test_cells_columns_and_values(y, cells_by_year):
    df = cells_by_year[y]
    need = ["cell_id", "lat", "lon", "area_km2", "province_id"]
    for v in CELL_VARS:
        need += [v, f"{v}__conf"]
    assert list(df.columns[:5]) == need[:5]
    assert set(need) <= set(df.columns)
    assert df.cell_id.is_unique and not df[need].isna().any().any()
    for v in CELL_VARS:
        assert set(df[f"{v}__conf"]) <= CONF
    for v in FRACTIONS:
        assert df[v].between(0, 1).all(), v
    assert (df["pop.total"] >= 0).all() and (df["land.coffee_ha"] >= 0).all()
    assert (df["area_km2"] > 50).all() and (df["area_km2"] < 130).all()
    # cell_id theo công thức hợp đồng (lat, lon là góc tây-nam)
    for r in df.itertuples():
        li = math.floor((r.lat + 90) * 10 + 1e-9)
        lo = math.floor((r.lon + 180) * 10 + 1e-9)
        assert r.cell_id == f"c{li}_{lo}"
    # cà phê không vượt diện tích ô
    assert (df["land.coffee_ha"] <= df["area_km2"] * 100).all()


@pytest.mark.parametrize("y", YEARS)
def test_provinces_valid_for_year(y, cells_by_year):
    df = cells_by_year[y]
    ids = gazetteer_ids("VN.")
    assert set(df.province_id) <= ids
    present = set(df.province_id)
    # ranh giới ngày 01/01/y: Gia Lai - Kon Tum tách từ 08/1991 nên @1991 còn gộp, @1992 đã tách
    assert ("VN.GIA_LAI_KON_TUM" in present) == (y < 1992)
    assert ("VN.GIA_LAI" in present) == (y >= 1992) and ("VN.KON_TUM" in present) == (y >= 1992)
    assert ("VN.DAK_NONG" in present) == (y >= 2004)
    assert {"VN.DAK_LAK", "VN.LAM_DONG"} <= present
    prov = pd.read_parquet(sdir(y) / "provinces.parquet")
    assert set(prov.province_id) == present
    assert prov.province_id.is_unique
    for c in ["pop.total", "pop.total__conf", "land.coffee_ha", "land.coffee_ha__conf"]:
        assert c in prov.columns
    assert set(prov["pop.total__conf"]) <= CONF and set(prov["land.coffee_ha__conf"]) <= CONF
    # tổng tỉnh = tổng ô
    s = df.groupby("province_id")["pop.total"].sum()
    pp = prov.set_index("province_id")["pop.total"]
    for pid, v in pp.items():
        assert abs(v - s[pid]) < 1e-6 * max(1.0, s[pid])


@pytest.mark.parametrize("y", YEARS)
def test_groups_sum_to_one(y, cells_by_year):
    g = pd.read_parquet(sdir(y) / "groups.parquet")
    assert list(g.columns[:3]) == ["cell_id", "ethnic_id", "pop_share"]
    assert (g.pop_share > 0).all() and (g.pop_share <= 1).all()
    s = g.groupby("cell_id").pop_share.sum()
    assert set(s.index) == set(cells_by_year[y].cell_id)
    assert (s - 1).abs().max() < 1e-6
    assert not g.duplicated(["cell_id", "ethnic_id"]).any()
    assert g.ethnic_id.str.startswith("ETH.").all()
    # pop.kinh_share khớp groups
    k = g[g.ethnic_id == "ETH.KINH"].set_index("cell_id").pop_share
    c = cells_by_year[y].set_index("cell_id")["pop.kinh_share"]
    assert (c - k.reindex(c.index).fillna(0)).abs().max() < 1e-9


@pytest.mark.parametrize("y", YEARS)
def test_world_and_meta_and_hash(y):
    d = sdir(y)
    w = json.loads((d / "world.json").read_text(encoding="utf-8"))
    assert 0.2 < w["price.coffee"] < 6
    m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    for k in ["region", "year", "grid_deg", "created", "variables", "hash"]:
        assert k in m
    assert m["region"] == REGION and m["year"] == y and m["grid_deg"] == 0.1
    for v in CELL_VARS + ["price.coffee"]:
        assert set(m["variables"][v]) >= {"unit", "level", "source", "conf"}
        assert m["variables"][v]["conf"] in CONF
    h = hashlib.sha256()
    for f in sorted(d.iterdir(), key=lambda p: p.name):
        if f.name != "meta.json":
            h.update(f.read_bytes())
    assert h.hexdigest() == m["hash"]


def test_cell_set_same_across_years(cells_by_year):
    base = set(cells_by_year[1990].cell_id)
    for y in YEARS:
        s = set(cells_by_year[y].cell_id)
        assert len(s & base) / len(base | s) > 0.98


def test_static_variables_do_not_change(cells_by_year):
    a, b = cells_by_year[1990].set_index("cell_id"), cells_by_year[2005].set_index("cell_id")
    assert (a["land.coffee_suit"] - b["land.coffee_suit"].reindex(a.index)).abs().max() < 1e-12


def test_coffee_matches_national_share(cells_by_year):
    fao = pd.read_csv(ROOT / "data" / "ref" / "faostat_coffee_area_vn.csv").set_index("year").area_ha
    for y in (1990, 2000, 2005, 2010):  # ảnh chụp @y dùng diện tích năm y-1
        tot = cells_by_year[y]["land.coffee_ha"].sum()
        assert 0.5 * fao[y - 1] < tot <= 0.75 * fao[y - 1] + 1


def test_province_by_year_csv():
    df = pd.read_csv(ROOT / "data" / "ref" / "province_by_year.csv")
    assert list(df.columns[:3]) == ["province_id", "year", "gadm_gid_1"]
    assert sorted(df.year.unique()) == list(range(1990, 2020))
    assert len(df[(df.year == 1990)]) == 5 and len(df[(df.year == 2005)]) == 5
    for y in range(2004, 2020):  # từ 2004 đủ 5 tỉnh (Đắk Nông đã tách), ranh giới không đổi tới 2019
        assert set(df[df.year == y].province_id) == {"VN.GIA_LAI", "VN.KON_TUM", "VN.DAK_LAK", "VN.DAK_NONG", "VN.LAM_DONG"}
    assert set(df[df.year == 1995].province_id) == {"VN.GIA_LAI", "VN.KON_TUM", "VN.DAK_LAK", "VN.LAM_DONG"}
    assert "VN.GIA_LAI_KON_TUM" in set(df[df.year == 1991].province_id)  # 01/01/1991 chưa tách


@pytest.mark.parametrize("var", TRUTH_VARS)
def test_truth_files(var):
    df = pd.read_parquet(TRUTH / f"{var}.parquet")
    assert list(df.columns) == ["level", "unit_id", "year", "value", "source", "conf", "anchor_lo", "anchor_hi"]
    assert set(df.level) <= {"cell", "province", "region"}
    assert set(df.conf) <= CONF
    last = 2019 if var == "price.coffee" else TRAIN_LAST   # giá cà phê là đòn bẩy ngoại sinh: giữ tới 2019
    assert df.value.notna().all() and df.year.between(1986, last).all()
    assert str(df.year.dtype).startswith("int") and str(df.value.dtype) == "float64"


def test_truth_covers_1991_2009():
    for var in ["land.forest_frac", "land.crop_frac", "clim.precip_anom", "pop.total"]:
        df = pd.read_parquet(TRUTH / f"{var}.parquet")
        assert set(range(1991, 2010)) <= set(df[df.level == "region"].year), var
    for var in ["land.coffee_ha", "econ.coffee_prod_t"]:
        fao = pd.read_parquet(TRUTH / f"{var}.parquet")
        assert set(range(1991, 2010)) <= set(fao.year)
    assert set(range(1986, 2020)) <= set(pd.read_parquet(TRUTH / "price.coffee.parquet").year)


def test_truth_extended_sources():
    pop = pd.read_parquet(TRUTH / "pop.total.parquet")
    wp = pop[pop.source.str.startswith("WorldPop")]
    assert set(wp.year) == set(range(2000, 2010)) and set(wp.conf) == {"yellow"}   # nguồn số dân chính từ 2000
    assert set(pop[pop.source.str.startswith("HYDE")].year) == set(range(1990, 2010))
    crop = pd.read_parquet(TRUTH / "land.crop_frac.parquet")
    esa = crop[crop.source.str.startswith("ESA")]
    assert set(esa.year) == set(range(1992, 2010)) and set(esa.conf) == {"yellow"}
    assert esa.value.between(0, 1).all()
    for lv in ("cell", "province", "region"):
        assert lv in set(esa.level)


def test_events_header_only_or_valid():
    p = TRUTH / "events.csv"
    assert p.exists()
    first = p.read_text(encoding="utf-8").splitlines()[0]
    assert first == "date,province_id,kind,severity,source_url"


# ---------- ràng buộc trong ô (hợp đồng §1) ----------
@pytest.mark.parametrize("y", YEARS)
def test_land_constraints(y, cells_by_year):
    df = cells_by_year[y]
    assert (df["land.forest_frac"] + df["land.crop_frac"] <= 1 + 1e-9).all()
    crop_ha = df["land.crop_frac"] * df["area_km2"] * 100
    assert (df["land.coffee_ha"] <= crop_ha + 1e-6).all()


# ---------- không rò rỉ: ảnh chụp @Y chỉ dùng dữ liệu tới hết Y-1 ----------
LABEL_VARS = CELL_VARS + ["price.coffee", "pop.natural_growth_rate"]


@pytest.mark.parametrize("y", YEARS)
def test_source_year_before_snapshot_year(y):
    m = json.loads((sdir(y) / "meta.json").read_text(encoding="utf-8"))
    assert m["as_of"] == f"{y}-01-01"
    for v in LABEL_VARS:
        sy = m["variables"][v].get("source_year")
        assert isinstance(sy, int), f"{v} thiếu source_year"
        assert sy < y, f"{v}@{y} dùng nguồn năm {sy}"


def test_forest_1990_is_backcast_and_yellow(cells_by_year):
    assert set(cells_by_year[1990]["land.forest_frac__conf"]) == {"yellow"}
    assert set(cells_by_year[1991]["land.forest_frac__conf"]) == {"green"}


def test_values_come_from_previous_year():
    """Đối chiếu giá trị với số liệu thật của năm Y-1 (truth là trạng thái cuối năm)."""
    forest = pd.read_parquet(TRUTH / "land.forest_frac.parquet")
    forest = forest[forest.level == "cell"]
    price = pd.read_csv(ROOT / "data" / "ref" / "coffee_price_yearly.csv").set_index("year").robusta_usd_kg
    pop = pd.read_parquet(TRUTH / "pop.total.parquet")
    pop = pop[(pop.level == "cell") & pop.source.str.startswith("HYDE")]
    for y in range(1991, 2006):
        c = pd.read_parquet(sdir(y) / "cells.parquet").set_index("cell_id")
        t = forest[forest.year == y - 1].set_index("unit_id").value.reindex(c.index)
        assert (c["land.forest_frac"] - t).abs().max() < 1e-9, f"rừng @{y} không phải cuối năm {y-1}"
        w = json.loads((sdir(y) / "world.json").read_text(encoding="utf-8"))
        assert abs(w["price.coffee"] - round(price[y - 1], 4)) < 1e-9
        if y >= 2001:  # HYDE có mốc từng năm: @y dùng mốc y-1
            tp = pop[pop.year == y - 1].set_index("unit_id").value.reindex(c.index)
            assert (c["pop.total"] - tp).abs().max() < 1e-6


def test_snapshot_not_changed_by_later_data():
    """Dân số/đất canh tác @1991..@2000 dùng mốc HYDE 1990 trở về trước, không dùng 2000."""
    pop = pd.read_parquet(TRUTH / "pop.total.parquet")
    p2000 = pop[(pop.level == "region") & (pop.year == 2000) & pop.source.str.startswith("HYDE")].value.iloc[0]
    for y in range(1991, 2001):
        c = pd.read_parquet(sdir(y) / "cells.parquet")
        m = json.loads((sdir(y) / "meta.json").read_text(encoding="utf-8"))
        assert m["variables"]["pop.total"]["source_year"] <= 1990
    # @2001 trùng mốc 2000
    c = pd.read_parquet(sdir(2001) / "cells.parquet")
    assert abs(c["pop.total"].sum() - p2000) < 1


def test_truth_provinces_use_end_of_year_boundaries():
    """Truth năm Y là trạng thái 31/12/Y: tỉnh theo ranh giới 01/01/(Y+1)."""
    f = pd.read_parquet(TRUTH / "land.forest_frac.parquet")
    f = f[f.level == "province"]
    assert "VN.GIA_LAI_KON_TUM" in set(f[f.year == 1990].unit_id)
    assert "VN.GIA_LAI_KON_TUM" not in set(f[f.year == 1991].unit_id)
    assert "VN.DAK_NONG" not in set(f[f.year == 2002].unit_id)
    assert "VN.DAK_NONG" in set(f[f.year == 2003].unit_id)


def test_kinh_anchors_only_before_snapshot_year(tmp_path, monkeypatch):
    """Mốc điều tra chỉ áp cho ảnh chụp có năm > năm điều tra."""
    import sys
    sys.path.insert(0, str(ROOT))
    import pandas as pd2
    from pipeline import ethnic

    a = pd2.DataFrame({"gadm_gid_1": ["VNM.15_1", "VNM.15_1"], "year": [1989, 1999], "kinh_share": [0.5, 0.7]})
    monkeypatch.setattr(ethnic, "_anchor_table", lambda: a)
    assert ethnic.anchor_source_year(1989) is None
    assert ethnic.anchor_source_year(1990) == 1989
    assert ethnic.anchor_source_year(1999) == 1989
    assert ethnic.anchor_source_year(2000) == 1999
    assert ethnic._target(a, "VNM.15_1", 1989) is None
    assert ethnic._target(a, "VNM.15_1", 1995) == 0.5
    assert ethnic._target(a, "VNM.15_1", 2003) == 0.7


# ---------- nội suy và mốc (anchor): không rò rỉ qua số nội suy ----------
@pytest.mark.parametrize("var", TRUTH_VARS)
def test_truth_anchor_columns_consistent(var):
    df = pd.read_parquet(TRUTH / f"{var}.parquet")
    assert (df.anchor_lo <= df.year).all() and (df.anchor_hi >= df.year).all()
    interp = df.anchor_lo != df.anchor_hi
    # dòng nội suy luôn là grey và ghi "(nội suy)"; dòng đo được có hai mốc bằng năm
    assert (df[interp].conf == "grey").all() and df[interp].source.str.contains("nội suy").all()
    assert ((df.anchor_lo == df.year) & (df.anchor_hi == df.year))[~interp].all()


def test_hyde_truth_interpolated_rows_point_at_2000():
    for var in ("pop.total", "land.crop_frac"):
        df = pd.read_parquet(TRUTH / f"{var}.parquet")
        h = df[df.source.str.startswith("HYDE")]
        mid = h[h.year.between(1991, 1999)]
        assert len(mid) and (mid.anchor_lo == 1990).all() and (mid.anchor_hi == 2000).all()
        ok = h[~h.year.between(1991, 1999)]
        assert (ok.anchor_lo == ok.year).all() and (ok.anchor_hi == ok.year).all()
    # các nguồn đo hằng năm không bị đánh dấu nội suy
    for var in ("land.forest_frac", "clim.precip_anom", "price.coffee", "land.coffee_ha"):
        df = pd.read_parquet(TRUTH / f"{var}.parquet")
        assert (df.anchor_lo == df.anchor_hi).all()


@pytest.mark.parametrize("y", YEARS)
def test_snapshot_anchors_not_after_previous_year(y):
    """Ảnh chụp @Y không dùng mốc có năm >= Y (kể cả khi nội suy/ngoại suy): anchor_hi <= Y-1; ngoại suy từ quá khứ nhãn grey."""
    m = json.loads((sdir(y) / "meta.json").read_text(encoding="utf-8"))
    for v in ("pop.total", "land.crop_frac"):
        e = m["variables"][v]
        assert e["anchor_lo"] <= e["anchor_hi"] <= y - 1, (v, y, e)
        extrap = e["anchor_lo"] != e["anchor_hi"]
        assert (e["conf"] == "grey") == extrap
    if 1992 <= y <= 2000:
        assert m["variables"]["pop.total"]["anchor_lo"] == 1980 and m["variables"]["pop.total"]["anchor_hi"] == 1990
    nir = m["variables"]["pop.natural_growth_rate"]
    assert nir["source_year"] <= y - 1 and nir["conf"] in ("grey", "yellow")


@pytest.mark.parametrize("y", YEARS)
def test_young_coffee_and_natural_growth(y, cells_by_year):
    c = cells_by_year[y]
    assert (c["land.coffee_young_ha"] >= 0).all()
    crop_ha = c["land.crop_frac"] * c["area_km2"] * 100
    assert (c["land.coffee_ha"] + c["land.coffee_young_ha"] <= crop_ha + 1e-6).all()
    ratio = c["land.coffee_young_ha"].sum() / max(c["land.coffee_ha"].sum(), 1.0)
    assert 0 <= ratio <= 1.0 + 1e-9
    p = pd.read_parquet(sdir(y) / "provinces.parquet")
    assert p["pop.natural_growth_rate"].between(0.005, 0.05).all() and set(p["pop.natural_growth_rate__conf"]) <= CONF
    # mốc tăng tự nhiên chỉ <= Y-1 (giữ giá trị gần nhất, không nội suy tới mốc sau)
    t = pd.read_csv(ROOT / "data" / "ref" / "natural_increase_tay_nguyen.csv")
    use = t[t.anchor_hi <= y - 1].sort_values("anchor_year").iloc[-1]
    assert abs(p["pop.natural_growth_rate"].iloc[0] - use.nir) < 1e-12


def test_young_ratio_uses_only_past_years():
    sys_path = str(ROOT)
    import sys
    sys.path.insert(0, sys_path)
    from pipeline.snapshot import young_ratio
    h = pd.Series({1987: 100.0, 1988: 110.0, 1989: 130.0, 1990: 150.0, 1991: 9e9})
    assert abs(young_ratio(h, 1990) - 0.5) < 1e-12         # H(1990)/H(1987) - 1; năm 1991 không được dùng
    assert young_ratio(pd.Series({1987: 100.0, 1990: 40.0}), 1990) == 0.0


# ---------- niêm phong 2010-2019 (cửa sổ kiểm tra mù) ----------
def test_no_snapshot_after_2010():
    """Chỉ @2010 là ảnh chụp cuối: @2011..@2019 cần dữ liệu >= 2010 nên không được dựng."""
    years = sorted(int(p.name.split("@")[1]) for p in SNAP.glob(f"{REGION}@*") if p.is_dir() and not p.name.endswith(".tmp"))
    assert years and max(years) == SEAL_FIRST and years == YEARS
    for d in (ROOT / "data").glob("snapshots*"):
        for p in d.glob("*@*"):
            assert int(re.search(r"@(\d{4})", p.name).group(1)) <= SEAL_FIRST, p.name


def test_no_endogenous_truth_from_2010():
    """data/truth giữ số thật tới 2009; chỉ price.coffee (đòn bẩy ngoại sinh) được tới 2019."""
    files = sorted(TRUTH.glob("*.parquet"))
    assert {f.stem for f in files} == set(TRUTH_VARS)
    for f in files:
        df = pd.read_parquet(f)
        if f.stem == "price.coffee":
            assert df.year.max() == 2019
            continue
        assert df.year.max() <= TRAIN_LAST, f.name


def test_no_training_row_anchored_at_or_after_2010():
    for f in TRUTH.glob("*.parquet"):
        if f.stem == "price.coffee":
            continue
        df = pd.read_parquet(f)
        assert (df.anchor_hi < SEAL_FIRST).all(), f.name
        assert (df.anchor_lo <= df.anchor_hi).all()


def test_snapshots_anchors_and_sources_before_seal():
    for y in YEARS:
        m = json.loads((sdir(y) / "meta.json").read_text(encoding="utf-8"))
        for v, e in m["variables"].items():
            assert e.get("source_year", 0) <= y - 1, (y, v)
            assert e.get("anchor_hi", 0) <= y - 1, (y, v)
            assert e.get("anchor_hi", 0) < SEAL_FIRST, (y, v)
    assert (ROOT / "data" / "snapshots" / f"{REGION}@2010").is_dir()


def test_ref_tables_not_exposing_sealed_years():
    fao = pd.read_csv(ROOT / "data" / "ref" / "faostat_coffee_area_vn.csv")
    prod = pd.read_csv(ROOT / "data" / "ref" / "faostat_coffee_prod_vn.csv")
    assert fao.year.max() <= TRAIN_LAST and prod.year.max() <= TRAIN_LAST
    price = pd.read_csv(ROOT / "data" / "ref" / "coffee_price_yearly.csv")
    assert price.year.max() <= 2019   # đòn bẩy ngoại sinh: được phép tới 2019


def test_sealed_feature_caches_not_in_state():
    """Đặc trưng theo ô của năm >= 2010 nằm trong data/sealed/.work, không rải ở data/.state/features."""
    for f in (ROOT / "data" / ".state" / "features").glob("*.parquet"):
        yrs = [int(t) for t in re.findall(r"(?<!\d)((?:19|20)\d\d)(?!\d)", f.stem)]
        assert all(t < SEAL_FIRST for t in yrs), f.name


def test_sealed_manifest_checksums_match():
    """Chỉ băm byte và đọc MANIFEST: không đọc giá trị trong file niêm phong."""
    man = json.loads((SEALED_DIR / "MANIFEST.json").read_text(encoding="utf-8"))
    assert man["seal_years"] == [2010, 2019] and "peek.py" in man["rule"]
    assert set(man["files"]) == {f"truth/{v}.parquet" for v in SEALED_VARS}
    assert (SEALED_DIR / "README.md").exists() and "calibration/peek.py" in (SEALED_DIR / "README.md").read_text(encoding="utf-8")
    on_disk = {p.relative_to(SEALED_DIR).as_posix() for p in (SEALED_DIR / "truth").glob("*") if p.is_file()}
    assert on_disk == set(man["files"])
    for name, info in man["files"].items():
        h = hashlib.sha256((SEALED_DIR / name).read_bytes()).hexdigest()
        assert h == info["sha256"], name
        assert (SEALED_DIR / name).stat().st_size == info["bytes"]
        assert info["columns"] == ["level", "unit_id", "year", "value", "source", "conf", "anchor_lo", "anchor_hi"]
        assert SEAL_FIRST <= info["year_min"] and info["year_max"] <= 2019
        assert sum(info["nulls"].values()) == 0 and info["rows"] > 0
        assert info["validation"]["n_fail"] == 0 and info["validation"]["n_pass"] == info["validation"]["n_checks"]


def test_natural_increase_anchor_columns():
    t = pd.read_csv(ROOT / "data" / "ref" / "natural_increase_tay_nguyen.csv")
    assert {"anchor_lo", "anchor_hi"} <= set(t.columns)
    assert (t.anchor_lo <= t.anchor_hi).all() and (t.anchor_hi <= t.anchor_year).all()
    r89 = t[t.anchor_year == 1989].iloc[0]
    assert r89.conf == "grey" and "verify" in str(r89.verify)
    assert "~1.5 nhu 1999" not in str(r89.source)     # không mượn tỷ lệ TFR vùng/cả nước của 1999 (rò rỉ vào @1990-@1999)
    assert 0.025 < r89.nir < 0.05


def test_natural_increase_filters_on_anchor_hi(tmp_path, monkeypatch):
    """Dòng có anchor_year <= Y-1 nhưng anchor_hi >= Y (dựa vào số sau Y-1) không được dùng."""
    import sys
    sys.path.insert(0, str(ROOT))
    from pipeline import common, snapshot

    t = pd.DataFrame({"anchor_year": [1989, 1999], "nir": [0.03, 0.02], "source": ["a", "b"],
                      "anchor_lo": [1989, 1999], "anchor_hi": [1995, 1999]})
    t.to_csv(tmp_path / "natural_increase_tay_nguyen.csv", index=False)
    monkeypatch.setattr(common, "REF", tmp_path)
    with pytest.raises(SystemExit):
        snapshot.natural_increase_for(1990)        # mốc 1989 dựa vào số tới 1995
    assert snapshot.natural_increase_for(2000)[1] == 1999


def test_feature_cache_for_sealed_years_goes_to_sealed_work():
    import sys
    sys.path.insert(0, str(ROOT))
    from pipeline import features
    assert features._cache("tmf_2012").parent == features.FEAT_SEALED
    assert features._cache("chirps_2010_2019").parent == features.FEAT_SEALED
    assert features._cache("esa_crop_2010").parent == features.FEAT_SEALED
    assert features._cache("tmf_2009").parent == features.FEAT
    assert features._cache("chirps_1981_2009").parent == features.FEAT
