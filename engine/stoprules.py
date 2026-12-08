"""Quy tắc tự dừng (SPEC D8). Hàm thuần để dễ kiểm thử."""
import numpy as np


def spread_check(values, limit, floor=1e-9):
    """values: {biến: mảng (R,)} của các đại lượng tổng hợp chính.
    Độ toả = (p90 - p10) / |p50|. Trả (vượt?, biến, độ toả lớn nhất)."""
    worst_var, worst = None, 0.0
    for var, x in values.items():
        p10, p50, p90 = np.percentile(x, [10, 50, 90])
        s = (p90 - p10) / max(abs(p50), floor)
        if s > worst:
            worst_var, worst = var, float(s)
    return worst > limit, worst_var, worst


def branch_check(p12, flags, step, min_step, lo=0.25, hi=0.75):
    """p12: (R, P) xác suất sự kiện trong 12 tháng tới của từng lần chạy.
    Điểm rẽ nhánh = xác suất trung bình của một tỉnh VÀO khoảng [lo, hi] từ bên ngoài.
    Trả (danh sách (chỉ số tỉnh, xác suất), cờ mới). Trước min_step không dừng và KHÔNG cập nhật cờ,
    nên tỉnh đã ở trong khoảng từ sớm vẫn gây dừng khi tới min_step."""
    if step < min_step:
        return [], flags
    mean = p12.mean(axis=0)
    inband = (mean >= lo) & (mean <= hi)
    entered = inband & ~flags
    cands = [(int(i), float(mean[i])) for i in np.nonzero(entered)[0]]
    return cands, inband
