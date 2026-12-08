import numpy as np

from engine.runner import run_simulation
from engine.stoprules import branch_check, spread_check
from engine_helpers import make_compiled, quiet_opts, rec
from engine.runner import RunOptions


def test_spread_check_crafted():
    tight = {"a": np.linspace(99, 101, 50)}
    wide = {"a": np.linspace(10, 200, 50)}
    assert spread_check(tight, 0.5)[0] is False
    hit, var, s = spread_check(wide, 0.5)
    assert hit and var == "a" and s > 0.5
    # lấy biến toả rộng nhất
    hit, var, _ = spread_check({"a": tight["a"], "b": wide["a"]}, 0.5)
    assert var == "b"


def test_branch_band_entry_and_hysteresis():
    R, P = 10, 3
    flags = np.zeros(P, bool)
    p12 = np.zeros((R, P))
    p12[:, 1] = 0.5                                    # tỉnh 1 trong khoảng
    c, flags = branch_check(p12, flags, step=20, min_step=12)
    assert [i for i, _ in c] == [1] and flags.tolist() == [False, True, False]
    c, flags = branch_check(p12, flags, step=21, min_step=12)     # vẫn trong khoảng: không dừng lại
    assert c == []
    p12[:, 1] = 0.9                                    # ra khỏi khoảng
    c, flags = branch_check(p12, flags, step=22, min_step=12)
    assert c == [] and not flags[1]
    p12[:, 1] = 0.7                                    # vào lại: dừng lần nữa
    c, flags = branch_check(p12, flags, step=23, min_step=12)
    assert [i for i, _ in c] == [1]
    # biên: 0,25 và 0,75 thuộc khoảng; 0,2499 thì không
    p = np.full((R, 1), 0.25)
    assert branch_check(p, np.zeros(1, bool), 20, 12)[0]
    assert not branch_check(np.full((R, 1), 0.2499), np.zeros(1, bool), 20, 12)[0]
    assert branch_check(np.full((R, 1), 0.75), np.zeros(1, bool), 20, 12)[0]
    # trước min_step không dừng và KHÔNG ghi cờ: tỉnh đã trong khoảng từ sớm vẫn dừng khi tới min_step
    c, fl = branch_check(np.full((R, 1), 0.5), np.zeros(1, bool), 5, 12)
    assert c == [] and not fl[0]
    c, fl = branch_check(np.full((R, 1), 0.5), fl, 12, 12)
    assert [i for i, _ in c] == [0] and fl[0]


def test_integration_spread_pause(snap_root, tmp_path):
    opts = RunOptions(max_spread=1e-6, branch_lo=2.0, branch_hi=3.0, progress=False)
    s = run_simulation(make_compiled([]), snap_root, runs=6, until=60, out_dir=tmp_path / "a", options=opts)
    assert s["stop_reason"] == "spread" and s["stop_step"] == 12
    assert s["stop_details"]["var"] and "toả quá rộng" in s["stop_message"]


def test_integration_branch_pause(snap_root, tmp_path):
    opts = RunOptions(max_spread=1e9, branch_lo=0.0, branch_hi=1.0, min_pause_step=0, progress=False)
    s = run_simulation(make_compiled([]), snap_root, runs=4, until=60, out_dir=tmp_path / "b", options=opts)
    assert s["stop_reason"] == "branch" and s["stop_step"] == 1
    assert s["stop_details"]["provinces"]


def test_integration_until(snap_root, tmp_path):
    s = run_simulation(make_compiled([]), snap_root, runs=3, until=7, out_dir=tmp_path / "c", options=quiet_opts())
    assert s["stop_reason"] == "until" and s["stop_step"] == 7


def test_no_pause_runs_to_end_and_flags_spread(snap_root, tmp_path):
    # cùng thiết lập làm dừng ở nhánh/độ toả, nhưng --no-pause chạy tới hết và chỉ ghi cờ toả
    base = dict(max_spread=1e-6, branch_lo=0.0, branch_hi=1.0, min_pause_step=0, progress=False)
    s0 = run_simulation(make_compiled([]), snap_root, runs=4, until=36, out_dir=tmp_path / "a", options=RunOptions(**base))
    assert s0["stop_reason"] == "branch"
    s1 = run_simulation(make_compiled([]), snap_root, runs=4, until=36, out_dir=tmp_path / "b", options=RunOptions(no_pause=True, **base))
    assert s1["stop_reason"] == "until" and s1["stop_step"] == 36
    assert s1["options"]["no_pause"] is True and s1["spread_flags"]
    assert {f["step"] for f in s1["spread_flags"]} == {12, 24, 36}           # cờ mỗi cuối năm, ngưỡng không bị nâng
    assert s1["run_id"] != s0["run_id"]                                        # nằm trong options nên đổi mã lần chạy
    assert "no_pause" not in s0["options"] and s0["spread_flags"] == []        # không bật thì không đổi dạng cũ


def test_natural_growth_relaxes_toward_income_equilibrium(snap_root):
    """g kéo dần về g_eq theo thu nhập (không theo năm lịch): g cao hơn g_eq thì giảm, thấp hơn thì tăng; thu nhập cao hạ g_eq."""
    import numpy as np
    from engine.loader import load_model
    m = load_model().mechs["pop.natural_growth"]

    class Ctx:
        G, kinh_idx, step, dt, P, N = 1, None, 0, 1 / 12, 1, 1
        def to_prov(self, x):
            return x
        def to_cells(self, x):
            return x

    class Rng:
        def normal(self, size):
            return np.zeros((1, size))

    p = {k: np.full((1, 1), v["value"]) for k, v in m.params.items()}
    p["shock_sd"][:] = 0.0

    def run(g0, income):
        v = {"pop.total": np.full((1, 1), 1000.0), "pop.group_share": np.ones((1, 1, 1)), "pop.kinh_share": np.ones((1, 1)),
             "pop.natural_growth_rate": np.full((1, 1), g0), "econ.coffee_income": np.full((1, 1), income * 1000.0),
             "hidden.shock_natural": np.zeros((1, 1))}
        class V(dict):
            pass
        vv = V(v)
        m.apply(vv, p, Rng(), Ctx())
        return float(vv["pop.natural_growth_rate"][0, 0])

    g_eq_low_income = p["g_cap"][0, 0]
    assert run(0.05, 0.0) < 0.05                      # trên g_eq thì giảm
    assert run(0.005, 0.0) > 0.005                    # dưới g_eq thì tăng
    assert run(0.02, 0.0) > run(0.02, 5000.0)         # thu nhập cao hạ mức cân bằng
    assert abs(run(g_eq_low_income, 0.0) - g_eq_low_income) < 1e-12


def test_resume_keeps_spread_flags(snap_root, tmp_path):
    """Chạy tiếp từ điểm dừng giữ cờ toả của đoạn trước (spread_flags nằm trong checkpoint)."""
    from engine.runner import RunOptions, run_simulation
    from engine_helpers import make_compiled
    base = dict(max_spread=1e-9, branch_lo=2.0, branch_hi=3.0, progress=False)
    comp = make_compiled([])
    a = run_simulation(comp, snap_root, runs=4, until=12, out_dir=tmp_path / "a", options=RunOptions(no_pause=True, **base))
    assert a["spread_flags"]
    b = run_simulation(comp, snap_root, runs=4, until=36, out_dir=tmp_path / "b", resume=tmp_path / "a" / "checkpoint.npz",
                       options=RunOptions(no_pause=True, **base))
    c = run_simulation(comp, snap_root, runs=4, until=36, out_dir=tmp_path / "c", options=RunOptions(no_pause=True, **base))
    assert [f["step"] for f in b["spread_flags"]] == [f["step"] for f in c["spread_flags"]] == [12, 24, 36]
