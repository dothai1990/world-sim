"""Số thật nội suy xuyên cửa sổ chấm: score.json đánh dấu dòng có anchor_hi sau ngày bắt đầu; nới dải chỉ khi có artefact và bật."""
import json

from scoring_helpers import START, make_series, make_truth

BASE = [100.0, 200.0, 300.0, 400.0]


def _world(world, anchors):
    t = make_truth("pop.total", lambda i, y: BASE[i] + (y - START + 1) * 12, range(1998, 2004), conf_by_year={y: "grey" for y in (1999, 2000, 2001, 2002)})
    t["anchor_lo"], t["anchor_hi"] = t["year"], t["year"]
    for y, (lo, hi) in anchors.items():
        m = t["year"] == y
        t.loc[m, "anchor_lo"], t.loc[m, "anchor_hi"] = lo, hi
    world.put_truth("pop.total", t)
    world.put_run(make_series("pop.total", lambda i, s: BASE[i] + s), stop_step=36)


def _overall(res, cls):
    (v,) = [x for x in res["variables"] if x["var"] == "pop.total"]
    return v, v["levels"]["region"][cls]["overall"]


def test_interpolated_rows_are_flagged(world):
    # năm 2000-2002 nội suy giữa mốc 1999 (đo) và 2003 (đo): anchor_hi = 2003 > start - 1 = 1999
    _world(world, {2000: (1999, 2003), 2001: (1999, 2003), 2002: (1999, 2003)})
    res = world.score()
    v, o = _overall(res, "reference")
    assert v["interpolated_through_window"] is True
    assert o["n_interpolated"] == 3 and o["baseline_interpolated"] is False and o["interpolated_through_window"] is True
    assert any("nội suy xuyên cửa sổ chấm" in n for n in res["notes"])


def test_interpolated_baseline_is_flagged(world):
    # điểm xuất phát (năm 1999) là số nội suy mang mốc 2003 -> baseline_interpolated
    _world(world, {1999: (1995, 2003)})
    res = world.score()
    v, o = _overall(res, "reference")
    assert o["baseline_interpolated"] is True and v["interpolated_through_window"] is True


def test_measured_truth_is_not_flagged_and_legacy_files_work(world):
    _world(world, {})
    res = world.score()
    v, o = _overall(res, "reference")
    assert o["n_interpolated"] == 0 and o["interpolated_through_window"] is False and v["interpolated_through_window"] is False
    # file cũ không có cột anchor: coi là đo trực tiếp
    t = make_truth("pop.total", lambda i, y: BASE[i] + (y - START + 1) * 12, range(1998, 2004))
    world.put_truth("pop.total", t)
    res2 = world.score()
    (v2,) = [x for x in res2["variables"] if x["var"] == "pop.total"]
    assert v2["interpolated_through_window"] is False


def test_widening_applies_only_when_enabled_and_present(world, tmp_path):
    _world(world, {})
    art = tmp_path / "w.json"
    art.write_text(json.dumps({"schema": "wsim-widening/0.3", "w": {"pop.total": {"a": 0.5, "b": 0.0, "n": 20, "n_by_h": {}}}, "trained_on": "test", "method": "m"}), encoding="utf-8")
    res = world.score(widen_path=art)
    assert res["widening"]["applied"] is True and any("nới" in n for n in res["notes"])
    assert world.score(widen=False, widen_path=art)["widening"] == {"applied": False}
    assert world.score(widen_path=tmp_path / "khong-co.json")["widening"] == {"applied": False}
