import pandas as pd
import pytest

from scoring_helpers import empty_events
from scoring.events import NO_TRUTH_MSG, map_province, score_events

PROVS = ["P_A", "P_B"]


def ev(rows):
    """rows: (run, year_index, province)"""
    df = pd.DataFrame(rows, columns=["run", "year_index", "unit_id"])
    df["step"] = df.year_index * 12
    df["level"] = "province"
    df["kind"] = "unrest"
    df["severity"] = 0.1
    df["escalated"] = False
    df["hazard"] = 0.01
    return df


def truth(rows):
    return pd.DataFrame(rows, columns=["date", "province_id", "kind"]).assign(severity="", source_url="")


def test_brier_with_climatology_baseline():
    # R = 4. (P_A,2000): 2 lần chạy có sự kiện -> p = 0,5; (P_B,2001): 1 lần -> 0,25; run 0 có hai sự kiện cùng tỉnh-năm chỉ tính một
    run = ev([(0, 0, "P_A"), (0, 0, "P_A"), (1, 0, "P_A"), (0, 1, "P_B")])
    t = truth([("2000-03-01", "P_A", "unrest"), ("2001-07-01", "P_B", "unrest"), ("1998-05-01", "P_A", "unrest"),
               ("2000-09-01", "P_A", "strike")])           # kind khác bị bỏ qua
    r = score_events(run, t, 4, PROVS, 2000, [2000, 2001], coverage=(1998, 2001))
    assert r["status"] == "ok" and r["n"] == 4
    # (0,5-1)^2 + 0 + 0 + (0,25-1)^2 = 0,25 + 0,5625 -> /4
    assert r["brier"] == pytest.approx(0.203125)
    # khoảng 1998-1999 có 1 tỉnh-năm có sự kiện trong 2 tỉnh x 2 năm -> 0,25
    assert r["climatology_years"] == [1998, 1999]
    assert r["climatology_rate"] == pytest.approx(0.25)
    assert r["brier_climatology"] == pytest.approx(0.3125)
    assert r["skill_climatology"] == pytest.approx(1 - 0.203125 / 0.3125)
    assert r["mean_forecast"] == pytest.approx((0.5 + 0.25) / 4)
    assert r["observed_rate"] == pytest.approx(0.5)


def test_climatology_window_is_coverage_from_to_start_minus_one():
    t = truth([("1997-01-01", "P_A", "unrest"), ("1999-06-01", "P_B", "unrest"), ("1990-01-01", "P_A", "unrest"),
               ("2000-01-01", "P_A", "unrest")])
    r = score_events(empty_events(), t, 4, PROVS, 2000, [2000], coverage=(1997, 2001))
    # cửa sổ 1997-1999: 3 năm x 2 tỉnh = 6 tỉnh-năm, 2 có sự kiện; sự kiện 1990 nằm ngoài khoảng đã mã hóa nên bị bỏ
    assert r["climatology_years"] == [1997, 1999]
    assert r["climatology_rate"] == pytest.approx(2 / 6)


def test_zero_events_inside_coverage_are_scored_as_zeros():
    run = ev([(0, 0, "P_A"), (1, 0, "P_A")])            # p(P_A, 2000) = 0,5 và không có sự kiện thật nào
    r = score_events(run, truth([]), 4, PROVS, 2000, [2000, 2001], coverage=(1998, 2002))
    assert r["status"] == "ok" and r["observed_rate"] == 0.0
    assert r["brier"] == pytest.approx(0.25 / 4)
    assert r["climatology_rate"] == 0.0 and r["brier_climatology"] == pytest.approx(0.0)
    assert r["skill_climatology"] is None               # mức cơ sở bằng 0: không tính


def test_only_years_inside_coverage_are_scored():
    r = score_events(empty_events(), truth([]), 4, PROVS, 2000, [2000, 2001, 2002, 2003], coverage=(1998, 2001))
    assert r["years"] == [2000, 2001] and r["n"] == 4
    r = score_events(empty_events(), truth([]), 4, PROVS, 2000, [2000, 2001], coverage=(2005, 2008))
    assert r["status"] == "no_truth_in_range"


def test_no_climatology_when_coverage_starts_at_or_after_start():
    run = ev([(0, 0, "P_A")])
    t = truth([("2000-03-01", "P_A", "unrest")])
    r = score_events(run, t, 2, PROVS, 2000, [2000], coverage=(2000, 2005))
    assert r["status"] == "ok" and r["brier_climatology"] is None and r["skill_climatology"] is None
    assert "không có mức cơ sở" in r["climatology_note"]
    assert r["brier"] == pytest.approx(((0.5 - 1) ** 2 + 0) / 2)


@pytest.mark.parametrize("coverage", [None, (None, None)])
def test_no_coverage_means_no_scoring(coverage):
    t = truth([("2000-03-01", "P_A", "unrest")])
    r = score_events(empty_events(), t, 4, PROVS, 2000, [2000, 2001], coverage=coverage)
    assert r["status"] == "no_truth" and r["message"] == NO_TRUTH_MSG == "Chưa có dữ liệu sự kiện thật để chấm"


def test_pre_start_event_in_parent_province_counts_for_each_child():
    # tỉnh cũ P_OLD (1990) gồm gid G1 và G2; đến năm bắt đầu 2000 thuộc hai tỉnh P_A và P_B
    ref = ({("P_OLD", 1995): {"G1", "G2"}}, {("G1", 2000): "P_A", ("G2", 2000): "P_B"})
    t = truth([("1995-02-01", "P_OLD", "unrest")])
    r = score_events(empty_events(), t, 4, PROVS, 2000, [2000], ref, coverage=(1995, 2001))
    assert r["multi_mapped"] == 1
    assert r["climatology_rate"] == pytest.approx(2 / (2 * 5))   # 1995-1999: 5 năm x 2 tỉnh, cả hai tỉnh con có sự kiện 1995
    # sau năm bắt đầu thì không đoán: bỏ và đếm là không gán được
    t2 = truth([("2001-02-01", "P_OLD", "unrest")])
    ref2 = ({("P_OLD", 2001): {"G1", "G2"}}, ref[1])
    r2 = score_events(empty_events(), t2, 4, PROVS, 2000, [2000, 2001], ref2, coverage=(1998, 2001))
    assert r2["unmatched"] == 1 and r2["observed_rate"] == 0.0


def test_partial_years_not_scored():
    run = ev([(0, 5, "P_A")])  # năm thứ 6 chưa trọn vẹn: không nằm trong danh sách năm chấm
    t = truth([("2000-01-01", "P_B", "unrest")])
    r = score_events(run, t, 4, PROVS, 2000, [2000, 2001], coverage=(1999, 2005))
    assert r["mean_forecast"] == 0.0


def test_province_split_mapping_through_gid():
    by_prov = {("P_NEW", 2004): {"G2"}}
    by_gid = {("G2", 2000): "P_A", ("G1", 2000): "P_B"}
    ref = (by_prov, by_gid)
    assert map_province("P_NEW", 2004, PROVS, 2000, ref) == ["P_A"]
    assert map_province("P_B", 2004, PROVS, 2000, ref) == ["P_B"]
    assert map_province("P_X", 2004, PROVS, 2000, ref) == []
    t = truth([("2004-02-01", "P_NEW", "unrest"), ("2004-02-01", "P_X", "unrest")])
    r = score_events(empty_events(), t, 4, PROVS, 2000, [2004], ref, coverage=(2000, 2005))
    assert r["status"] == "ok" and r["unmatched"] == 1 and r["observed_rate"] == 0.5


def _events_world(world, coverage, rows):
    from scoring_helpers import make_series, make_truth
    world.put_truth("pop.total", make_truth("pop.total", lambda i, y: 1.0, range(1998, 2004)))
    world.put_run(make_series("pop.total", lambda i, s: 1.0), events=ev([(0, 0, "P_A")]), stop_step=24)
    (world.truth / "events.csv").write_text("date,province_id,kind,severity,source_url\n" + rows, encoding="utf-8")
    import json
    (world.truth / "events_meta.json").write_text(json.dumps({"coverage_from": coverage[0], "coverage_to": coverage[1], "note": "x"}), encoding="utf-8")


def test_events_appear_in_run_score_with_fixture(world):
    _events_world(world, (1999, 2003), "2000-05-01,P_A,unrest,2,http://x\n")
    res = world.score()
    assert res["events"]["status"] == "ok" and res["events"]["n"] == 4
    from scoring.report import render_md
    assert "Điểm Brier" in render_md(res)


def test_events_not_scored_when_meta_missing_or_null(world):
    _events_world(world, (None, None), "2000-05-01,P_A,unrest,2,http://x\n")
    from scoring.report import render_md
    assert "Chưa có dữ liệu sự kiện thật để chấm" in render_md(world.score())
    (world.truth / "events_meta.json").unlink()
    assert world.score()["events"]["status"] == "no_truth"


def test_real_events_meta_is_not_yet_coded():
    import json
    from pathlib import Path
    m = json.loads((Path(__file__).resolve().parents[2] / "data" / "truth" / "events_meta.json").read_text(encoding="utf-8"))
    assert m["coverage_from"] is None
