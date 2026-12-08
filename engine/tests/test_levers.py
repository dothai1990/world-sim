import numpy as np
import pytest

from engine.levers import LeverPlan, base_values, series_value
from engine_helpers import PROVS, rec


def plan(model, layout, snapshot, items):
    return LeverPlan(items, model, layout, base_values(model, layout, snapshot))


def world(**kw):
    r = {"step": kw.pop("step", 0), "var": "price.coffee", "target": "WORLD"}
    r.update(kw)
    return r


def test_base_values_from_snapshot_and_default(model, layout, snapshot):
    p = plan(model, layout, snapshot, [])
    v = p.values_at(0)
    assert v["price.coffee"][0] == 1.5                      # từ world.json
    assert np.allclose(v["policy.land_rights"], 0.2)         # default của biến


def test_set_scale_add(model, layout, snapshot):
    p = plan(model, layout, snapshot, [world(op="scale", value=2.0, step=3), world(op="add", value=0.5, step=6),
                                       world(op="set", value=4.0, step=9)])
    assert p.values_at(2)["price.coffee"][0] == 1.5
    assert p.values_at(3)["price.coffee"][0] == 3.0
    assert p.values_at(6)["price.coffee"][0] == 3.5
    assert p.values_at(9)["price.coffee"][0] == 4.0          # set gán đè
    assert p.values_at(50)["price.coffee"][0] == 4.0          # vĩnh viễn


def test_duration_reverts(model, layout, snapshot):
    p = plan(model, layout, snapshot, [world(op="set", value=5.0, step=10, duration=6)])
    assert p.values_at(9)["price.coffee"][0] == 1.5
    assert p.values_at(10)["price.coffee"][0] == 5.0
    assert p.values_at(15)["price.coffee"][0] == 5.0
    assert p.values_at(16)["price.coffee"][0] == 1.5          # hết 6 tháng thì quay về


def test_series_step_and_linear(model, layout, snapshot):
    s = [[0, 1.0], [12, 3.0], [24, 2.0]]
    assert series_value(s, "step", 11) == 1.0
    assert series_value(s, "step", 12) == 3.0
    assert series_value(s, "linear", 6) == pytest.approx(2.0)
    assert series_value(s, "linear", 18) == pytest.approx(2.5)
    assert series_value(s, "linear", 100) == 2.0              # sau mốc cuối giữ nguyên
    assert series_value([[5, 1.0]], "step", 4) is None
    p = plan(model, layout, snapshot, [world(op="series", series=s, interp="linear", step=0)])
    assert p.values_at(6)["price.coffee"][0] == pytest.approx(2.0)
    p = plan(model, layout, snapshot, [world(op="series", series=[[6, 9.0]], interp="step", step=6)])
    assert p.values_at(0)["price.coffee"][0] == 1.5           # trước mốc đầu chưa có hiệu lực
    assert p.values_at(6)["price.coffee"][0] == 9.0


def test_targets_region_province_country(model, layout, snapshot):
    items = [rec("policy.land_rights", "set", value=0.9, target="VN.DAK_LAK"),
             rec("policy.forest_protection", "set", value=0.8, target="VN"),
             rec("policy.migration_freedom", "set", value=0.1)]
    v = plan(model, layout, snapshot, items).values_at(0)
    i = layout.province_ids.index("VN.DAK_LAK")
    assert v["policy.land_rights"][i] == 0.9
    assert np.allclose(np.delete(v["policy.land_rights"], i), 0.2)
    assert np.allclose(v["policy.forest_protection"], 0.8)    # mã nước = mọi tỉnh của nước
    assert np.allclose(v["policy.migration_freedom"], 0.1)    # vùng = các tỉnh thành viên


def test_range_clip(model, layout, snapshot):
    v = plan(model, layout, snapshot, [rec("policy.land_rights", "add", value=5.0)]).values_at(0)
    assert np.allclose(v["policy.land_rights"], 1.0)
    v = plan(model, layout, snapshot, [rec("policy.land_rights", "scale", value=0.0)]).values_at(0)
    assert np.allclose(v["policy.land_rights"], 0.0)


def test_order_by_step_then_file(model, layout, snapshot):
    # scale ở bước 5 rồi set ở bước 10: từ bước 10 set thắng
    p = plan(model, layout, snapshot, [world(op="set", value=2.0, step=10), world(op="scale", value=3.0, step=5)])
    assert p.values_at(7)["price.coffee"][0] == pytest.approx(4.5)
    assert p.values_at(10)["price.coffee"][0] == 2.0
