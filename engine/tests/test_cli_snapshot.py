import json
import shutil

import pandas as pd
import pytest

from engine import synth
from engine.errors import EngineError
from engine.run import main
from engine.runner import run_simulation
from engine.snapshot import compute_hash, load_snapshot
from engine_helpers import EXAMPLE, SNAP, make_compiled, quiet_opts


def test_synth_is_contract_compliant(snap_root):
    d = snap_root / SNAP
    snap = load_snapshot(d)
    c = snap.cells
    assert 600 <= len(c) <= 900
    assert set(c["province_id"]) == {"VN.GIA_LAI_KON_TUM", "VN.DAK_LAK", "VN.LAM_DONG"}
    # cell_id theo công thức hợp đồng, lat/lon là góc tây-nam
    for _, r in c.head(50).iterrows():
        li, lo = int((r["lat"] + 90) * 10 + 1e-6), int((r["lon"] + 180) * 10 + 1e-6)
        assert r["cell_id"] == f"c{li}_{lo}"
    for v in ("pop.total", "pop.kinh_share", "land.forest_frac", "land.crop_frac", "land.coffee_ha",
              "land.coffee_suit", "clim.precip_anom"):
        assert v in c.columns and c[v + "__conf"].isin(["green", "yellow", "grey"]).all()
    g = snap.groups.groupby("cell_id")["pop_share"].sum()
    assert (g - 1).abs().max() < 1e-6
    assert set(snap.groups["ethnic_id"]) == set(synth.ETH)
    assert snap.meta["hash"] == compute_hash(d)
    assert snap.world["price.coffee"] > 0


def test_synth_deterministic(tmp_path):
    a = synth.make_snapshot(tmp_path / "a")
    b = synth.make_snapshot(tmp_path / "b")
    assert (a / "meta.json").read_bytes() == (b / "meta.json").read_bytes()
    assert (a / "cells.parquet").read_bytes() == (b / "cells.parquet").read_bytes()


def test_snapshot_hash_mismatch_is_rejected(snap_root, tmp_path):
    root = tmp_path / "snaps"
    shutil.copytree(snap_root, root)
    w = root / SNAP / "world.json"
    w.write_text(w.read_text(encoding="utf-8").replace("1.5", "9.5"), encoding="utf-8")
    with pytest.raises(EngineError, match="mã kiểm tra"):
        run_simulation(make_compiled([]), root, runs=2, until=2, options=quiet_opts())


def test_missing_snapshot(tmp_path):
    with pytest.raises(EngineError, match="Không thấy ảnh chụp"):
        run_simulation(make_compiled([]), tmp_path, runs=2, until=2, options=quiet_opts())


def test_cli_writes_outputs_and_vietnamese_messages(snap_root, tmp_path, capsys):
    out = tmp_path / "out"
    code = main([str(EXAMPLE), "--snapshots", str(snap_root), "--runs", "3", "--until", "13", "--out", str(out), "--quiet",
                 "--max-spread", "1000"])
    txt = capsys.readouterr().out
    assert code == 0
    assert "Đã chạy 3 lần" in txt and "Chưa dùng" in txt
    assert "!" not in txt
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert s["stop_step"] in (13,) or s["stop_reason"] in ("branch", "spread")
    assert [u["var"] for u in s["unused_levers"]] == ["flow.aid"]


def test_cli_error_is_one_vietnamese_sentence(tmp_path, capsys):
    code = main([str(tmp_path / "khong-co.json"), "--snapshots", str(tmp_path)])
    err = capsys.readouterr().err
    assert code == 1 and err.strip().endswith(".") and "\n" not in err.strip() and "!" not in err
