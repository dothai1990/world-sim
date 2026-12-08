"""Đọc/ghi tham số trong engine/mechanisms/*.py (sửa văn bản nguyên tại chỗ, giữ nguyên chú thích)."""
import json
import re

from . import config as C

TAG = "calibrated 1991–1998, see docs/CALIBRATION.md"
TAG_V2 = "calibrated on rolling-origin training 1991/93/95→1998 (forest TMF + FAOSTAT national coffee), see docs/CALIBRATION.md"


def mech_files():
    out = {}
    for f in sorted(C.MECH_DIR.glob("*.py")):
        m = re.search(r'"id":\s*"([^"]+)"', f.read_text(encoding="utf-8"))
        out[m.group(1)] = f
    return out


def _fmt(v):
    return repr(float(f"{v:.5g}"))


def set_param(mid, name, value, low, high, calibrated=False, tag=None, files=None):
    """Đặt value/low/high/calibrated của một tham số. calibrated=True thêm `tag` vào đầu nguồn; False gỡ mọi tag hiệu chỉnh cũ."""
    f = (files or mech_files())[mid]
    txt = f.read_text(encoding="utf-8")
    m = re.search(r'"%s":\s*\{\s*"value":\s*[-0-9.eE+]+,\s*"low":\s*[-0-9.eE+]+,\s*"high":\s*[-0-9.eE+]+,\s*"calibrated":\s*(?:True|False),(\s*)"source":\s*((?:"[^"]*"\s*)+)\}' % re.escape(name), txt)
    if not m:
        raise KeyError(f"{mid}|{name}: không khớp mẫu trong {f.name}")
    parts = re.findall(r'"([^"]*)"', m.group(2))
    src = "".join(parts)
    for t in (TAG, TAG_V2):
        src = src.replace(t + ". ", "").replace(t, "")
    src = re.sub(r";?\s*chưa hiệu chỉnh$", "", src.strip()).strip()
    if calibrated:
        src = f"{tag or TAG_V2}. {src}" if src else (tag or TAG_V2)
    new = (f'"{name}": {{"value": {_fmt(value)}, "low": {_fmt(low)}, "high": {_fmt(high)}, "calibrated": {calibrated},\n'
           f'        "source": {json.dumps(src, ensure_ascii=False)}}}')
    f.write_text(txt[:m.start()] + new + txt[m.end():], encoding="utf-8")


def load_priors():
    return json.loads(C.PRIORS.read_text(encoding="utf-8"))
