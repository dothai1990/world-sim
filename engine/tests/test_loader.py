import shutil
from pathlib import Path

import pytest

from engine.errors import EngineError
from engine.loader import HERE, load_model


@pytest.fixture
def dirs(tmp_path):
    v, m = tmp_path / "vars", tmp_path / "mechanisms"
    shutil.copytree(HERE / "vars", v)
    shutil.copytree(HERE / "mechanisms", m, ignore=shutil.ignore_patterns("__pycache__"))
    return v, m


def edit(path, old, new):
    t = Path(path).read_text(encoding="utf-8")
    assert old in t
    Path(path).write_text(t.replace(old, new), encoding="utf-8")


def test_real_model_loads_and_orders(model):
    assert len(model.mechs) == 9
    o = model.order
    assert o.index("econ.coffee_income") < o.index("land.coffee_expansion") < o.index("land.conversion")
    assert o.index("land.conversion") < o.index("hidden.land_loss_minority") < o.index("hidden.tension")
    assert o.index("hidden.tension") < o.index("event.unrest")
    assert model.notes == []                                  # mọi vòng lặp đều đã khai báo reads_prev


def test_state_var_without_writer(dirs):
    v, m = dirs
    (m / "econ_coffee_income.py").unlink()
    with pytest.raises(EngineError, match="chưa có cơ chế nào ghi"):
        load_model(v, m)


def test_unknown_read_and_write(dirs):
    v, m = dirs
    edit(m / "clim_precip_noise.py", '"reads": [],', '"reads": ["khong.co.bien"],')
    with pytest.raises(EngineError, match="đọc biến 'khong.co.bien' chưa khai báo"):
        load_model(v, m)
    edit(m / "clim_precip_noise.py", '"reads": ["khong.co.bien"],', '"reads": [],')
    edit(m / "clim_precip_noise.py", '"writes": ["clim.precip_anom"]', '"writes": ["clim.precip_anom", "khong.co.bien"]')
    with pytest.raises(EngineError, match="ghi biến 'khong.co.bien' chưa khai báo"):
        load_model(v, m)


def test_written_by_mismatch(dirs):
    v, m = dirs
    edit(v / "clim_precip_anom.yaml", "written_by: [clim.precip_noise]", "written_by: [mechanism.khac]")
    with pytest.raises(EngineError, match="written_by khác cơ chế thật"):
        load_model(v, m)


def test_mechanism_cannot_write_lever(dirs):
    v, m = dirs
    edit(m / "clim_precip_noise.py", '"writes": ["clim.precip_anom"]', '"writes": ["clim.precip_anom", "price.coffee"]')
    with pytest.raises(EngineError, match="đòn bẩy"):
        load_model(v, m)


def test_hidden_needs_default_and_bad_enum(dirs):
    v, m = dirs
    edit(v / "hidden_tension.yaml", "default: 0.15", "default: null")
    with pytest.raises(EngineError, match="cần giá trị mặc định"):
        load_model(v, m)
    edit(v / "hidden_tension.yaml", "default: null", "default: 0.15")
    edit(v / "hidden_tension.yaml", "level: province", "level: planet")
    with pytest.raises(EngineError, match="level"):
        load_model(v, m)


def test_param_out_of_range_and_missing_fields(dirs):
    import re
    v, m = dirs
    f = m / "pop_natural_growth.py"
    orig = f.read_text(encoding="utf-8")
    # đặt value của g_cap ngoài [low, high] bất kể giá trị đã hiệu chỉnh hiện tại
    f.write_text(re.sub(r'("g_cap": \{"value": )[-0-9.e]+', r"\g<1>9.0", orig), encoding="utf-8")
    with pytest.raises(EngineError, match="ngoài khoảng"):
        load_model(v, m)
    f.write_text(orig, encoding="utf-8")
    edit(m / "pop_natural_growth.py", '"cite":', '"cite_khac":')
    with pytest.raises(EngineError, match="thiếu mục 'cite'"):
        load_model(v, m)


def test_duplicate_ids_and_broken_file(dirs):
    v, m = dirs
    shutil.copy(m / "pop_natural_growth.py", m / "ban_sao.py")
    with pytest.raises(EngineError, match="khai báo hai lần"):
        load_model(v, m)
    (m / "ban_sao.py").write_text("def oops(:\n", encoding="utf-8")
    with pytest.raises(EngineError, match="không đọc được"):
        load_model(v, m)


def test_reads_prev_must_be_in_reads(dirs):
    v, m = dirs
    edit(m / "hidden_tension.py", '"reads_prev": ["event.unrest_sev"]', '"reads_prev": ["pop.total"]')
    with pytest.raises(EngineError, match="reads_prev"):
        load_model(v, m)


def test_undeclared_cycle_is_reported_not_fatal(dirs):
    v, m = dirs
    edit(m / "hidden_tension.py", '"reads_prev": ["event.unrest_sev"],', '"reads_prev": [],')
    model = load_model(v, m)
    assert any("Vòng lặp" in n for n in model.notes)


def test_unauthorised_access_raises(model, snap_root):
    from engine.runner import run_simulation
    from engine_helpers import make_compiled, quiet_opts
    # cơ chế ghi biến không khai báo -> lỗi rõ ràng
    from engine.state import State, Layout
    from engine.snapshot import load_snapshot
    from engine_helpers import SNAP
    layout = Layout(load_snapshot(snap_root / SNAP))
    st = State(model, layout, 2)
    view = st.view(model.mechs["clim.precip_noise"])
    with pytest.raises(EngineError, match="ghi biến"):
        view["pop.total"] = 0
    with pytest.raises(EngineError, match="đọc biến"):
        _ = view["pop.total"]
