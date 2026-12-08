"""Đăng ký trước: mã băm, so khớp, CLI, và chấm theo ngưỡng đã đăng ký."""
import json

import pytest

from calibration import preregister as PR

BARS = {"rows_class": "main", "levels": ["region", "province"], "level_error_max": 0.05, "skill_persistence_min": 0.0,
        "skill_trend_min": 0.0, "coverage_range": [0.70, 0.90], "coverage_band": "widened"}
YAML = """version: 1
window:
  start: 2010
  end: 2019
bars:
  rows_class: main
  levels: [region, province]
  level_error_max: 0.05
  skill_persistence_min: 0.0
  skill_trend_min: 0.0
  coverage_range: [0.70, 0.90]
  coverage_band: widened
# ---- registered (do not edit by hand) ----
registered: null
"""


class FakeModel:
    fingerprint = "fp1"

    class M:
        params = {"a": {"value": 1.0, "low": 0.5, "high": 2.0}}
    mechs = {"m": M()}


def test_cli_records_current_hashes_and_hash_check(tmp_path, monkeypatch):
    path = tmp_path / "pre.yaml"
    path.write_text(YAML, encoding="utf-8")
    wid = tmp_path / "w.json"
    wid.write_text(json.dumps({"schema": "wsim-widening/0.3", "w": {"v": {"a": 0.1, "b": 0.5, "n": 9, "n_by_h": {}}}}), encoding="utf-8")
    monkeypatch.setattr(PR, "_model", lambda: FakeModel)
    monkeypatch.setattr(PR, "WIDENING_PATH", wid)
    from calibration import peek as PK
    monkeypatch.setattr(PK, "read_peeks", lambda p=None: [])
    assert PR.main([], path=path) == 0
    cfg = PR.load(path)
    reg = cfg["registered"]
    assert reg["model_fingerprint"] == "fp1" and reg["params_hash"] == PR.params_hash(FakeModel) and reg["widening_hash"] == PR.widening_hash(wid)
    assert reg["bars_hash"] == PR.bars_hash(cfg)
    assert cfg["bars"]["level_error_max"] == 0.05 and cfg["window"] == {"start": 2010, "end": 2019}           # phần viết tay giữ nguyên
    now = PR.current(cfg=cfg)
    assert PR.mismatches(cfg, now) == []
    # đổi bất kỳ thứ nào thì khớp hỏng
    assert PR.mismatches(cfg, {**now, "model_fingerprint": "khac"}) == ["dấu vân tay mô hình khác với phần đã đăng ký"]
    assert len(PR.mismatches(cfg, {**now, "params_hash": "x", "widening_hash": "y"})) == 2
    wid.write_text(wid.read_text(encoding="utf-8").replace("0.1", "0.2"), encoding="utf-8")
    assert PR.widening_hash(wid) != reg["widening_hash"]
    cfg["bars"]["level_error_max"] = 0.10                                                                       # sửa ngưỡng sau khi đăng ký
    assert any("window/bars" in m for m in PR.mismatches(cfg, PR.current(cfg=cfg)))
    assert PR.mismatches({"registered": None}, now)[0].startswith("chưa đăng ký")


def test_cli_refuses_reregistration_after_a_look(tmp_path, monkeypatch, capsys):
    path = tmp_path / "pre.yaml"
    path.write_text(YAML, encoding="utf-8")
    monkeypatch.setattr(PR, "current", lambda model=None, widening_path=None, cfg=None: {"model_fingerprint": "f", "params_hash": "p", "widening_hash": "w", "bars_hash": "b"})
    from calibration import peek as PK
    monkeypatch.setattr(PK, "read_peeks", lambda p=None: [{"kind": "intent", "id": "i", "start": 2010, "end": 2015, "scored_years": list(range(2010, 2016))}])
    assert PR.main([], path=path) == 2
    assert PR.load(path)["registered"] is None
    monkeypatch.setattr(PK, "read_peeks", lambda p=None: [{"label": "v1"}])                                    # cửa sổ cũ 1999-2005 không giao 2010-2019
    assert PR.main([], path=path) == 0


def test_the_real_preregister_file_has_the_agreed_bars():
    cfg = PR.load()
    b = cfg["bars"]
    assert b["level_error_max"] == 0.05 and b["skill_persistence_min"] == 0 and b["skill_trend_min"] == 0
    assert b["coverage_range"] == [0.70, 0.90] and cfg["window"] == {"start": 2010, "end": 2019}


def _row(level="region", level_rel=0.03, q=0.01, persist=0.05, trend=0.04, qt_sub=0.01, inside_w=8, n=10, cls="main"):
    return {"var": "land.forest_frac", "group": "TMF x", "level": level, "class": cls, "n": n, "n_pairs": n, "level_rel": level_rel,
            "q_rel": q, "persist_rel": persist, "trend_rel": trend, "q_rel_trend_subset": qt_sub, "n_inside_widened": inside_w, "n_inside_raw": 2}


def test_evaluate_pass_fail_and_interval():
    v = PR.evaluate([_row(), _row("province", inside_w=8)], BARS)
    assert v["pass"] is True and v["coverage"]["pooled"] == 0.8 and v["coverage"]["n"] == 20
    lo, hi = v["coverage"]["interval95_all_points"]
    assert lo < 0.8 < hi and v["coverage"]["interval95_region_points"][0] < v["coverage"]["interval95_all_points"][0]   # khoảng theo điểm vùng rộng hơn
    assert PR.evaluate([_row(level_rel=0.06)], BARS)["pass"] is False                 # sai số mức > 5%
    assert PR.evaluate([_row(q=0.06, persist=0.05)], BARS)["pass"] is False          # kém giữ nguyên
    assert PR.evaluate([_row(qt_sub=0.05)], BARS)["pass"] is False                   # kém xu hướng
    assert PR.evaluate([_row(inside_w=10)], BARS)["pass"] is False                   # độ phủ 100% ngoài [70, 90]
    assert PR.evaluate([_row(cls="reference")], BARS)["pass"] is None                # không có dòng main: không được gọi là đạt
    assert "KHÔNG ĐẠT" in PR.render_verdict(PR.evaluate([_row(level_rel=0.06)], BARS))
