"""Tăng dân số tự nhiên: tăng trưởng g của tỉnh (biến trạng thái pop.natural_growth_rate) kéo dần về mức cân bằng theo thu nhập.

Cơ chế không biết năm lịch (SPEC D14): mức khởi đầu g đến từ ảnh chụp (xây từ số điều tra/ước lượng <= năm trước ngày bắt đầu),
phần còn lại là động lực theo trạng thái mô hình.

  g_eq   = g_floor + (g_cap - g_floor) * y_half / (y_half + y_pc)      y_pc = thu nhập cà phê bình quân đầu người của tỉnh (USD/năm)
  dg/dt  = lam * (g_eq - g)                                           lam: tốc độ kéo (1/năm)
  g_hiệu_dụng = g * hệ số nhiễu bền AR(1) của tỉnh (engine/noisekit.py)

Chuyển đổi nhân khẩu (mức sinh giảm khi thu nhập và đô thị hoá tăng) nằm ở g_eq: thu nhập cao hơn thì g_eq thấp hơn.
Chênh lệch giữa nhóm: tăng của nhóm = g_hiệu_dụng x hệ số nhóm / trung bình ô, hệ số = kinh_rel cho người Kinh, 1 cho nhóm khác,
chuẩn hoá để tăng trung bình theo dân số trong ô đúng bằng g_hiệu_dụng (nên tỷ lệ Kinh tăng chậm hơn nếu chỉ có tăng tự nhiên).
Tham số lấy từ văn liệu/điều tra, KHÔNG hiệu chỉnh trên chuỗi số dân (docs/CALIBRATION.md, docs/research/vn-demography-tay-nguyen.md).
"""
import numpy as np

from engine.noisekit import ar1_step, multiplier
from engine.popkit import add_people

MECH = {
    "id": "pop.natural_growth",
    "reads": ["pop.total", "pop.group_share", "pop.kinh_share", "pop.natural_growth_rate", "econ.coffee_income",
              "hidden.shock_natural"],
    "writes": ["pop.total", "pop.group_share", "pop.kinh_share", "pop.natural_growth_rate", "hidden.shock_natural"],
    "params": {
        "g_cap": {"value": 0.028, "low": 0.022, "high": 0.034, "calibrated": False,
                  "source": "Tăng tự nhiên khi chưa có thu nhập (mỗi năm). Tâm = ước lượng 1989 ~2,9%/năm (CDR cả nước 1989 = 7,3‰ GSO; CBR vùng giả định ~38‰); "
                            "bảng tham chiếu natural_increase_tay_nguyen.csv (kho dữ liệu), docs/research/vn-demography-tay-nguyen.md; verify"},
        "g_floor": {"value": 0.011, "low": 0.008, "high": 0.014, "calibrated": False,
                    "source": "Tăng tự nhiên khi thu nhập rất cao (mỗi năm). Tâm cỡ mức cả nước 1999 (CBR 19,9‰ - CDR 5,6‰ = 1,4%) trừ chênh lệch vùng; verify"},
        "y_half": {"value": 150.0, "low": 80.0, "high": 300.0, "calibrated": False,
                   "source": "Thu nhập cà phê bình quân đầu người (USD/năm) ở đó g_eq nằm giữa g_cap và g_floor; số minh hoạ chọn để g_eq ~2,2% ở mức thu nhập cuối thập niên 1990 "
                             "(tăng tự nhiên vùng 1999 ~2,2%); không nhận dạng được từ số liệu, giữ ở giá trị chọn"},
        "lam": {"value": 0.10, "low": 0.05, "high": 0.20, "calibrated": False,
                "source": "Tốc độ kéo g về g_eq (1/năm): ~ nửa vòng 7 năm, hợp với TFR Tây Nguyên giảm 3,56 xuống 2,65 trong 1999-2009 (GSO 2010 Bảng 4.2); verify"},
        "kinh_rel": {"value": 0.75, "low": 0.6, "high": 0.9, "calibrated": False,
                     "source": "Tăng tự nhiên người Kinh so với nhóm khác trong cùng ô (mức sinh thấp hơn ở đô thị/Kinh: TFR đô thị 1,67 so nông thôn 2,57 năm 1999, GSO 2010 Bảng 4.1); verify"},
        "shock_sd": {"value": 0.10, "low": 0.0, "high": 0.25, "calibrated": False,
                     "source": "Độ lệch chuẩn dừng của log-nhiễu bền của tăng tự nhiên (cấp tỉnh). Đặt theo độ rộng không chắc chắn của ước lượng g (±0,4 điểm trên 2,5% ~ 15%); "
                               "bước hiệu chỉnh độ phủ có thể đổi (docs/CALIBRATION.md)"},
        "shock_rho": {"value": 0.7, "low": 0.7, "high": 0.7, "calibrated": False,
                      "source": "Tự tương quan hằng năm của nhiễu bền; chọn mô hình, không có số liệu để ước lượng"},
        "shock_w_reg": {"value": 0.5, "low": 0.5, "high": 0.5, "calibrated": False,
                        "source": "Phần phương sai nhiễu chung cho cả vùng (phần còn lại riêng từng tỉnh); chọn mô hình"},
    },
    "cite": "GSO, Tổng điều tra 2009: Kết quả chủ yếu (2010) - TFR Tây Nguyên 3,56 (1999) xuống 2,65 (2009), CDR cả nước 1989 7,3‰, 1999 5,6‰; "
            "UNFPA (TFR cả nước 3,80 năm 1989). Hướng và độ lớn chuyển đổi nhân khẩu; giá trị tham số: docs/research/vn-demography-tay-nguyen.md.",
}


def apply(state, p, rng, ctx):
    pop = state["pop.total"]
    g = state["pop.natural_growth_rate"]                       # (R, P)
    pop_prov = ctx.to_prov(pop)
    income_pc = ctx.to_prov(state["econ.coffee_income"]) / np.maximum(pop_prov, 1.0)
    g_eq = p["g_floor"] + (p["g_cap"] - p["g_floor"]) * p["y_half"] / (p["y_half"] + income_pc)
    g = g + (g_eq - g) * (1.0 - np.exp(-p["lam"] * ctx.dt))
    state["pop.natural_growth_rate"] = g

    z = ar1_step(state["hidden.shock_natural"], p["shock_rho"], p["shock_sd"], p["shock_w_reg"], rng, ctx)
    state["hidden.shock_natural"] = z
    g_eff = ctx.to_cells(g * multiplier(z, p["shock_sd"]))      # (R, N)

    share = state["pop.group_share"]
    w_group = np.ones(share.shape)
    if ctx.kinh_idx is not None:
        w_group[:, :, ctx.kinh_idx] = p["kinh_rel"]
    mean_w = np.maximum((share * w_group).sum(axis=2), 1e-9)
    rates = g_eff[:, :, None] * w_group / mean_w[:, :, None]
    delta = share * pop[:, :, None] * rates * ctx.dt
    add_people(state, ctx, delta)
