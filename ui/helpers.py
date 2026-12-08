"""Phần xử lý dữ liệu cho giao diện: danh mục, địa danh, dựng YAML từ biểu mẫu, ảnh chụp, lần chạy, so sánh, bản đồ.

Không đọc data/truth khi dựng đầu vào, trừ "Theo lịch sử" (mục cuối file, docs/HISTORY-INPUTS.md): chỉ các nguồn ngoại sinh
đã đăng ký trong HISTORY_SOURCES. Phần "So với thực tế" đọc score.json do scoring/ sinh ra.
"""
import hashlib
import importlib.util
import io
import json
import logging
import math
import os
import re
import secrets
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


def start_year_message():
    """Một câu duy nhất cho năm bắt đầu quá MAX_YEAR (biểu mẫu, API chạy, thông số nhánh gốc, số thật)."""
    return f"Chọn năm bắt đầu từ {MAX_YEAR} trở về trước."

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


def _retry_io(fn, tries=8, delay=0.05):
    """Windows báo PermissionError khi file đang được tiến trình khác mở (đọc, quét virus): thử lại vài lần ngắn."""
    for i in range(tries):
        try:
            return fn()
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(delay * (i + 1))


def read_json_retry(path):
    return _retry_io(lambda: read_json(path))


def write_json_atomic(path, obj):
    """Ghi vào file tạm tên riêng (theo tiến trình và số ngẫu nhiên, nên hai tiến trình không đè nhau) rồi đổi tên."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    try:
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        _retry_io(lambda: os.replace(tmp, path))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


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
            "explore_supported": explore_supported(), "max_year": MAX_YEAR}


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


GLOBE_DIR = UI / "static" / "globe"
SEARCH_LABEL = {"WORLD": "Thế giới", "COUNTRY": "Nước", "GROUP": "Khối nước", "REGION": "Vùng", "PROVINCE": "Tỉnh",
                "ETHNIC": "Dân tộc", "admin1": "Tỉnh/bang", "place": "Thành phố"}
CONTINENT_VI = {"Asia": "Châu Á", "Europe": "Châu Âu", "Africa": "Châu Phi", "North America": "Bắc Mỹ",
                "South America": "Nam Mỹ", "Oceania": "Châu Đại Dương", "Antarctica": "Châu Nam Cực"}
# nhóm GREG (G1SHORTNAM) ứng với dân tộc trong danh mục: 5 nhóm đầu cùng bảng với pipeline/ethnic.py, 4 nhóm sau chỉ để tìm kiếm có vị trí
GREG_OF_CATALOG = {"ETH.KINH": "Vietnamese", "ETH.EDE": "Ede", "ETH.JRAI": "Jarai", "ETH.MNONG": "Mnong and Brao", "ETH.BAHNAR": "Banar",
                   "ETH.HMONG": "Miao", "ETH.KHMER": "Khmers", "ETH.TAY": "Tay", "ETH.THAI": "Thai (incl. Thai Nea, Thai Pho)"}
TIER = {"REGION_RUN": 0, "COUNTRY": 1, "WORLD": 1, "GROUP": 1, "REGION": 2, "PROVINCE": 2, "admin1": 2, "ETHNIC": 3, "place": 4}


def _round3(v):
    return None if v is None else [round(float(x), 3) for x in v]


def _union_bbox(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


# từ hành chính chung: bỏ khỏi tên và từ khoá trước khi so (để "paris" không ra "… Parish")
GENERIC_ADMIN = ("parish", "province", "county", "district", "department", "region", "state", "prefecture",
                 "tinh", "quan", "huyen", "hat", "khu vuc", "vung", "bang")
_GENERIC_RE = re.compile(r"\b(?:" + "|".join(GENERIC_ADMIN) + r")\b")


def _form(nm, s):
    """Dạng so khớp của một tên: (chuỗi liền, từ, từ sau khi bỏ từ hành chính chung).

    Tách từ ở dấu cách, gạch nối, dấu nháy; chuỗi liền thì bỏ dấu nháy như c.norm."""
    toks = nm(str(s).replace("'", " ").replace("’", " ")).split()
    st = _GENERIC_RE.sub(" ", " ".join(toks)).split() or toks
    return nm(s), toks, st


def _forms_of(nm, names):
    """[(tên gốc, dạng so khớp)] không lặp (theo chuỗi liền); tên chính đứng đầu."""
    out, seen = [], set()
    for x in names:
        if not x:
            continue
        f = _form(nm, x)
        if f[0] and f[0] not in seen:
            seen.add(f[0])
            out.append((x, f))
    return out


def _level(q, n):
    """Mức khớp của truy vấn q với tên n (cùng dạng _form): 0 trùng hẳn, 1 là phần đầu của cả tên,
    2 mọi từ của truy vấn là phần đầu của các từ liên tiếp trong tên; None nếu không khớp. Không có khớp chứa chuỗi tuỳ ý."""
    if q[0] == n[0] or q[2] == n[2]:
        return 0
    if n[0].startswith(q[0]) or " ".join(n[2]).startswith(" ".join(q[2])):
        return 1
    qt, nt = q[2], n[2]
    for j in range(len(nt) - len(qt) + 1):
        if all(nt[j + i].startswith(t) for i, t in enumerate(qt)):
            return 2
    return None


def _best_level(q, forms):
    """(mức, tên khác tên chính đã khớp hoặc None). Tên chính thắng khi cùng mức."""
    best = None
    for pos, (orig, f) in enumerate(forms):
        lv = _level(q, f)
        if lv is not None and (best is None or lv < best[0]):
            best = (lv, orig if pos else None)
    return best


def _merge_city_admin1(entries, nm):
    """Tỉnh/bang và thành phố cùng tên (chuẩn hoá), tâm cách nhau < 0,5° là một nơi: giữ bbox của tỉnh/bang, nhãn "Thành phố"."""
    by = {}
    for e in entries:
        if e["kind"] == "admin1" and e["lat"] is not None:
            by.setdefault(nm(e["name"]), []).append(e)
    drop = set()
    for k, e in sorted(((k, e) for k, e in enumerate(entries) if e["kind"] == "place"), key=lambda t: -t[1]["pop"]):
        cands = [a for a in by.get(nm(e["name"]), []) if "merged" not in a and math.hypot(a["lat"] - e["lat"], a["lon"] - e["lon"]) < 0.5]
        if not cands:
            continue
        a = min(cands, key=lambda a: math.hypot(a["lat"] - e["lat"], a["lon"] - e["lon"]))
        a.update(merged=True, label=e["label"], context=e["context"], pop=e["pop"])
        a["others"] = list(dict.fromkeys(a["others"] + e["others"]))
        have = {f[0] for _, f in a["forms"]}
        a["forms"] += [x for x in e["forms"] if x[1][0] not in have]
        drop.add(k)
    return [e for k, e in enumerate(entries) if k not in drop]


def globe_index():
    """Chỉ mục tìm kiếm toàn cầu (nước, tỉnh/bang, thành phố, dân tộc), dựng một lần từ ui/static/globe rồi giữ trong bộ nhớ.

    Trả None nếu chưa dựng dữ liệu quả địa cầu (python -m pipeline.globe).
    """
    names_p, places_p = GLOBE_DIR / "names.json", GLOBE_DIR / "places.json"
    if not (names_p.exists() and places_p.exists()):
        return None
    d = ROOT / "input-compiler"
    # khoá bộ nhớ: dữ liệu toàn cầu, danh mục/địa danh bộ biên dịch và danh sách ảnh chụp (ảnh chụp vùng mới -> thẻ `region` mới)
    sig = (names_p.stat().st_mtime_ns, places_p.stat().st_mtime_ns,
           tuple((d / n).stat().st_mtime_ns for n in ("catalog.yaml", "gazetteer.yaml")),
           tuple((x["id"], x["hash"]) for x in list_snapshots()["snapshots"]))
    with _lock:
        hit = _cache.get("globe")
        if hit and hit[0] == sig:
            return hit[1]
    c = compiler()
    nm = c.norm
    names = json.loads(names_p.read_text(encoding="utf-8"))
    pl = json.loads(places_p.read_text(encoding="utf-8"))
    countries, admin1, ethnic = names["countries"], names["admin1"], names["ethnic"]
    cname = lambda k: countries[k]["name"] if 0 <= k < len(countries) else ""  # noqa: E731
    entries = []

    def add(e):
        e["forms"] = _forms_of(nm, e["all_names"])
        e["codes"] = [nm(x) for x in e.pop("codes", []) if x]
        entries.append(e)

    for k, e in enumerate(countries):
        alts = [e["name_en"]]
        ctx = SEARCH_LABEL["COUNTRY"] + (" · " + CONTINENT_VI[e["continent"]] if e.get("continent") in CONTINENT_VI else "")
        cen = e["centroid"] or [None, None]
        add({"id": f"GC.{e['iso3']}", "name": e["name"], "kind": "country", "tier": TIER["COUNTRY"], "label": SEARCH_LABEL["COUNTRY"],
             "context": ctx, "lat": cen[1], "lon": cen[0], "bbox": e["bbox"], "cells_url": None, "region": None,
             "others": [x for x in alts if x and x != e["name"]], "all_names": [e["name"]] + alts, "codes": [e["iso3"], e.get("iso2")],
             "pop": 0, "ref": ("country", k)})
    for k, e in enumerate(admin1):
        ctry = cname(e["country"])
        cen = e["centroid"] or [None, None]
        add({"id": f"GA.{k}", "name": e["name"], "kind": "admin1", "tier": TIER["admin1"], "label": SEARCH_LABEL["admin1"],
             "context": SEARCH_LABEL["admin1"] + (" · " + ctry if ctry else ""), "lat": cen[1], "lon": cen[0], "bbox": e["bbox"],
             "cells_url": None, "region": None, "others": [e["name_en"]] if e["name_en"] and e["name_en"] != e["name"] else [],
             "all_names": [e["name"], e["name_en"]], "pop": 0, "ref": ("admin1", k)})
    for k, e in enumerate(ethnic):
        ctry = cname(e["country"])
        cen = e["centroid"] or [None, None]
        add({"id": f"GE.{k}", "name": e["name"], "kind": "ethnic", "tier": TIER["ETHNIC"], "label": SEARCH_LABEL["ETHNIC"],
             "context": SEARCH_LABEL["ETHNIC"] + (" · " + ctry if ctry else ""), "lat": cen[1], "lon": cen[0], "bbox": e["bbox"],
             "cells_url": f"/api/globe/ethnic_cells?id={k}", "region": None,
             "others": [x for x in (e["name_en"], e.get("greg")) if x and x != e["name"]],
             "all_names": [e["name"], e["name_en"], e.get("greg")], "pop": 0, "ref": ("ethnic", k)})
    rows = pl["rows"]
    for k, (pname, pen, lon, lat, pop, ci, ai) in enumerate(rows):
        ctry = cname(ci)
        adm = admin1[ai]["name"] if 0 <= ai < len(admin1) else ""
        where = ", ".join(x for x in ((adm if adm and nm(adm) != nm(pname) else ""), ctry) if x)
        add({"id": f"GP.{k}", "name": pname, "kind": "place", "tier": TIER["place"], "label": SEARCH_LABEL["place"],
             "context": SEARCH_LABEL["place"] + (" · " + where if where else ""), "lat": lat, "lon": lon, "bbox": None,
             "cells_url": None, "region": None, "others": [pen] if pen and pen != pname else [],
             "all_names": [pname, pen], "pop": pop, "ref": ("place", k, ci, ai)})
    entries = _merge_city_admin1(entries, nm)
    idx = {"entries": entries, "countries": countries, "admin1": admin1, "ethnic": ethnic}
    _link_catalog(idx)
    with _lock:
        _cache["globe"] = (sig, idx)
    return idx


def _admin_has_name(nm, e, names):
    """Tỉnh/bang e có tên (tiếng Việt hoặc tiếng Anh) nằm trong tập tên chuẩn hoá `names`."""
    return nm(e["name"]) in names or nm(e["name_en"]) in names


def _link_catalog(idx):
    """Gắn mục danh mục (bộ biên dịch) với mục toàn cầu: lấy toạ độ, bbox, bối cảnh; mục toàn cầu trùng thì bỏ (danh mục thắng).

    Tây Nguyên và các tỉnh thành viên (theo tên) đánh dấu vùng chạy được cho địa danh nằm trong đó.
    """
    cat, gaz = refs()
    c = compiler()
    nm = c.norm
    countries, admin1, ethnic, entries = idx["countries"], idx["admin1"], idx["ethnic"], idx["entries"]
    by_ref = {e["ref"][:2]: e for e in entries if e["ref"][0] != "place"}
    geo = {}      # id danh mục -> {lat, lon, bbox, context, cells_url, hide: [(kind,k)]}
    vn = next((k for k, e in enumerate(countries) if e["iso3"] == "VNM"), -1)

    def norms(nid):
        return {nm(x) for x in gaz.nodes[nid].get("names", [])} | {nm(nid)}

    def fill(nid, ent, ctx, hide=()):
        cen = [ent["lon"], ent["lat"]] if ent else [None, None]
        geo[nid] = {"lat": cen[1], "lon": cen[0], "bbox": ent["bbox"] if ent else None, "context": ctx,
                    "cells_url": ent["cells_url"] if ent else None, "hide": list(hide)}

    for nid, n in gaz.nodes.items():
        kind = n["kind"]
        if kind == "COUNTRY":
            ns = norms(nid)
            k = next((k for k, e in enumerate(countries) if e.get("iso2") == nid), None)
            if k is None:
                k = next((k for k, e in enumerate(countries) if ns & {nm(e["name"]), nm(e["name_en"]), nm(e["iso3"])}), None)
            ent = by_ref.get(("country", k)) if k is not None else None
            fill(nid, ent, ent["context"] if ent else SEARCH_LABEL["COUNTRY"], [("country", k)] if k is not None else [])
        elif kind == "PROVINCE":
            ns = norms(nid)
            parts = {nm(p) for name in n.get("names", []) for p in re.split(r"\s+-\s+", name) if p}
            both = ns | parts
            ks = [k for k, e in enumerate(admin1) if e["country"] == vn and _admin_has_name(nm, e, both)]
            ents = [by_ref[("admin1", k)] for k in ks]
            fill(nid, None, SEARCH_LABEL["PROVINCE"] + " · " + (countries[vn]["name"] if vn >= 0 else "Việt Nam"), [("admin1", k) for k in ks])
            if ents:
                bb = _union_bbox([e["bbox"] for e in ents])
                geo[nid].update(bbox=bb, lon=(bb[0] + bb[2]) / 2, lat=(bb[1] + bb[3]) / 2)
                if len(ents) == 1:
                    geo[nid].update(lat=ents[0]["lat"], lon=ents[0]["lon"])
        elif kind == "ETHNIC":
            greg = GREG_OF_CATALOG.get(nid)
            ns = norms(nid)
            k = next((k for k, e in enumerate(ethnic) if (greg and e.get("greg") == greg)), None)
            if k is None and not greg:
                k = next((k for k, e in enumerate(ethnic) if ns & {nm(e["name"]), nm(e["name_en"]), nm(e.get("greg") or "")}), None)
            ent = by_ref.get(("ethnic", k)) if k is not None else None
            fill(nid, ent, ent["context"] if ent else SEARCH_LABEL["ETHNIC"], [("ethnic", k)] if k is not None else [])
    for nid, n in gaz.nodes.items():     # vùng: hợp bbox các thành viên
        if n["kind"] == "REGION":
            mem = [geo[m] for m in n.get("members", []) if m in geo and geo[m]["bbox"]]
            bb = _union_bbox([g["bbox"] for g in mem])
            geo[nid] = {"lat": None if not bb else (bb[1] + bb[3]) / 2, "lon": None if not bb else (bb[0] + bb[2]) / 2, "bbox": bb,
                        "context": SEARCH_LABEL["REGION"] + " · " + (countries[vn]["name"] if vn >= 0 else "Việt Nam"), "cells_url": None, "hide": []}
    hidden = {h for g in geo.values() for h in g["hide"]}
    idx["geo"] = geo
    idx["entries"] = [e for e in entries if e["ref"][:2] not in hidden]
    # địa danh trong tỉnh thuộc vùng chạy được -> region (theo ảnh chụp của vùng)
    region_of_admin1 = {}
    mi = map_index()
    for nid, g in geo.items():
        reg = (mi.get(nid) or {}).get("region")
        if reg and gaz.kind(nid) == "PROVINCE":
            for h in g["hide"]:
                region_of_admin1[h[1]] = reg
    for e in idx["entries"]:
        r = e["ref"]
        if r[0] == "admin1" and r[1] in region_of_admin1:
            e["region"] = region_of_admin1[r[1]]
        elif r[0] == "place" and r[3] in region_of_admin1:
            e["region"] = region_of_admin1[r[3]]


def globe_ethnic_cells(k):
    """Chỉ số các ô có nhóm dân tộc k (chỉ số trong names.json.ethnic) trong 3 nhóm lớn nhất."""
    import numpy as np
    idx = globe_index()
    p = GLOBE_DIR / "ethnic.u16"
    if idx is None or not p.exists():
        raise UiError("Chưa có dữ liệu quả địa cầu.", 404)
    if not 0 <= k < len(idx["ethnic"]):
        raise UiError("Không thấy dân tộc này.", 404)
    sig = p.stat().st_mtime_ns
    with _lock:
        hit = _cache.get("ethnic_u16")
        if not hit or hit[0] != sig:
            hit = (sig, np.fromfile(p, dtype="<u2").reshape(-1, 3))
            _cache["ethnic_u16"] = hit
    arr = hit[1]
    return {"cells": np.flatnonzero((arr == k + 1).any(axis=1)).tolist()}


def search_places(q, kinds=None, year=None, limit=12):
    """Tìm địa danh không phân biệt dấu: mục danh mục của bộ biên dịch (có `map`) và, khi không lọc `kinds`, cả mục toàn cầu.

    kinds: danh sách loại cho phép (chỉ danh mục); year: năm đang xem (lọc theo ranh giới năm đó).
    Mức khớp: 0 trùng hẳn tên, 1 là phần đầu của cả tên, 2 các từ của truy vấn là phần đầu của các từ liên tiếp trong tên
    (tách ở dấu cách, gạch nối, dấu nháy; bỏ từ hành chính chung như parish, county, tỉnh trước khi so). Mức 2 chỉ hiện khi
    có dưới 5 kết quả mức 0 và 1. Mã nước (2–3 chữ) chỉ khớp khi truy vấn đúng 2–3 chữ, tính mức 1 và đứng sau tên khớp đầu.
    Cùng mức thì vùng chạy được, nước, tỉnh, dân tộc, thành phố (đông dân trước). Khớp bằng tên khác (tên tiếng Anh...)
    thì tên đó được ghi thêm vào cuối `context`. Mục trùng cả tên lẫn `context` chỉ giữ một.
    """
    cat, gaz = refs()
    c = compiler()
    q = (q or "").strip()
    if not q and not kinds:
        return []
    nm = c.norm
    qf = _form(nm, q) if q else None
    code_ok = bool(q) and 2 <= len(q) <= 3 and qf[0] != ""
    mi = map_index()
    gi = globe_index()
    geo = (gi or {}).get("geo") or {}
    out = []

    def judge(forms, codes):
        """(mức, mã nước?, tên khác đã khớp) hoặc None."""
        if qf is None:
            return 1, 0, None
        best = _best_level(qf, forms)
        hit = (best[0], 0, best[1]) if best else None
        if code_ok and qf[0] in codes and (hit is None or hit[0] > 1):
            hit = (1, 1, None)
        return hit

    def ctx_of(base, via):
        return base + (" · " + via if via else "")

    for nid in sorted(gaz.nodes):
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
        hit = judge(_forms_of(nm, names), [nm(nid)] if "." not in nid else [])
        if hit is None:
            continue
        kind = gaz.kind(nid)
        g = geo.get(nid) or {}
        m = mi.get(nid)
        region = m["region"] if m else None
        tier = TIER["REGION_RUN"] if (kind == "REGION" and m) else TIER.get(kind, 2)
        out.append({"map": m, "id": nid, "name": gaz.name(nid), "kind": kind.lower(), "kind_label": SEARCH_LABEL[kind],
                    "context": ctx_of(g.get("context") or SEARCH_LABEL[kind], hit[2]), "lat": g.get("lat"), "lon": g.get("lon"),
                    "bbox": _round3(g.get("bbox")), "cells_url": g.get("cells_url"), "region": region,
                    "others": names[1:], "valid": ok, "from": lo, "to": hi,
                    "_lv": hit[0], "_rank": (hit[0], hit[1], tier, 0 if ok else 1, 0, len(names[0]) if names else 0)})
    if gi and q and not kinds:
        for e in gi["entries"]:
            hit = judge(e["forms"], e["codes"])
            if hit is None:
                continue
            out.append({"map": None, "id": e["id"], "name": e["name"], "kind": e["kind"], "kind_label": e["label"],
                        "context": ctx_of(e["context"], hit[2]),
                        "lat": e["lat"], "lon": e["lon"], "bbox": _round3(e["bbox"]), "cells_url": e["cells_url"], "region": e["region"],
                        "others": e["others"], "valid": True, "from": None, "to": None,
                        "_lv": hit[0], "_rank": (hit[0], hit[1], e["tier"], 0, -e["pop"], len(e["name"]))})
    out.sort(key=lambda x: x["_rank"])
    seen, res = set(), []
    for x in out:
        key = (x["name"], x["context"])
        if key not in seen:
            seen.add(key)
            res.append(x)
    if sum(1 for x in res if x["_lv"] <= 1) >= 5:
        res = [x for x in res if x["_lv"] <= 1]
    for x in res:
        x.pop("_rank")
        x.pop("_lv")
    return res[:limit]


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


def describe_op(r):
    """Một thao tác bằng chữ thường, vd 'Giá cà phê thế giới ×1,5' (không kèm tháng)."""
    op = r.get("op")
    if op == "scale":
        txt = f"×{vn_num(r['value'])}"
    elif op == "add":
        txt = ("+" if r["value"] >= 0 else "−") + vn_num(abs(r["value"]))
    elif op == "set":
        txt = f"= {vn_num(r['value'])}"
    else:
        txt = "theo chuỗi"
    return f"{var_label(r['var'])} {txt}"


def ops_of(compiled, start_year):
    """Danh sách thao tác theo tháng: [{step, month_label, text}], mỗi thao tác một dòng."""
    items = sorted(compiled.get("interventions", []), key=lambda r: r["step"])
    return [{"step": r["step"], "month_label": month_label(r["step"], start_year), "text": describe_op(r)} for r in items]


def describe_compiled(compiled, start_year, limit=2):
    """Mô tả ngắn các thay đổi của một đầu vào, vd 'Giá cà phê ×1,5 từ 1/1994'."""
    items = sorted(compiled.get("interventions", []), key=lambda r: r["step"])
    if not items:
        return "Không nhập gì"
    parts = [f"{describe_op(r)} từ {r['step'] % 12 + 1}/{start_year + r['step'] // 12}" for r in items]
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
        d = describe_compiled(c, year)
        # nhánh chạy từ nút "Theo lịch sử" (biểu mẫu lưu trong runmeta mang dấu history)
        if meta and (meta.get("form") or {}).get("history") and meta.get("kind") == "branch":
            return "Theo lịch sử: " + d
        return d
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
    comp = compiled_index().get(s.get("input_hash"))
    return {"id": d.name, "snapshot": snap.get("id"), "year": year, "runs": s.get("runs"), "start_step": s.get("start_step"),
            "place": gaz.name(rid) if rid in gaz.nodes else rid, "desc": run_desc(s, meta),
            "ops": ops_of(comp, year) if comp is not None else [],
            "stop_step": stop, "stop_reason": s.get("stop_reason"), "stop_label": month_label(stop, year) if year else "",
            "until": s.get("until"), "input_hash": (s.get("input_hash") or "")[:12], "date": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.stat().st_mtime)),
            "ts": st.stat().st_mtime, "seconds": s.get("seconds"), "mode": s.get("mode"),
            "intervened": [var_label(v) for v in (iv or [])], "is_base": iv == [],
            "has_members": (d / "members.npz").exists(), "has_score": (d / "score.json").exists(),
            "compares": cmp_files, "fp_ok": s.get("model_fingerprint") == fingerprint(),
            "from_run": meta.get("from_run"), "fork_step": meta.get("fork_step"), "base_run": meta.get("base_run"),
            "kind": meta.get("kind"), "bai_pending": meta.get("bai_pending") if isinstance(meta.get("bai_pending"), dict) else None,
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


# ---------------------------------------------------------------- theo lịch sử và thông số nhánh gốc
# Xem docs/HISTORY-INPUTS.md. Sổ đăng ký: đòn bẩy -> nguồn số thật. Thêm số thật mới = thêm một mục ở đây
# (và một hàm nạp ở HISTORY_LOADERS nếu chưa có kiểu nạp phù hợp); giao diện không phải sửa.
SEAL_YEAR = 2010          # năm >= 2010 là vùng niêm phong (SPEC, docs/CALIBRATION.md): nguồn không ngoại sinh không được cho ra
HISTORY_MONTH = 7         # trung bình năm đặt tại giữa năm
HISTORY_SOURCES = {
    "price.coffee": {
        "loader": "truth_annual",
        "path": "data/truth/price.coffee.parquet",    # World Bank Pink Sheet, Robusta, USD/kg, 1986-2019
        "unit_id": "WORLD",                           # "WORLD" hoặc "REGION" (mã vùng bắt đầu)
        "target": "WORLD",                            # nơi ghi vào biểu mẫu: "WORLD" hoặc "REGION"
        "op": "series", "interp": "linear",
        "exogenous": True,                            # giá thế giới không bị niêm phong (D2); chỉ nguồn ngoại sinh mới được qua năm 2010
        "tag": "Số thật · World Bank",
    },
}


def _truth_annual(entry, region, y0, y1):
    """[(năm, giá trị)] cho y0..y1 từ file parquet dạng data/truth (cột unit_id, year, value)."""
    import pandas as pd
    unit = region if entry["unit_id"] == "REGION" else entry["unit_id"]
    hi = y1 if entry.get("exogenous") else min(y1, SEAL_YEAR - 1)
    # lọc ngay khi đọc: nguồn không ngoại sinh không bao giờ nạp dòng từ năm niêm phong
    df = pd.read_parquet(ROOT / entry["path"], columns=["unit_id", "year", "value"],
                         filters=[("year", ">=", int(y0)), ("year", "<=", int(hi))])
    df = df[df["unit_id"] == unit].sort_values("year")
    return [(int(y), float(v)) for y, v in zip(df["year"], df["value"])]


HISTORY_LOADERS = {"truth_annual": _truth_annual}


def history_points(var, region, y0, y1):
    """Số thật của một đòn bẩy trong năm y0..y1: [(năm, giá trị)]; [] nếu không có.

    Năm từ SEAL_YEAR trở đi bị bỏ với mọi nguồn không khai exogenous, và bỏ cả năm vượt MAX_YEAR."""
    entry = HISTORY_SOURCES.get(var)
    if entry is None:
        return []
    y1 = min(int(y1), MAX_YEAR)
    if not entry.get("exogenous"):
        y1 = min(y1, SEAL_YEAR - 1)
    if int(y0) > y1:
        return []
    pts = HISTORY_LOADERS[entry["loader"]](entry, region, int(y0), y1)
    return [(y, v) for y, v in pts if int(y0) <= y <= y1 and (entry.get("exogenous") or y < SEAL_YEAR)]


def history_series_text(points):
    """[(năm, giá trị)] -> '1991-07: 1,0708; 1992-07: 0,94' (dấu phẩy thập phân như ô nhập của biểu mẫu)."""
    return "; ".join(f"{y}-{HISTORY_MONTH:02d}: " + fmt_num(v).replace(".", ",") for y, v in points)


def history_inputs(region, year, until=None):
    """Các dòng biểu mẫu cho mọi đòn bẩy có số thật từ năm bắt đầu tới năm kết thúc, và danh sách đòn bẩy chưa có số thật."""
    cat, gaz = refs()
    try:
        year = int(year)
    except (TypeError, ValueError):
        raise UiError("Chọn năm bắt đầu.")
    if not year <= MAX_YEAR:
        raise UiError(start_year_message())
    until = year + 9 if until in (None, "") else int(until)
    until = min(until, MAX_YEAR)
    if until < year:
        raise UiError(f"Năm kết thúc từ {year} đến {MAX_YEAR}.")
    if not region or region not in gaz.nodes:
        raise UiError("Chọn nơi bắt đầu.")
    rows, missing = [], []
    for var in sorted(supported_levers(), key=lambda v: list(cat["vars"]).index(v) if v in cat["vars"] else 999):
        spec = cat["vars"].get(var)
        if spec is None:
            continue
        entry = HISTORY_SOURCES.get(var)
        pts = history_points(var, region, year, until) if entry else []
        if not pts:
            missing.append({"var": var, "label": spec["label"], "unit": spec["unit"], "help": spec.get("help", "")})
            continue
        tid = region if entry["target"] == "REGION" else "WORLD"
        rows.append({"year": pts[0][0], "month": str(HISTORY_MONTH), "var": var, "op": entry["op"],
                     "value": history_series_text(pts), "duration": "", "interp": entry.get("interp", "step"),
                     "target": tid, "targetName": gaz.name(tid), "edge_from": "", "edge_fromName": "", "edge_to": "", "edge_toName": "",
                     "src": entry["tag"]})
    return {"region": region, "year": year, "until": until, "operations": rows, "missing": missing}


def history_flag(form, until_year):
    """Giữ nhãn "Theo lịch sử" cho biểu mẫu chỉ khi mọi dòng số thật còn nguyên (chưa sửa, chưa xoá)
    và không có dòng nào khác: dòng nhắm vào đòn bẩy số thật chưa phủ cũng làm mất nhãn. Nhãn chỉ là ghi chú: lỗi gì cũng trả None, không làm hỏng lần chạy."""
    flag = form.get("history")
    if not flag:
        return None
    try:
        start = form.get("start") or {}
        h = history_inputs(start.get("region"), start.get("year"), until_year)
        rows = [r for r in form.get("rows") or [] if isinstance(r, dict) and r.get("var")]       # dòng trống chưa chọn gì không tính
        key = lambda r: (r.get("var"), str(r.get("value")), str(r.get("year")), str(r.get("month")), r.get("op"))  # noqa: E731
        need = {(r["var"], r["value"], str(r["year"]), r["month"], r["op"]) for r in h["operations"]}
        if not need or not need <= {key(r) for r in rows}:
            return None
        if any(key(r) not in need for r in rows):
            return None                         # có dòng khác số thật (đòn bẩy số thật chưa phủ, hoặc dòng thêm cho đòn bẩy đã phủ): không còn là thuần lịch sử
        return {"start": h["year"], "until": h["until"]}
    except UiError as e:
        LOG.info("Bỏ nhãn Theo lịch sử: %s", e.message)
        return None
    except Exception:
        LOG.exception("Không xác định được nhãn Theo lịch sử, bỏ nhãn")
        return None


def _lever_specs():
    """Đòn bẩy trong engine/vars (kind: lever): id, đơn vị, mức mặc định, khoảng, cấp."""
    d = ROOT / "engine" / "vars"
    out = {}
    for p in sorted(d.glob("*.yaml")):
        try:
            v = yaml.safe_load(p.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            LOG.exception("Không đọc được %s", p)
            continue
        if isinstance(v, dict) and v.get("kind") == "lever":
            out[v["id"]] = v
    return out


def _snapshot_lever_values(snapshot_id):
    """Giá trị đòn bẩy ghi sẵn trong ảnh chụp: world.json (cấp thế giới) và cột của provinces.parquet (cấp tỉnh)."""
    import pandas as pd
    d = ROOT / "data" / "snapshots" / snapshot_id
    out = {}
    try:
        out.update({k: float(v) for k, v in read_json(d / "world.json").items() if isinstance(v, (int, float))})
        prov = pd.read_parquet(d / "provinces.parquet")
        for c in prov.columns:
            if "." in c and not c.endswith("__conf") and prov[c].notna().any() and c not in out:
                out[c] = float(prov[c].median())
    except (OSError, ValueError):
        pass
    return out


def base_params(snapshot_id):
    """Mọi đòn bẩy: tên, giá trị lúc bắt đầu, đơn vị, và máy làm gì khi không nhập (đọc từ engine/vars và ảnh chụp)."""
    info = snapshot_info(snapshot_id)
    if info["year"] > MAX_YEAR:
        raise UiError(start_year_message())
    cat, gaz = refs()
    snap = _snapshot_lever_values(snapshot_id)
    items = []
    for vid, sp in _lever_specs().items():
        c = cat["vars"].get(vid)
        if c is None:
            continue
        if vid in snap:
            val, from_snap = snap[vid], True
        elif sp.get("default") is not None:
            val, from_snap = float(sp["default"]), False
        else:
            val, from_snap = None, False
        if from_snap and sp.get("level") == "world":
            how = f"Giữ nguyên mức năm {info['year'] - 1}"
        else:
            how = "Giữ nguyên như lúc bắt đầu"
        items.append({"var": vid, "label": c["label"], "unit": sp.get("unit") or c["unit"],
                      "value": val, "value_text": "—" if val is None else fmt_num(val).replace(".", ","), "how": how,
                      "history": vid in HISTORY_SOURCES})
    order = list(cat["vars"])
    items.sort(key=lambda x: order.index(x["var"]))
    return {"snapshot": snapshot_id, "place": info["region_name"], "year": info["year"], "items": items}
