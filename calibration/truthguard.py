"""Cổng duy nhất để mã hiệu chỉnh đọc số thật: bỏ mọi dòng mà giá trị còn dựa vào mốc ở hoặc sau `cutoff` (năm bắt đầu cửa sổ kiểm tra).

Mã tìm kiếm và đánh giá huấn luyện (evaluate.py, search.py, finalize.py) chỉ được lấy số thật qua đây.
Chỉ calibration/heldout.py và calibration/peek.py (chấm điểm kiểm tra, sau khi khoá tham số) được dùng cutoff=None.

Một dòng số thật có `anchor_lo`, `anchor_hi` (pipeline/truth.py): năm các mốc đo được mà giá trị dựa vào. Dòng đo được: cả hai bằng năm.
Dòng nội suy (HYDE 1991-1999 giữa mốc 1990 và 2000): anchor_hi = 2000, nên mang thông tin của mốc 2000 dù `year` < 1999.
Bản cũ chỉ lọc theo `year` và kiểm tra rò rỉ SAU khi lọc (không bao giờ báo được gì); bản này:
  1. kiểm tra dữ liệu thô TRƯỚC khi lọc: thiếu cột anchor, anchor sai thứ tự, dòng nội suy không gắn nhãn grey đều là TruthLeak;
  2. lọc theo year < cutoff VÀ anchor_hi < cutoff (`DROPPED` ghi số dòng bị bỏ vì nội suy);
  3. kiểm tra lại phần còn lại (đai an toàn).
"""
from pathlib import Path

from scoring import data as D


class TruthLeak(Exception):
    pass


DROPPED = {}        # biến -> số dòng bị bỏ vì anchor_hi >= cutoff dù year < cutoff (để báo cáo, không phải lỗi)


def check_raw(df, cutoff, var="?"):
    """Kiểm tra bản thô, trước khi lọc. Ném TruthLeak nếu không thể bảo đảm không rò rỉ."""
    if "anchors_declared" in df.columns:
        declared = bool(df["anchors_declared"].all())
    else:
        declared = {"anchor_lo", "anchor_hi"} <= set(df.columns)
    if not declared:
        raise TruthLeak(f"số thật '{var}' không có cột anchor_lo/anchor_hi: không biết dòng nào là nội suy, hãy dựng lại bằng pipeline.build")
    if (df["anchor_lo"] > df["year"]).any() or (df["anchor_hi"] < df["year"]).any():
        raise TruthLeak(f"số thật '{var}' có anchor ngoài khoảng chứa năm của dòng (dữ liệu hỏng)")
    interp = df["anchor_lo"] != df["anchor_hi"]
    if interp.any() and (df.loc[interp, "conf"] != "grey").any():
        raise TruthLeak(f"số thật '{var}' có dòng nội suy không gắn nhãn grey")
    if cutoff is not None:
        leaky = (df["year"] < cutoff) & (df["anchor_hi"] >= cutoff)
        DROPPED[var] = int(leaky.sum())


def load_truth_capped(truth_dir, var, cutoff, measured_only=False, conf=None):
    """Số thật của một biến mà mọi mốc nguồn < cutoff. cutoff=None chỉ dành cho chấm kiểm tra (heldout.py, peek.py).

    measured_only: chỉ giữ dòng đo trực tiếp (anchor_lo == anchor_hi), bỏ nội suy hẳn kể cả nội suy giữa hai mốc đều < cutoff.
    conf: tập nhãn được giữ (vd ("green", "yellow")); None = không lọc."""
    df = D.load_truth(Path(truth_dir), var)
    if df is None:
        return None
    if cutoff is None:
        return df
    check_raw(df, cutoff, var)                       # TRƯỚC khi lọc
    out = df[(df["year"] < cutoff) & (df["anchor_hi"] < cutoff)].copy()
    if measured_only:
        out = out[out["anchor_lo"] == out["anchor_hi"]].copy()
    if conf is not None:
        out = out[out["conf"].isin(conf)].copy()
    if len(out) and (int(out["year"].max()) >= cutoff or int(out["anchor_hi"].max()) >= cutoff):
        raise TruthLeak(f"số thật năm/mốc >= {cutoff} lọt vào mã hiệu chỉnh ({var})")   # đai an toàn
    return out
