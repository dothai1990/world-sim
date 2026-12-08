"""D14: cơ chế chỉ thấy bước và dt, không thấy năm lịch. Không file nào trong engine/mechanisms được nhắc tới năm."""
import ast
from pathlib import Path

MECH_DIR = Path(__file__).resolve().parents[1] / "mechanisms"
BANNED_ATTRS = {"year", "start_year", "_label_year", "label_year", "__dict__"}
BANNED_NAMES = {"REF_YEAR", "START_YEAR", "BASE_YEAR", "year", "start_year"}


def _mech_files():
    return sorted(p for p in MECH_DIR.glob("*.py") if not p.name.startswith("_"))


def test_mechanisms_do_not_reference_calendar():
    bad = []
    for f in _mech_files():
        tree = ast.parse(f.read_text(encoding="utf-8"))
        doc_nodes = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr) \
                    and isinstance(getattr(n.body[0], "value", None), ast.Constant):
                doc_nodes.add(id(n.body[0].value))
        for n in ast.walk(tree):
            if isinstance(n, ast.Attribute) and n.attr in BANNED_ATTRS:
                bad.append(f"{f.name}:{n.lineno} thuộc tính .{n.attr}")
            if isinstance(n, ast.Name) and n.id in BANNED_NAMES:
                bad.append(f"{f.name}:{n.lineno} tên {n.id}")
            # hằng số kiểu năm lịch (số nguyên HOẶC số thực 1900-2100) trong mã
            if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
                if 1900 <= n.value <= 2100:
                    bad.append(f"{f.name}:{n.lineno} hằng số giống năm lịch {n.value}")
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
                # vars(ctx) lấy cả từ điển thuộc tính; getattr(...) với tên ghép chuỗi trên ctx là cách vòng qua việc cấm tên thuộc tính
                if n.func.id == "vars" and n.args and _is_ctx(n.args[0]):
                    bad.append(f"{f.name}:{n.lineno} vars(ctx)")
                if n.func.id in ("getattr", "hasattr") and n.args and _is_ctx(n.args[0]) and not _is_literal_str(n.args[1:2]):
                    bad.append(f"{f.name}:{n.lineno} {n.func.id}(ctx, <tên không phải chuỗi hằng>)")
                if n.func.id in ("getattr", "hasattr") and n.args and _is_ctx(n.args[0]) and _is_literal_str(n.args[1:2])                         and n.args[1].value in BANNED_ATTRS:
                    bad.append(f"{f.name}:{n.lineno} {n.func.id}(ctx, '{n.args[1].value}')")
    assert not bad, bad


def _is_ctx(node):
    return isinstance(node, ast.Name) and node.id == "ctx"


def _is_literal_str(args):
    return bool(args) and isinstance(args[0], ast.Constant) and isinstance(args[0].value, str)


def test_checker_catches_bypasses():
    """Chính bộ kiểm tra phải bắt được các cách vòng: ghép chuỗi trong getattr, vars(ctx), ctx.__dict__, số thực kiểu năm."""
    import textwrap
    src = textwrap.dedent("""
        def f(ctx):
            a = getattr(ctx, "ye" + "ar")
            b = vars(ctx)
            c = ctx.__dict__
            d = 1991.0
            e = getattr(ctx, "dt")
    """)
    found = _scan_source(src)
    assert len(found) == 4 and not any(":7 " in x for x in found), found


def _scan_source(src):
    tree = ast.parse(src)
    bad = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and n.attr in BANNED_ATTRS:
            bad.append(f"x:{n.lineno} .{n.attr}")
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool) and 1900 <= n.value <= 2100:
            bad.append(f"x:{n.lineno} const")
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            if n.func.id == "vars" and n.args and _is_ctx(n.args[0]):
                bad.append(f"x:{n.lineno} vars")
            if n.func.id in ("getattr", "hasattr") and n.args and _is_ctx(n.args[0]) and not _is_literal_str(n.args[1:2]):
                bad.append(f"x:{n.lineno} getattr")
    return bad


def test_context_hides_calendar():
    from engine.state import Context
    assert not hasattr(Context, "year") and not hasattr(Context, "start_year")
    import inspect as _i
    assert "_label_year" not in _i.getsource(Context) and "_label_year" not in _i.getsource(__import__("engine.runner", fromlist=["x"]))
    import inspect
    src = inspect.getsource(Context)
    assert "self.start_year" not in src


def test_conversion_notes_when_forest_exhausted(snap_root, tmp_path):
    """Khi rừng đã hết mà đất canh tác vẫn nhỏ hơn cà phê đã trồng, kết quả phải ghi ghi chú (không im lặng)."""
    import numpy as np
    from engine import snapshot as snapmod
    from engine.runner import run_simulation
    from engine_helpers import make_compiled, quiet_opts
    import shutil, pandas as pd
    root = tmp_path / "s"
    shutil.copytree(snap_root, root)
    d = root / "REG.TAY_NGUYEN@1990"
    cells = pd.read_parquet(d / "cells.parquet")
    cells["land.forest_frac"] = 0.0                                     # hết rừng
    cells["land.crop_frac"] = 0.01
    cells["land.coffee_ha"] = cells["area_km2"] * 100 * 0.05           # cà phê 5% diện tích ô > đất canh tác 1%
    cells.to_parquet(d / "cells.parquet", index=False)
    import json
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    meta["hash"] = snapmod.compute_hash(d)
    (d / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    s = run_simulation(make_compiled([]), root, runs=2, until=2, out_dir=None, options=quiet_opts())
    assert any("rừng đã hết" in n for n in s["notes"])
