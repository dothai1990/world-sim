"""Mở rộng diện tích cà phê theo lợi nhuận kỳ vọng, có độ trễ 3 năm trước khi cho trái.

land.coffee_ha là diện tích ĐANG CHO TRÁI (khớp định nghĩa của ảnh chụp và số thật FAOSTAT "diện tích thu hoạch");
diện tích trồng mới nằm ở vòng đệm land.coffee_young và chuyển sang land.coffee_ha sau 36 tháng. Tổng diện tích
đã trồng = land.coffee_ha + tổng land.coffee_young. Ở bước đầu, vòng đệm được điền từ dữ liệu ảnh chụp land.coffee_young_ha
(ước lượng từ tốc độ tăng diện tích thu hoạch các năm trước ngày bắt đầu, xem pipeline/snapshot.py:young_ratio), theo
profile mũ: đợt trồng càng gần càng lớn, trọng số exp(-g x tuổi), g = ln(1 + tỷ lệ chưa cho trái / đang cho trái) / 3 năm.
Không còn hằng số hiệu chỉnh toàn cục pre_growth. Nhiễu: hệ số nhân bền AR(1) cấp tỉnh lên tốc độ trồng mới.

Lợi nhuận kỳ vọng mỗi ha = doanh thu theo giá kỳ vọng (trung bình trượt của giá) - chi phí. Diện tích trồng mới
mỗi tháng tỷ lệ với diện tích hiện có (người đi trước kéo người đi sau) x phản ứng với lợi nhuận, bị chặn bởi
đất còn trống (đất canh tác chuyển đổi được + rừng có thể tiếp cận, giảm khi bảo vệ rừng) và lao động
(dân x tỷ lệ lao động x số ha mỗi lao động). Cây trồng mới được ghi vào vòng đệm 36 tháng land.coffee_young:
đủ 36 tháng thì cây cho trái. Lợi nhuận âm kéo dài làm một phần diện tích bị bỏ.
"""
import numpy as np

from engine.noisekit import ar1_step, multiplier

RING = 36  # = độ dài trục thứ ba của land.coffee_young (độ trễ 36 tháng)

MECH = {
    "id": "land.coffee_expansion",
    "reads": ["price.coffee", "econ.coffee_revenue_ha", "land.coffee_suit", "pop.total", "land.forest_frac",
              "land.crop_frac", "policy.forest_protection", "land.coffee_young", "land.coffee_young_ha", "hidden.shock_coffee"],
    "reads_prev": ["pop.total", "land.forest_frac", "land.crop_frac"],
    "writes": ["land.coffee_ha", "land.coffee_young", "land.coffee_new_ha", "hidden.coffee_price_expect", "hidden.shock_coffee"],
    "params": {
        "cost_ha": {"value": 1362.5, "low": 1212.5, "high": 1512.5, "calibrated": True,
        "source": "calibrated on rolling-origin training 1991/93/95→1998 (forest TMF + FAOSTAT national coffee), see docs/CALIBRATION.md. Chi phí sản xuất cà phê mỗi ha mỗi năm gồm công lao động (USD); ước lượng thô,"},
        "roi_ref": {"value": 1.0, "low": 0.6, "high": 1.5, "calibrated": False,
        "source": "Tỷ suất lợi nhuận/chi phí mà ở đó tốc độ mở rộng đạt mức cơ sở"},
        "f_max": {"value": 1.5, "low": 1.2, "high": 2.0, "calibrated": False,
        "source": "Trần của hệ số phản ứng với lợi nhuận"},
        "growth_rate": {"value": 0.22938, "low": 0.17938, "high": 0.27938, "calibrated": True,
        "source": "calibrated on rolling-origin training 1991/93/95→1998 (forest TMF + FAOSTAT national coffee), see docs/CALIBRATION.md. Tốc độ nở diện tích mỗi năm ở mức phản ứng cơ sở"},
        "seed_ha": {"value": 2.0, "low": 0.5, "high": 5.0, "calibrated": False,
        "source": "Diện tích 'hạt giống' (ha) ở ô thích hợp chưa có cà phê"},
        "tau_expect": {"value": 0.95312, "low": 0.57812, "high": 1.3281, "calibrated": True,
        "source": "calibrated on rolling-origin training 1991/93/95→1998 (forest TMF + FAOSTAT national coffee), see docs/CALIBRATION.md. Thời hằng (năm) của giá kỳ vọng"},
        "labour_share": {"value": 0.45, "low": 0.35, "high": 0.55, "calibrated": False,
        "source": "Tỷ lệ dân số tham gia lao động nông nghiệp"},
        "ha_per_worker": {"value": 1.2, "low": 0.8, "high": 2.0, "calibrated": False,
        "source": "Số ha cà phê một lao động chăm được"},
        "shift_share": {"value": 0.25, "low": 0.1, "high": 0.4, "calibrated": False,
        "source": "Phần đất canh tác khác có thể chuyển sang cà phê"},
        "forest_access": {"value": 0.5, "low": 0.3, "high": 0.8, "calibrated": False,
        "source": "Phần rừng trong ô có thể tiếp cận để khai hoang"},
        "fp_eff": {"value": 0.6, "low": 0.3, "high": 0.9, "calibrated": False,
        "source": "Mức chặn khai hoang rừng tối đa khi bảo vệ rừng = 1"},
        "abandon_rate": {"value": 0.1, "low": 0.05, "high": 0.2, "calibrated": False,
        "source": "Tỷ lệ diện tích bỏ mỗi năm khi lỗ hết vốn"},
        "noise_sd": {"value": 0.2, "low": 0.0, "high": 0.3, "calibrated": False,
        "source": "Độ lệch chuẩn nhiễu ngẫu nhiên của quyết định trồng ở từng ô"},
        "shock_sd": {"value": 0.5, "low": 0.0, "high": 0.5, "calibrated": True,
        "source": "calibrated on rolling-origin training 1991/93/95→1998 (forest TMF + FAOSTAT national coffee), see docs/CALIBRATION.md. Độ lệch chuẩn dừng của log-nhiễu bền của tốc độ trồng cà phê mới (cấp tỉnh); bước hiệu chỉnh độ phủ có thể đổi"},
        "shock_rho": {"value": 0.7, "low": 0.7, "high": 0.7, "calibrated": False,
                      "source": "Tự tương quan hằng năm của nhiễu bền; chọn mô hình"},
        "shock_w_reg": {"value": 0.5, "low": 0.5, "high": 0.5, "calibrated": False,
                        "source": "Phần phương sai nhiễu chung cho cả vùng; chọn mô hình"},
    },
    "cite": "Hướng tác động theo Müller & Zeller 2002 (Agricultural Economics 27) và Meyfroidt, Vu & Hoang 2013 "
            "(Global Environmental Change 23): mở rộng cà phê theo lợi nhuận, lao động và đất; cây cà phê vối cho trái sau "
            "khoảng 3 năm. Tham số tự do hiệu chỉnh trên gốc lăn 1991/93/95 tới 1998 (rừng TMF + cà phê FAOSTAT), phần còn lại giữ giá trị văn liệu (docs/CALIBRATION.md).",
}


def apply(state, p, rng, ctx):
    dt = ctx.dt
    price = state["price.coffee"]                       # (R, 1)
    pe = state["hidden.coffee_price_expect"]            # (R, 1)
    pe = np.where(pe <= 0, price, pe)
    pe = pe + (price - pe) * dt / p["tau_expect"]
    state["hidden.coffee_price_expect"] = pe

    rev_exp = state["econ.coffee_revenue_ha"] * pe / np.maximum(price, 0.05)
    cost = p["cost_ha"]
    roi = (rev_exp - cost) / cost                        # (R, N)
    f = np.clip(roi / p["roi_ref"], 0.0, p["f_max"])

    A = ctx.area_ha
    coffee = state["land.coffee_ha"]                    # đang cho trái
    young = state["land.coffee_young"]
    suit = state["land.coffee_suit"]
    if ctx.step == 0:
        # vòng đệm bước đầu: tổng chưa cho trái lấy từ ảnh chụp, chia theo profile mũ. Ô thích hợp thấp (<= 0,2) vẫn có phần
        # tỷ lệ với diện tích cà phê sẵn có (ảnh chụp đã chia như vậy), không cần điều kiện độ thích hợp ở đây.
        tot0 = state["land.coffee_young_ha"]                              # (R, N)
        ratio = tot0.sum(axis=1, keepdims=True) / np.maximum(coffee.sum(axis=1, keepdims=True), 1e-9)   # (R, 1)
        g_exp = np.log1p(ratio) / (RING / 12.0)                           # (R, 1) tốc độ tăng mỗi năm
        age_m = RING - np.arange(RING)                                    # ô k đang giữ đợt trồng cách đây RING-k tháng
        w = np.exp(-g_exp[:, :, None] * age_m[None, None, :] / 12.0)      # (R, 1, RING)
        w = w / w.sum(axis=2, keepdims=True)
        young[...] = tot0[:, :, None] * w
    planted = coffee + young.sum(axis=2)                # tổng diện tích đã trồng (cho trái + chưa cho trái)
    crop_ha = state["land.crop_frac"] * A
    forest_ha = state["land.forest_frac"] * A
    fp = ctx.to_cells(state["policy.forest_protection"])
    land_room = np.maximum(crop_ha - planted, 0.0) * p["shift_share"] + forest_ha * p["forest_access"] * (1 - p["fp_eff"] * fp)
    labour_cap = state["pop.total"] * p["labour_share"] * p["ha_per_worker"]
    cap = np.minimum(labour_cap, planted + land_room)
    room = np.maximum(cap - planted, 0.0)

    base = np.maximum(planted, p["seed_ha"] * (suit > 0.2))
    sd = p["noise_sd"]
    noise = np.exp(sd * rng.normal(ctx.N) - 0.5 * sd * sd)
    fill = np.clip(1.0 - planted / np.maximum(cap, 1e-9), 0.0, 1.0)
    z = ar1_step(state["hidden.shock_coffee"], p["shock_rho"], p["shock_sd"], p["shock_w_reg"], rng, ctx)
    state["hidden.shock_coffee"] = z
    new = np.clip(p["growth_rate"] * base * f * fill * dt * noise * ctx.to_cells(multiplier(z, p["shock_sd"])), 0.0, room)

    # bỏ diện tích khi lỗ (cả cây đã cho trái lẫn cây chưa cho trái)
    loss_frac = np.where(roi < 0, p["abandon_rate"] * np.minimum(-roi, 1.0) * dt, 0.0)
    abandoned = coffee * loss_frac
    young *= (1.0 - loss_frac)[:, :, None]
    slot = ctx.step % RING            # ô này đang giữ đợt trồng cách đây 36 tháng: đợt đó vừa đủ tuổi cho trái
    matured = young[:, :, slot].copy()
    young[:, :, slot] = new
    state["land.coffee_new_ha"] = new
    state["land.coffee_ha"] = coffee - abandoned + matured
