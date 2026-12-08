"""Kiểm tra dữ liệu quả địa cầu trong ui/static/globe (hợp đồng docs/GLOBE.md, cách dựng docs/GLOBE-DATA.md).

Chạy: python -m pytest pipeline/tests/test_globe.py -q   (chỉ cần numpy; không đọc dữ liệu thô)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pipeline import globe as G  # noqa: E402

OUT = ROOT / "ui" / "static" / "globe"
pytestmark = pytest.mark.skipif(not (OUT / "meta.json").exists(), reason="chưa chạy python -m pipeline.globe")


@pytest.fixture(scope="module")
def names():
    return json.loads((OUT / "names.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def meta():
    return json.loads((OUT / "meta.json").read_text(encoding="utf-8"))


def test_cell_index_geometry():
    assert G.cell_index(89.9, -179.9) == 0
    assert G.cell_index(-89.9, 179.9) == G.W * G.H - 1
    i = G.cell_index(21.03, 105.85)
    assert i == 137 * 720 + 571
    lat, lon = G.cell_center(i)
    assert abs(lat - 21.25) < 1e-9 and abs(lon - 105.75) < 1e-9
    assert G.cell_index(*G.cell_center(12345)) == 12345


def test_file_sizes(meta):
    assert (OUT / "country.u16").stat().st_size == 720 * 360 * 2
    assert (OUT / "admin1.u16").stat().st_size == 720 * 360 * 2
    assert (OUT / "ethnic.u16").stat().st_size == 720 * 360 * 3 * 2
    total = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    assert total <= 40 * 1024 ** 2
    for var, sp in meta["layers"].items():
        for y in sp["years"]:
            assert (OUT / "layers" / f"{var}_{y}.u8").stat().st_size == 720 * 360, (var, y)


def test_layer_years_and_sealing(meta):
    assert meta["layers"]["pop_density"]["years"] == [1970, 1980, 1990] + list(range(2000, 2010))
    assert meta["layers"]["cropland_frac"]["years"] == meta["layers"]["pop_density"]["years"]
    assert meta["layers"]["precip_mm"]["years"] == list(range(1990, 2010))
    assert all(max(sp["years"]) <= 2009 for sp in meta["layers"].values())
    assert not [p.name for p in (OUT / "layers").iterdir() if any(f"_{y}." in p.name for y in range(2010, 2030))]
    with pytest.raises(SystemExit):
        G._guard_year(2010)


def test_hanoi_cell(names):
    co, a1 = G.load_u16("country.u16"), G.load_u16("admin1.u16")
    i = G.cell_index(21.03, 105.85)
    assert names["countries"][co[i] - 1]["iso3"] == "VNM"
    assert names["countries"][co[i] - 1]["name"] == "Việt Nam"
    assert names["admin1"][a1[i] - 1]["name"] == "Hà Nội"


def test_indices_in_range(names):
    co, a1, eth = G.load_u16("country.u16"), G.load_u16("admin1.u16"), G.load_ethnic()
    assert co.max() <= len(names["countries"]) and a1.max() <= len(names["admin1"]) and eth.max() <= len(names["ethnic"])
    assert (co > 0).sum() > 80000
    sea = G.cell_index(0.0, -150.0)         # giữa Thái Bình Dương
    assert co[sea] == 0 and a1[sea] == 0 and not eth[sea].any()
    assert (a1[co == 0] == 0).all()        # tỉnh chỉ có trong ô có nước
    # tỉnh thuộc đúng nước của ô
    adm_country = np.array([0] + [e["country"] + 1 for e in names["admin1"]])
    m = a1 > 0
    assert (adm_country[a1[m]] == co[m]).all()


def test_dak_lak_ethnic(names):
    co, a1, eth = G.load_u16("country.u16"), G.load_u16("admin1.u16"), G.load_ethnic()
    i = G.cell_index(12.67, 108.04)          # Buôn Ma Thuột
    assert names["admin1"][a1[i] - 1]["name"] == "Đắk Lắk"
    groups = [names["ethnic"][k - 1] for k in eth[i] if k]
    assert groups and any(g.get("greg") == "Ede" and g["name"] == "Ê Đê" for g in groups)
    # nhóm xếp theo diện tích giảm dần và không lặp
    ks = [int(k) for k in eth[i] if k]
    assert len(ks) == len(set(ks))
    # ô không có nhóm nào thì không có khoảng trống giữa các hạng
    gap = (eth[:, 0] == 0) & (eth[:, 1] > 0)
    assert not gap.any()


def test_layer_roundtrip(meta):
    spec = G.LAYERS["pop_density"]
    vals = np.array([0.01, 1.0, 10.0, 1234.5, 31622.0])
    b = G.encode_layer(vals, np.ones(5, bool), spec)
    assert b[0] == 1 and b[-1] == 255
    back = G.decode_layer(b, spec)
    assert np.all(np.abs(np.log10(back) - np.log10(vals)) <= (spec["max"] - spec["min"]) / 254 / 2 + 1e-9)
    assert np.isnan(G.decode_layer(np.array([0], dtype=np.uint8), spec)[0])
    lin = G.LAYERS["cropland_frac"]
    x = np.array([0.0, 0.25, 1.0])
    back = G.decode_layer(G.encode_layer(x, np.ones(3, bool), lin), lin)
    assert np.all(np.abs(back - x) <= 1 / 254 / 2 + 1e-9)
    # meta khớp hằng số trong mã
    for var, sp in G.LAYERS.items():
        for k in ("min", "max", "scale", "years"):
            assert meta["layers"][var][k] == sp[k]


def test_layer_content_sane():
    sp = G.LAYERS["pop_density"]
    pop = G.decode_layer(np.fromfile(OUT / "layers" / "pop_density_2000.u8", dtype=np.uint8), sp)
    i_hanoi, i_sahara = G.cell_index(21.03, 105.85), G.cell_index(23.0, 12.0)
    assert pop[i_hanoi] > 300                    # đồng bằng sông Hồng
    assert pop[i_sahara] < 1.0
    assert np.isnan(pop[G.cell_index(0.0, -150.0)])
    crop = G.decode_layer(np.fromfile(OUT / "layers" / "cropland_frac_2000.u8", dtype=np.uint8), G.LAYERS["cropland_frac"])
    assert np.nanmax(crop) <= 1.0 and crop[i_hanoi] > crop[i_sahara]
    rain = G.decode_layer(np.fromfile(OUT / "layers" / "precip_mm_2000.u8", dtype=np.uint8), G.LAYERS["precip_mm"])
    assert rain[G.cell_index(12.67, 108.04)] > 1000   # Tây Nguyên
    assert rain[i_sahara] < 100
    assert np.isnan(rain[G.cell_index(60.0, 100.0)])  # ngoài 50°N–50°S
    # mặt nạ mưa chỉ nằm trong 50°N–50°S (hàng 80..279)
    b = np.fromfile(OUT / "layers" / "precip_mm_2000.u8", dtype=np.uint8).reshape(G.H, G.W)
    assert not b[:80].any() and not b[280:].any()


def test_names_shape(names):
    c = names["countries"][0]
    assert {"iso3", "name", "name_en", "centroid", "bbox"} <= set(c)
    assert {"name", "name_en", "country", "centroid", "bbox"} <= set(names["admin1"][0])
    assert {"name", "name_en"} <= set(names["ethnic"][0])
    vn = next(c for c in names["countries"] if c["iso3"] == "VNM")
    w, s, e, n = vn["bbox"]
    assert 100 < w < 104 and 8 < s < 9 and 109 < e < 110 and 23 < n < 24


def test_borders():
    for name, lo in (("borders0", 1000), ("borders1", 3000)):
        d = json.loads((OUT / f"{name}.json").read_text(encoding="utf-8"))
        assert len(d["lines"]) > lo * 0.2
        ln = d["lines"][0]
        assert len(ln) >= 4 and len(ln) % 2 == 0
        assert all(-180.01 <= ln[k] <= 180.01 and -90.01 <= ln[k + 1] <= 90.01 for k in range(0, len(ln), 2))
    assert (OUT / "borders1.json").stat().st_size < 4 * 1024 ** 2


def _boxes(names):
    for key in ("countries", "admin1", "ethnic"):
        for e in names[key]:
            if e["bbox"]:
                yield key, e


def test_antimeridian_bboxes(names):
    """Hình bị cắt ở ±180° có bbox băng qua kinh tuyến 180° (w > e), không còn [-180, ..., 180]."""
    by = {e["name"]: e for k, e in _boxes(names) if k == "admin1"}
    chuk = by["Khu tự trị Chukotka"]["bbox"]
    assert chuk[0] > chuk[2] and chuk[0] > 150 and chuk[2] < -160
    assert 165 < by["Khu tự trị Chukotka"]["centroid"][0] <= 180
    fiji = by["Khu vực Đông"]["bbox"]
    assert fiji[0] > 170 and fiji[2] < -170
    chukchi = next(e for e in names["ethnic"] if e["greg"] == "Chukchi")
    assert chukchi["bbox"][0] > chukchi["bbox"][2]
    for k, e in _boxes(names):      # chỉ còn các bbox rộng thật sự (Nam Cực)
        w, s, east, n = e["bbox"]
        if east - w > 180:
            assert n < -60, (k, e["name"], e["bbox"])


def test_geom_info_wraps_antimeridian():
    sh = pytest.importorskip("shapely.geometry")
    east = sh.box(170, 60, 180, 70)
    west = sh.box(-180, 60, -170, 70)
    info = G._geom_info(sh.MultiPolygon([east, west]))
    assert info["bbox"] == [170.0, 60.0, -170.0, 70.0]
    plain = G._geom_info(sh.MultiPolygon([sh.box(10, 0, 20, 5), sh.box(30, 0, 40, 5)]))
    assert plain["bbox"] == [10.0, 0.0, 40.0, 5.0]
    wide = G._geom_info(sh.box(-180, -90, 180, -70))        # thật sự quanh cực: giữ nguyên
    assert wide["bbox"] == [-180.0, -90.0, 180.0, -70.0]


def test_vietnamese_ethnic_names(names):
    by = {e["greg"]: e["name"] for e in names["ethnic"]}
    for greg, vi in (("Vietnamese", "Kinh"), ("Ede", "Ê Đê"), ("Muong", "Mường"), ("Yao", "Dao"), ("Miao", "H'Mông"),
                     ("Tay", "Tày"), ("Cham", "Chăm"), ("Khmers", "Khmer"), ("Sedang", "Xơ Đăng")):
        assert by[greg] == vi, greg
    assert by["Burmese"] == "Burmese"          # ngoài Việt Nam, Lào, Campuchia: giữ tên nguồn


def test_layer_source_is_short(meta):
    assert meta["layers"]["pop_density"]["source"] == "HYDE 3.2.1"
    assert meta["layers"]["precip_mm"]["source"] == "CHIRPS"
    assert all(v["method"] for v in meta["layers"].values())
