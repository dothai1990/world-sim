import json

from engine.levers import (LeverPlan, REASON_EDGE, REASON_ETHNIC, REASON_NO_MECH, REASON_NO_VAR, REASON_OUTSIDE,
                           base_values)
from engine.runner import run_simulation
from engine_helpers import make_compiled, quiet_opts, rec


def test_unused_levers_listed_with_reasons(model, layout, snapshot):
    items = [
        {"step": 12, "var": "flow.aid", "op": "scale", "edges": [["SU", "VN"], ["CU", "VN"]], "value": 0.2, "duration": None},
        rec("policy.minority_support", "set", value=5.0, target="ETH.EDE"),
        rec("shock.storm", "set", value=3, target="VN.DAK_LAK"),
        {"step": 0, "var": "price.rice", "op": "set", "target": "WORLD", "value": 500, "duration": None},
        rec("policy.land_rights", "set", value=0.5, target="VN.DAK_NONG"),     # tỉnh không có trong ảnh chụp 1990
        rec("policy.land_rights", "set", value=0.6, target="VN.DAK_LAK"),      # dùng được
    ]
    p = LeverPlan(items, model, layout, base_values(model, layout, snapshot))
    reasons = {(u["var"], u["reason"]) for u in p.unused}
    assert ("flow.aid", REASON_EDGE) in reasons
    assert ("policy.minority_support", REASON_ETHNIC) in reasons
    assert ("shock.storm", REASON_NO_VAR) in reasons
    assert ("price.rice", REASON_NO_VAR) in reasons
    assert ("policy.land_rights", REASON_OUTSIDE) in reasons
    assert len(p.unused) == 5                                  # thao tác dùng được không bị liệt kê


def test_lever_declared_but_unread_is_unused(model, layout, snapshot):
    import copy
    m = copy.copy(model)
    m.mechs = {k: v for k, v in model.mechs.items()}
    # giả lập: không cơ chế nào đọc policy.forest_protection
    class M:  # noqa: D401
        pass
    for k in ("land.coffee_expansion", "land.conversion"):
        mm = M()
        mm.__dict__.update(model.mechs[k].__dict__)
        mm.reads = [r for r in mm.reads if r != "policy.forest_protection"]
        m.mechs[k] = mm
    p = LeverPlan([rec("policy.forest_protection", "set", value=0.9)], m, layout, base_values(m, layout, snapshot))
    assert p.unused and p.unused[0]["reason"] == REASON_NO_MECH


def test_summary_json_lists_unused(snap_root, tmp_path):
    items = [{"step": 12, "var": "flow.aid", "op": "scale", "edges": [["SU", "VN"]], "value": 0.2, "duration": None},
             rec("policy.land_rights", "set", value=0.6)]
    out = tmp_path / "o"
    s = run_simulation(make_compiled(items), snap_root, runs=2, until=3, out_dir=out, options=quiet_opts())
    data = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert [u["var"] for u in data["unused_levers"]] == ["flow.aid"]
    assert data["unused_levers"][0]["reason"]


def test_region_province_mismatch_is_reported(model, layout, snapshot):
    from engine.levers import REASON_PROV_EXTRA, REASON_PROV_MISSING
    it = rec("policy.land_rights", "set", value=0.5)
    it["provinces"] = ["VN.DAK_LAK", "VN.DAK_NONG"]            # DAK_NONG không có trong ảnh chụp; thiếu hai tỉnh khác
    p = LeverPlan([it], model, layout, base_values(model, layout, snapshot))
    by = {u["reason"]: u["target"] for u in p.unused}
    assert by[REASON_PROV_MISSING] == ["VN.DAK_NONG"]
    assert by[REASON_PROV_EXTRA] == ["VN.GIA_LAI_KON_TUM", "VN.LAM_DONG"]
    v = p.values_at(0)["policy.land_rights"]
    assert v[layout.province_ids.index("VN.DAK_LAK")] == 0.5      # tỉnh khớp vẫn nhận tác động
