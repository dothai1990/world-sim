"""Số thật cho `main` (SPEC D18a) và trạng thái pass của mô hình (SPEC D18b). Hợp đồng: docs/BAI.md §6, §7.

main_line(): chuỗi số đo được theo năm ở cấp vùng cho các chỉ số của Bài. Số thật nạp qua `calibration.truthguard.load_truth_capped`
(cổng duy nhất mã ngoài hiệu chỉnh được dùng, bỏ cả dòng nội suy mang mốc từ năm niêm phong) với cutoff = `sealed_from`. Các năm trong
cửa sổ niêm phong chỉ được trả về dạng `{year, value: null, holdout: true}`: module này chỉ đọc hai con số `sealed_from`, `sealed_to`
trong calibration/sealed.yaml và không bao giờ mở kho số thật bị niêm phong (có test theo dõi mọi lần mở file).

read_pass(): đọc calibration/pass/<gói>/<vùng>.json. File này CHỈ do bước chấm kiểm tra giữ lại (calibration/peek.py) ghi; ở đây chỉ đọc và
kiểm tra. Thiếu file = mọi mục tiêu chưa pass.
"""
import re
import sys
from pathlib import Path

import helpers as H

TRUTH_DIR = H.ROOT / "data" / "truth"
SNAP_DIR = H.ROOT / "data" / "snapshots"
VARS_DIR = H.ROOT / "engine" / "vars"
PASS_ROOT = H.ROOT / "calibration" / "pass"
PASS_SCHEMA = "wsim-pass/0.1"
PENDING, PASS, FAIL = "pending", "pass", "fail"
VERDICTS = ("pass", "fail", None)
# Ba giai đoạn theo D18b, theo thứ tự; giai đoạn cuối là phần kiểm tra giữ lại (khoá cuối của dict).
STAGES = {"train": "Huấn luyện", "joint": "Chạy chung", "holdout": "Kiểm tra giữ lại"}
FINAL = list(STAGES)[-1]
NOT_PASS_MSG = "Mô hình chưa pass."
SAFE_NAME = re.compile(r"^[A-Za-z0-9_@-][A-Za-z0-9_.@-]*$")
CONF_RANK = {"green": 0, "yellow": 1, "grey": 2}


def _scoring():
    if str(H.ROOT) not in sys.path:
        sys.path.insert(0, str(H.ROOT))
    from scoring import data as D
    return D


def seal_window():
    """(sealed_from, sealed_to) từ calibration/sealed.yaml, qua bộ đọc của scoring. Thiếu thì báo lỗi (không đoán)."""
    D = _scoring()
    a, b = D.holdout_start(), D.holdout_end()
    if a is None or b is None or b < a:
        raise H.UiError("Chưa đọc được năm niêm phong, hãy kiểm tra calibration/sealed.yaml.", 500)
    return a, b


_SPECS = {}


def var_specs():
    if not _SPECS:
        _SPECS.update(_scoring().load_var_specs(VARS_DIR))
    return _SPECS


# ---------------------------------------------------------------- main: số thật theo năm
def _pick_series(df, region):
    """Một chuỗi theo năm từ các dòng cấp vùng: một đơn vị (vùng, rồi VN, rồi mã nhỏ nhất), một nguồn (nguồn có nhiều năm nhất, bỏ hậu tố
    nội suy) để đường liền một mặt bằng. Trả về (DataFrame[year, value, conf], mã đơn vị, tên nguồn) hoặc None."""
    reg = df[df["level"] == "region"]
    if reg.empty:
        return None
    units = set(reg["unit_id"])
    unit = region if region in units else ("VN" if "VN" in units else sorted(units)[0])
    reg = reg[reg["unit_id"] == unit]
    counts = reg.groupby("group")["year"].nunique()
    best = sorted(counts.index, key=lambda g: (-int(counts[g]), str(g)))[0]
    reg = reg[reg["group"] == best].copy()
    reg["rank"] = reg["conf"].map(CONF_RANK).fillna(2).astype(int)
    reg = reg.sort_values(["year", "rank"]).drop_duplicates("year", keep="first").sort_values("year")
    return reg[["year", "value", "conf"]], unit, str(best)


def _scale_to_region(series, var, region, start_year, snap_id):
    """Số thật chỉ có cấp cả nước: quy về vùng bằng tỷ lệ vùng/cả nước của ảnh chụp ở năm ngay trước năm bắt đầu (như bộ chấm, SCORING.md).
    None nếu không quy được."""
    D = _scoring()
    try:
        _, cells = D.load_start_snapshot(SNAP_DIR, snap_id)
        spec = var_specs().get(var) or {}
        sv = D.snapshot_values(cells, var, spec.get("aggregate"), region)
        regional = float(sv["region"].iloc[0])
    except Exception:
        return None
    anchor = series.loc[series["year"] == start_year - 1, "value"]
    if anchor.empty or float(anchor.iloc[0]) <= 0:
        return None
    out = series.copy()
    out["value"] = out["value"] * (regional / float(anchor.iloc[0]))
    out["conf"] = "grey"                              # giả định tỷ lệ không đổi chưa kiểm chứng
    return out


def target_points(var, region, start_year, cut, snap_id):
    """Các điểm số thật của một chỉ số, chỉ năm < cut. Trả về (điểm, nguồn, đã quy về vùng)."""
    from calibration.truthguard import TruthLeak, load_truth_capped
    if str(H.ROOT) not in sys.path:
        sys.path.insert(0, str(H.ROOT))
    try:
        df = load_truth_capped(TRUTH_DIR, var, cut)
    except TruthLeak:
        return [], None, False
    if df is None:
        return [], None, False
    picked = _pick_series(df, region)
    if picked is None:
        return [], None, False
    ser, unit, src = picked
    scaled = unit != region
    if scaled:
        ser = _scale_to_region(ser, var, region, start_year, snap_id)
        if ser is None:
            return [], src, True
    pts = [{"year": int(y), "value": float(v), "conf": str(c), "holdout": False}
           for y, v, c in zip(ser["year"], ser["value"], ser["conf"]) if int(y) < cut]
    return pts, src, scaled


def main_line(bai):
    """Dữ liệu của `main` cho một Bài: {targets: [{var, label, unit, conf, points: [{year, value|null, cờ niêm phong}]}], ...}."""
    cut, last = seal_window()
    region = bai["scope"][0]
    start = int(bai["start_year"])
    snap_id = (bai.get("snapshots") or {}).get(region) or f"{region}@{start}"
    specs = var_specs()
    out = []
    for var in bai.get("targets") or []:
        pts, src, scaled = target_points(var, region, start, cut, snap_id)
        confs = [p["conf"] for p in pts]
        conf = None
        if confs:                                      # nhãn phổ biến nhất; hoà thì lấy nhãn kém tin cậy hơn
            conf = sorted(set(confs), key=lambda c: (-confs.count(c), -CONF_RANK.get(c, 2)))[0]
        if pts:
            pts = pts + [{"year": y, "value": None, "holdout": True} for y in range(cut, last + 1)]
        spec = specs.get(var) or {}
        out.append({"var": var, "label": H.var_label(var), "unit": spec.get("unit") or "", "conf": conf,
                    "source": src, "scaled": scaled, "has_data": bool(pts), "points": pts})
    return {"bai": bai.get("id"), "region": region, "start_year": start, "sealed_from": cut, "sealed_to": last,
            "last_year": last, "targets": out}


# ---------------------------------------------------------------- trạng thái pass
def blank_target():
    t = {k: None for k in STAGES}
    t.update({"threshold": None, "metric": None, "baselines_beaten": False, "attempts": 0, "ts": None})
    return t


def compute_overall(targets, target_ids=None):
    """Kết luận chung tính trên các mục tiêu của Bài (`target_ids`; không nêu thì lấy mọi mục tiêu trong `targets`). pass chỉ khi MỌI mục tiêu
    đều pass ở cả ba giai đoạn (và thắng hai cách đoán ngây thơ); mục tiêu thiếu trong `targets` coi như chưa chấm. fail nếu có mục tiêu
    trượt ở phần kiểm tra giữ lại; còn lại pending (kể cả khi không có mục tiêu nào)."""
    ids = list(target_ids) if target_ids else list(targets)
    if not ids:
        return PENDING
    ts = [targets.get(i) if isinstance(targets.get(i), dict) else None for i in ids]
    if any(t is not None and t.get(FINAL) == "fail" for t in ts):
        return FAIL
    if all(t is not None and all(t.get(k) == "pass" for k in STAGES) and t.get("baselines_beaten") is True for t in ts):
        return PASS
    return PENDING


def validate_pass_doc(doc, pack=None, region=None):
    """Danh sách lỗi (rỗng = hợp lệ) của một file pass. Định dạng ở docs/CALIBRATION.md §11a."""
    errs = []
    if not isinstance(doc, dict):
        return ["File pass không phải một đối tượng JSON."]
    if doc.get("schema") not in (None, PASS_SCHEMA):
        errs.append("schema lạ.")
    for k, want in (("pack", pack), ("region", region)):
        if not isinstance(doc.get(k), str) or not doc.get(k):
            errs.append(f"thiếu {k}.")
        elif want is not None and doc[k] != want:
            errs.append(f"{k} không khớp đường dẫn file.")
    fp = doc.get("model_fingerprint")
    if fp is not None and not isinstance(fp, str):
        errs.append("model_fingerprint phải là chữ hoặc null.")
    tg = doc.get("targets")
    if not isinstance(tg, dict):
        return errs + ["thiếu targets."]
    for var, t in tg.items():
        if not isinstance(t, dict):
            errs.append(f"{var}: không phải đối tượng.")
            continue
        for k in STAGES:
            if k not in t or t[k] not in VERDICTS:
                errs.append(f"{var}.{k}: chỉ nhận pass, fail hoặc null.")
        if t.get(FINAL) == "pass" and not all(t.get(k) == "pass" for k in STAGES if k != FINAL):
            errs.append(f"{var}: chấm giữ lại chỉ có khi huấn luyện và chạy chung đã pass.")
        th = t.get("threshold")
        if th is not None and (isinstance(th, bool) or not isinstance(th, (int, float)) or th < 0):
            errs.append(f"{var}.threshold: số không âm hoặc null.")
        if t.get("metric") is not None and not isinstance(t.get("metric"), str):
            errs.append(f"{var}.metric: chữ hoặc null.")
        if not isinstance(t.get("baselines_beaten"), bool):
            errs.append(f"{var}.baselines_beaten: true hoặc false.")
        if t.get(FINAL) == "pass" and t.get("baselines_beaten") is not True:
            errs.append(f"{var}: pass cần thắng hai cách đoán ngây thơ.")
        at = t.get("attempts")
        if isinstance(at, bool) or not isinstance(at, int) or at < 0:
            errs.append(f"{var}.attempts: số nguyên không âm.")
        ts = t.get("ts")
        if ts is not None and (isinstance(ts, bool) or not isinstance(ts, (int, float, str))):
            errs.append(f"{var}.ts: thời điểm hoặc null.")
    ov = doc.get("overall")
    if ov not in (PASS, FAIL, PENDING):
        errs.append("overall: pass, fail hoặc pending.")
    elif not errs and ov != compute_overall(tg):
        errs.append("overall không khớp các mục tiêu.")
    return errs


def check_names(pack, region):
    for what, v in (("pack", pack), ("region", region)):
        if not isinstance(v, str) or not v or len(v) > 80 or ".." in v or not SAFE_NAME.match(v):
            raise H.UiError("Chọn gói và vùng hợp lệ.")
    return pack, region


def pass_path(pack, region):
    check_names(pack, region)
    return PASS_ROOT / pack / f"{region}.json"


STALE_MSG = "Mô hình đã đổi, cần chấm lại."
MARKS = {"pass": "đạt", "fail": "trượt", "pending": "chưa"}


def target_mark(t):
    """Dấu hiện trên Tái hiện cho một mục tiêu (SPEC D18c): "đạt" khi qua cả ba giai đoạn và thắng hai cách đoán ngây thơ, "trượt" khi trượt ở phần
    kiểm tra giữ lại, còn lại "chưa"."""
    return MARKS[compute_overall({"x": t}, ["x"])]


def _decorate(tg):
    """Thêm `label` (tên chỉ số) và `mark` vào từng mục tiêu để giao diện hiện "Rừng: đạt" mà không phải tự suy ra."""
    return {var: dict(t, label=H.var_label(var), mark=target_mark(t)) for var, t in tg.items()}


def read_pass(pack, region, target_ids=None):
    """Trạng thái pass của (gói, vùng) cho các mục tiêu `target_ids` của Bài. Kết luận chung tính lại trên đúng các mục tiêu đó (không tin
    `overall` trong file): thiếu file, file hỏng, thiếu mục tiêu trong file hoặc lệch dấu vân tay mô hình đều không phải pass. Pass chỉ
    có hiệu lực khi dấu vân tay trong file và dấu vân tay mô hình hiện tại đều có và bằng nhau; không thì `stale` (kèm `reason`)."""
    p = pass_path(pack, region)
    blank = {t: blank_target() for t in (target_ids or [])}
    res = {"pack": pack, "region": region, "model_fingerprint": None, "targets": _decorate(blank), "overall": PENDING, "exists": False,
           "stale": False, "reason": None, "invalid": []}
    if not p.is_file():
        return res
    try:
        doc = H.read_json(p)
    except (OSError, ValueError):
        res["invalid"] = ["Không đọc được file pass."]
        return res
    errs = validate_pass_doc(doc, pack, region)
    if errs:
        H.LOG.warning("File pass %s không hợp lệ: %s", p, errs)
        res["invalid"] = errs
        return res
    tg = dict(blank)
    tg.update(doc["targets"])
    overall = compute_overall(tg, target_ids)
    res.update({"model_fingerprint": doc.get("model_fingerprint"), "targets": _decorate(tg), "overall": overall, "exists": True})
    if overall == PASS:
        file_fp, cur = doc.get("model_fingerprint"), H.fingerprint()
        if not file_fp or not cur or file_fp != cur:
            res.update({"overall": PENDING, "stale": True, "reason": STALE_MSG})
    return res
