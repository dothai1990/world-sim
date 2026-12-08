import json

import pandas as pd
import pytest

from scoring_helpers import CELLS, REGION, START, make_series, make_truth, write_snapshot
from scoring import ScoreError
from scoring.score import intervened_vars, main

BASE = [100.0, 200.0, 300.0, 400.0]  # = cột pop.total của ảnh chụp bắt đầu


def pop_world(world, stop_step=36, truth_years=range(1998, 2005), conf_by_year=None, **kw):
    world.put_truth("pop.total", make_truth("pop.total", lambda i, y: BASE[i] + (y - START + 1) * 12, truth_years,
                                            conf_by_year=conf_by_year))
    world.put_run(make_series("pop.total", lambda i, s: BASE[i] + s), stop_step=stop_step, **kw)


def var_result(res, var, source=None):
    return [v for v in res["variables"] if v["var"] == var and (source is None or v["source"] == source)]


def test_year_step_alignment(world):
    """Truth năm Y = trạng thái cuối năm Y = bước (Y - start + 1) * 12; mô hình đúng tuyệt đối thì sai số 0."""
    pop_world(world, stop_step=40)  # series có tới bước 60 nhưng lần chạy chỉ tới bước 40
    res = world.score()
    assert res["run"]["scored_years"] == [2000, 2001, 2002]   # bước 12, 24, 36; năm 2003 (bước 48) > 40 nên không chấm
    (v,) = var_result(res, "pop.total")
    for level in ("region", "province", "cell"):
        o = v["levels"][level]["main"]["overall"]
        assert o["qscore"] == pytest.approx(0, abs=1e-9)
        assert o["coverage"] == 1.0
        assert o["skill_persistence"] == pytest.approx(1.0)       # giữ nguyên số ban đầu thì sai
    assert v["levels"]["cell"]["main"]["overall"]["n"] == 4 * 3
    assert list(v["levels"]["region"]["main"]["by_lead"]) == ["1", "2", "3"]


def test_misaligned_model_is_detected(world):
    world.put_truth("pop.total", make_truth("pop.total", lambda i, y: BASE[i] + (y - START + 1) * 12, range(1998, 2005)))
    world.put_run(make_series("pop.total", lambda i, s: BASE[i] + s - 12), stop_step=36)  # chậm một năm
    (v,) = var_result(world.score(), "pop.total")
    assert v["levels"]["region"]["main"]["overall"]["qscore"] > 0.03   # lệch 48 trên ~1100


def test_start_year_itself_is_never_scored(world):
    pop_world(world, truth_years=range(1998, 2005))
    res = world.score()
    assert min(res["run"]["scored_years"]) == START
    (v,) = var_result(res, "pop.total")
    assert "0" not in v["levels"]["region"]["main"]["by_lead"]


def test_relative_error_is_pooled_ratio_not_mean_of_ratios(world):
    # mô hình lệch +10 người ở mọi ô (ô nhỏ 100, ô lớn 400); chỉ một năm
    world.put_truth("pop.total", make_truth("pop.total", lambda i, y: BASE[i] + (y - START + 1) * 12, range(1999, 2002)))
    world.put_run(make_series("pop.total", lambda i, s: BASE[i] + s + 10), stop_step=12)
    (v,) = var_result(world.score(), "pop.total")
    o = v["levels"]["cell"]["main"]["overall"]
    assert o["qscore"] == pytest.approx(40 / 1000, abs=1e-5)                 # gộp: tổng sai số / tổng số lúc bắt đầu
    assert o["qscore"] != pytest.approx((0.1 + 0.05 + 10 / 300 + 10 / 400) / 4, abs=1e-3)   # không phải trung bình các tỷ lệ
    assert v["levels"]["region"]["main"]["overall"]["qscore"] == pytest.approx(40 / 1000, abs=1e-5)
    assert v["error_kind"] == "relative"


def test_error_is_on_change_since_start_not_level(world):
    # số thật có mặt bằng khác ảnh chụp: số thật = ảnh chụp + 24%; mô hình theo đúng mức thay đổi thì sai số vẫn bằng 0
    off = lambda i, y: BASE[i] * 1.24 + (y - START + 1) * 12
    world.put_truth("pop.total", make_truth("pop.total", off, range(1998, 2004)))
    world.put_run(make_series("pop.total", lambda i, s: BASE[i] + s), stop_step=36)
    (v,) = var_result(world.score(), "pop.total")
    for lv in ("region", "province", "cell"):
        o = v["levels"][lv]["main"]["overall"]
        assert o["qscore"] == pytest.approx(0, abs=1e-9) and o["coverage"] == 1.0
    assert v["level_gap"]["flagged"] and v["level_gap"]["rel"] == pytest.approx(0.24, abs=1e-4)


def test_source_offset_does_not_change_scores(world):
    base_t = lambda i, y: BASE[i] + (y - START + 1) * 14                      # thật tăng nhanh hơn mô hình: có sai số thật
    series = make_series("pop.total", lambda i, s: BASE[i] + s, spread=5.0)

    def run(offset):
        world.put_truth("pop.total", make_truth("pop.total", lambda i, y: base_t(i, y) + offset * BASE[i], range(1998, 2004)))
        world.put_run(series, stop_step=36)
        return var_result(world.score(), "pop.total")[0]

    a, b = run(0.0), run(0.24)
    assert a["levels"] == b["levels"]
    assert not a["level_gap"]["flagged"] and b["level_gap"]["flagged"]
    from scoring.report import render_md
    md = render_md(world.score())
    assert "lệch 24%" in md


def test_fraction_gap_flag_uses_absolute_threshold(world):
    vals = [0.5, 0.5, 0.2, 0.4]
    world.put_truth("land.forest_frac", make_truth("land.forest_frac", lambda i, y: vals[i] + 0.03, range(1999, 2003), agg="mean"))
    world.put_run(make_series("land.forest_frac", lambda i, s: vals[i], agg="mean"), stop_step=36)
    (v,) = var_result(world.score(), "land.forest_frac")
    assert v["level_gap"]["flagged"] and v["level_gap"]["abs"] == pytest.approx(0.03, abs=1e-5)
    assert v["levels"]["cell"]["main"]["overall"]["qscore"] == pytest.approx(0, abs=1e-9)


def test_source_without_value_before_start_is_skipped(world):
    a = make_truth("pop.total", lambda i, y: BASE[i] + (y - START + 1) * 12, range(1999, 2003), source="Nguon A 1")
    b = make_truth("pop.total", lambda i, y: BASE[i] + (y - START + 1) * 12, range(2000, 2003), source="Nguon B 1 km")
    world.put_truth("pop.total", pd.concat([a, b]))
    world.put_run(make_series("pop.total", lambda i, s: BASE[i] + s), stop_step=36)
    res = world.score()
    assert {v["source"] for v in res["variables"]} == {"Nguon A 1"}
    sk = [s for s in res["skipped"] if s["reason_code"] == "no_anchor"]
    assert len(sk) == 1 and sk[0]["var"] == "pop.total" and "Nguon" in sk[0]["label"]
    assert sk[0]["reason"] == "Nguồn này không có số năm trước khi bắt đầu"


def test_by_lead_skill_needs_three_units(world):
    pop_world(world, stop_step=36)
    (v,) = var_result(world.score(), "pop.total")
    for k in ("1", "2", "3"):
        assert v["levels"]["region"]["main"]["by_lead"][k]["skill_persistence"] is None       # 1 đơn vị
        assert v["levels"]["province"]["main"]["by_lead"][k]["skill_persistence"] is None     # 2 tỉnh
        assert v["levels"]["cell"]["main"]["by_lead"][k]["skill_persistence"] == pytest.approx(1.0)   # 4 ô
        assert v["levels"]["region"]["main"]["by_lead"][k]["qscore"] is not None             # sai số vẫn có
    from scoring.report import render_md
    assert "—" in render_md(world.score())


def test_skill_skipped_when_baseline_is_negligible(world):
    # số thật gần như không đổi ở năm đầu rồi đổi mạnh: ở năm đầu mức giữ nguyên quá nhỏ so với mức thay đổi chung
    ch = {2000: 0.001, 2001: 50.0, 2002: 100.0}
    world.put_truth("pop.total", make_truth("pop.total", lambda i, y: BASE[i] + (ch[y] if y >= 2000 else 0), range(1999, 2003)))
    world.put_run(make_series("pop.total", lambda i, s: BASE[i] + {0: 0.0, 12: 0.0, 24: 49.0, 36: 99.0}.get(s, 99.0)), stop_step=36)
    (v,) = var_result(world.score(), "pop.total")
    bl = v["levels"]["cell"]["main"]["by_lead"]
    assert bl["1"]["skill_persistence"] is None
    assert bl["2"]["skill_persistence"] == pytest.approx(1 - 1 / 50)
    assert v["levels"]["cell"]["main"]["overall"]["skill_persistence"] is not None


def test_mixed_conf_in_one_year_is_consistent_across_levels(world):
    # năm 2001: ô c2 xám, ba ô còn lại vàng. Tỉnh P_A (có c2) và cả vùng phải thành tham khảo; P_B vẫn là chính;
    # và không ô nào của P_A / vùng lọt vào kết quả chính trong năm đó (cả ở mức ô)
    t = make_truth("pop.total", lambda i, y: BASE[i] + (y - START + 1) * 12, range(1999, 2003))
    t.loc[(t.unit_id == "c2") & (t.year == 2001), "conf"] = "grey"
    world.put_truth("pop.total", t)
    world.put_run(make_series("pop.total", lambda i, s: BASE[i] + s), stop_step=36)
    (v,) = var_result(world.score(), "pop.total")
    L = v["levels"]
    assert L["region"]["main"]["by_lead"].keys() == {"1", "3"} and list(L["region"]["reference"]["by_lead"]) == ["2"]
    # P_A: 2000, 2002 chính; 2001 tham khảo. P_B: cả 3 năm chính
    assert L["province"]["main"]["overall"]["n"] == 2 + 3
    assert L["province"]["reference"]["overall"]["n"] == 1
    # ô: năm 2001 cả bốn ô đều bị đẩy sang tham khảo vì vùng-năm đó không đủ tin cậy
    assert L["cell"]["main"]["overall"]["n"] == 4 * 2 and L["cell"]["reference"]["overall"]["n"] == 4


def test_province_only_truth_scored_at_province_level(world):
    rows = [{"level": "province", "unit_id": u, "year": y, "value": v0 + (y - 1999) * 10.0, "source": "TK", "conf": "green"}
            for u, v0 in (("P_A", 300.0), ("P_B", 700.0), ("P_RAC", 5.0)) for y in range(1998, 2003)]
    world.put_truth("land.coffee_ha", pd.DataFrame(rows))
    world.put_run(make_series("land.coffee_ha", lambda i, s: 10.0 + (s / 12) * 5.0 * (1 if i in (0, 1) else 0) + (s / 12) * 5.0 * (1 if i in (2, 3) else 0)),
                  stop_step=36)
    (v,) = var_result(world.score(), "land.coffee_ha")
    assert list(v["levels"]) == ["province"]                     # chỉ tỉnh; tỉnh lạ (P_RAC) không có trong lần chạy nên bị bỏ
    o = v["levels"]["province"]["main"]["overall"]
    assert o["units"] == 2 and o["n"] == 6


def test_region_row_choice_is_deterministic(world):
    rows = []
    for unit, mult in (("ZZ", 7.0), ("VN", 100.0), (REGION, 1.0)):
        rows += [{"level": "region", "unit_id": unit, "year": y, "value": 40.0 * mult * (1 + 0.1 * (y - 1999)), "source": "FAO", "conf": "green"}
                 for y in range(1997, 2003)]
    world.put_truth("land.coffee_ha", pd.DataFrame(rows).sample(frac=1.0, random_state=3))
    world.put_run(make_series("land.coffee_ha", lambda i, s: 10.0 * (1 + 0.1 * s / 12)), stop_step=36)
    (v,) = var_result(world.score(), "land.coffee_ha")
    assert "scaled_from" not in v                                # chọn đúng mã vùng của lần chạy, không phải VN
    assert v["levels"]["region"]["main"]["overall"]["qscore"] == pytest.approx(0, abs=1e-9)


def test_variable_missing_from_snapshot_reported(world):
    world.put_truth("econ.income", make_truth("econ.income", lambda i, y: 1.0, range(1998, 2004)))
    pop_world(world)
    extra = make_series("econ.income", lambda i, s: 1.0)
    world.put_run(pd.concat([pd.read_parquet(world.run / "series.parquet"), extra]), stop_step=36)
    res = world.score()
    sk = {s["var"]: s for s in res["skipped"]}
    assert sk["econ.income"]["reason_code"] == "no_snapshot"
    assert sk["econ.income"]["reason"] == "Chưa có số ở ảnh chụp bắt đầu"


def test_md_notes_mention_coffee_price_assumption(world):
    pop_world(world)
    from scoring.report import render_md
    assert "giá cà phê thật" in render_md(world.score())


def test_exclusions_with_reasons(world):
    pop_world(world, intervened=["land.crop_frac"])
    for var in ("price.coffee", "clim.precip_anom", "land.coffee_suit", "land.crop_frac", "hidden.tension"):
        world.put_truth(var, make_truth(var, lambda i, y: 0.1, range(1998, 2005)))
    res = world.score()
    skipped = {s["var"]: s["reason_code"] for s in res["skipped"]}
    assert skipped["price.coffee"] == "lever"
    assert skipped["clim.precip_anom"] == "exogenous"
    assert skipped["land.coffee_suit"] == "static"
    assert skipped["land.crop_frac"] == "intervened"
    assert skipped["hidden.tension"] == "hidden"
    assert skipped["econ.income"] == "no_truth"
    assert {v["var"] for v in res["variables"]} == {"pop.total"}
    assert all(s["reason"] for s in res["skipped"])


def test_intervened_var_scored_when_not_targeted(world):
    pop_world(world, intervened=[])
    assert "pop.total" in {v["var"] for v in world.score()["variables"]}


def test_intervened_vars_fallback_reads_compiled_input(tmp_path):
    comp = {"hash": "abc", "interventions": [{"var": "land.crop_frac", "step": 0}, {"var": "price.coffee", "step": 0}]}
    (tmp_path / "x.compiled.json").write_text(json.dumps(comp), encoding="utf-8")
    assert intervened_vars({"input_hash": "abc"}, search_dirs=[tmp_path]) == {"land.crop_frac", "price.coffee"}
    assert intervened_vars({"input_hash": "abc", "intervened_vars": ["z"]}) == {"z"}
    with pytest.raises(ScoreError):
        intervened_vars({"input_hash": "other"}, search_dirs=[tmp_path])


def test_grey_truth_reported_separately(world):
    pop_world(world, stop_step=36, conf_by_year={2002: "grey"})
    (v,) = var_result(world.score(), "pop.total")
    c = v["levels"]["cell"]
    assert c["main"]["overall"]["n"] == 4 * 2          # 2000 và 2001 (yellow)
    assert c["reference"]["overall"]["n"] == 4 * 1     # 2002 (grey)
    assert list(c["main"]["by_lead"]) == ["1", "2"] and list(c["reference"]["by_lead"]) == ["3"]
    md = (lambda: __import__("scoring.report", fromlist=["x"]).render_md(world.score()))()
    assert "Tham khảo" in md


def test_all_grey_has_no_main_results(world):
    pop_world(world, conf_by_year={y: "grey" for y in range(1998, 2005)})
    (v,) = var_result(world.score(), "pop.total")
    assert all("main" not in lv for lv in v["levels"].values())


def test_two_sources_are_scored_separately(world):
    a = make_truth("pop.total", lambda i, y: BASE[i] + (y - START + 1) * 12, range(1999, 2003), source="Nguon A 1")
    b = make_truth("pop.total", lambda i, y: 2 * (BASE[i] + (y - START + 1) * 12), range(1999, 2003), source="Nguon B 1 km")
    world.put_truth("pop.total", pd.concat([a, b]))
    world.put_run(make_series("pop.total", lambda i, s: BASE[i] + s), stop_step=36)
    res = world.score()
    assert {v["source"] for v in var_result(res, "pop.total")} == {"Nguon A 1", "Nguon B 1 km"}
    qa = var_result(res, "pop.total", "Nguon A 1")[0]["levels"]["region"]["main"]["overall"]["qscore"]
    qb = var_result(res, "pop.total", "Nguon B 1 km")[0]["levels"]["region"]["main"]["overall"]["qscore"]
    assert qa == pytest.approx(0) and qb > 0.05


def test_trend_baseline_needs_three_pre_years(world):
    # số thật cuối năm 1997-1999 = 10, 20, 30 cho mọi ô -> xu hướng dự báo 2000 = 40, 2001 = 50, tức thay đổi so với 1999: +10, +20
    truth = {1997: 10.0, 1998: 20.0, 1999: 30.0, 2000: 45.0, 2001: 52.0}
    world.put_truth("pop.total", make_truth("pop.total", lambda i, y: truth[y], truth))
    # số thật thay đổi +15, +22; mô hình dự báo +14, +22
    world.put_run(make_series("pop.total", lambda i, s: BASE[i] + {0: 0.0, 12: 14.0, 24: 22.0}.get(s, 0.0)), stop_step=24)
    (v,) = var_result(world.score(), "pop.total")
    assert v["trend_available"]
    o = v["levels"]["cell"]["main"]["overall"]
    # tổng sai số mô hình 4 ô x (1 + 0) = 4; xu hướng sai 5 và 2 -> 4 ô x 7 = 28; mẫu số: tổng số lúc bắt đầu 2 năm x 1000
    assert o["qscore"] == pytest.approx(4 / 2000, abs=1e-5)
    assert o["qscore_trend"] == pytest.approx(28 / 2000, abs=1e-5)
    assert o["skill_trend"] == pytest.approx(1 - 4 / 28, abs=1e-5)
    bl = v["levels"]["cell"]["main"]["by_lead"]
    assert bl["1"]["skill_trend"] == pytest.approx(1 - 1 / 5, abs=1e-5)
    assert bl["2"]["skill_trend"] == pytest.approx(1.0)


def test_trend_omitted_with_fewer_than_three_pre_years(world):
    pop_world(world, truth_years=[1999, 2000, 2001, 2002])
    (v,) = var_result(world.score(), "pop.total")
    assert not v["trend_available"]
    assert v["levels"]["region"]["main"]["overall"]["skill_trend"] is None


def test_region_only_truth_is_scaled_and_grey(world):
    # số thật cả nước (VN) = 100 vùng 40 ha => tỷ lệ 0,4 theo năm 1999; chỉ chấm ở mức vùng, tham khảo
    rows = [{"level": "region", "unit_id": "VN", "year": y, "value": 100.0 * (1 + 0.1 * (y - 1999)), "source": "FAO", "conf": "green"}
            for y in range(1995, 2004)]
    world.put_truth("land.coffee_ha", pd.DataFrame(rows))
    world.put_run(make_series("land.coffee_ha", lambda i, s: 10.0 * (1 + 0.1 * s / 12)), stop_step=36)
    (v,) = var_result(world.score(), "land.coffee_ha")
    assert list(v["levels"]) == ["region"] and list(v["levels"]["region"]) == ["reference"]
    assert v["region_share"] == pytest.approx(0.4) and v["scaled_from"] == "VN"
    assert v["levels"]["region"]["reference"]["overall"]["qscore"] == pytest.approx(0, abs=1e-9)
    assert v["trend_available"]
    assert any("cả nước" in n for n in world.score()["notes"])


def test_synthetic_run_refused(world):
    pop_world(world, synthetic=True)
    with pytest.raises(ScoreError, match="giả lập"):
        world.score()


def test_synthetic_snapshot_dir_refused(tmp_path, world):
    pop_world(world)
    from scoring.score import score_run
    synth = tmp_path / "snapshots_synth"
    synth.mkdir()
    with pytest.raises(ScoreError, match="giả lập"):
        score_run(world.run, world.truth, synth, vars_dir=world.vars)


def test_wrong_snapshot_hash_refused(world):
    pop_world(world)
    write_snapshot(world.snaps, h="other")
    with pytest.raises(ScoreError, match="không khớp"):
        world.score()


def test_run_shorter_than_one_year_refused(world):
    pop_world(world, stop_step=7)
    with pytest.raises(ScoreError, match="chưa tới cuối năm"):
        world.score()


def test_cli_writes_files_deterministically(world, capsys):
    pop_world(world, conf_by_year={2002: "grey"})
    args = [str(world.run), "--truth", str(world.truth), "--snapshots", str(world.snaps), "--vars", str(world.vars)]
    assert main(args) == 0
    j1 = (world.run / "score.json").read_bytes()
    m1 = (world.run / "score.md").read_bytes()
    assert main(args) == 0
    assert j1 == (world.run / "score.json").read_bytes() and m1 == (world.run / "score.md").read_bytes()
    assert not list(world.run.glob("*.tmp"))
    out = capsys.readouterr().out
    assert "Số dân" in out
    data = json.loads(j1.decode("utf-8"))
    assert data["schema"].startswith("wsim-score")
    md = m1.decode("utf-8")
    assert "!" not in md and "pop.total" not in md                      # không lộ mã nội bộ, không chấm than
    import re
    assert not re.search(r"\b[A-ZÀ-Ỹ]{4,}\b", md)                      # không viết hoa toàn từ
    assert "Không chấm" in md and "Lưu ý" in md


def test_cli_error_returns_1(world, capsys):
    pop_world(world, synthetic=True)
    assert main([str(world.run), "--truth", str(world.truth), "--snapshots", str(world.snaps), "--vars", str(world.vars)]) == 1
    assert "giả lập" in capsys.readouterr().err
