"""Nhiễu cấu trúc bền (AR(1)) cho các tốc độ chính, cấp tỉnh, có phần chung toàn vùng.

Mỗi kênh nhiễu là một biến ẩn cấp tỉnh z (R, P) = log của hệ số nhân. Mỗi bước:
    z' = phi * z + sqrt(1 - phi^2) * sd * eps,   phi = rho ** dt  (rho = tự tương quan hằng năm, ~0,7)
    eps = sqrt(w) * e_vùng + sqrt(1 - w) * e_tỉnh,  e ~ N(0, 1)   (w = phần chung toàn vùng)
Phân phối dừng của z là N(0, sd^2). Hệ số nhân = exp(z - sd^2 / 2) có trung bình 1.

Số ngẫu nhiên lấy **cố định mỗi bước** (1 số vùng + P số tỉnh mỗi lần chạy), kể cả khi sd = 0, nên hai nhánh dùng cùng chuỗi
(số ngẫu nhiên chung, xem ENGINE-CONTRACT mục 5). Không có tham số nào ở đây nhìn thấy năm lịch.
"""
import numpy as np


def ar1_step(z, rho, sd, w_reg, rng, ctx):
    """z: (R, P) trạng thái nhiễu hiện tại. rho, sd, w_reg: tham số (R, 1). Trả về z mới (R, P)."""
    phi = rho ** ctx.dt
    reg = rng.normal(1)                 # (R, 1)
    loc = rng.normal(ctx.P)             # (R, P)
    eps = np.sqrt(w_reg) * reg + np.sqrt(1.0 - w_reg) * loc
    return phi * z + np.sqrt(1.0 - phi * phi) * sd * eps


def multiplier(z, sd):
    """Hệ số nhân trung bình 1 từ log-nhiễu z."""
    return np.exp(z - 0.5 * sd * sd)
