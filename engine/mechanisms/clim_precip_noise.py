"""Mưa năm: độ lệch chuẩn so với trung bình dài hạn, vẽ mới mỗi năm (bước chia hết cho 12).

Trong chế độ kiểm chứng engine không có số mưa thật sau năm bắt đầu, nên mưa là ngẫu nhiên:
một phần chung cho cả vùng (năm khô/ướt chung) cộng phần riêng từng ô.
"""
import numpy as np

MECH = {
    "id": "clim.precip_noise",
    "reads": [],
    "writes": ["clim.precip_anom"],
    "params": {
        "regional_share": {"value": 0.7, "low": 0.5, "high": 0.85, "calibrated": False,
                           "source": "Tỷ trọng phần mưa chung cả vùng trong tổng phương sai; chưa hiệu chỉnh"},
    },
    "cite": "Giả định thống kê đơn giản (mưa năm độc lập giữa các năm, chuẩn hoá); chưa hiệu chỉnh với số liệu khí hậu.",
}


def apply(state, p, rng, ctx):
    if ctx.step == 0 or ctx.step % ctx.steps_per_year != 0:
        return
    rho = p["regional_share"]
    common = rng.normal(1)          # (R, 1)
    local = rng.normal(ctx.N)       # (R, N)
    state["clim.precip_anom"] = np.sqrt(rho) * common + np.sqrt(1 - rho) * local
