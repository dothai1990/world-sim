"""scoring.score từ chối chấm năm bị niêm phong; score.json báo cả dải gốc (raw) lẫn dải nới (widened) với tên rõ ràng."""
import json

import pytest

from scoring import ScoreError
from scoring import data as D
from scoring.report import headline
from scoring_helpers import START, make_series, make_truth

BASE = [100.0, 200.0, 300.0, 400.0]


def _put(world, spread=0.0):
    t = make_truth("pop.total", lambda i, y: BASE[i] + (y - START + 1) * 12, range(1998, 2004))
    world.put_truth("pop.total", t)
    world.put_run(make_series("pop.total", lambda i, s: BASE[i] + 0.5 * s, spread=spread), stop_step=36)


def _cfg(tmp_path, text):
    p = tmp_path / "sealed.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def test_holdout_start_reads_config(tmp_path):
    assert D.holdout_start(_cfg(tmp_path, "# c\nsealed_from: 2010\nsealed_to: 2019\n")) == 2010
    assert D.holdout_start(tmp_path / "khong-co.yaml") is None
    assert D.holdout_start(_cfg(tmp_path, "x: 1\n")) is None
    assert D.holdout_start() == 2010                                       # file thật của repo


def test_scoring_refuses_sealed_years_with_vietnamese_sentence(world, tmp_path, monkeypatch):
    _put(world)                                                            # chấm 2000, 2001, 2002
    monkeypatch.setattr(D, "HOLDOUT_CONFIG", _cfg(tmp_path, "sealed_from: 2002\n"))
    with pytest.raises(ScoreError) as e:
        world.score()
    msg = str(e.value)
    assert "niêm phong" in msg and "2002" in msg and msg.count(".") <= 2 and "\n" not in msg
    monkeypatch.setattr(D, "HOLDOUT_CONFIG", _cfg(tmp_path, "sealed_from: 2003\n"))
    assert world.score()["run"]["scored_years"] == [2000, 2001, 2002]       # năm cuối 2002 < 2003: chấm được
    monkeypatch.setattr(D, "HOLDOUT_CONFIG", tmp_path / "khong-co.yaml")
    assert world.score()["run"]["scored_years"] == [2000, 2001, 2002]


def test_cli_returns_error_for_sealed_years(world, tmp_path, monkeypatch, capsys):
    from scoring.score import main
    _put(world)
    monkeypatch.setattr(D, "HOLDOUT_CONFIG", _cfg(tmp_path, "sealed_from: 2001\n"))
    assert main([str(world.run), "--truth", str(world.truth), "--snapshots", str(world.snaps), "--vars", str(world.vars)]) == 1
    assert "niêm phong" in capsys.readouterr().err


def test_score_json_reports_raw_and_widened_bands(world, tmp_path):
    _put(world)
    art = tmp_path / "w.json"
    art.write_text(json.dumps({"schema": "wsim-widening/0.3", "trained_on": "t", "method": "m",
                               "w": {"pop.total": {"a": 0.3, "b": 0.0, "n": 20, "n_by_h": {}}}, "unwidened": {"land.coffee_ha": "chưa đủ số để nới dải"}}), encoding="utf-8")
    res = world.score(widen_path=art)
    (v,) = [x for x in res["variables"] if x["var"] == "pop.total"]
    o = v["levels"]["region"]["main"]["overall"]
    assert o["qscore"] == o["qscore_raw"] and o["coverage"] == o["coverage_raw"]       # `qscore` giữ nghĩa dải gốc
    assert o["coverage_raw"] == 0.0 and o["coverage_widened"] > 0.0                    # dải gốc không chứa số thật, dải nới chứa
    assert o["qscore_widened"] is not None and o["qscore_widened"] != o["qscore_raw"]
    assert o["skill_persistence_widened"] is not None
    lead1 = v["levels"]["region"]["main"]["by_lead"]["1"]
    assert lead1["qscore_widened"] is not None and lead1["qscore_raw"] == lead1["qscore"]
    # cấp ô không nới (độ rộng huấn luyện ở vùng/tỉnh)
    assert v["levels"]["cell"]["main"]["overall"]["qscore_widened"] is None
    assert v["levels"]["province"]["main"]["overall"]["qscore_widened"] is not None
    assert res["widening"]["widened_vars"] == ["pop.total"] and "land.coffee_ha" in res["widening"]["unwidened_vars"]
    # tiêu đề "Sai số" của bảng chính dùng dải gốc; có thêm cột riêng cho dải nới
    table = "\n".join(headline(res, "main"))
    assert "| Sai số |" in table and "Sai số (dải nới)" in table and "Trong khoảng 80% (dải nới)" in table
    from scoring.report import err_text
    first = [l for l in headline(res, "main")[2:] if l.startswith("| Số dân | Cả vùng")][0].split("|")
    assert first[3].strip() == err_text(o["qscore_raw"], "relative") and first[7].strip() == err_text(o["qscore_widened"], "relative")


def test_unwidened_variable_gets_no_widened_scores(world, tmp_path):
    _put(world)
    art = tmp_path / "w.json"
    art.write_text(json.dumps({"schema": "wsim-widening/0.3", "w": {"land.forest_frac": {"a": 0.3, "b": 0.0, "n": 20, "n_by_h": {}}}}), encoding="utf-8")
    res = world.score(widen_path=art)
    (v,) = [x for x in res["variables"] if x["var"] == "pop.total"]
    o = v["levels"]["region"]["main"]["overall"]
    assert o["qscore_widened"] is None and o["coverage_widened"] is None and o["qscore_raw"] is not None
    no = world.score(widen=False)["variables"][0]["levels"]["region"]["main"]["overall"]
    assert no["qscore_widened"] is None and "Sai số (dải nới)" not in "\n".join(headline(world.score(widen=False), "main"))
