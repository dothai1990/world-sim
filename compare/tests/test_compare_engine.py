"""So nhánh trên kết quả thật của engine (ảnh chụp giả lập, ít lần chạy, chân trời ngắn): không có số dựng tay nào."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine" / "tests"))      # dùng lại make_compiled, quiet_opts của test engine

from compare import CompareError  # noqa: E402
from compare.diff import compare_runs, main  # noqa: E402
from compare.load import Run  # noqa: E402
from engine import synth  # noqa: E402
from engine.runner import run_simulation  # noqa: E402
from engine_helpers import make_compiled, quiet_opts  # noqa: E402

STEP = 12


def lever(value):
    return {"step": STEP, "var": "price.coffee", "op": "scale", "target": "WORLD", "value": value, "duration": None}


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    snap_root = tmp_path_factory.mktemp("snap")
    synth.make_snapshot(snap_root)
    out = tmp_path_factory.mktemp("runs")
    kw = dict(runs=4, until=36)
    run_simulation(make_compiled([]), snap_root, out_dir=out / "base", options=quiet_opts(), **kw)
    run_simulation(make_compiled([lever(2.0)]), snap_root, out_dir=out / "branch", options=quiet_opts(), **kw)
    run_simulation(make_compiled([lever(2.0)]), snap_root, out_dir=out / "fixed", options=quiet_opts(sample_params=False), **kw)
    return out


def test_compare_on_real_engine_runs(runs):
    res, _ = compare_runs(Run(runs / "base"), Run(runs / "branch"))
    assert res["common_step"] == 36 and res["last_year_step"] == 36
    assert [(m["step"], m["var"]) for m in res["marks"]] == [(STEP, "price.coffee")]
    order = {o["var"]: o for o in res["chain"]["order"]}
    assert order["price.coffee"]["root"] and order["price.coffee"]["step"] == STEP + 1       # bước nhập k -> bản ghi k+1
    assert order["econ.coffee_income"]["step"] >= STEP + 1 and "econ.coffee_income" in {e["to"] for e in res["chain"]["edges"]}
    # mọi nút đều được in trong md
    from compare.report import chain_lines, render_md
    lines, loose = chain_lines(res["chain"])
    md = render_md(res)
    for o in res["chain"]["order"]:
        assert o["label"] in md
    # trước lúc nhập thì giống hệt: dòng thời gian trùng nhau ở mọi biến tới bước nhập
    for t in res["timeline"]:
        for k in ("p10", "p50", "p90"):
            assert t["region"]["base"][k][:STEP + 1] == t["region"]["branch"][k][:STEP + 1]
    inc = {c["var"]: c for c in res["indicators"]}["econ.coffee_income"]["region"]["last"]
    assert inc["d_p50"] > 0 and inc["same"] == 4 and inc["clear"]


def test_cli_on_real_runs_writes_files(runs, capsys):
    assert main([str(runs / "base"), str(runs / "branch")]) == 0
    rid = json.loads((runs / "base" / "summary.json").read_text(encoding="utf-8"))["run_id"]
    for name in (f"compare-{rid}.json", f"compare-{rid}.md", f"compare-{rid}-map.parquet"):
        assert (runs / "branch" / name).is_file()
    assert "Chuỗi lan truyền" in capsys.readouterr().out


def test_real_runs_with_different_parameter_sampling_are_refused(runs, capsys):
    with pytest.raises(CompareError, match="bộ tham số"):
        compare_runs(Run(runs / "base"), Run(runs / "fixed"))
    assert main([str(runs / "base"), str(runs / "fixed")]) == 1
    assert "bộ tham số" in capsys.readouterr().err
