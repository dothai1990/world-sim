import numpy as np
import pandas as pd

from engine.rng import derive_seed
from engine.runner import run_simulation
from engine_helpers import make_compiled, quiet_opts, rec


def compiled():
    return make_compiled([
        {"step": 0, "var": "price.coffee", "op": "series", "target": "WORLD", "series": [[0, 1.5], [24, 3.0]], "interp": "linear"},
        rec("policy.migration_freedom", "set", value=0.8)])


def test_seed_is_function_of_snapshot_fingerprint_and_index_only():
    base = derive_seed("snap", "fp", 0)
    assert base == derive_seed("snap", "fp", 0)
    assert base != derive_seed("snap", "fp", 1)
    assert base != derive_seed("snap2", "fp", 0)
    assert base != derive_seed("snap", "fp2", 0)


def test_bit_identical_rerun(snap_root, tmp_path):
    a = run_simulation(compiled(), snap_root, runs=4, until=30, out_dir=tmp_path / "a", options=quiet_opts())
    b = run_simulation(compiled(), snap_root, runs=4, until=30, out_dir=tmp_path / "b", options=quiet_opts())
    for k, arr in a["_sim"]["state"].v.items():
        assert np.array_equal(arr, b["_sim"]["state"].v[k]), k
    for f in ("series.parquet", "events.parquet"):
        pd.testing.assert_frame_equal(pd.read_parquet(tmp_path / "a" / f), pd.read_parquet(tmp_path / "b" / f))
    assert a["seeds"] == b["seeds"]


def test_run_i_independent_of_ensemble_size(snap_root):
    a = run_simulation(compiled(), snap_root, runs=3, until=24, options=quiet_opts())
    b = run_simulation(compiled(), snap_root, runs=5, until=24, options=quiet_opts())
    for k in ("pop.total", "land.coffee_ha", "hidden.tension"):
        assert np.array_equal(a["_sim"]["state"].v[k], b["_sim"]["state"].v[k][:3]), k


def test_same_snapshot_different_input_hash_shares_seeds_but_not_run_dir(snap_root):
    a = run_simulation(make_compiled([], salt="h1"), snap_root, runs=3, until=24, options=quiet_opts())
    b = run_simulation(make_compiled([], salt="h2"), snap_root, runs=3, until=24, options=quiet_opts())
    assert a["seeds"] == b["seeds"]                       # D16: seed không gồm hash đầu vào
    assert a["run_id"] != b["run_id"]                     # nhưng thư mục kết quả vẫn tách theo đầu vào
    assert np.array_equal(a["_sim"]["state"].v["pop.total"], b["_sim"]["state"].v["pop.total"])


def test_common_random_numbers_late_intervention_leaves_earlier_steps_bit_identical(snap_root, tmp_path):
    base = make_compiled([rec("policy.migration_freedom", "set", value=0.8)])
    late = make_compiled([rec("policy.migration_freedom", "set", value=0.8),
                          {"step": 60, "var": "price.coffee", "op": "scale", "target": "WORLD", "value": 1.5, "duration": None}])
    assert base["hash"] != late["hash"]
    a = run_simulation(base, snap_root, runs=4, until=72, out_dir=tmp_path / "a", options=quiet_opts())
    b = run_simulation(late, snap_root, runs=4, until=72, out_dir=tmp_path / "b", options=quiet_opts())
    from engine import members
    ma, aa = members.load(tmp_path / "a" / "members.npz")
    mb, ab = members.load(tmp_path / "b" / "members.npz")
    assert set(aa) == set(ab) and aa
    for key in aa:
        level, _ = key.split("|", 1)
        steps = np.array(ma["steps"][level])
        early = steps < 60
        assert early.any()
        assert np.array_equal(aa[key][early], ab[key][early]), key        # từng bit, mọi biến, mọi cấp
    # sau bước 60 thì phải lệch (thật sự có tác động)
    ca, cb = aa["region|land.coffee_ha"], ab["region|land.coffee_ha"]
    assert not np.array_equal(ca[-1], cb[-1])
    pa = pd.read_parquet(tmp_path / "a" / "events.parquet")
    pb = pd.read_parquet(tmp_path / "b" / "events.parquet")
    pd.testing.assert_frame_equal(pa[pa.step < 60].reset_index(drop=True), pb[pb.step < 60].reset_index(drop=True))


def test_streams_are_independent_of_other_mechanisms_draws():
    from engine.rng import Streams
    s = Streams([11, 22])
    a = s.for_mech("land.conversion", 5).normal(3)
    s.for_mech("event.unrest", 5).random(1000)           # cơ chế khác lấy nhiều số cũng không ảnh hưởng
    b = Streams([11, 22]).for_mech("land.conversion", 5).normal(3)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, s.for_mech("land.conversion", 6).normal(3))
    assert not np.array_equal(a, s.for_mech("event.unrest", 5).normal(3))
    assert np.array_equal(Streams([11]).param_uniform("m", "k"), Streams([11, 22]).param_uniform("m", "k")[:1])


def test_members_file(snap_root, tmp_path, layout):
    out = tmp_path / "m"
    run_simulation(compiled(), snap_root, runs=3, until=30, out_dir=out, options=quiet_opts())
    from engine import members
    meta, arr = members.load(out / "members.npz")
    assert meta["runs"] == 3 and meta["stop_step"] == 30 and meta["dtype"] == "float32"
    assert all(a.dtype == np.float32 for a in arr.values())
    assert meta["steps"]["region"] == list(range(31)) and meta["steps"]["cell"] == [0, 12, 24]
    assert arr["region|pop.total"].shape == (31, 3)
    assert arr["cell|pop.total"].shape == (3, 3, layout.N)
    assert arr["province|pop.group"].shape == (31, 3, layout.P, layout.G)
    assert arr["region|pop.group"].shape == (31, 3, layout.G)
    assert np.allclose(arr["region|pop.group"].sum(axis=2), arr["region|pop.total"], rtol=1e-5)
    assert meta["interventions"] == compiled()["interventions"]


def test_outputs_per_contract(snap_root, tmp_path):
    out = tmp_path / "o"
    run_simulation(compiled(), snap_root, runs=3, until=24, out_dir=out, options=quiet_opts())
    assert {p.name for p in out.iterdir()} == {"summary.json", "series.parquet", "events.parquet", "checkpoint.npz", "members.npz"}
    s = pd.read_parquet(out / "series.parquet")
    assert {"var", "level", "unit_id", "year_index", "step", "p10", "p50", "p90"} <= set(s.columns)
    assert set(s["year_index"]) == {0, 1, 2}
    assert (s["p10"] <= s["p50"] + 1e-9).all() and (s["p50"] <= s["p90"] + 1e-9).all()
    assert {"cell", "province", "region", "world"} <= set(s["level"])


def test_levers_change_outcomes(snap_root):
    base = run_simulation(make_compiled([]), snap_root, runs=3, until=36, options=quiet_opts(), )
    hi = run_simulation(make_compiled([{"step": 0, "var": "price.coffee", "op": "set", "target": "WORLD", "value": 4.0, "duration": None}]),
                        snap_root, runs=3, until=36, options=quiet_opts())
    assert hi["_sim"]["state"].v["land.coffee_ha"].sum() > base["_sim"]["state"].v["land.coffee_ha"].sum()
    # bảo vệ rừng làm mất rừng ít hơn
    prot = run_simulation(make_compiled([rec("policy.forest_protection", "set", value=1.0)]), snap_root, runs=3, until=36, options=quiet_opts())
    assert prot["_sim"]["state"].v["land.forest_frac"].mean() > base["_sim"]["state"].v["land.forest_frac"].mean()


def test_invariants(snap_root, layout):
    s = run_simulation(compiled(), snap_root, runs=4, until=48, options=quiet_opts())
    v = s["_sim"]["state"].v
    assert np.allclose(v["pop.group_share"].sum(axis=2), 1.0, atol=1e-9)
    assert np.allclose(v["pop.group_share"][:, :, layout.kinh_idx], v["pop.kinh_share"], atol=1e-9)
    assert (v["land.forest_frac"] + v["land.crop_frac"] <= 1 + 1e-9).all()
    assert (v["land.coffee_ha"] <= v["land.crop_frac"] * layout.area_ha + 1e-6).all()
    assert np.isfinite(v["hidden.tension"]).all()


def test_summary_has_three_hashes_and_run_folder_is_combined(snap_root, tmp_path):
    import json
    from engine.hashing import run_id
    c = compiled()
    s = run_simulation(c, snap_root, runs=2, until=2, out_root=tmp_path, options=quiet_opts())
    d = json.loads((tmp_path / s["run_id"] / "summary.json").read_text(encoding="utf-8"))
    assert d["input_hash"] == c["hash"] and len(d["model_fingerprint"]) == 64 and len(d["snapshot"]["hash"]) == 64
    assert d["run_id"] == run_id(d["input_hash"], d["snapshot"]["hash"], d["model_fingerprint"], d["runs"], d["options"])
    assert (tmp_path / d["run_id"]).is_dir()


def test_changed_model_changes_seed_and_folder(snap_root, tmp_path, model):
    import copy
    a = run_simulation(compiled(), snap_root, runs=2, until=2, options=quiet_opts())
    m2 = copy.copy(model)
    m2.fingerprint = "x" * 64
    b = run_simulation(compiled(), snap_root, runs=2, until=2, options=quiet_opts(), model=m2)
    assert a["seeds"] != b["seeds"] and a["run_id"] != b["run_id"]


def test_fingerprint_covers_all_files(tmp_path):
    import shutil
    from engine.loader import HERE, load_model
    v, m = tmp_path / "vars", tmp_path / "mechanisms"
    shutil.copytree(HERE / "vars", v)
    shutil.copytree(HERE / "mechanisms", m, ignore=shutil.ignore_patterns("__pycache__"))
    f1 = load_model(v, m).fingerprint
    assert f1 == load_model(HERE / "vars", HERE / "mechanisms").fingerprint
    (v / "hidden_tension.yaml").write_text((v / "hidden_tension.yaml").read_text(encoding="utf-8") + "# x\n", encoding="utf-8")
    assert load_model(v, m).fingerprint != f1


def test_tampered_input_hash_is_refused(snap_root):
    import pytest
    from engine.errors import EngineError
    c = compiled()
    c["interventions"][1]["value"] = 0.1                 # sửa tay mà không tính lại hash
    with pytest.raises(EngineError, match="mã kiểm tra không khớp"):
        run_simulation(c, snap_root, runs=2, until=2, options=quiet_opts())


def test_hash_matches_input_compiler():
    import json
    from engine_helpers import EXAMPLE
    from engine.hashing import input_hash
    c = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    assert input_hash(c) == c["hash"]


def test_run_id_includes_runs_and_fixed_params_and_stop_options(snap_root):
    a = run_simulation(compiled(), snap_root, runs=2, until=2, options=quiet_opts())
    b = run_simulation(compiled(), snap_root, runs=3, until=2, options=quiet_opts())
    c = run_simulation(compiled(), snap_root, runs=2, until=2, options=quiet_opts(sample_params=False))
    d = run_simulation(compiled(), snap_root, runs=2, until=2, options=quiet_opts(max_spread=5.0))
    assert len({a["run_id"], b["run_id"], c["run_id"], d["run_id"]}) == 4
    assert a["options"]["sample_params"] is True and c["options"]["sample_params"] is False


def test_params_hash_in_summary_and_members_and_same_for_two_inputs(snap_root, tmp_path):
    from engine import members
    a = run_simulation(make_compiled([], salt="x"), snap_root, runs=3, until=2, out_dir=tmp_path / "a", options=quiet_opts())
    b = run_simulation(make_compiled([rec("policy.migration_freedom", "set", value=0.8)]), snap_root, runs=3, until=2,
                       out_dir=tmp_path / "b", options=quiet_opts())
    assert a["params_hash"] == b["params_hash"] and len(a["params_hash"]) == 64
    assert members.load(tmp_path / "a" / "members.npz")[0]["params_hash"] == a["params_hash"]
    c = run_simulation(make_compiled([]), snap_root, runs=3, until=2, options=quiet_opts(sample_params=False))
    assert c["params_hash"] != a["params_hash"]


def test_exogenous_weather_is_bit_identical_after_intervention(snap_root, tmp_path):
    from engine import members
    base = make_compiled([])
    late = make_compiled([{"step": 12, "var": "price.coffee", "op": "scale", "target": "WORLD", "value": 2.0, "duration": None},
                          rec("policy.migration_freedom", "set", step=12, value=0.9)])
    run_simulation(base, snap_root, runs=3, until=48, out_dir=tmp_path / "a", options=quiet_opts())
    run_simulation(late, snap_root, runs=3, until=48, out_dir=tmp_path / "b", options=quiet_opts())
    _, aa = members.load(tmp_path / "a" / "members.npz")
    _, ab = members.load(tmp_path / "b" / "members.npz")
    assert np.array_equal(aa["region|clim.precip_anom"], ab["region|clim.precip_anom"])     # mọi bước, cả sau lúc can thiệp
    assert np.array_equal(aa["cell|clim.precip_anom"], ab["cell|clim.precip_anom"])
    assert not np.array_equal(aa["region|land.coffee_ha"], ab["region|land.coffee_ha"])      # còn can thiệp thì có tác động thật


def test_tiny_perturbation_leaves_event_sets_identical(snap_root, tmp_path):
    base = make_compiled([{"step": 0, "var": "price.coffee", "op": "scale", "target": "WORLD", "value": 1.0, "duration": None}])
    pert = make_compiled([{"step": 0, "var": "price.coffee", "op": "scale", "target": "WORLD", "value": 1.0 + 1e-9, "duration": None}])
    run_simulation(base, snap_root, runs=4, until=60, out_dir=tmp_path / "a", options=quiet_opts())
    run_simulation(pert, snap_root, runs=4, until=60, out_dir=tmp_path / "b", options=quiet_opts())
    cols = ["run", "step", "unit_id", "kind"]
    ea = pd.read_parquet(tmp_path / "a" / "events.parquet")[cols].sort_values(cols).reset_index(drop=True)
    eb = pd.read_parquet(tmp_path / "b" / "events.parquet")[cols].sort_values(cols).reset_index(drop=True)
    assert len(ea) > 0
    pd.testing.assert_frame_equal(ea, eb)


def test_overwriting_a_run_dir_removes_stale_compare_and_score_files(snap_root, tmp_path):
    out = tmp_path / "o"
    out.mkdir()
    for n in ("compare-abc.json", "compare-abc.md", "score.md", "score.json"):
        (out / n).write_text("cu", encoding="utf-8")
    (out / "ghi-chu.txt").write_text("giữ", encoding="utf-8")
    run_simulation(compiled(), snap_root, runs=2, until=2, out_dir=out, options=quiet_opts())
    assert not list(out.glob("compare-*")) and not list(out.glob("score.*")) and (out / "ghi-chu.txt").exists()
