"""Điểm dừng ở dạng npz + json: không chứa mã chạy được (không dùng pickle). Ghi nguyên tử."""
import json
import os
from pathlib import Path

import numpy as np

from . import members
from .errors import EngineError

VERSION = 4
SEP = "|"


def atomic_write(path, writer):
    """Ghi vào file tạm cùng thư mục rồi đổi tên, để không bao giờ để lại file ghi dở."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "wb") as f:
            writer(f)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def save(path, ck):
    """ck: dict gồm state {var: mảng}, params {mid: {tên: mảng}}, series, events, flags và các trường thường."""
    arrays, meta = {}, {}
    for k in ("input_hash", "snapshot", "snapshot_hash", "fingerprint", "runs", "step", "seeds",
              "spread_limit", "interventions", "options"):
        meta[k] = ck[k]
    meta["version"] = VERSION
    meta["spread_flags"] = ck.get("spread_flags", [])      # khoá tuỳ chọn: điểm dừng cũ không có thì coi như rỗng
    for vid, a in ck["state"].items():
        arrays[f"state{SEP}{vid}"] = a
    for mid, ps in ck["params"].items():
        for name, a in ps.items():
            arrays[f"param{SEP}{mid}{SEP}{name}"] = a
    arrays["flags"] = np.asarray(ck["flags"], bool)
    meta["series_steps"] = []
    for i, rec in enumerate(ck["series"]):
        meta["series_steps"].append(rec["step"])
        for level in ("cell", "province", "region", "world"):
            for vid, q in rec[level].items():
                arrays[f"series{SEP}{i}{SEP}{level}{SEP}{vid}"] = q
    meta["events"] = []
    j = 0
    for step, batches in ck["events"]:
        for e in batches:
            meta["events"].append({"step": step, "kind": e["kind"], "id": j})
            for f in ("run", "unit", "severity", "escalated", "hazard"):
                arrays[f"event{SEP}{j}{SEP}{f}"] = e[f]
            j += 1
    m_arrays, m_steps = members.pack(ck["members"])
    for k, a in m_arrays.items():
        arrays[f"members{SEP}{k}"] = a
    meta["members_steps"] = m_steps
    arrays["meta"] = np.array(json.dumps(meta, ensure_ascii=False))

    def w(f):
        np.savez_compressed(f, **arrays)
    atomic_write(path, w)


def load(path):
    try:
        z = np.load(path, allow_pickle=False)
        meta = json.loads(str(z["meta"]))
        data = {k: z[k] for k in z.files}
    except Exception:  # noqa: BLE001
        raise EngineError("Không đọc được điểm dừng, hãy kiểm tra đường dẫn checkpoint.npz.")
    if meta.get("version") != VERSION:
        raise EngineError("Điểm dừng được lưu bằng phiên bản engine khác, hãy chạy lại từ đầu.")
    ck = {k: meta[k] for k in ("input_hash", "snapshot", "snapshot_hash", "fingerprint", "runs", "step", "seeds",
                               "spread_limit", "interventions", "options")}
    m_arrays = {}
    ck["state"], ck["params"] = {}, {}
    series = [{"step": s, "cell": {}, "province": {}, "region": {}, "world": {}} for s in meta["series_steps"]]
    ev = {}
    for k, a in data.items():
        p = k.split(SEP)
        if p[0] == "state":
            ck["state"][p[1]] = a
        elif p[0] == "param":
            ck["params"].setdefault(p[1], {})[p[2]] = a
        elif p[0] == "series":
            series[int(p[1])][p[2]][SEP.join(p[3:])] = a
        elif p[0] == "event":
            ev.setdefault(int(p[1]), {})[p[2]] = a
        elif p[0] == "members":
            m_arrays[SEP.join(p[1:])] = a
    ck["series"] = series
    ck["members"] = members.unpack(m_arrays, meta["members_steps"])
    ck["flags"] = data["flags"].astype(bool)
    ck["spread_flags"] = list(meta.get("spread_flags", []))
    events = []
    for m in meta["events"]:
        e = dict(ev[m["id"]], kind=m["kind"])
        if events and events[-1][0] == m["step"]:
            events[-1][1].append(e)
        else:
            events.append((m["step"], [e]))
    ck["events"] = events
    return ck
