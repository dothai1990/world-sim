"""Nới dải theo từng biến: status.base.widened là cờ tổng (true chỉ khi mọi biến hiện ra đều được nới), widened_by_var theo biến; B2: bước 0 có chân trời 0."""
import json

import numpy as np
import pandas as pd

from compare.diff import compare_runs
from compare.load import Run
from compare.status import build_status, render_text
from compare_helpers import write_run
from engine import synth
from engine.loader import load_model
from engine.snapshot import load_snapshot
from scoring import widen as W


def _art(tmp_path, monkeypatch, w):
    p = tmp_path / "wid.json"
    p.write_text(json.dumps({"schema": "wsim-widening/0.3", "w": {v: {"a": a, "b": 0.0, "n": 20, "n_by_h": {}} for v, a in w.items()}}), encoding="utf-8")
    monkeypatch.setattr(W, "DEFAULT_PATH", p)


def _base_run(tmp_path, snap):
    run = tmp_path / "run"
    run.mkdir()
    (run / "summary.json").write_text(json.dumps({"run_id": "r", "model_fingerprint": load_model().fingerprint,
                                                  "snapshot": {"hash": snap.hash, "year": 1990}}), encoding="utf-8")
    rows = [(v, "region", snap.meta["region"], 90.0, 100.0, 110.0) for v in ("pop.total", "land.forest_frac")]
    pd.DataFrame({"var": [r[0] for r in rows], "level": [r[1] for r in rows], "unit_id": [r[2] for r in rows], "year_index": 1, "step": 12,
                  "p10": [r[3] for r in rows], "p50": [r[4] for r in rows], "p90": [r[5] for r in rows]}).to_parquet(run / "series.parquet", index=False)
    return run


def test_status_widened_is_per_variable_and_top_level_requires_all(tmp_path, monkeypatch):
    synth.make_snapshot(tmp_path / "s")
    d = tmp_path / "s" / synth.NAME
    snap = load_snapshot(d)
    run = _base_run(tmp_path, snap)
    _art(tmp_path, monkeypatch, {"land.forest_frac": 0.5})                    # chỉ rừng có w đã huấn luyện
    res = build_status(d, run)
    rows = {r["var"]: r for r in res["indicators"]}
    by = res["base"]["widened_by_var"]
    assert by["land.forest_frac"] is True and by["pop.total"] is False and set(by) == set(rows)
    assert res["base"]["widened"] is False                                    # không phải mọi biến hiện ra đều được nới
    assert rows["land.forest_frac"]["region"]["base_band"] == (50.0, 100.0, 150.0)   # nới: nửa độ rộng tối thiểu 0,5 x |p50|
    assert rows["pop.total"]["region"]["base_band"] == (90.0, 100.0, 110.0)         # biến chưa huấn luyện: giữ dải gốc, không nới mặc định
    assert "chưa được hiệu chỉnh" in render_text(res) and "Số dân" in render_text(res).split("chưa được hiệu chỉnh")[1]
    # mọi biến hiện ra đều có w: cờ tổng true
    _art(tmp_path, monkeypatch, {v: 0.5 for v in by})
    assert build_status(d, run)["base"]["widened"] is True
    # tắt nới: không biến nào được nới
    off = build_status(d, run, widen=False)["base"]
    assert off["widened"] is False and not any(off["widened_by_var"].values())
    # không có artefact: không biến nào được nới
    monkeypatch.setattr(W, "DEFAULT_PATH", tmp_path / "khong-co.json")
    none = build_status(d, run)["base"]
    assert none["widened"] is False and not any(none["widened_by_var"].values())


def test_widen_has_zero_width_at_step_zero_and_widens_later(tmp_path, monkeypatch):
    """B2: với --widen, bước 0 có chân trời 0 nên dải bằng 0 ở t=0 vẫn bằng 0; các bước sau bị nới."""
    T, R = 25, 5
    pop = np.full((T, R), 1000.0)
    pop[1:] += np.arange(R) * 10.0                                         # các lần chạy toả ra từ bước 1; bước 0 giống hệt nhau
    kw = dict(region={"pop.total": pop}, province={"pop.total": np.stack([pop * 0.6, pop * 0.4], axis=2)}, stop_step=24, interventions=[])
    b = write_run(tmp_path / "base", run_id="base00000000", **kw)
    n = write_run(tmp_path / "branch", run_id="branch000000", **kw)
    _art(tmp_path, monkeypatch, {"pop.total": 0.1})
    res, _ = compare_runs(Run(b), Run(n), widen=True)
    tl = {t["var"]: t for t in res["timeline"]}["pop.total"]
    for side in ("base", "branch"):
        band = tl["region"][side]
        assert tl["steps"][0] == 0 and band["p10"][0] == band["p50"][0] == band["p90"][0] == 1000.0      # bước 0: dải rộng 0
        assert band["p50"][1] - band["p10"][1] >= 0.1 * band["p50"][1] - 1e-6                            # bước 1 (chân trời 1): đã nới
        assert band["p50"][13] - band["p10"][13] >= 0.1 * band["p50"][13] - 1e-6                           # chân trời 2: b = 0 nên cùng w
    assert res["widened_bands"] is True
    res0, _ = compare_runs(Run(b), Run(n))                                                              # mặc định không nới
    t0 = {t["var"]: t for t in res0["timeline"]}["pop.total"]
    assert t0["region"]["base"]["p90"][1] - t0["region"]["base"]["p10"][1] < 100


def test_factor_zero_at_lead_zero_and_negative():
    art = {"schema": "wsim-widening/0.3", "w": {"v": {"a": 0.2, "b": 0.5, "n": 9, "n_by_h": {}}}}
    assert W.factor(art, "v", 0) == 0.0 and W.factor(art, "v", -3) == 0.0
    assert W.factor(art, "v", 4) == 0.2 * 4 ** 0.5
    lead = np.array([0, 1, 2])
    lo, _, hi = W.apply(np.full(3, 100.0), np.full(3, 100.0), np.full(3, 100.0), "v", lead, art)
    assert hi[0] - lo[0] == 0 and hi[1] - lo[1] > 0 and hi[2] > hi[1]
