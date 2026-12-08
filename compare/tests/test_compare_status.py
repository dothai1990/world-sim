import json

import pandas as pd
import pytest

from compare import CompareError
from compare.status import CONF_LABEL, build_status, lowest_conf, main
from engine import synth
from engine.snapshot import load_snapshot


@pytest.fixture(scope="module")
def snap_root(tmp_path_factory):
    root = tmp_path_factory.mktemp("snaps")
    synth.make_snapshot(root)
    return root


def test_lowest_conf_and_labels():
    assert lowest_conf(pd.Series(["green", "yellow", "green"])) == "yellow"
    assert lowest_conf(pd.Series(["green", "grey", "yellow"])) == "grey"
    assert lowest_conf(pd.Series([], dtype=object)) is None
    assert CONF_LABEL == {"green": "đo được", "yellow": "gián tiếp", "grey": "suy luận"}


def test_status_values_match_hand_aggregates(snap_root):
    d = snap_root / synth.NAME
    res = build_status(d)
    snap = load_snapshot(d)
    rows = {r["var"]: r for r in res["indicators"]}
    assert rows["pop.total"]["region"]["value"] == pytest.approx(snap.cells["pop.total"].sum(), rel=1e-5)
    p = snap.cells[snap.cells["province_id"] == "VN.DAK_LAK"]
    assert rows["pop.total"]["provinces"]["VN.DAK_LAK"]["value"] == pytest.approx(p["pop.total"].sum(), rel=1e-5)
    # rừng: trung bình theo diện tích; Kinh: trung bình theo số dân
    assert rows["land.forest_frac"]["region"]["value"] == pytest.approx((snap.cells["land.forest_frac"] * snap.cells["area_km2"]).sum() / snap.cells["area_km2"].sum(), rel=1e-4)
    assert rows["pop.kinh_share"]["region"]["value"] == pytest.approx((snap.cells["pop.kinh_share"] * snap.cells["pop.total"]).sum() / snap.cells["pop.total"].sum(), rel=1e-4)
    assert rows["pop.total"]["region"]["conf"] == lowest_conf(snap.cells["pop.total__conf"])
    missing = {m["var"] for m in res["missing"]}
    assert {"hidden.tension", "econ.coffee_income", "event.unrest_p12"} <= missing and "pop.total" not in missing


def test_status_cli_writes_json_outside_snapshot_and_prints_table(snap_root, tmp_path, capsys):
    d = snap_root / synth.NAME
    before = sorted(p.name for p in d.iterdir())
    out = tmp_path / "s" / "status.json"
    assert main([str(d), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert sorted(p.name for p in d.iterdir()) == before                            # không đụng vào thư mục ảnh chụp (hash)
    js = json.loads(out.read_text(encoding="utf-8"))
    assert js["schema"] == "wsim-status/0.1" and js["snapshot"]["hash"]
    assert "Số dân" in text and "Cả vùng" in text and "Tây Nguyên" in text
    assert any(w in text for w in ("đo được", "gián tiếp", "suy luận")) and "pop.total" not in text


def test_status_with_base_run_needs_same_snapshot(snap_root, tmp_path):
    d = snap_root / synth.NAME
    run = tmp_path / "run"
    run.mkdir()
    (run / "summary.json").write_text(json.dumps({"run_id": "r", "snapshot": {"hash": "khac", "year": 1990}}), encoding="utf-8")
    pd.DataFrame({"var": ["pop.total"], "level": ["region"], "unit_id": ["REG"], "year_index": [1], "step": [12],
                  "p10": [1.0], "p50": [2.0], "p90": [3.0]}).to_parquet(run / "series.parquet", index=False)
    with pytest.raises(CompareError, match="ảnh chụp khác"):
        build_status(d, run)
    snap = load_snapshot(d)
    (run / "summary.json").write_text(json.dumps({"run_id": "r", "model_fingerprint": "cu", "snapshot": {"hash": snap.hash, "year": 1990}}), encoding="utf-8")
    with pytest.raises(CompareError, match="dấu vân tay mô hình"):
        build_status(d, run)
    from engine.loader import load_model
    (run / "summary.json").write_text(json.dumps({"run_id": "r", "model_fingerprint": load_model().fingerprint,
                                                  "snapshot": {"hash": snap.hash, "year": 1990}}), encoding="utf-8")
    pd.DataFrame({"var": ["pop.total", "pop.total"], "level": ["region", "province"], "unit_id": [snap.meta["region"], "VN.DAK_LAK"],
                  "year_index": [1, 1], "step": [12, 12], "p10": [1.0, 5.0], "p50": [2.0, 6.0], "p90": [3.0, 7.0]}).to_parquet(run / "series.parquet", index=False)
    res = build_status(d, run)
    rows = {r["var"]: r for r in res["indicators"]}
    assert res["base"]["step"] == 12 and res["base"]["year_end"] == 1990
    assert rows["pop.total"]["region"]["base_band"] == (1.0, 2.0, 3.0)
    assert rows["pop.total"]["provinces"]["VN.DAK_LAK"]["base_band"] == (5.0, 6.0, 7.0)
    assert rows["land.forest_frac"]["region"]["base_band"] is None
