"""Nới dải: khớp lũy thừa w(h) = a x h^b trên mọi phần dư của biến, từ chối khi ít số, finalize --widening-only không đụng engine."""
import numpy as np
import pandas as pd
import pytest

from calibration import finalize as F
from scoring import widen as W


def test_power_fit_recovers_known_law_and_quantile():
    rng = np.random.default_rng(1)
    h = np.repeat(np.arange(1, 9), 60)
    true_a, true_b = 0.02, 0.8
    rel = true_a * h ** true_b * np.exp(rng.normal(0, 0.3, len(h)))
    r = F.fit_power(h, rel)
    assert r["n"] == len(h) and sum(r["n_by_h"].values()) == len(h) and r["n_by_h"]["1"] == 60
    assert r["b"] == pytest.approx(true_b, abs=0.1)
    # a chọn để đúng 80% phần dư nằm dưới đường cong (pooled)
    inside = np.mean(rel <= r["a"] * h ** r["b"])
    assert inside == pytest.approx(0.8, abs=0.005)
    # w tăng theo h và w(0) = 0 qua scoring.widen
    art = F.build_artefact({"v": r})
    assert art["schema"] == "wsim-widening/0.3" and "v" in art["w"] and art["unwidened"] == {} and art["n_by_h"]["v"]["1"] == 60
    ws = [W.factor(art, "v", k) for k in range(0, 10)]
    assert ws[0] == 0.0 and all(b > a for a, b in zip(ws[1:], ws[2:])) and ws[9] > ws[8]


def test_b_is_clipped_to_nonnegative_and_pooled_not_per_horizon():
    h = np.repeat([1, 2, 3, 4], 5)
    rel = np.array([0.5] * 5 + [0.4] * 5 + [0.3] * 5 + [0.2] * 5) + np.linspace(0, 0.01, 20)      # phần dư giảm theo h: b < 0 bị cắt về 0
    r = F.fit_power(h, rel)
    assert r["b"] == 0.0 and r["a"] > 0.4


def test_small_n_is_refused_with_message():
    r = F.fit_power([1, 1, 2, 3, 4, 5, 6], [0.1] * 7)                      # 7 < 8
    assert "a" not in r and r["unwidened"] == "chưa đủ số để nới dải" and r["n"] == 7
    assert "a" in F.fit_power(list(range(1, 9)), [0.1] * 8)                # đúng 8: được khớp
    art = F.build_artefact({"x": r, "y": F.fit_power(list(range(1, 9)), [0.1] * 8)})
    assert "x" not in art["w"] and art["unwidened"]["x"] == "chưa đủ số để nới dải" and "y" in art["w"]
    assert "default" not in art
    # biến bị từ chối: dải KHÔNG bị nới
    lo, p50, hi = W.apply(99.0, 100.0, 101.0, "x", 3, art)
    assert (lo, hi) == (99.0, 101.0) and not W.trained(art, "x") and W.trained(art, "y")


def test_widening_table_per_variable_residuals():
    d = pd.DataFrame({"var": ["a"] * 10 + ["b"] * 4, "lead": list(range(1, 11)) + [1, 2, 3, 4], "snap": 100.0, "p10": 100.0, "p50": 110.0, "p90": 120.0,
                      "dy": [12.0] * 10 + [12.0] * 4})
    per_var, scored = F.widening_table(d)
    assert "a" in per_var and "a" in per_var["a"] and per_var["b"]["unwidened"] == "chưa đủ số để nới dải"
    assert scored["rel"].iloc[0] == pytest.approx(abs(12 - 10) / 110)


def test_widening_only_leaves_engine_untouched(monkeypatch, tmp_path):
    """--widening-only chỉ ghi widening.json, train_residuals.csv và finalize.json; không gọi P.set_param (sửa engine/mechanisms)."""
    from calibration import params_io as P
    monkeypatch.setattr(P, "set_param", lambda *a, **k: (_ for _ in ()).throw(AssertionError("không được sửa engine")))
    monkeypatch.setattr(F.C, "OUT", tmp_path)
    monkeypatch.setattr(F.C, "ROOT", tmp_path)
    (tmp_path / "calibration").mkdir()
    d = pd.DataFrame({"var": ["a"] * 12, "lead": list(range(1, 7)) * 2, "snap": 100.0, "p10": 99.0, "p50": 110.0, "p90": 120.0, "dy": 13.0})

    class FakeEv:
        pass
    import calibration.evaluate as E
    monkeypatch.setattr(E, "RollingEvaluator", lambda: FakeEv())
    monkeypatch.setattr(F, "coverage", lambda ev, ov, runs=30: (0.2, {"a": 0.2}, d))
    assert F.main(["--widening-only"]) == 0
    import json
    art = json.loads((tmp_path / "calibration" / "widening.json").read_text(encoding="utf-8"))
    assert art["schema"] == "wsim-widening/0.3" and art["w"]["a"]["n"] == 12
    assert (tmp_path / "train_residuals.csv").is_file() and json.loads((tmp_path / "finalize.json").read_text(encoding="utf-8"))["widening_regenerated_only"]
