"""Công thức chấm điểm cho một dự báo ba phân vị (p10, p50, p90)."""
import numpy as np

TAUS = (0.1, 0.5, 0.9)


def pinball(y, q, tau):
    """Tổn thất pinball của phân vị q ở mức tau."""
    d = np.asarray(y, float) - np.asarray(q, float)
    return np.maximum(tau * d, (tau - 1.0) * d)


def qscore(y, p10, p50, p90):
    """2 x trung bình tổn thất pinball qua ba mức 0,1 / 0,5 / 0,9 (xấp xỉ CRPS từ ba phân vị).

    Với dự báo một điểm (p10 = p50 = p90 = x) kết quả đúng bằng |y - x|, nên so được với các mức cơ sở.
    """
    return 2.0 * (pinball(y, p10, TAUS[0]) + pinball(y, p50, TAUS[1]) + pinball(y, p90, TAUS[2])) / 3.0


def coverage_flags(y, p10, p90):
    """(dưới p10, trên p90, trong khoảng [p10, p90]) dạng mảng bool."""
    y = np.asarray(y, float)
    below = y < np.asarray(p10, float)
    above = y > np.asarray(p90, float)
    return below, above, ~(below | above)


def brier(p, o):
    p = np.asarray(p, float)
    o = np.asarray(o, float)
    return float(np.mean((p - o) ** 2))


def skill(model_err, base_err):
    """1 - sai số mô hình / sai số mức cơ sở; dương là tốt hơn mức cơ sở. None nếu mức cơ sở bằng 0 hoặc thiếu."""
    if base_err is None or not np.isfinite(base_err) or base_err <= 1e-12:
        return None
    return float(1.0 - model_err / base_err)
