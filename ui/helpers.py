"""Phần xử lý dữ liệu cho giao diện: danh mục, địa danh, dựng YAML từ biểu mẫu, ảnh chụp, lần chạy, so sánh, bản đồ.

Không đọc data/truth khi dựng đầu vào. Chỉ phần "So với thực tế" đọc score.json do scoring/ sinh ra.
"""
import hashlib
import importlib.util
import io
import json
import logging
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
UI = Path(__file__).resolve().parent
LOG = logging.getLogger("wsim.ui")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_.@-]+$")
MAX_YEAR = 2005

KIND_LABEL = {"WORLD": "thế giới", "COUNTRY": "nước", "GROUP": "khối nước",
              "REGION": "vùng", "PROVINCE": "tỉnh", "ETHNIC": "dân tộc"}
OP_LABEL = {"scale": "Nhân với", "add": "Cộng thêm", "set": "Đặt bằng", "series": "Theo chuỗi"}
GROUP_OF_PREFIX = [("price", "Giá thế giới"), ("world", "Giá thế giới"), ("flow", "Dòng chảy giữa các nước"),
                   ("rel", "Quan hệ giữa các nước"), ("policy", "Chính sách trong nước"),
                   ("decision", "Cách xử lý"), ("shock", "Thiên tai và dịch bệnh")]
CONF_WORD = {"green": "đo được", "yellow": "gián tiếp", "grey": "suy luận"}
OTHER_ETHNIC = "Dân tộc khác"


class UiError(Exception):
    """Lỗi có câu tiếng Việt ngắn để hiện cho người dùng."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


# ---------------------------------------------------------------- tiện ích chung
def utf8_env():
    import os
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    return env


def check_id(s, what="lần chạy"):
    if not isinstance(s, str) or not RUN_ID_RE.match(s) or ".." in s:
        raise UiError(f"Không thấy {what} này.", 404)
    return s


def read_json(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json_atomic(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    tmp.replace(path)


def month_label(step, start_year):
    return f"tháng {step % 12 + 1} năm {start_year + step // 12}"


def parse_number(s):
    """Số kiểu Việt Nam: dấu phẩy là phần thập phân; 1.500 là một nghìn rưỡi."""
    if isinstance(s, bool):
        raise ValueError("bool")
    if isinstance(s, (int, float)):
        return s
    t = str(s).strip().replace(" ", "")
    if not re.fullmatch(r"[+-]?[0-9.,]+", t):
        raise ValueError("không phải số")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    v = float(t)
    return int(v) if v.is_integer() and abs(v) < 1e15 else v


def fmt_num(v):
    if isinstance(v, int):
        return str(v)
    return f"{v:.10g}"


# ---------------------------------------------------------------- bộ biên dịch và danh mục
_lock = threading.Lock()
_cache = {}


def compiler():
    with _lock:
        mod = _cache.get("compiler")
        if mod is None:
            spec = importlib.util.spec_from_file_location("wsim_compile", ROOT / "input-compiler" / "compile.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _cache["compiler"] = mod
        return mod


def refs():
    """(catalog, gazetteer), nạp lại khi file đổi."""
    d = ROOT / "input-compiler"
    sig = tuple((d / n).stat().st_mtime_ns for n in ("catalog.yaml", "gazetteer.yaml"))
    with _lock:
        hit = _cache.get("refs")
        if hit and hit[0] == sig:
            return hit[1]
    c = compiler()
    r = c.load_refs()
    with _lock:
        _cache["refs"] = (sig, r)
    return r


def _dir_sig(*dirs):
    out = []
    for d in dirs:
        for p in sorted(Path(d).glob("*")):
            if p.is_file():
                st = p.stat()
                out.append((p.name, st.st_mtime_ns, st.st_size))
    return tuple(out)


def engine_vars():
    """Nhãn, đơn vị, loại của các biến engine (đọc engine/vars/*.yaml, chỉ để hiển thị)."""
    d = ROOT / "engine" / "vars"
    sig = _dir_sig(d)
    with _lock:
        hit = _cache.get("evars")
        if hit and hit[0] == sig:
            return hit[1]
    out = {}
    for p in sorted(d.glob("*.yaml")):
        try:
            v = yaml.safe_load(p.read_text(encoding="utf-8"))
            out[v["id"]] = {"label": v.get("label", v["id"]), "unit": v.get("unit", ""), "level": v.get("level"),
                            "kind": v.get("kind"), "exogenous": bool(v.get("exogenous", False))}
        except (OSError, yaml.YAMLError, KeyError, TypeError):
            LOG.exception("Không đọc được %s", p)
    with _lock:
        _cache["evars"] = (sig, out)
    return out


def var_label(var):
    v = engine_vars().get(var)
    if v:
        return v["label"]
    cat, _ = refs()
    c = cat["vars"].get(var)
    return c["label"] if c else var


def supported_levers():
    return {k for k, v in engine_vars().items() if v["kind"] == "lever"}


def explore_supported():
    try:
        return "Chế độ khám phá chưa hỗ trợ" not in (ROOT / "engine" / "runner.py").read_text(encoding="utf-8")
    except OSError:
        return False


def catalog_api():
    cat, gaz = refs()
    sup = supported_levers()
    groups = {}
    for vid, s in cat["vars"].items():
        gl = next((g for p, g in GROUP_OF_PREFIX if vid.startswith(p + ".")), "Khác")
        item = {"id": vid, "label": s["label"], "unit": s["unit"], "ops": list(s["ops"]),
                "min": s.get("min"), "max": s.get("max"), "default_duration": s.get("default_duration"),
                "supported": vid in sup}
        if s["scope"] == "edge":
            item["scope"] = "edge"
            item["kinds"] = ["WORLD", "COUNTRY", "GROUP"]
        else:
            item["scope"] = "target"
            item["kinds"] = list(s["scope"])
            if item["kinds"] == ["WORLD"]:
                item["fixed_target"] = {"id": "WORLD", "name": gaz.name("WORLD")}
        groups.setdefault(gl, []).append(item)
    order = [g for _, g in GROUP_OF_PREFIX]
    seen, out = set(), []
    for g in order:
        if g in groups and g not in seen:
            seen.add(g)
            out.append({"label": g, "vars": groups[g]})
    return {"groups": out, "ops": [{"id": k, "label": v} for k, v in OP_LABEL.items()],
            "explore_supported": explore_supported()}


# ---------------------------------------------------------------- tìm địa danh
def map_index():
    """Nơi nào có trên bản đồ (theo ảnh chụp): {id: {region, years}} cho vùng, tỉnh, dân tộc."""
    import pandas as pd
    snaps = list_snapshots()["snapshots"]
    sig = tuple(s["hash"] for s in snaps)
    with _lock:
        hit = _cache.get("mapidx")
        if hit and hit[0] == sig:
            return hit[1]
    idx = {}

    def add(nid, region, year):
        e = idx.setdefault(nid, {"region": region, "years": set()})
        e["years"].add(year)

    for s in snaps:
        add(s["region"], s["region"], s["year"])
        d = ROOT / "data" / "snapshots" / s["id"]
        try:
            for p in pd.read_parquet(d / "cells.parquet", columns=["province_id"])["province_id"].unique():
                add(p, s["region"], s["year"])
            for e in pd.read_parquet(d / "groups.parquet", columns=["ethnic_id"])["ethnic_id"].unique():
                add(e, s["region"], s["year"])
        except (OSError, ValueError, KeyError):
            LOG.exception("Không đọc được ảnh chụp %s", s["id"])
    out = {k: {"region": v["region"], "years": sorted(v["years"])} for k, v in idx.items()}
    with _lock:
        _cache["mapidx"] = (sig, out)
    return out


def _kind_ok(gaz, nid, kinds):
    return not kinds or gaz.kind(nid) in kinds


def search_places(q, kinds=None, year=None, limit=12):
    """Tìm địa danh không phân biệt dấu. kinds: danh sách loại cho phép; year: năm đang xem (lọc theo ranh giới năm đó)."""
    cat, gaz = refs()
    c = compiler()
    q = (q or "").strip()
    if not q and not kinds:
        return []
    ids = gaz.find(q) if q else sorted(gaz.nodes)
    nq = c.norm(q)
    mi = map_index()
    out = []
    for nid in ids:
        if not _kind_ok(gaz, nid, kinds):
            continue
        n = gaz.nodes[nid]
        names = n.get("names", [])
        lo, hi = n.get("valid") or [None, None]
        ok = True
        if year is not None:
            ok = gaz.valid(nid, (int(year), 1))
        if not ok and kinds:
            continue
        starts = any(c.norm(x).startswith(nq) for x in names) if nq else True
        out.append({"map": mi.get(nid), "id": nid, "name": gaz.name(nid), "kind": gaz.kind(nid), "kind_label": KIND_LABEL[gaz.kind(nid)],
                    "others": names[1:], "valid": ok, "from": lo, "to": hi, "_rank": (0 if starts else 1, 0 if ok else 1, len(names[0]) if names else 0)})
    out.sort(key=lambda x: x["_rank"])
    for x in out:
        x.pop("_rank")
    return out[:limit]


# ---------------------------------------------------------------- ảnh chụp
def list_snapshots():
    d = ROOT / "data" / "snapshots"
    sig = tuple((p.name, p.stat().st_mtime_ns) for p in sorted(d.glob("*")) if p.is_dir())
    with _lock:
        hit = _cache.get("snaps")
        if hit and hit[0] == sig:
            return hit[1]
    cat, gaz = refs()
    snaps = []
    for p in sorted(d.glob("*")):
        mp = p / "meta.json"
        if not mp.exists():
            continue
        try:
            m = read_json(mp)
        except (OSError, ValueError):
            continue
        rid = m.get("region", p.name.split("@")[0])
        snaps.append({"id": p.name, "region": rid, "year": int(m.get("year", 0)), "hash": m.get("hash"),
                      "region_name": gaz.name(rid) if rid in gaz.nodes else rid})
    regions = {}
    for s in snaps:
        r = regions.setdefault(s["region"], {"id": s["region"], "name": s["region_name"], "years": []})
        r["years"].append(s["year"])
    for r in regions.values():
        r["years"].sort()
    res = {"snapshots": snaps, "regions": sorted(regions.values(), key=lambda r: r["name"])}
    with _lock:
        _cache["snaps"] = (sig, res)
    return res


def snapshot_info(snapshot_id):
    check_id(snapshot_id, "ảnh chụp")
    for s in list_snapshots()["snapshots"]:
        if s["id"] == snapshot_id:
            return s
    raise UiError("Không có ảnh chụp này.", 404)


def snapshot_cells(snapshot_id):
    """Dữ liệu ô cho bản đồ: toạ độ góc tây-nam, tỉnh, các chỉ số, nhãn tin cậy, tỷ lệ dân tộc."""
    import pandas as pd
    info = snapshot_info(snapshot_id)
    d = ROOT / "data" / "snapshots" / snapshot_id
    key = ("cells", snapshot_id, (d / "cells.parquet").stat().st_mtime_ns)
    with _lock:
        if key in _cache:
            return _cache[key]
    cat, gaz = refs()
    ev = engine_vars()
    cells = pd.read_parquet(d / "cells.parquet").sort_values("cell_id").reset_index(drop=True)
    groups = pd.read_parquet(d / "groups.parquet")
    meta = read_json(d / "meta.json")
    pids = sorted(cells["province_id"].unique())
    prov_idx = {p: i for i, p in enumerate(pids)}
    layers = []
    for vid, vm in meta.get("variables", {}).items():
        if vm.get("level") != "cell" or vid not in cells.columns:
            continue
        e = ev.get(vid, {})
        kind = "fraction" if str(vm.get("unit", "")).replace("-", "–") == "0–1" else "count"
        confcol = f"{vid}__conf"
        layers.append({"var": vid, "label": e.get("label", vid), "unit": e.get("unit", vm.get("unit", "")), "kind": kind,
                       "values": [round(float(x), 4) for x in cells[vid]],
                       "conf": list(cells[confcol]) if confcol in cells else None,
                       "static": e.get("kind") == "static"})
    shares = {}
    cid_idx = {c: i for i, c in enumerate(cells["cell_id"])}
    for eid, g in groups.groupby("ethnic_id"):
        arr = [0.0] * len(cells)
        for cid, sh in zip(g["cell_id"], g["pop_share"]):
            if cid in cid_idx:
                arr[cid_idx[cid]] = round(float(sh), 4)
        shares[eid] = arr
    eth = []
    for eid in sorted(shares):
        name = gaz.name(eid) if eid in gaz.nodes else (OTHER_ETHNIC if eid == "ETH.OTHER" else eid)
        eth.append({"id": eid, "name": name, "shares": shares[eid], "searchable": eid in gaz.nodes})
    res = {"snapshot": info, "cells": {"id": list(cells["cell_id"]), "lat": [float(x) for x in cells["lat"]],
                                      "lon": [float(x) for x in cells["lon"]],
                                      "prov": [prov_idx[p] for p in cells["province_id"]]},
           "provinces": [{"id": p, "name": gaz.name(p) if p in gaz.nodes else p} for p in pids],
           "layers": layers, "ethnic": eth, "grid": float(meta.get("grid_deg", 0.1))}
    with _lock:
        _cache[key] = res
    return res


# ---------------------------------------------------------------- biểu mẫu -> YAML
_PLAIN = re.compile(r"^[\w][\w .'’-]*$")
_RESERVED = {"true", "false", "null", "yes", "no", "on", "off", "~"}


def _yq(s):
    s = str(s)
    if _PLAIN.match(s) and s.lower() not in _RESERVED and ": " not in s and not s.endswith(" ") and not re.fullmatch(r"[\d.\-]+", s):
        return s
    return json.dumps(s, ensure_ascii=False)


def _blank(v):
    return v is None or (isinstance(v, str) and not v.strip())


def _place_name(gaz, key):
    """Tên địa danh từ id hoặc tên người dùng gõ; trả về chuỗi để ghi vào YAML (id nếu tên bị trùng)."""
    if _blank(key):
        return None
    key = str(key).strip()
    if key in gaz.nodes:
        nm = gaz.name(key)
        c = compiler()
        return key if len(gaz.index.get(c.norm(nm), ())) > 1 else nm
    return key


def parse_series(text, where):
    """'1991: 1,5; 1994: 3' -> [(năm, số)]. Nhận cả '1991-06'."""
    pairs = []
    for part in re.split(r"[;\n]+", str(text)):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d{4}(?:-\d{1,2})?)\s*[:=]\s*(.+)", part)
        if not m:
            raise UiError(f"{where}: ghi chuỗi dạng 1991: 1,5; 1994: 3.")
        try:
            pairs.append((m.group(1), parse_number(m.group(2))))
        except ValueError:
            raise UiError(f"{where}: “{m.group(2)}” chưa phải số.")
    if not pairs:
        raise UiError(f"{where}: nhập ít nhất một mốc cho chuỗi.")
    return pairs


def build_yaml(form):
    """Biểu mẫu (dict) -> (văn bản YAML, ánh xạ số mục -> số dòng của biểu mẫu, lỗi người dùng).

    Lỗi ở đây là lỗi nhập thiếu, nói bằng câu ngắn theo số dòng của biểu mẫu."""
    cat, gaz = refs()
    errors, rowmap, lines = [], [], []
    mode = form.get("mode") or "verify"
    if mode not in ("verify", "explore"):
        mode = "verify"
    start = form.get("start") or {}
    region = start.get("region")
    year = start.get("year")
    try:
        year = int(year)
    except (TypeError, ValueError):
        raise UiError("Chọn năm bắt đầu.")
    if _blank(region):
        raise UiError("Chọn nơi bắt đầu.")
    rname = _place_name(gaz, region)
    lines += ["schema: wsim-input/0.1", f"mode: {mode}", "start:", f"  region: {_yq(rname)}", f"  year: {year}", ""]
    items = []
    for i, row in enumerate(form.get("rows") or [], 1):
        if not isinstance(row, dict):
            continue
        if all(_blank(row.get(k)) for k in ("var", "year", "value", "target", "edge_from", "edge_to")):
            continue          # dòng trống
        w = f"Dòng {i}"
        var = row.get("var")
        spec = cat["vars"].get(var) if not _blank(var) else None
        if spec is None:
            errors.append(f"{w}: chọn biến.")
            continue
        op = row.get("op")
        if op not in spec["ops"]:
            errors.append(f"{w}: chọn cách thay đổi.")
            continue
        it = []
        # thời điểm
        ymd = row.get("year")
        month = row.get("month")
        series = None
        if op == "series":
            try:
                series = parse_series(row.get("value"), w)
            except UiError as e:
                errors.append(e.message)
                continue
        if _blank(ymd) and series:
            t = series[0][0]
        else:
            try:
                y = int(ymd)
            except (TypeError, ValueError):
                errors.append(f"{w}: nhập năm.")
                continue
            if _blank(month):
                t = str(y)
            else:
                try:
                    mo = int(month)
                    assert 1 <= mo <= 12
                except (TypeError, ValueError, AssertionError):
                    errors.append(f"{w}: tháng từ 1 đến 12.")
                    continue
                t = f"{y}-{mo:02d}"
        it.append(("t", t))
        if spec["scope"] == "edge":
            a, b = _place_name(gaz, row.get("edge_from")), _place_name(gaz, row.get("edge_to"))
            if not a or not b:
                errors.append(f"{w}: chọn nơi đi và nơi đến.")
                continue
            it.append(("edge", "{from: %s, to: %s}" % (_yq(a), _yq(b))))
        else:
            tg = _place_name(gaz, row.get("target"))
            if not tg and spec["scope"] == ["WORLD"]:
                tg = gaz.name("WORLD")
            if not tg:
                errors.append(f"{w}: chọn nơi.")
                continue
            it.append(("target", _yq(tg)))
        it.append(("var", var))
        it.append(("op", op))
        if op == "series":
            it.append(("value", "{" + ", ".join(f"{k}: {fmt_num(v)}" for k, v in series) + "}"))
            if row.get("interp") == "linear":
                it.append(("interp", "linear"))
        else:
            if _blank(row.get("value")):
                errors.append(f"{w}: nhập giá trị.")
                continue
            try:
                v = parse_number(row.get("value"))
            except ValueError:
                errors.append(f"{w}: “{row.get('value')}” chưa phải số.")
                continue
            it.append(("value", fmt_num(v)))
            if not _blank(row.get("duration")):
                try:
                    d = parse_number(row.get("duration"))
                    assert d > 0 and float(d).is_integer()
                except (ValueError, AssertionError):
                    errors.append(f"{w}: thời gian kéo dài ghi số tháng, ví dụ 6.")
                    continue
                it.append(("duration", str(int(d))))
        items.append(it)
        rowmap.append(i)
    if items:
        lines.append("interventions:")
        for it in items:
            for j, (k, v) in enumerate(it):
                lines.append(("  - " if j == 0 else "    ") + f"{k}: {v}")
    else:
        lines.append("interventions: []")
    return "\n".join(lines) + "\n", rowmap, errors


def _friendly_error(msg, rowmap):
    def row(m):
        n = int(m.group(1))
        return f"dòng {rowmap[n - 1]}" if 0 < n <= len(rowmap) else f"dòng {n}"
    s = re.sub(r"Mục (\d+)", lambda m: "Dòng " + str(rowmap[int(m.group(1)) - 1] if 0 < int(m.group(1)) <= len(rowmap) else m.group(1)), msg)
    s = re.sub(r"\bmục (\d+)", row, s)
    s = re.sub(r"\s*Xem danh sách: python compile\.py --vars", "", s)
    s = re.sub(r"\s*Tra tên: python compile\.py --find \"[^\"]*\"", "", s)
    s = re.sub(r"\((.+?)\): \1 ", r"(\1): ", s)
    s = s.replace("Giữ một mục.", "Giữ một dòng.").replace("value cần là số", "giá trị cần là số")
    s = s.replace("scale cần số từ 0 trở lên (0.2 = còn 20%)", "cần số từ 0 trở lên, ví dụ 0,2 là còn 20%")
    s = s.replace("thời điểm trước năm bắt đầu", "thời điểm phải từ năm bắt đầu trở đi")
    s = s.replace("series có mốc trước năm bắt đầu", "chuỗi có mốc trước năm bắt đầu")
    return s.rstrip(".") + "."


def validate_form(form):
    """Trả về dict: ok, errors, warnings, yaml, views, hash (nếu biên dịch được)."""
    c = compiler()
    cat, gaz = refs()
    try:
        text, rowmap, errs = build_yaml(form)
    except UiError as e:
        return {"ok": False, "errors": [e.message], "warnings": [], "yaml": "", "views": [], "hash": None}
    res = {"ok": False, "errors": errs, "warnings": [], "yaml": text, "views": [], "hash": None}
    if errs:
        return res
    try:
        doc = yaml.safe_load(text)
        compiled, views, warnings, _ = c.compile_input(doc, cat, gaz)
    except c.CompileErrors as e:
        res["errors"] = [_friendly_error(m, rowmap) for m in e.errors]
        return res
    except yaml.YAMLError:
        res["errors"] = ["Không đọc được biểu mẫu, kiểm tra lại các dòng."]
        return res
    sup = {cat["vars"][v]["label"] for v in supported_levers() if v in cat["vars"]}
    res["warnings"] = [w for w in warnings if any(w.startswith(lbl) for lbl in sup)]
    res["views"] = views
    res["hash"] = compiled["hash"]
    res["ok"] = True
    min_step = min((r["step"] for r in compiled["interventions"]), default=None)
    res["first_step"] = min_step
    res["compiled"] = compiled
    return res


def write_inputs(form, stamp=None):
    """Ghi inputs/ui/<thời gian>.yaml và .compiled.json. Trả về (đường dẫn yaml, đường dẫn compiled, kết quả kiểm tra)."""
    v = validate_form(form)
    if not v["ok"]:
        raise UiError(v["errors"][0] if v["errors"] else "Chưa biên dịch được.")
    d = ROOT / "inputs" / "ui"
    d.mkdir(parents=True, exist_ok=True)
    base = stamp or time.strftime("%Y%m%d-%H%M%S")
    name, n = base, 1
    while (d / f"{name}.yaml").exists():
        n += 1
        name = f"{base}-{n}"
    yp, cp = d / f"{name}.yaml", d / f"{name}.compiled.json"
    yp.write_text(v["yaml"], encoding="utf-8", newline="\n")
    with io.open(cp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(v["compiled"], f, ensure_ascii=False, indent=2)
        f.write("\n")
    return yp, cp, v


def write_base_inputs(snapshot_id, mode="verify"):
    """Đầu vào nhánh gốc (không thao tác nào) cho một ảnh chụp; tên file cố định theo ảnh chụp và chế độ."""
    info = snapshot_info(snapshot_id)
    form = {"mode": mode, "start": {"region": info["region"], "year": info["year"]}, "rows": []}
    v = validate_form(form)
    if not v["ok"]:
        raise UiError(v["errors"][0] if v["errors"] else "Chưa biên dịch được.")
    d = ROOT / "inputs" / "ui"
    d.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9_.@-]", "_", f"goc-{snapshot_id}-{mode}")
    yp, cp = d / f"{stem}.yaml", d / f"{stem}.compiled.json"
    yp.write_text(v["yaml"], encoding="utf-8", newline="\n")
    with io.open(cp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(v["compiled"], f, ensure_ascii=False, indent=2)
        f.write("\n")
    return yp, cp, v["compiled"]


# ---------------------------------------------------------------- lần chạy
def fingerprint():
    """Dấu vân tay mô hình hiện tại (engine/vars + engine/mechanisms); None nếu không tính được."""
    d1, d2 = ROOT / "engine" / "vars", ROOT / "engine" / "mechanisms"
    sig = _dir_sig(d1, d2)
    with _lock:
        hit = _cache.get("fp")
        if hit and hit[0] == sig:
            return hit[1]
    fp = None
    try:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from engine.loader import load_model
        fp = load_model().fingerprint
    except Exception:
        LOG.exception("Không tính được dấu vân tay mô hình")
    with _lock:
        _cache["fp"] = (sig, fp)
    return fp


def expected_run_id(compiled, snapshot_id, runs):
    """Mã thư mục kết quả engine sẽ dùng (cùng công thức với engine). None nếu không tính được."""
    fp = fingerprint()
    try:
        snap = snapshot_info(snapshot_id)
        if fp is None or not snap.get("hash"):
            return None
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from engine.hashing import run_id
        from engine.runner import RunOptions, effective_options
        return run_id(compiled["hash"], snap["hash"], fp, int(runs), effective_options(RunOptions(progress=False)))
    except Exception:
        LOG.exception("Không tính được mã lần chạy")
        return None


def run_dir(run_id):
    return ROOT / "runs" / check_id(run_id)


def read_summary(run_id):
    p = run_dir(run_id) / "summary.json"
    if not p.exists():
        return None
    try:
        return read_json(p)
    except (OSError, ValueError):
        return None


def meta_path(run_id):
    return UI / "runmeta" / f"{run_id}.json"


def read_meta(run_id):
    p = meta_path(run_id)
    if p.exists():
        try:
            m = read_json(p)
        except (OSError, ValueError):
            return {}
        if m.get("from_run") == run_id:        # một lần chạy không thể là con của chính nó
            m["from_run"] = None
        return m
    return {}


def write_meta(run_id, data):
    """Gộp vào file cũ; giá trị rỗng không ghi đè giá trị đã có (chạy lại không làm mất dòng dõi)."""
    old = read_meta(run_id)
    for k, v in data.items():
        if v is None and old.get(k) is not None:
            continue
        if k == "from_run" and v == run_id:
            continue
        old[k] = v
    write_json_atomic(meta_path(run_id), old)


def vn_num(v):
    """Số kiểu Việt Nam cho câu mô tả: dấu phẩy thập phân, dấu chấm hàng nghìn."""
    if isinstance(v, int) or float(v).is_integer():
        return f"{int(v):,}".replace(",", ".")
    t = f"{v:.4g}"
    return t.replace(".", ",")


def describe_compiled(compiled, start_year, limit=2):
    """Mô tả ngắn các thay đổi của một đầu vào, vd 'Giá cà phê ×1,5 từ 1/1994'."""
    items = sorted(compiled.get("interventions", []), key=lambda r: r["step"])
    if not items:
        return "Không nhập gì"
    parts = []
    for r in items:
        op = r.get("op")
        if op == "scale":
            txt = f"×{vn_num(r['value'])}"
        elif op == "add":
            txt = ("+" if r["value"] >= 0 else "−") + vn_num(abs(r["value"]))
        elif op == "set":
            txt = f"= {vn_num(r['value'])}"
        else:
            txt = "theo chuỗi"
        parts.append(f"{var_label(r['var'])} {txt} từ {r['step'] % 12 + 1}/{start_year + r['step'] // 12}")
    out = "; ".join(parts[:limit])
    if len(parts) > limit:
        out += f" và {len(parts) - limit} thay đổi khác"
    return out


def compiled_index():
    """Các đầu vào đã biên dịch trong inputs/ theo mã băm đầy đủ (để mô tả cả lần chạy cũ)."""
    files = sorted((ROOT / "inputs").rglob("*.compiled.json"))
    sig = tuple((str(f), f.stat().st_mtime_ns) for f in files)
    with _lock:
        hit = _cache.get("cidx")
        if hit and hit[0] == sig:
            return hit[1]
    idx = {}
    for f in files:
        try:
            c = read_json(f)
            idx[c["hash"]] = c
        except (OSError, ValueError, KeyError, TypeError):
            continue
    with _lock:
        _cache["cidx"] = (sig, idx)
    return idx


def run_desc(summary, meta=None):
    c = compiled_index().get(summary.get("input_hash"))
    year = summary.get("snapshot", {}).get("year", 0)
    if c is not None:
        return describe_compiled(c, year)
    iv = summary.get("intervened_vars")
    if iv == []:
        return "Không nhập gì"
    return "Đổi " + ", ".join(var_label(v) for v in (iv or [])[:2]) if iv else "—"


def run_row(d):
    s = read_json(d / "summary.json")
    snap = s.get("snapshot", {})
    year = snap.get("year", 0)
    st = d / "summary.json"
    meta = read_meta(d.name)
    iv = s.get("intervened_vars")
    stop = s.get("stop_step", 0)
    cmp_files = sorted(p.name[len("compare-"):-len(".json")] for p in d.glob("compare-*.json"))
    _, gaz = refs()
    rid = (snap.get("id") or "").split("@")[0]
    return {"id": d.name, "snapshot": snap.get("id"), "year": year, "runs": s.get("runs"), "start_step": s.get("start_step"),
            "place": gaz.name(rid) if rid in gaz.nodes else rid, "desc": run_desc(s, meta),
            "stop_step": stop, "stop_reason": s.get("stop_reason"), "stop_label": month_label(stop, year) if year else "",
            "until": s.get("until"), "input_hash": (s.get("input_hash") or "")[:12], "date": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.stat().st_mtime)),
            "ts": st.stat().st_mtime, "seconds": s.get("seconds"), "mode": s.get("mode"),
            "intervened": [var_label(v) for v in (iv or [])], "is_base": iv == [],
            "has_members": (d / "members.npz").exists(), "has_score": (d / "score.json").exists(),
            "compares": cmp_files, "fp_ok": s.get("model_fingerprint") == fingerprint(),
            "from_run": meta.get("from_run"), "base_run": meta.get("base_run"), "kind": meta.get("kind"),
            "unused": sorted({var_label(u["var"]) for u in s.get("unused_levers", [])}),
            "params_hash": (s.get("params_hash") or "")[:12]}


def list_runs():
    out = []
    root = ROOT / "runs"
    if root.exists():
        for d in sorted(root.iterdir()):
            if (d / "summary.json").exists():
                try:
                    out.append(run_row(d))
                except Exception:
                    LOG.exception("Không đọc được lần chạy %s", d.name)
    out.sort(key=lambda r: -r["ts"])
    return out


def find_base_run(snapshot_id, runs=None, mode="verify"):
    """Lần chạy gốc (không thao tác) mới nhất khớp ảnh chụp (cả mã băm), đầu vào gốc, tuỳ chọn, mô hình hiện tại và số lần chạy.

    Khớp theo đúng cách expected_run_id dựng mã thư mục; không khớp thì không có dải "nếu không ai làm gì"."""
    info = snapshot_info(snapshot_id)
    base_hash = validate_form({"mode": mode, "start": {"region": info["region"], "year": info["year"]}, "rows": []}).get("hash")
    try:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from engine.runner import RunOptions, effective_options
        eff = effective_options(RunOptions(progress=False))
    except Exception:
        LOG.exception("Không tính được tuỳ chọn mặc định của engine")
        return None
    best = None
    for r in list_runs():
        if r["snapshot"] != snapshot_id or not r["is_base"] or not r["fp_ok"] or not r["has_members"]:
            continue
        if runs is not None and r["runs"] != runs:
            continue
        s = read_summary(r["id"]) or {}
        if s.get("snapshot", {}).get("hash") != info.get("hash") or s.get("input_hash") != base_hash or s.get("options") != eff:
            continue
        k = (r["stop_step"], r["ts"])
        if best is None or k > best[0]:
            best = (k, r)
    return best[1] if best else None


# ---------------------------------------------------------------- hiện trạng
def _run_py(args, timeout=300):
    p = subprocess.run([sys.executable] + args, cwd=str(ROOT), env=utf8_env(), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def get_status(snapshot_id, runs=None):
    info = snapshot_info(snapshot_id)
    base = find_base_run(snapshot_id, runs)
    cache_dir = UI / "cache"
    cache_dir.mkdir(exist_ok=True)
    fp = (fingerprint() or "x")[:8]
    tries = [base["id"]] if base else []
    tries.append(None)
    for rid in tries:
        key = f"status-{snapshot_id}-{rid or 'none'}-{fp}"
        out = cache_dir / f"{key}.json"
        if rid:
            dep = run_dir(rid) / "summary.json"
            if out.exists() and out.stat().st_mtime >= dep.stat().st_mtime:
                return _status_out(read_json(out), info)
        elif out.exists():
            return _status_out(read_json(out), info)
        args = ["-m", "compare.status", f"data/snapshots/{snapshot_id}", "--out", str(out)]
        if rid:
            args += ["--base", f"runs/{rid}"]
        code, so, se = _run_py(args)
        if code == 0 and out.exists():
            return _status_out(read_json(out), info)
        LOG.warning("compare.status lỗi (%s): %s %s", rid, so[-300:], se[-600:])
    raise UiError("Chưa lấy được hiện trạng của năm này.", 500)


def _status_out(st, info):
    cat, gaz = refs()
    st["province_names"] = {p: (gaz.name(p) if p in gaz.nodes else p)
                            for r in st["indicators"] for p in r["provinces"]}
    st["conf_words"] = CONF_WORD
    return st


# ---------------------------------------------------------------- so sánh
def get_compare(base_id, branch_id, force=False):
    b, r = check_id(base_id), check_id(branch_id)
    if b == r:
        raise UiError("Chọn hai lần chạy khác nhau.")
    bd, rd = run_dir(b), run_dir(r)
    if not (bd / "summary.json").exists() or not (rd / "summary.json").exists():
        raise UiError("Không thấy lần chạy này.", 404)
    out = rd / f"compare-{b}.json"
    newest = max((bd / "summary.json").stat().st_mtime, (rd / "summary.json").stat().st_mtime)
    if force or not out.exists() or out.stat().st_mtime < newest:
        code, so, se = _run_py(["-m", "compare.diff", f"runs/{b}", f"runs/{r}"])
        if code != 0:
            LOG.warning("compare.diff lỗi: %s %s", so[-300:], se[-600:])
            line = (se.strip().splitlines() or [""])[-1]
            if "Traceback" in se or not line or len(line) > 220:
                raise UiError("Chưa so được hai lần chạy này.", 500)
            raise UiError(line)
    res = read_json(out)
    cat, gaz = refs()
    sb, sr = read_summary(b), read_summary(r)
    res["province_names"] = {p: (gaz.name(p) if p in gaz.nodes else p) for p in sr["snapshot"].get("provinces", [])}
    res["ui"] = {"base": run_row(bd), "branch": run_row(rd),
                 "unused": sorted({var_label(u["var"]) for u in sr.get("unused_levers", [])}),
                 "start_year": sr["snapshot"]["year"], "snapshot": sr["snapshot"]["id"],
                 "region": sr["snapshot"]["id"].split("@")[0]}
    res.pop("map_file", None)
    res["ui"]["marks"] = _marks(res.get("marks", []), res["ui"]["start_year"])
    return res


_MARK_RE = re.compile(r"^(.*?): (.*) từ tháng (\d+) \(tháng \d+ năm \d+\)$")


def _marks(marks, start_year):
    """Vạch lúc nhập: tên biến bằng nhãn tiếng Việt, bỏ mã biến."""
    out = []
    for m in marks:
        mm = _MARK_RE.match(m.get("label", ""))
        op = mm.group(2) if mm else ""
        out.append({"step": m["step"], "var": m["var"], "var_label": var_label(m["var"]), "op": op, "used": bool(m.get("used"))})
    return out


def _map_df(base_id, branch_id):
    import pandas as pd
    p = run_dir(branch_id) / f"compare-{base_id}-map.parquet"
    if not p.exists():
        get_compare(base_id, branch_id)
    key = ("map", str(p), p.stat().st_mtime_ns)
    with _lock:
        if key in _cache:
            return _cache[key]
        for k in [k for k in _cache if isinstance(k, tuple) and k[0] == "map"]:
            del _cache[k]
    df = pd.read_parquet(p)
    with _lock:
        _cache[key] = df
    return df


def get_map(base_id, branch_id, var=None):
    import numpy as np
    import pandas as pd
    b, r = check_id(base_id), check_id(branch_id)
    df = _map_df(b, r)
    sr = read_summary(r)
    snap_id = sr["snapshot"]["id"]
    cells = snapshot_cells(snap_id)
    ev = engine_vars()
    cid = cells["cells"]["id"]
    idx = {c: i for i, c in enumerate(cid)}
    vars_ = []
    for v, g in df.groupby("var"):
        if ev.get(v, {}).get("exogenous"):
            continue
        am = float(np.nanmax(np.abs(g["diff_p50"].to_numpy(dtype=float)))) if len(g) else 0.0
        vars_.append({"var": v, "label": var_label(v), "unit": ev.get(v, {}).get("unit", ""), "absmax": am,
                      "signal": am > 0})
    cmp_order = []
    try:
        cmp_order = [i["var"] for i in read_json(run_dir(r) / f"compare-{b}.json")["indicators"]]
    except (OSError, ValueError, KeyError):
        pass
    vars_.sort(key=lambda x: (not x["signal"], cmp_order.index(x["var"]) if x["var"] in cmp_order else 99, x["label"]))
    if not vars_:
        raise UiError("Chưa có bản đồ chênh lệch cho hai lần chạy này.", 404)
    pick = var if var and any(v["var"] == var for v in vars_) else vars_[0]["var"]
    g = df[df["var"] == pick]
    steps = sorted(int(s) for s in g["step"].unique())
    d, s = {}, {}
    for st in steps:
        gs = g[g["step"] == st]
        dv = [None] * len(cid)
        sv = [None] * len(cid)
        for c, x, y in zip(gs["cell_id"], gs["diff_p50"], gs["same_sign"]):
            i = idx.get(c)
            if i is not None:
                dv[i] = float(f"{float(x):.6g}")
                sv[i] = round(float(y), 3)
        d[str(st)], s[str(st)] = dv, sv
    return {"var": pick, "vars": vars_, "steps": steps, "start_year": sr["snapshot"]["year"], "diff": d, "same": s,
            "cells": cells["cells"], "provinces": cells["provinces"], "absmax": next(v["absmax"] for v in vars_ if v["var"] == pick),
            "label": var_label(pick), "unit": ev.get(pick, {}).get("unit", ""), "runs": sr.get("runs")}


def get_series(run_id, var, level="region", unit=None):
    import pandas as pd
    check_id(run_id)
    s = read_summary(run_id)
    if s is None:
        raise UiError("Không thấy lần chạy này.", 404)
    if level not in ("region", "province", "world"):
        raise UiError("Chưa có chuỗi này.", 404)
    unit = unit or ("region" if level == "region" else None)
    df = pd.read_parquet(run_dir(run_id) / "series.parquet")
    g = df[(df["var"] == var) & (df["level"] == level)]
    if level == "region":
        rid = s["snapshot"]["id"].split("@")[0]
        g = g[g["unit_id"] == rid] if (g["unit_id"] == rid).any() else g
    elif unit:
        g = g[g["unit_id"] == unit]
    g = g.sort_values("step")
    if g.empty:
        raise UiError("Chưa có chuỗi này.", 404)
    return {"var": var, "label": var_label(var), "start_year": s["snapshot"]["year"],
            "steps": [int(x) for x in g["step"]], "p10": [float(f"{x:.6g}") for x in g["p10"]],
            "p50": [float(f"{x:.6g}") for x in g["p50"]], "p90": [float(f"{x:.6g}") for x in g["p90"]]}


# ---------------------------------------------------------------- so với thực tế (score.json / score.md)
def _parse_md_tables(text):
    sections, cur = [], None
    lines = text.splitlines()
    i = 0
    cap = ""
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("## "):
            cur = {"title": ln[3:].strip(), "tables": [], "text": []}
            sections.append(cur)
            cap = ""
        elif ln.startswith("|") and cur is not None:
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            if rows:
                cur["tables"].append({"caption": cap, "head": rows[0], "rows": rows[1:]})
            cap = ""
            continue
        elif ln.strip() and cur is not None:
            if ln.rstrip().endswith(":") and len(ln) < 90:
                cap = ln.strip().rstrip(":")
            else:
                cur["text"].append(ln.strip())
        i += 1
    return sections


SCORE_HEAD = {"Trong khoảng 80%": "Số thật nằm trong dải", "So với giữ nguyên": "So với đoán giữ nguyên",
              "So với xu hướng": "So với đoán theo xu hướng"}
_BARE = re.compile(r"^(dưới )?([0-9]+(?:,[0-9]+)?)$")


def _pp(v):
    """0,005 trên thang 0 đến 1 -> '0,5 điểm %' (số thập phân kiểu Việt Nam)."""
    m = _BARE.match(v.strip())
    if not m:
        return v
    x = float(m.group(2).replace(",", ".")) * 100
    t = f"{x:.0f}" if x >= 10 else f"{x:.2f}".rstrip("0").rstrip(".")
    return f"{m.group(1) or ''}{t.replace('.', ',')} điểm %"


def polish_score(sections):
    """Chữ dễ hiểu cho bảng chấm điểm: nhãn cột, ô trống, và đơn vị của sai số (điểm % cho tỷ lệ thang 0–1; số đếm đã là %)."""
    for sec in sections:
        for t in sec["tables"]:
            cap = t.get("caption") or ""
            err_cols = set(range(2, len(t["head"]))) if cap == "Sai số" else (
                {i for i, x in enumerate(t["head"]) if x == "Sai số"})
            t["head"] = [SCORE_HEAD.get(x, x) for x in t["head"]]
            if cap.startswith("So với cách giữ nguyên"):
                t["caption"] = cap.replace("So với cách giữ nguyên", "So với đoán giữ nguyên")
            for row in t["rows"]:
                for i, x in enumerate(row):
                    if x.strip() == "không có":
                        row[i] = "—"
                    elif i in err_cols:
                        row[i] = _pp(x)
    return sections


def get_score(run_id):
    check_id(run_id)
    d = run_dir(run_id)
    if not (d / "summary.json").exists():
        raise UiError("Không thấy lần chạy này.", 404)
    md, js = d / "score.md", d / "score.json"
    if not md.exists() or md.stat().st_mtime < (d / "summary.json").stat().st_mtime:
        code, so, se = _run_py(["-m", "scoring.score", f"runs/{run_id}"])
        if code != 0 or not md.exists():
            LOG.warning("scoring lỗi: %s %s", so[-300:], se[-600:])
            raise UiError("Chưa chấm được lần chạy này.", 500)
    secs = polish_score(_parse_md_tables(md.read_text(encoding="utf-8")))
    ev = None
    try:
        ev = read_json(js).get("events", {}).get("message")
    except (OSError, ValueError):
        pass
    keep = [s for s in secs if s["tables"] or s["title"].startswith("Sự kiện")]
    return {"run": run_row(d), "sections": keep, "events": ev}
