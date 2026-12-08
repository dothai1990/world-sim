"""Hàm và hằng dùng chung cho test engine (tên riêng để không đụng conftest.py của gói khác)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine import synth  # noqa: E402
from engine.hashing import input_hash  # noqa: E402
from engine.loader import load_model  # noqa: E402
from engine.runner import RunOptions  # noqa: E402
from engine.snapshot import load_snapshot  # noqa: E402
from engine.state import Layout  # noqa: E402

SNAP = synth.NAME
PROVS = ["VN.DAK_LAK", "VN.GIA_LAI_KON_TUM", "VN.LAM_DONG"]
EXAMPLE = ROOT / "inputs" / "lat-cat-tay-nguyen-1990.compiled.json"


def make_compiled(interventions, salt=None, mode="verify"):
    """Đầu vào đã biên dịch với hash đúng. salt: thêm một khoá phụ để có hash khác với cùng thao tác."""
    c = {"schema": "wsim-compiled/0.1", "mode": mode, "boundary": "closed", "start": {"snapshot": SNAP},
         "step_unit": "month", "interventions": interventions}
    if salt is not None:
        c["salt"] = salt
    c["hash"] = input_hash(c)
    return c


def rec(var, op, step=0, target="REG.TAY_NGUYEN", **kw):
    r = {"step": step, "var": var, "op": op, "target": target}
    if target.startswith("REG."):
        r["provinces"] = PROVS
    r.update(kw)
    return r


def quiet_opts(**kw):
    """Tắt các quy tắc dừng để chạy đủ số bước."""
    d = dict(max_spread=1e9, branch_lo=2.0, branch_hi=3.0, progress=False)
    d.update(kw)
    return RunOptions(**d)
