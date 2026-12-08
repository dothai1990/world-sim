#!/usr/bin/env python3
"""Biên dịch file đầu vào World-Sim (YAML) thành bản ghi chuẩn cho engine.

    python compile.py inputs/vi-du.yaml          # biên dịch, ghi vi-du.compiled.json
    python compile.py --vars                     # xem danh sách biến
    python compile.py --find "tay nguyen"        # tra địa danh / dân tộc

Nguyên tắc (SPEC D14): engine chỉ nhận bản ghi có cấu trúc.
- Dòng `note` (mô tả bằng lời) bị bỏ, engine không đọc.
- Thời điểm đổi thành số bước (tháng) tính từ điểm bắt đầu.
- Khối nước / vùng được tách thành thành viên theo ranh giới TẠI NĂM BẮT ĐẦU,
  không dùng hiểu biết về những gì xảy ra sau đó.
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import re
import sys
import unicodedata
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
SCHEMA_IN = "wsim-input/0.1"
SCHEMA_OUT = "wsim-compiled/0.1"
ITEM_KEYS = {"t", "target", "edge", "var", "op", "value", "duration", "interp", "note"}
EDGE_KINDS = {"WORLD", "COUNTRY", "GROUP"}
KIND_LABEL = {"WORLD": "thế giới", "COUNTRY": "nước", "GROUP": "khối nước",
              "REGION": "vùng", "PROVINCE": "tỉnh", "ETHNIC": "dân tộc"}


class InputError(Exception):
    pass


class CompileErrors(Exception):
    def __init__(self, errors):
        super().__init__("\n".join(errors))
        self.errors = errors


def norm(s):
    s = str(s).strip().lower().replace("đ", "d")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.replace("'", "").replace("’", "")
    return re.sub(r"[\s_\-–]+", " ", s).strip()


def load_yaml(path):
    with io.open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def parse_month(v, where):
    if isinstance(v, bool):
        v = None
    if isinstance(v, int):
        return (v, 1)
    if isinstance(v, (dt.date, dt.datetime)):
        return (v.year, v.month)
    m = re.fullmatch(r"(\d{4})(?:-(\d{1,2}))?", str(v).strip()) if v is not None else None
    if not m or not 1 <= int(m.group(2) or 1) <= 12:
        raise InputError(f"{where}: ghi thời điểm dạng 1991 hoặc 1991-02.")
    return (int(m.group(1)), int(m.group(2) or 1))


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def fmt_num(v):
    return f"{v:g}" if isinstance(v, float) else str(v)


class Gazetteer:
    def __init__(self, data):
        self.nodes = data["nodes"]
        self.index = {}
        for nid, n in self.nodes.items():
            for name in [nid] + list(n.get("names", [])):
                self.index.setdefault(norm(name), set()).add(nid)

    def name(self, nid):
        names = self.nodes[nid].get("names")
        return names[0] if names else nid

    def kind(self, nid):
        return self.nodes[nid]["kind"]

    def valid(self, nid, ym):
        lo, hi = self.nodes[nid].get("valid") or [None, None]
        return ((lo is None or parse_month(lo, nid) <= ym)
                and (hi is None or ym < parse_month(hi, nid)))

    def resolve(self, name, where, kinds, ym):
        ids = self.index.get(norm(name)) if name is not None else None
        if not ids:
            raise InputError(f"{where}: không thấy “{name}”. Tra tên: python compile.py --find \"{name}\"")
        fit = sorted(i for i in ids if self.kind(i) in kinds)
        if not fit:
            have = KIND_LABEL[self.kind(sorted(ids)[0])]
            need = " hoặc ".join(sorted({KIND_LABEL[k] for k in kinds}))
            raise InputError(f"{where}: “{name}” là {have}, chỗ này cần {need}.")
        if len(fit) > 1:
            raise InputError(f"{where}: “{name}” trùng nhiều nơi ({', '.join(fit)}), ghi mã thay cho tên.")
        nid = fit[0]
        if not self.valid(nid, ym):
            raise InputError(f"{where}: “{name}” không có vào năm bắt đầu.")
        return nid

    def members(self, nid, ym):
        """Thành viên còn tồn tại tại thời điểm ym (dùng năm bắt đầu)."""
        if "members" not in self.nodes[nid]:
            return [nid]
        return sorted(m for m in self.nodes[nid]["members"] if self.valid(m, ym))

    def find(self, query):
        q = norm(query)
        hits = set()
        for key, ids in self.index.items():
            if q in key:
                hits |= ids
        return sorted(hits)


def load_refs(catalog_path=None, gazetteer_path=None):
    catalog = load_yaml(catalog_path or HERE / "catalog.yaml")
    gaz = Gazetteer(load_yaml(gazetteer_path or HERE / "gazetteer.yaml"))
    return catalog, gaz


def _unit(spec):
    u = spec["unit"]
    return f" trên thang {u}" if "–" in u and not u.startswith("cấp") else f" {u}"


def _check_range(v, spec, where):
    if not is_number(v):
        raise InputError(f"{where}: value cần là số.")
    lo, hi = spec.get("min"), spec.get("max")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise InputError(f"{where}: {spec['label']} chỉ nhận từ {fmt_num(lo)} đến {fmt_num(hi)} ({spec['unit']}).")


def _compile_item(i, it, catalog, gaz, start_ym):
    where = f"Mục {i}"
    if not isinstance(it, dict):
        raise InputError(f"{where}: sai dạng. Mỗi mục bắt đầu bằng dấu - và có các dòng t, var, op, value.")
    extra = sorted(set(it) - ITEM_KEYS)
    if extra:
        raise InputError(f"{where}: bỏ dòng {', '.join(extra)}, engine không dùng.")
    var = it.get("var")
    spec = catalog["vars"].get(var)
    if not spec:
        raise InputError(f"{where}: chưa có biến “{var}”. Xem danh sách: python compile.py --vars")
    where = f"Mục {i} ({spec['label']})"
    if "t" not in it:
        raise InputError(f"{where}: thiếu t (thời điểm).")
    ym = parse_month(it["t"], where)
    if ym < start_ym:
        raise InputError(f"{where}: thời điểm trước năm bắt đầu.")
    step = (ym[0] - start_ym[0]) * 12 + ym[1] - start_ym[1]

    op = it.get("op")
    if op not in spec["ops"]:
        raise InputError(f"{where}: op chỉ nhận {' / '.join(spec['ops'])}.")
    rec = {"step": step, "var": var, "op": op}

    if spec["scope"] == "edge":
        e = it.get("edge")
        if "target" in it:
            raise InputError(f"{where}: biến này dùng edge, bỏ dòng target.")
        if not isinstance(e, dict) or not {"from", "to"} <= set(e):
            raise InputError(f"{where}: cần dòng edge: {{from: ..., to: ...}}.")
        a = gaz.resolve(e["from"], where, EDGE_KINDS, start_ym)
        b = gaz.resolve(e["to"], where, EDGE_KINDS, start_ym)
        edges = sorted([x, y] for x in gaz.members(a, start_ym)
                       for y in gaz.members(b, start_ym) if x != y)
        if not edges:
            raise InputError(f"{where}: from và to trùng nhau.")
        rec["edges"] = edges
        label_target = f"{gaz.name(a)} → {gaz.name(b)}"
    else:
        if "edge" in it:
            raise InputError(f"{where}: biến này dùng target, bỏ dòng edge.")
        if it.get("target") is None:
            raise InputError(f"{where}: thiếu target (nơi chịu tác động).")
        nid = gaz.resolve(it["target"], where, set(spec["scope"]), start_ym)
        rec["target"] = nid
        if gaz.kind(nid) == "REGION":
            rec["provinces"] = gaz.members(nid, start_ym)
        label_target = gaz.name(nid)

    v = it.get("value")
    if op == "series":
        if isinstance(v, dict):
            pairs = list(v.items())
        elif isinstance(v, list) and all(isinstance(p, list) and len(p) == 2 for p in v):
            pairs = [tuple(p) for p in v]
        else:
            raise InputError(f"{where}: series ghi dạng {{1990: 1.2, 1991: 1.5}}.")
        if not pairs:
            raise InputError(f"{where}: series chưa có số nào.")
        series = []
        for t, x in pairs:
            pym = parse_month(t, where)
            if pym < start_ym:
                raise InputError(f"{where}: series có mốc trước năm bắt đầu.")
            _check_range(x, spec, where)
            series.append([(pym[0] - start_ym[0]) * 12 + pym[1] - start_ym[1], x])
        series.sort()
        if len({s for s, _ in series}) != len(series):
            raise InputError(f"{where}: series có mốc bị lặp.")
        rec["series"] = series
        rec["step"] = min(rec["step"], series[0][0])
        interp = it.get("interp", "step")
        if interp not in ("step", "linear"):
            raise InputError(f"{where}: interp chỉ nhận step hoặc linear.")
        rec["interp"] = interp
        if "duration" in it:
            raise InputError(f"{where}: series không dùng duration, bỏ dòng này.")
        label_op = f"chuỗi {len(series)} mốc"
    else:
        if "interp" in it:
            raise InputError(f"{where}: interp chỉ dùng cho series.")
        if op == "scale":
            if not is_number(v) or v < 0:
                raise InputError(f"{where}: scale cần số từ 0 trở lên (0.2 = còn 20%).")
            label_op = f"× {fmt_num(v)}"
        elif op == "add":
            if not is_number(v):
                raise InputError(f"{where}: value cần là số.")
            label_op = f"{'+' if v >= 0 else ''}{fmt_num(v)}{_unit(spec)}"
        else:  # set
            _check_range(v, spec, where)
            label_op = f"= {fmt_num(v)}{_unit(spec)}"
        rec["value"] = v
        d = it.get("duration", spec.get("default_duration", "permanent"))
        if d == "permanent":
            rec["duration"] = None
        elif isinstance(d, int) and not isinstance(d, bool) and d > 0:
            rec["duration"] = d
            label_op += f", {d} tháng"
        else:
            raise InputError(f"{where}: duration ghi số tháng (vd 6) hoặc permanent.")

    view = {"step": rec["step"], "t": f"{ym[0]}-{ym[1]:02d}", "label": spec["label"],
            "target": label_target, "op": label_op}
    return rec, view


def _key(rec):
    where = rec.get("target") or json.dumps(rec["edges"])
    return (rec["var"], where)


def compile_input(doc, catalog, gaz):
    """Trả về (compiled, views, warnings). Lỗi thì ném CompileErrors."""
    if not isinstance(doc, dict):
        raise CompileErrors(["File trống hoặc sai dạng."])
    errors, warnings = [], []
    if doc.get("schema") != SCHEMA_IN:
        errors.append(f"Dòng đầu cần ghi: schema: {SCHEMA_IN}")
    mode = doc.get("mode", "verify")
    if mode not in ("verify", "explore"):
        errors.append("mode chỉ nhận verify (kiểm chứng) hoặc explore (khám phá).")
    start = doc.get("start") or {}
    year = start.get("year")
    if not is_number(year) or not isinstance(year, int):
        raise CompileErrors(errors + ["Ghi năm bắt đầu ở start.year, ví dụ 1990."])
    start_ym = (year, 1)
    try:
        region = gaz.resolve(start.get("region"), "Điểm bắt đầu", {"COUNTRY", "REGION", "PROVINCE"}, start_ym)
    except InputError as e:
        raise CompileErrors(errors + [str(e)])

    items = doc.get("interventions") or []
    if not isinstance(items, list):
        raise CompileErrors(errors + ["interventions cần là danh sách, mỗi mục bắt đầu bằng dấu -."])
    recs, views, src = [], [], []
    for i, it in enumerate(items, 1):
        try:
            rec, view = _compile_item(i, it, catalog, gaz, start_ym)
        except InputError as e:
            errors.append(str(e))
            continue
        recs.append(rec)
        views.append(view)
        src.append(i)

    # Hai mục cùng gán (set/series) một biến, cùng nơi, cùng thời điểm thì mâu thuẫn.
    seen = {}
    for rec, i in zip(recs, src):
        if rec["op"] not in ("set", "series"):
            continue
        k = _key(rec) + (rec["step"],)
        if k in seen:
            errors.append(f"Mục {seen[k]} và mục {i} cùng gán một biến, cùng nơi, cùng lúc. Giữ một mục.")
        else:
            seen[k] = i

    if errors:
        raise CompileErrors(errors)

    if mode == "verify":
        given = {r["var"] for r in recs}
        for var, spec in catalog["vars"].items():
            if spec["kind"] == "external" and spec["scope"] != "edge" and var not in given:
                warnings.append(f"{spec['label']} chưa nhập, máy giữ theo xu hướng trước năm {year}.")

    # Ổn định: cùng bước thì giữ nguyên thứ tự trong file (scale rồi add khác add rồi scale).
    order = sorted(range(len(recs)), key=lambda j: (recs[j]["step"], j))
    compiled = {
        "schema": SCHEMA_OUT,
        "mode": mode,
        "boundary": "closed" if mode == "verify" else "historical",
        "start": {"snapshot": f"{region}@{year}"},
        "step_unit": "month",
        "interventions": [recs[j] for j in order],
    }
    blob = json.dumps(compiled, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    compiled["hash"] = hashlib.sha256(blob.encode("utf-8")).hexdigest()
    return compiled, [views[j] for j in order], warnings, gaz.name(region)


def _print_vars(catalog):
    print(f"{'Biến':<28} {'Tên':<34} {'Đơn vị':<30} Nơi tác động")
    for var, s in catalog["vars"].items():
        on = "edge (from → to)" if s["scope"] == "edge" else ", ".join(KIND_LABEL[k] for k in s["scope"])
        print(f"{var:<28} {s['label']:<34} {s['unit']:<30} {on}")


def _print_find(gaz, query):
    hits = gaz.find(query)
    if not hits:
        print("Không thấy.")
        return
    for nid in hits:
        n = gaz.nodes[nid]
        extra = f"  ({', '.join(n['names'][1:])})" if len(n.get("names", [])) > 1 else ""
        print(f"{nid:<22} {KIND_LABEL[n['kind']]:<10} {gaz.name(nid)}{extra}")


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(description="Biên dịch đầu vào World-Sim.")
    ap.add_argument("file", nargs="?")
    ap.add_argument("-o", "--out")
    ap.add_argument("--vars", action="store_true")
    ap.add_argument("--find")
    a = ap.parse_args(argv)
    catalog, gaz = load_refs()
    if a.vars:
        _print_vars(catalog)
        return 0
    if a.find:
        _print_find(gaz, a.find)
        return 0
    if not a.file:
        ap.print_help()
        return 2
    try:
        doc = load_yaml(a.file)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        line = f" dòng {mark.line + 1}" if mark else ""
        print(f"File sai cú pháp YAML ở{line}. Kiểm tra dấu hai chấm và thụt lề.", file=sys.stderr)
        return 1
    try:
        compiled, views, warnings, region_name = compile_input(doc, catalog, gaz)
    except CompileErrors as e:
        print("Chưa biên dịch được, sửa các chỗ sau:", file=sys.stderr)
        for msg in e.errors:
            print(f"  - {msg}", file=sys.stderr)
        return 1
    out = Path(a.out) if a.out else Path(a.file).with_suffix(".compiled.json")
    with io.open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(compiled, f, ensure_ascii=False, indent=2)
        f.write("\n")
    mode_txt = ("kiểm chứng (thế giới bên ngoài không dùng dữ liệu thật)" if compiled["mode"] == "verify"
                else "khám phá (thế giới bên ngoài theo dữ liệu thật)")
    print(f"Đã biên dịch: {out}")
    print(f"Chế độ: {mode_txt}")
    print(f"Bắt đầu: {region_name}, {doc['start']['year']}")
    print(f"Mã phiên bản: {compiled['hash'][:12]}")
    print(f"\n{'Bước':>5}  {'Tháng':<8} {'Biến':<30} {'Tác động lên':<26} Thao tác")
    for v in views:
        print(f"{v['step']:>5}  {v['t']:<8} {v['label']:<30} {v['target']:<26} {v['op']}")
    if warnings:
        print("\nCần biết:")
        for w in warnings:
            print(f"  - {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
