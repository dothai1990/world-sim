import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import compile as C  # noqa: E402

EXAMPLE = ROOT.parent / "inputs" / "vi-du-1990-tay-nguyen.yaml"


@pytest.fixture(scope="module")
def refs():
    return C.load_refs()


def run(doc, refs):
    catalog, gaz = refs
    return C.compile_input(doc, catalog, gaz)


def base(items, year=1990, mode="verify"):
    return {"schema": "wsim-input/0.1", "mode": mode,
            "start": {"region": "Việt Nam", "year": year}, "interventions": items}


def errors_of(doc, refs):
    with pytest.raises(C.CompileErrors) as e:
        run(doc, refs)
    return e.value.errors


def test_example_compiles(refs):
    compiled, views, warns, name = run(C.load_yaml(EXAMPLE), refs)
    assert name == "Việt Nam"
    assert compiled["start"]["snapshot"] == "VN@1990"
    assert compiled["boundary"] == "closed"
    assert len(compiled["interventions"]) == 7
    assert all("note" not in r for r in compiled["interventions"])
    # giá gạo, dầu, phân bón, tăng trưởng thế giới chưa nhập → có nhắc
    assert len(warns) == 4


def test_group_expanded_at_start_year(refs):
    item = {"t": "1991-01", "edge": {"from": "SEV", "to": "Viet Nam"},
            "var": "flow.aid", "op": "scale", "value": 0.2}
    c1990 = run(base([item]), refs)[0]["interventions"][0]
    froms = {a for a, _ in c1990["edges"]}
    assert "SU" in froms and "DD" in froms        # Đông Đức còn vào 1/1990
    c1991 = run(base([item], year=1991), refs)[0]["interventions"][0]
    assert "DD" not in {a for a, _ in c1991["edges"]}
    assert c1990["step"] == 12


def test_name_without_diacritics_and_region_provinces(refs):
    item = {"t": 1990, "target": "tay nguyen", "var": "policy.migration_freedom",
            "op": "set", "value": 0.5}
    r = run(base([item]), refs)[0]["interventions"][0]
    assert r["target"] == "REG.TAY_NGUYEN"
    assert r["provinces"] == ["VN.DAK_LAK", "VN.GIA_LAI_KON_TUM", "VN.LAM_DONG"]
    r05 = run(base([dict(item, t=2005)], year=2005), refs)[0]["interventions"][0]
    assert r05["provinces"] == ["VN.DAK_LAK", "VN.DAK_NONG", "VN.GIA_LAI", "VN.KON_TUM", "VN.LAM_DONG"]


def test_note_does_not_change_hash(refs):
    item = {"t": 1991, "target": "Việt Nam", "var": "policy.land_rights", "op": "set", "value": 0.7}
    h1 = run(base([item]), refs)[0]["hash"]
    noted = dict(item, note="bất kỳ")
    assert run(base([noted]), refs)[0]["hash"] == h1
    changed = dict(item, value=0.6)
    assert run(base([changed]), refs)[0]["hash"] != h1


def test_order_does_not_change_hash(refs):
    a = {"t": 1991, "target": "Việt Nam", "var": "policy.land_rights", "op": "set", "value": 0.7}
    b = {"t": 1992, "target": "Thế giới", "var": "price.oil", "op": "set", "value": 20}
    assert run(base([a, b]), refs)[0]["hash"] == run(base([b, a]), refs)[0]["hash"]


def test_same_step_keeps_file_order(refs):
    sc = {"t": 1991, "target": "Thế giới", "var": "price.oil", "op": "scale", "value": 2}
    ad = {"t": 1991, "target": "Thế giới", "var": "price.oil", "op": "add", "value": 0.5}
    c1 = run(base([sc, ad]), refs)[0]
    c2 = run(base([ad, sc]), refs)[0]
    assert [r["op"] for r in c1["interventions"]] == ["scale", "add"]
    assert [r["op"] for r in c2["interventions"]] == ["add", "scale"]
    assert c1["hash"] != c2["hash"]                       # thứ tự trong cùng bước ảnh hưởng mã
    assert run(base([dict(sc, note="x"), ad]), refs)[0]["hash"] == c1["hash"]   # note thì không


@pytest.mark.parametrize("item,needle", [
    ({"t": 1991, "target": "Việt Nam", "var": "fdi", "op": "set", "value": 1}, "chưa có biến"),
    ({"t": 1991, "target": "Việt Nam", "var": "policy.land_rights", "op": "set", "value": 3}, "chỉ nhận từ 0 đến 1"),
    ({"t": 1989, "target": "Việt Nam", "var": "policy.land_rights", "op": "set", "value": 0.5}, "trước năm bắt đầu"),
    ({"t": 1991, "target": "Tây Nguyên", "var": "policy.private_sector", "op": "set", "value": 0.5}, "là vùng"),
    ({"t": 1991, "target": "Việt Nam", "var": "flow.fdi", "op": "scale", "value": 0.5}, "dùng edge"),
    ({"t": 1991, "edge": {"from": "Nga", "to": "Việt Nam"}, "var": "flow.aid", "op": "set", "value": 1}, "không có vào năm bắt đầu"),
    ({"t": "91", "target": "Việt Nam", "var": "policy.land_rights", "op": "set", "value": 0.5}, "dạng 1991"),
    ({"t": 1991, "target": "Việt Nam", "var": "policy.land_rights", "op": "scale", "value": 0.5}, "op chỉ nhận"),
    ({"t": 1991, "target": "Việt Nam", "var": "policy.land_rights", "op": "set", "value": 0.5, "foo": 1}, "bỏ dòng foo"),
    ({"t": 1991, "target": "Nowhere", "var": "policy.land_rights", "op": "set", "value": 0.5}, "không thấy"),
])
def test_errors(refs, item, needle):
    errs = errors_of(base([item]), refs)
    assert any(needle in e for e in errs), errs


def test_conflicting_sets(refs):
    a = {"t": 1991, "target": "Việt Nam", "var": "policy.land_rights", "op": "set", "value": 0.5}
    errs = errors_of(base([a, copy.deepcopy(a)]), refs)
    assert any("Giữ một mục" in e for e in errs)


def test_all_errors_reported_together(refs):
    bad1 = {"t": 1991, "target": "Việt Nam", "var": "fdi", "op": "set", "value": 1}
    bad2 = {"t": 1991, "target": "Việt Nam", "var": "policy.land_rights", "op": "set", "value": 9}
    assert len(errors_of(base([bad1, bad2]), refs)) == 2


def test_series_and_shock_duration(refs):
    s = {"t": 1990, "target": "Thế giới", "var": "price.coffee", "op": "series",
         "value": {1992: 2.0, 1990: 1.0}}
    shock = {"t": "1999-11", "target": "Lâm Đồng", "var": "shock.flood", "op": "set", "value": 4}
    out = run(base([s, shock]), refs)[0]["interventions"]
    ser = next(r for r in out if r["var"] == "price.coffee")
    assert ser["series"] == [[0, 1.0], [24, 2.0]] and ser["interp"] == "step"
    fl = next(r for r in out if r["var"] == "shock.flood")
    assert fl["duration"] == 1 and fl["step"] == 9 * 12 + 10


def test_explore_mode_no_boundary_warnings(refs):
    compiled, _, warns, _ = run(base([], mode="explore"), refs)
    assert compiled["boundary"] == "historical" and warns == []


def test_cli_roundtrip(tmp_path):
    src = tmp_path / "x.yaml"
    src.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    assert C.main([str(src)]) == 0
    assert (tmp_path / "x.compiled.json").exists()
