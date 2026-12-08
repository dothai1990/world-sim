"""peek.py: chặn trùng năm chấm với MỌI lần nhìn trước (kể cả dòng cũ không có khoá calib), ghi intent TRƯỚC khi chạy, đăng ký trước, không cờ bỏ qua.
Mọi test dùng nhật ký giả và thư mục tạm, không đọc số thật."""
import json

import numpy as np
import pytest

from calibration import config as C
from calibration import peek as P
from calibration import preregister as PR


REG = {"model_fingerprint": "F", "params_hash": "P", "widening_hash": "W"}
BARS = {"rows_class": "main", "levels": ["region", "province"], "level_error_max": 0.05, "skill_persistence_min": 0.0,
        "skill_trend_min": 0.0, "coverage_range": [0.70, 0.90], "coverage_band": "widened"}


def _cfg(window=(2010, 2019), registered=True):
    cfg = {"version": 1, "window": {"start": window[0], "end": window[1]}, "bars": dict(BARS), "registered": None}
    if registered:
        cfg["registered"] = {**REG, "bars_hash": PR.bars_hash(cfg)}
    return cfg


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Nhật ký, thư mục kết quả, cấu hình đăng ký và mô hình giả trong thư mục tạm."""
    log = tmp_path / "peeks.jsonl"
    monkeypatch.setattr(P, "PEEKS", log)
    monkeypatch.setattr(P.C, "OUT", tmp_path)
    cfg = _cfg()
    monkeypatch.setattr(PR, "load", lambda path=None: cfg)
    monkeypatch.setattr(PR, "current", lambda model=None, widening_path=None, cfg=None: {**REG, "bars_hash": PR.bars_hash(_cfg(registered=False))})
    monkeypatch.setattr(P, "sealed_config", lambda: (2010, 2019))
    monkeypatch.setattr(P.D, "holdout_start", lambda path=None: 2010)
    state = {"cfg": cfg, "log": log, "calls": [], "tmp": tmp_path}

    def fake_run(which, runs, start, last=None, score=True):
        # intent phải đã nằm trên đĩa trước khi engine chạy
        state["log_at_run"] = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.is_file() else []
        state["calls"].append((which, runs, start, last, score))
        d = tmp_path / "run"
        d.mkdir(exist_ok=True)
        (d / "summary.json").write_text(json.dumps({"run_id": "r1", "params_hash": "p", "model_fingerprint": "F"}), encoding="utf-8")
        return d
    monkeypatch.setattr(P.H, "run_cli", fake_run)
    monkeypatch.setattr(P.H, "table", lambda d, truth_loader=None: {"run_id": "r1", "runs": 30, "rows": [], "start": 2010, "years": [2010], "spread_flags": [], "stop_reason": "until"})
    monkeypatch.setattr(P, "measured_baseline_table", lambda d, truth_loader=None: [])
    monkeypatch.setattr(P.H, "render_md", lambda t, title: "md\n")
    return state


def _write(log, *entries):
    log.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")


def test_blocks_overlap_with_legacy_v1_line_without_calib_key(env, monkeypatch, capsys):
    # dòng v1 không có khoá calib, start, years: coi là cửa sổ 1999-2005
    _write(env["log"], {"label": "peek 1", "run_id": "old", "runs": 30})
    monkeypatch.setattr(PR, "load", lambda path=None: _cfg(window=(1999, 2019)))
    monkeypatch.setattr(PR, "current", lambda model=None, widening_path=None, cfg=None: {**REG, "bars_hash": PR.bars_hash(_cfg(window=(1999, 2019), registered=False))})
    assert P.main(["--start", "2003", "--end", "2012"]) == 2            # giao 2003-2005
    err = capsys.readouterr().err
    assert "Từ chối" in err and "trùng" in err and env["calls"] == []     # không chạy engine
    assert P.main(["--start", "2006", "--end", "2012"]) == 0              # không giao: qua


def test_blocks_overlap_across_calibration_versions_and_open_intents(env, capsys):
    _write(env["log"], {"calib": "v2", "start": 1999, "run_id": "a"},                                        # v2 cũ: không có năm cuối, tới 2005
           {"kind": "intent", "id": "x1", "calib": "v3", "start": 2010, "end": 2012, "scored_years": [2010, 2011, 2012]})  # intent dở dang cũng tính
    assert P.main(["--start", "2012", "--end", "2019"]) == 2
    assert env["calls"] == []
    assert P.main(["--start", "2013", "--end", "2019"]) == 0


def test_no_bypass_flag(env):
    _write(env["log"], {"kind": "result", "intent": "i", "run_id": "a", "start": 2010, "end": 2019, "scored_years": list(range(2010, 2020))})
    with pytest.raises(SystemExit):
        P.main(["--start", "2010", "--end", "2019", "--i-know"])
    assert P.main(["--start", "2010", "--end", "2019"]) == 2


def test_intent_line_written_before_engine_runs(env):
    assert P.main(["--start", "2010", "--end", "2019", "--label", "t"]) == 0
    before = env["log_at_run"]
    assert len(before) == 1 and before[0]["kind"] == "intent"
    i = before[0]
    assert i["model_fingerprint"] == "F" and i["params_hash"] == "P" and i["widening_hash"] == "W" and i["bars_hash"]
    assert i["bars"]["level_error_max"] == 0.05 and i["bars"]["coverage_range"] == [0.70, 0.90]
    assert i["scored_years"] == list(range(2010, 2020))
    lines = [json.loads(x) for x in env["log"].read_text(encoding="utf-8").splitlines()]
    assert [l["kind"] for l in lines] == ["intent", "result"] and lines[1]["intent"] == i["id"] and lines[1]["run_id"] == "r1"
    assert env["calls"] == [("test", 30, 2010, 2019, False)]               # chấm run_cli không gọi scoring vì năm bị niêm phong
    assert P.main(["--start", "2010", "--end", "2019"]) == 2               # lần hai bị chặn


def test_intent_counts_even_if_engine_crashes(env, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("engine hỏng")
    monkeypatch.setattr(P.H, "run_cli", boom)
    with pytest.raises(RuntimeError):
        P.main(["--start", "2010", "--end", "2019"])
    lines = [json.loads(x) for x in env["log"].read_text(encoding="utf-8").splitlines()]
    assert [l["kind"] for l in lines] == ["intent"]
    assert P.main(["--start", "2010", "--end", "2019"]) == 2               # vẫn bị chặn: lần nhìn dở dang đã tính


def test_resume_open_intent_with_run_dir_and_retable(env, monkeypatch):
    monkeypatch.setattr(P.H, "run_cli", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    with pytest.raises(RuntimeError):
        P.main(["--start", "2010", "--end", "2019"])
    d = env["tmp"] / "run"
    d.mkdir()
    (d / "summary.json").write_text(json.dumps({"run_id": "r9", "params_hash": "p", "model_fingerprint": "F"}), encoding="utf-8")
    monkeypatch.setattr(P.H, "table", lambda dd, truth_loader=None: {"run_id": "r9", "runs": 30, "rows": [], "start": 2010, "years": [2010], "spread_flags": [], "stop_reason": "until"})
    assert P.main(["--start", "2010", "--end", "2019", "--run-dir", str(d)]) == 0     # hoàn tất intent dở dang
    kinds = [json.loads(x)["kind"] for x in env["log"].read_text(encoding="utf-8").splitlines()]
    assert kinds == ["intent", "result"]
    assert P.main(["--start", "2010", "--end", "2019", "--run-dir", str(d)]) == 0     # lập lại bảng: dòng retable
    kinds = [json.loads(x)["kind"] for x in env["log"].read_text(encoding="utf-8").splitlines()]
    assert kinds == ["intent", "result", "retable"]
    assert P.main(["--start", "2010", "--end", "2019"]) == 2                           # retable không mở cửa cho nhìn mới
    other = env["tmp"] / "other"
    other.mkdir()
    (other / "summary.json").write_text(json.dumps({"run_id": "zzz", "model_fingerprint": "F"}), encoding="utf-8")
    assert P.main(["--start", "2010", "--end", "2019", "--run-dir", str(other)]) == 2  # thư mục không thuộc lần nhìn nào


def test_rejects_train_window_start_and_outside_registered_window(env, capsys):
    assert P.main(["--start", "1995", "--end", "1996"]) == 2
    assert P.main(["--start", "2005", "--end", "2012"]) == 2               # ngoài cửa sổ đã đăng ký 2010-2019
    assert "ngoài cửa sổ" in capsys.readouterr().err
    assert env["calls"] == []


def test_refuses_when_unregistered_or_hash_differs(env, monkeypatch, capsys):
    monkeypatch.setattr(PR, "load", lambda path=None: _cfg(registered=False))
    assert P.main(["--start", "2010", "--end", "2019"]) == 2
    assert "chưa đăng ký" in capsys.readouterr().err
    monkeypatch.setattr(PR, "load", lambda path=None: _cfg())
    monkeypatch.setattr(PR, "current", lambda model=None, widening_path=None, cfg=None: {**REG, "model_fingerprint": "KHAC", "bars_hash": PR.bars_hash(_cfg(registered=False))})
    assert P.main(["--start", "2010", "--end", "2019"]) == 2
    assert "dấu vân tay mô hình khác" in capsys.readouterr().err
    assert env["calls"] == [] and not env["log"].is_file()                  # chưa ghi gì, chưa chạy gì


def test_truth_loader_reads_sealed_only_for_sealed_years(tmp_path, monkeypatch):
    import pandas as pd
    open_dir, sealed_dir = tmp_path / "open", tmp_path / "s"
    open_dir.mkdir()
    sealed_dir.mkdir()

    def frame(years, val):
        return pd.DataFrame({"level": "region", "unit_id": "R", "year": years, "value": val, "source": "S", "conf": "green",
                             "anchor_lo": years, "anchor_hi": years})
    frame([2008, 2009, 2010, 2011], 1.0).to_parquet(open_dir / "v.parquet", index=False)      # data mở lỡ có cả năm 2010+
    frame([2010, 2011], 2.0).to_parquet(sealed_dir / "v.parquet", index=False)
    monkeypatch.setattr(P.C, "TRUTH", open_dir)
    df = P.make_truth_loader(sealed_dir, 2010)("v")
    assert sorted(df["year"]) == [2008, 2009, 2010, 2011]
    assert set(df.loc[df["year"] >= 2010, "value"]) == {2.0} and set(df.loc[df["year"] < 2010, "value"]) == {1.0}
    assert P.make_truth_loader(sealed_dir, 2010)("khong-co") is None


def test_widening_is_additive_floor_and_zero_at_lead_zero():
    from scoring import widen as W
    art = {"schema": "wsim-widening/0.3", "w": {"v": {"a": 0.1, "b": 1.0, "n": 20, "n_by_h": {}}}}
    lo, p50, hi = W.apply(np.array([99.0, 100.0]), np.array([100.0, 100.0]), np.array([101.0, 100.0]), "v", 1, art)
    assert list(lo) == [90.0, 90.0] and list(hi) == [110.0, 110.0]               # w(1) = 0,1: nửa độ rộng tối thiểu 0,1 x |p50|
    lo3, _, hi3 = W.apply(99.0, 100.0, 101.0, "v", 3, art)                        # w(3) = 0,3
    assert (lo3, hi3) == (70.0, 130.0)
    lo2, _, hi2 = W.apply(80.0, 100.0, 120.0, "v", 1, art)                        # dải máy rộng hơn mức tối thiểu thì giữ nguyên
    assert (lo2, hi2) == (80.0, 120.0)
    assert W.apply(99.0, 100.0, 101.0, "v", 1, None)[0] == 99.0                    # không có artefact thì không nới
    lo_d, _, hi_d = W.apply(99.0, 100.0, 101.0, "khac", 1, art)                    # biến chưa huấn luyện: KHÔNG nới, không có mức mặc định
    assert (lo_d, hi_d) == (99.0, 101.0)
    lo0, _, hi0 = W.apply(100.0, 100.0, 100.0, "v", 0, art)                        # chân trời 0: dải bằng 0 giữ nguyên
    assert (lo0, hi0) == (100.0, 100.0)
