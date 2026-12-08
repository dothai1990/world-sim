import pandas as pd
import pytest

from scoring_helpers import CELLS, REGION, make_truth
from scoring import ScoreError
from scoring import data as D


def test_province_rebuilt_from_cells_after_split():
    """Truth có tỉnh tách sau năm bắt đầu (P_NEW tách từ P_B): vẫn gộp theo ranh giới ảnh chụp bắt đầu."""
    t = make_truth("pop.total", lambda i, y: 10.0 * (i + 1) + (y - 2000), [2001, 2002])
    # thêm dòng tỉnh "đúng thời điểm" theo ranh giới mới: bộ chấm phải bỏ qua chúng
    split = pd.DataFrame([{"level": "province", "unit_id": "P_NEW", "year": 2002, "value": 1.0, "source": "x", "conf": "green"}])
    t = pd.concat([t, split])
    out = D.aggregate_cells(t[t.level == "cell"][["unit_id", "year", "value", "conf"]], CELLS, "sum", REGION)
    p = out["province"].set_index(["unit_id", "year"])["value"]
    assert set(out["province"].unit_id) == {"P_A", "P_B"}
    assert p[("P_A", 2001)] == pytest.approx(11 + 21)          # c1 + c2
    assert p[("P_B", 2002)] == pytest.approx(32 + 42)          # c3 + c4
    assert out["region"].set_index("year")["value"][2001] == pytest.approx(11 + 21 + 31 + 41)


def test_mean_is_area_weighted():
    vals = [0.5, 0.5, 0.2, 0.4]
    t = make_truth("land.forest_frac", lambda i, y: vals[i], [2001], agg="mean")
    out = D.aggregate_cells(t[t.level == "cell"][["unit_id", "year", "value", "conf"]], CELLS, "mean", REGION)
    p = out["province"].set_index("unit_id")["value"]
    assert p["P_A"] == pytest.approx(0.5)
    assert p["P_B"] == pytest.approx((0.2 * 100 + 0.4 * 300) / 400)
    assert out["region"]["value"].iloc[0] == pytest.approx((0.5 * 200 + 0.2 * 100 + 0.4 * 300) / 600)


def test_year_with_missing_cell_is_dropped():
    t = make_truth("pop.total", lambda i, y: 1.0, [2001, 2002])
    t = t[~((t.unit_id == "c3") & (t.year == 2002))]
    out = D.aggregate_cells(t[t.level == "cell"][["unit_id", "year", "value", "conf"]], CELLS, "sum", REGION)
    assert sorted(out["region"].year) == [2001]


def test_province_conf_is_worst_of_cells():
    t = make_truth("pop.total", lambda i, y: 1.0, [2001])
    t.loc[(t.unit_id == "c2"), "conf"] = "grey"
    out = D.aggregate_cells(t[t.level == "cell"][["unit_id", "year", "value", "conf"]], CELLS, "sum", REGION)
    conf = out["province"].set_index("unit_id")["conf"]
    assert conf["P_A"] == "grey" and conf["P_B"] == "yellow"
    assert out["region"]["conf"].iloc[0] == "grey"


def test_snapshot_values_and_source_group():
    v = D.snapshot_values(CELLS, "pop.total", "sum", REGION)
    assert v["province"]["P_A"] == 300 and v["region"][REGION] == 1000
    assert D.source_group("HYDE 3.2.1 popc (nội suy)") == "HYDE 3.2.1 popc"
    assert D.source_short("WorldPop 1 km") == "WorldPop"


def test_linear_trend_needs_three_years():
    assert D.linear_trend([1990, 1991], [1, 2]) is None
    a, b = D.linear_trend([1997, 1998, 1999], [10, 20, 30])
    assert a == pytest.approx(10) and a * 2000 + b == pytest.approx(40)


def test_flat_yaml_fallback_parser():
    d = D._parse_flat_yaml("id: a.b\nlabel: Số dân  # ghi chú\nrange: [0, 1]\nexogenous: true\ndefault: null\n  nested: x\n")
    assert d == {"id": "a.b", "label": "Số dân", "range": [0, 1], "exogenous": True, "default": None}


def test_var_specs_flags(world):
    s = D.load_var_specs(world.vars)
    assert s["clim.precip_anom"]["exogenous"] and not s["pop.total"]["exogenous"]
    assert D.is_fraction(s["land.forest_frac"]) and not D.is_fraction(s["pop.total"])


def test_synthetic_snapshot_refused(tmp_path):
    from scoring_helpers import write_snapshot
    sid = write_snapshot(tmp_path, synthetic=True, sid="X@1990")
    with pytest.raises(ScoreError, match="giả lập"):
        D.load_start_snapshot(tmp_path, sid)
