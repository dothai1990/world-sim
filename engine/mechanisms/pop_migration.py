"""Người Kinh nhập cư vào vùng: tăng theo chênh lệch thu nhập cà phê và theo tự do cư trú.

Tổng số người nhập cư mỗi tháng = dân vùng x tỷ lệ cơ sở x exp(kappa x chênh lệch thu nhập) x tự do cư trú
(trung bình có trọng số). Chênh lệch = (thu nhập nền Tây Nguyên + thu nhập cà phê bình quân đầu người) so với
thu nhập vùng xuất cư, trừ 1. Người đến được chia cho các ô theo độ thích hợp cà phê và quy mô dân cư sẵn có.
Cập nhật số dân, tỷ lệ Kinh và tỷ lệ từng dân tộc.
Nhiễu: hệ số nhân bền AR(1) cấp tỉnh (có phần chung toàn vùng) lên số người đến từng ô, thêm nhiễu hằng tháng cấp vùng (noise_sd).
Tham số đặt từ văn liệu/điều tra (nhập cư thuần ~2,5%/năm đầu thập niên 1990, ~0,5%/năm sau 1999; docs/research/vn-demography-tay-nguyen.md),
KHÔNG khớp vào chuỗi số dân (docs/CALIBRATION.md).
"""
import numpy as np

from engine.noisekit import ar1_step, multiplier
from engine.popkit import add_people

MECH = {
    "id": "pop.migration",
    "reads": ["econ.coffee_income", "pop.total", "pop.group_share", "pop.kinh_share", "land.coffee_suit",
              "policy.migration_freedom", "hidden.shock_migration"],
    "writes": ["pop.total", "pop.group_share", "pop.kinh_share", "pop.inflow_rate", "hidden.shock_migration"],
    "params": {
        "base_rate": {"value": 0.06, "low": 0.04, "high": 0.08, "calibrated": False,
        "source": "Tỷ lệ nhập cư cơ sở (mỗi năm, trước hệ số thu nhập và tự do cư trú 0,5). Đặt để dòng nhập cư thuần đầu mô phỏng cỡ 2-3%/năm dân: "
                  "tăng dân số Tây Nguyên 1989-1999 ~5,1%/năm (bài tạp chí 2015, verify) trừ tăng tự nhiên ~2,5%; Hardy 2003; GSO 2010 Bảng 3.5. Không khớp vào HYDE"},
        "kappa": {"value": 1.0, "low": 0.5, "high": 1.5, "calibrated": False,
        "source": "Độ nhạy của dòng nhập cư với chênh lệch thu nhập; giá trị đầu của bản gốc, dữ liệu hiện có không nhận dạng được (docs/CALIBRATION.md)"},
        "y_base": {"value": 120.0, "low": 80.0, "high": 180.0, "calibrated": False,
        "source": "Thu nhập nền bình quân đầu người ngoài cà phê ở Tây Nguyên (USD/năm); số minh họa, không nhận dạng được"},
        "y_origin": {"value": 250.0, "low": 180.0, "high": 350.0, "calibrated": False,
        "source": "Thu nhập bình quân đầu người ở vùng xuất cư (USD/năm); số minh họa, không nhận dạng được"},
        "noise_sd": {"value": 0.20, "low": 0.0, "high": 0.30, "calibrated": False,
                     "source": "Nhiễu ngẫu nhiên hằng tháng của dòng nhập cư (không bền); giữ ở giá trị đầu"},
        "shock_sd": {"value": 0.30, "low": 0.0, "high": 0.50, "calibrated": False,
                     "source": "Độ lệch chuẩn dừng của log-nhiễu bền của nhập cư (cấp tỉnh). Dòng nhập cư biến động mạnh theo năm và theo tỉnh (chính sách kinh tế mới, di cư tự phát); bước hiệu chỉnh độ phủ có thể đổi"},
        "shock_rho": {"value": 0.7, "low": 0.7, "high": 0.7, "calibrated": False,
                      "source": "Tự tương quan hằng năm của nhiễu bền; chọn mô hình"},
        "shock_w_reg": {"value": 0.5, "low": 0.5, "high": 0.5, "calibrated": False,
                        "source": "Phần phương sai nhiễu chung cho cả vùng; chọn mô hình"},
    },
    "cite": "Hardy 2003, Red Hills: Migrants and the State in the Highlands of Vietnam (NIAS Press); "
            "Đặng Nguyên Anh 2003, Migration in Vietnam: a review of information on current trends and patterns. "
            "Hướng tác động (thu nhập kéo, tự do cư trú); độ lớn từ số điều tra (docs/research/vn-demography-tay-nguyen.md).",
}


def apply(state, p, rng, ctx):
    pop = state["pop.total"]
    tot = pop.sum(axis=1, keepdims=True)
    coffee_pc = state["econ.coffee_income"].sum(axis=1, keepdims=True) / np.maximum(tot, 1.0)
    gap = np.clip((p["y_base"] + coffee_pc) / p["y_origin"] - 1.0, -1.0, 3.0)

    mfree = ctx.to_cells(state["policy.migration_freedom"])
    w = (0.05 + state["land.coffee_suit"]) * np.sqrt(pop + 100.0)
    mfree_region = (w * mfree).sum(axis=1, keepdims=True) / np.maximum(w.sum(axis=1, keepdims=True), 1e-9)
    noise = np.exp(p["noise_sd"] * rng.normal(1) - 0.5 * p["noise_sd"] ** 2)
    flow = tot * p["base_rate"] * np.exp(p["kappa"] * gap) * mfree_region * ctx.dt * noise

    z = ar1_step(state["hidden.shock_migration"], p["shock_rho"], p["shock_sd"], p["shock_w_reg"], rng, ctx)
    state["hidden.shock_migration"] = z

    wm = w * mfree
    share = wm / np.maximum(wm.sum(axis=1, keepdims=True), 1e-9)
    add = flow * share * ctx.to_cells(multiplier(z, p["shock_sd"]))   # (R, N) người Kinh đến mỗi ô

    delta = np.zeros(pop.shape + (ctx.G,))
    if ctx.kinh_idx is not None:
        delta[:, :, ctx.kinh_idx] = add
    pop_prov = ctx.to_prov(pop)
    state["pop.inflow_rate"] = ctx.to_prov(add) / np.maximum(pop_prov, 1.0) / ctx.dt
    add_people(state, ctx, delta)
