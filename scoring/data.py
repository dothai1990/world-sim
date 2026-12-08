"""Đọc khai báo biến, ảnh chụp bắt đầu và kho số liệu thật; dựng lại số thật theo ranh giới của ảnh chụp."""
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from . import ScoreError

HOLDOUT_CONFIG = Path(__file__).resolve().parents[1] / "calibration" / "sealed.yaml"


def holdout_start(path=None):
    """Năm đầu của phần số thật niêm phong cho kiểm tra giữ lại (calibration/sealed.yaml, khoá `sealed_from`). Không có file thì None.

    Chỉ đọc con số này; bộ chấm không bao giờ đọc kho số thật bị niêm phong."""
    p = Path(path) if path else HOLDOUT_CONFIG
    try:
        text = p.read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"^\s*sealed_from\s*:\s*(\d{4})\s*(?:#.*)?$", text, re.M)
    return int(m.group(1)) if m else None


def holdout_end(path=None):
    """Năm cuối của phần số thật niêm phong (calibration/sealed.yaml, khoá `sealed_to`). Không có file hoặc khoá thì None. Chỉ đọc con số."""
    p = Path(path) if path else HOLDOUT_CONFIG
    try:
        text = p.read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"^\s*sealed_to\s*:\s*(\d{4})\s*(?:#.*)?$", text, re.M)
    return int(m.group(1)) if m else None


CONF_RANK = {"green": 0, "yellow": 1, "grey": 2}
CONF_NAME = {v: k for k, v in CONF_RANK.items()}
LEVELS = ("region", "province", "cell")


# ---------- khai báo biến (engine/vars/*.yaml) ----------

def _parse_flat_yaml(text):
    """Đọc file yaml phẳng 'khoá: giá trị' khi máy không có PyYAML (file biến của engine đều phẳng)."""
    out = {}
    for line in text.splitlines():
        line = re.sub(r"(^|\s)#.*$", "", line).rstrip()
        if not line or line.startswith((" ", "\t")) or ":" not in line:
            continue
        k, v = line.split(":", 1)
        v = v.strip()
        if v.startswith("[") and v.endswith("]"):
            try:
                v = json.loads(v)
            except ValueError:
                v = [x.strip() for x in v[1:-1].split(",")]
        elif v.lower() in ("true", "false"):
            v = v.lower() == "true"
        elif v.lower() in ("null", "~", ""):
            v = None
        elif v[:1] in ("'", '"') and v[-1:] == v[:1]:
            v = v[1:-1]
        out[k.strip()] = v
    return out


def load_var_specs(vars_dir):
    try:
        import yaml
    except ImportError:  # pragma: no cover - phụ thuộc môi trường
        yaml = None
    specs = {}
    for f in sorted(Path(vars_dir).glob("*.yaml")):
        text = f.read_text(encoding="utf-8")
        d = yaml.safe_load(text) if yaml else _parse_flat_yaml(text)
        if not isinstance(d, dict) or "id" not in d:
            continue
        specs[d["id"]] = {
            "id": d["id"], "label": d.get("label", d["id"]), "unit": d.get("unit", ""),
            "level": d.get("level"), "kind": d.get("kind"), "range": d.get("range"),
            "aggregate": d.get("aggregate"), "exogenous": bool(d.get("exogenous", False)),
        }
    if not specs:
        raise ScoreError(f"Không thấy khai báo biến nào trong '{vars_dir}', hãy kiểm tra đường dẫn --vars.")
    return specs


def is_fraction(spec):
    """Biến tỷ lệ 0-1: báo sai số tuyệt đối; biến còn lại báo sai số tương đối (chia cho số thật trung bình)."""
    r = spec.get("range")
    return bool(r) and len(r) == 2 and r[0] == 0 and r[1] == 1


# ---------- ảnh chụp bắt đầu ----------

def load_start_snapshot(snap_dir, snapshot_id, expected_hash=None):
    p = Path(snap_dir) / snapshot_id
    if not p.is_dir():
        raise ScoreError(f"Không thấy ảnh chụp '{snapshot_id}' trong '{snap_dir}', hãy kiểm tra --snapshots.")
    try:
        meta = json.loads((p / "meta.json").read_text(encoding="utf-8"))
        cells = pd.read_parquet(p / "cells.parquet")
    except (OSError, ValueError):
        raise ScoreError(f"Ảnh chụp '{snapshot_id}' thiếu file hoặc file hỏng, hãy dựng lại ảnh chụp.")
    if meta.get("synthetic"):
        raise ScoreError("Lần chạy này dùng ảnh chụp giả lập (synthetic), không so được với số liệu thật. "
                         "Hãy chạy lại trên ảnh chụp thật trong data/snapshots.")
    if expected_hash is not None and meta.get("hash") != expected_hash:
        raise ScoreError("Ảnh chụp trong thư mục --snapshots khác với ảnh chụp mà lần chạy đã dùng (mã kiểm tra không khớp), "
                         "hãy trỏ --snapshots tới đúng thư mục.")
    return meta, cells


# ---------- gộp từ ô lên tỉnh và vùng ----------

def aggregate_cells(df, cells, agg, region_id, value_col="value"):
    """df: cột cell_id (hoặc unit_id), year, value, conf. Trả về {level: DataFrame[unit_id, year, value, conf]}.

    Ranh giới tỉnh lấy theo ảnh chụp bắt đầu (cells.province_id), không theo cột tỉnh trong kho số thật:
    tỉnh tách sau năm bắt đầu thì vẫn được gộp đúng như engine đã chạy.
    agg: 'sum' (cộng) hoặc 'mean' (trung bình theo diện tích ô).
    Năm nào thiếu số liệu của một ô nào đó thì bỏ cả năm đó (không gộp thiếu ô).
    """
    if agg not in ("sum", "mean"):
        raise ScoreError(f"Cách gộp '{agg}' chưa hỗ trợ ở bộ chấm điểm.")
    key = "unit_id" if "unit_id" in df.columns else "cell_id"
    anchors = None
    if {"anchor_lo", "anchor_hi"} <= set(df.columns):
        anchors = df.groupby("year").agg(anchor_lo=("anchor_lo", "min"), anchor_hi=("anchor_hi", "max"))
    d = df.rename(columns={key: "cell_id"})[["cell_id", "year", value_col, "conf"]]
    c = cells[["cell_id", "province_id", "area_km2"]]
    d = d.merge(c, on="cell_id", how="inner")
    need = len(c)
    full_years = d.groupby("year")["cell_id"].nunique()
    full_years = full_years[full_years == need].index
    d = d[d["year"].isin(full_years)].copy()
    d["rank"] = d["conf"].map(CONF_RANK).fillna(2).astype(int)
    d["_w"] = d["area_km2"] if agg == "mean" else 1.0
    d["_wv"] = d[value_col] * d["_w"]
    out = {}

    def fold(g):
        s = g.agg(wv=("_wv", "sum"), w=("_w", "sum"), rank=("rank", "max")).reset_index()
        s["value"] = s["wv"] if agg == "sum" else s["wv"] / s["w"]
        s["conf"] = s["rank"].map(CONF_NAME)
        return s

    prov = fold(d.groupby(["province_id", "year"]))
    reg = fold(d.groupby("year"))
    # Độ tin cậy nhất quán giữa các mức: một ô chỉ được tính là kết quả chính khi cả tỉnh và cả vùng của nó
    # trong năm đó cũng đủ tin cậy (tỉnh/vùng lấy mức thấp nhất của các ô cấu thành). Không có ô xám nào lọt vào kết quả chính.
    prank = prov.set_index(["province_id", "year"])["rank"]
    rrank = reg.set_index("year")["rank"]
    d["rank"] = np.maximum.reduce([
        d["rank"].to_numpy(),
        prank.reindex(pd.MultiIndex.from_arrays([d["province_id"], d["year"]])).to_numpy(),
        d["year"].map(rrank).to_numpy()])
    d["conf"] = d["rank"].map(CONF_NAME)
    cell = d.rename(columns={"cell_id": "unit_id", value_col: "value"})[["unit_id", "year", "value", "conf"]]
    out["cell"] = cell.sort_values(["unit_id", "year"]).reset_index(drop=True)
    prov = prov.rename(columns={"province_id": "unit_id"})
    out["province"] = prov[["unit_id", "year", "value", "conf"]].sort_values(["unit_id", "year"]).reset_index(drop=True)
    reg["unit_id"] = region_id
    out["region"] = reg[["unit_id", "year", "value", "conf"]].sort_values("year").reset_index(drop=True)
    for lv, tab in out.items():
        if anchors is not None:
            out[lv] = tab.merge(anchors, left_on="year", right_index=True, how="left")
        else:
            tab["anchor_lo"] = tab["year"]
            tab["anchor_hi"] = tab["year"]
    return out


def snapshot_values(cells, var, agg, region_id):
    """Giá trị của biến ở ảnh chụp bắt đầu theo ba mức, gộp cùng cách với số thật: {level: Series index unit_id}."""
    if var not in cells.columns:
        return {}
    c = cells[["cell_id", "province_id", "area_km2", var]].copy()
    out = {"cell": c.set_index("cell_id")[var]}
    if agg == "sum":
        out["province"] = c.groupby("province_id")[var].sum()
        out["region"] = pd.Series({region_id: float(c[var].sum())})
    elif agg == "mean":
        c["_wv"] = c[var] * c["area_km2"]
        g = c.groupby("province_id")
        out["province"] = g["_wv"].sum() / g["area_km2"].sum()
        out["region"] = pd.Series({region_id: float(c["_wv"].sum() / c["area_km2"].sum())})
    else:
        return {}
    return out


def source_group(src):
    """Tên nguồn bỏ hậu tố '(nội suy)': các năm nội suy cùng một nguồn gốc với năm đo được."""
    return re.sub(r"\s*\(nội suy\)\s*$", "", str(src)).strip()


def source_short(group):
    return str(group).split()[0] if str(group).split() else str(group)


def load_truth(truth_dir, var):
    f = Path(truth_dir) / f"{var}.parquet"
    if not f.is_file():
        return None
    df = pd.read_parquet(f)
    for col in ("level", "unit_id", "year", "value", "source", "conf"):
        if col not in df.columns:
            raise ScoreError(f"File số thật '{f.name}' thiếu cột '{col}', hãy dựng lại bằng pipeline.")
    df = df.copy()
    df["group"] = df["source"].map(source_group)
    # anchor_lo/anchor_hi: năm các mốc đo được mà giá trị dựa vào (đo trực tiếp: cả hai = năm). File cũ không có cột thì coi là đo trực tiếp.
    declared = "anchor_hi" in df.columns and "anchor_lo" in df.columns
    df["anchors_declared"] = declared
    if not declared:
        df["anchor_lo"] = df["year"]
        df["anchor_hi"] = df["year"]
    return df


def load_truth_events(truth_dir):
    f = Path(truth_dir) / "events.csv"
    if not f.is_file():
        return pd.DataFrame(columns=["date", "province_id", "kind", "severity", "source_url"])
    try:
        return pd.read_csv(f, dtype=str, keep_default_na=False, encoding="utf-8")
    except pd.errors.EmptyDataError:
        return pd.DataFrame(columns=["date", "province_id", "kind", "severity", "source_url"])


def load_events_meta(truth_dir):
    """data/truth/events_meta.json: {"coverage_from", "coverage_to", "note"}; thiếu file hoặc coverage_from rỗng = chưa mã hóa."""
    f = Path(truth_dir) / "events_meta.json"
    if not f.is_file():
        return {}
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        raise ScoreError("events_meta.json hỏng, hãy sửa lại cho đúng dạng JSON.")


def pick_region_rows(reg, region_id):
    """Chọn một đơn vị cấp vùng cho kết quả ổn định: ưu tiên mã vùng của lần chạy, rồi VN, rồi mã nhỏ nhất theo thứ tự chữ."""
    if reg.empty:
        return reg
    units = set(reg["unit_id"])
    pick = region_id if region_id in units else ("VN" if "VN" in units else sorted(units)[0])
    r = reg[reg["unit_id"] == pick]
    return r.sort_values(["year", "value"]).drop_duplicates("year", keep="first")


def linear_trend(years, values):
    """Hệ số (a, b) của đường thẳng value = a*year + b, hoặc None nếu dưới 3 năm."""
    years = np.asarray(years, float)
    values = np.asarray(values, float)
    if len(np.unique(years)) < 3:
        return None
    a, b = np.polyfit(years, values, 1)
    return float(a), float(b)
