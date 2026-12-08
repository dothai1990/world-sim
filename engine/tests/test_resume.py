import numpy as np
import pandas as pd
import pytest

from engine.errors import EngineError
from engine.hashing import input_hash
from engine.runner import run_simulation
from engine_helpers import make_compiled, quiet_opts, rec


def base():
    return make_compiled([
        {"step": 0, "var": "price.coffee", "op": "series", "target": "WORLD", "series": [[0, 1.5], [24, 3.0]], "interp": "linear"},
        rec("policy.migration_freedom", "set", value=0.8)])


def test_resume_equals_straight_run(snap_root, tmp_path):
    straight = run_simulation(base(), snap_root, runs=4, until=48, out_dir=tmp_path / "s", options=quiet_opts())
    run_simulation(base(), snap_root, runs=4, until=24, out_dir=tmp_path / "p", options=quiet_opts())
    resumed = run_simulation(base(), snap_root, until=48, out_dir=tmp_path / "r", resume=tmp_path / "p" / "checkpoint.npz",
                             options=quiet_opts())
    assert resumed["start_step"] == 24 and resumed["stop_step"] == 48
    for k, arr in straight["_sim"]["state"].v.items():
        assert np.array_equal(arr, resumed["_sim"]["state"].v[k]), k
    pd.testing.assert_frame_equal(pd.read_parquet(tmp_path / "s" / "series.parquet"), pd.read_parquet(tmp_path / "r" / "series.parquet"))
    pd.testing.assert_frame_equal(pd.read_parquet(tmp_path / "s" / "events.parquet"), pd.read_parquet(tmp_path / "r" / "events.parquet"))
    from engine import members
    (ms, a_s), (mr, a_r) = members.load(tmp_path / "s" / "members.npz"), members.load(tmp_path / "r" / "members.npz")
    assert ms["steps"] == mr["steps"] and set(a_s) == set(a_r)
    for k in a_s:
        assert np.array_equal(a_s[k], a_r[k]), k


def test_resume_new_branch_diverges_only_after(snap_root, tmp_path):
    run_simulation(base(), snap_root, runs=4, until=24, out_dir=tmp_path / "p", options=quiet_opts())
    branch = base()
    branch["interventions"].append({"step": 30, "var": "price.coffee", "op": "set", "target": "WORLD", "value": 0.8, "duration": None})
    branch["salt"] = "nhanh2"
    branch["hash"] = input_hash(branch)
    a = run_simulation(base(), snap_root, until=48, resume=tmp_path / "p" / "checkpoint.npz", options=quiet_opts())
    b = run_simulation(branch, snap_root, until=48, out_dir=tmp_path / "b", resume=tmp_path / "p" / "checkpoint.npz", options=quiet_opts())
    assert not np.array_equal(a["_sim"]["state"].v["land.coffee_ha"], b["_sim"]["state"].v["land.coffee_ha"])
    # phần trước bước 24 giống hệt (series của nhánh mang theo lịch sử từ điểm dừng)
    s = pd.read_parquet(tmp_path / "b" / "series.parquet")
    assert s["step"].min() == 0 and s["step"].max() == 48
    assert b["resumed_from"]["step"] == 24


def test_resume_rejects_changed_past(snap_root, tmp_path):
    run_simulation(base(), snap_root, runs=3, until=24, out_dir=tmp_path / "p", options=quiet_opts())
    changed = base()
    changed["interventions"][1]["value"] = 0.1            # sửa thao tác ở bước 0, đã chạy xong
    changed["hash"] = input_hash(changed)
    with pytest.raises(EngineError, match="phần đã chạy xong"):
        run_simulation(changed, snap_root, until=48, resume=tmp_path / "p" / "checkpoint.npz", options=quiet_opts())


def test_resume_checks(snap_root, tmp_path):
    run_simulation(base(), snap_root, runs=3, until=24, out_dir=tmp_path / "p", options=quiet_opts())
    ck = tmp_path / "p" / "checkpoint.npz"
    with pytest.raises(EngineError, match="lớn hơn bước đã chạy"):
        run_simulation(base(), snap_root, until=24, resume=ck, options=quiet_opts())
    with pytest.raises(EngineError, match="3 lần chạy"):
        run_simulation(base(), snap_root, runs=5, until=30, resume=ck, options=quiet_opts())
    with pytest.raises(EngineError, match="checkpoint"):
        run_simulation(base(), snap_root, until=30, resume=tmp_path / "khong-co.pkl", options=quiet_opts())


def test_mid_year_stop_then_resume_equals_straight_series(snap_root, tmp_path):
    run_simulation(base(), snap_root, runs=3, until=30, out_dir=tmp_path / "p", options=quiet_opts())   # dừng giữa năm
    run_simulation(base(), snap_root, until=48, out_dir=tmp_path / "r", resume=tmp_path / "p" / "checkpoint.npz", options=quiet_opts())
    run_simulation(base(), snap_root, runs=3, until=48, out_dir=tmp_path / "s", options=quiet_opts())
    r = pd.read_parquet(tmp_path / "r" / "series.parquet")
    pd.testing.assert_frame_equal(pd.read_parquet(tmp_path / "s" / "series.parquet"), r)
    assert not r.duplicated(["var", "unit_id", "year_index"]).any()
    assert not pd.read_parquet(tmp_path / "p" / "series.parquet").duplicated(["var", "unit_id", "year_index"]).any()


def test_checkpoint_is_not_pickle_and_writes_are_atomic(snap_root, tmp_path):
    import zipfile
    out = tmp_path / "p"
    run_simulation(base(), snap_root, runs=2, until=6, out_dir=out, options=quiet_opts())
    assert not list(out.glob("*.tmp")) and not list(out.glob("*.pkl"))
    z = np.load(out / "checkpoint.npz", allow_pickle=False)          # nạp được mà không cần pickle
    assert all(z[k].dtype != object for k in z.files)
    assert zipfile.is_zipfile(out / "checkpoint.npz")


def test_failed_write_leaves_no_partial_file(tmp_path):
    from engine.checkpoint import atomic_write
    target = tmp_path / "x.bin"
    target.write_bytes(b"cu")

    def bad(f):
        f.write(b"do dang")
        raise RuntimeError("hong")
    with pytest.raises(RuntimeError):
        atomic_write(target, bad)
    assert target.read_bytes() == b"cu" and not list(tmp_path.glob("*.tmp"))


def test_resume_keeps_stored_options_and_says_so_when_they_differ(snap_root, tmp_path):
    run_simulation(base(), snap_root, runs=3, until=24, out_dir=tmp_path / "p", options=quiet_opts(sample_params=False, max_spread=7.0))
    ck = tmp_path / "p" / "checkpoint.npz"
    same = run_simulation(base(), snap_root, until=30, resume=ck, options=quiet_opts(sample_params=False, max_spread=7.0))
    assert same["params_sampled"] is False and same["options"]["max_spread"] == 7.0
    assert not any("đã lưu" in n for n in same["notes"])
    diff = run_simulation(base(), snap_root, until=30, resume=ck, options=quiet_opts(sample_params=True, max_spread=9.0))
    assert diff["params_sampled"] is False and diff["options"]["max_spread"] == 7.0       # giữ giá trị đã lưu
    assert any("max_spread" in n and "đã lưu" in n for n in diff["notes"])
    assert any("sample_params" in n for n in diff["notes"])
    unspecified = run_simulation(base(), snap_root, until=30, resume=ck, options=quiet_opts(sample_params=False, max_spread=None))
    assert not any("max_spread" in n for n in unspecified["notes"])
    assert same["run_id"] == diff["run_id"] == unspecified["run_id"]                       # cùng tuỳ chọn đã lưu thì cùng mã
