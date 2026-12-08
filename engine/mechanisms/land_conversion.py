"""Rừng chuyển sang đất canh tác: một phần do trồng cà phê mới, một phần do nhu cầu đất canh tác của dân số.

policy.forest_protection giảm cả hai phần. Phần cà phê trồng mới không lấy từ rừng thì thay thế cây trồng khác
trên đất canh tác sẵn có. Chỉ một phần rừng mất (loss_to_crop) thành đất canh tác; phần còn lại thành đất khác
(cây trồng lâu năm ngoài cà phê, đất bỏ hoang, xây dựng) mà số liệu rừng (TMF) tính là mất còn số liệu đất canh tác (HYDE) không tính.
Đất canh tác không bao giờ nhỏ hơn tổng diện tích cà phê đã trồng (cho trái + chưa cho trái); nếu rừng đã hết mà vẫn thiếu thì
phần thiếu được ghi vào ghi chú của kết quả (ctx.note), không im lặng bỏ qua.
Nhiễu: hệ số nhân bền AR(1) cấp tỉnh lên phần mở đất canh tác theo dân số (from_pop).
"""
import numpy as np

from engine.noisekit import ar1_step, multiplier

MECH = {
    "id": "land.conversion",
    "reads": ["land.coffee_new_ha", "land.coffee_ha", "land.coffee_young", "pop.total", "land.forest_frac", "land.crop_frac",
              "policy.forest_protection", "hidden.shock_crop"],
    "reads_prev": ["pop.total"],
    "writes": ["land.forest_frac", "land.crop_frac", "land.conversion_ha", "hidden.shock_crop"],
    "params": {
        "coffee_forest_share": {"value": 0.7, "low": 0.5, "high": 0.9, "calibrated": False,
        "source": "Phần cà phê trồng mới lấy từ rừng; hướng theo Meyfroidt, Vu & Hoang 2013, số"},
        "fp_eff": {"value": 0.6, "low": 0.3, "high": 0.9, "calibrated": False,
        "source": "Mức giảm chuyển đổi rừng tối đa khi bảo vệ rừng = 1"},
        "ha_per_capita": {"value": 0.023828, "low": 0.015078, "high": 0.032578, "calibrated": True,
        "source": "calibrated on rolling-origin training 1991/93/95→1998 (forest TMF + FAOSTAT national coffee), see docs/CALIBRATION.md. Ha đất canh tác mở thêm mỗi người mỗi năm (ngoài cà phê); hướng theo Müller & Zeller 2002,"},
        "other_forest_share": {"value": 0.8, "low": 0.5, "high": 1.0, "calibrated": False,
        "source": "Phần đất canh tác mở thêm lấy từ rừng (còn lại là đất trống)"},
        "loss_to_crop": {"value": 0.8, "low": 0.5, "high": 1.0, "calibrated": False,
        "source": "Phần rừng mất trở thành đất canh tác; phần còn lại thành đất khác (cây lâu năm ngoài cà phê, đất bỏ hoang, xây dựng) mà rừng viễn thám tính là mất. Dữ liệu huấn luyện không có chuỗi đất canh tác đo được nên không nhận dạng được: giữ giá trị đầu"},
        "shock_sd": {"value": 0.5, "low": 0.0, "high": 0.5, "calibrated": True,
        "source": "calibrated on rolling-origin training 1991/93/95→1998 (forest TMF + FAOSTAT national coffee), see docs/CALIBRATION.md. Độ lệch chuẩn dừng của log-nhiễu bền của mở đất canh tác theo dân số (cấp tỉnh); bước hiệu chỉnh độ phủ có thể đổi"},
        "shock_rho": {"value": 0.7, "low": 0.7, "high": 0.7, "calibrated": False,
                      "source": "Tự tương quan hằng năm của nhiễu bền; chọn mô hình"},
        "shock_w_reg": {"value": 0.5, "low": 0.5, "high": 0.5, "calibrated": False,
                        "source": "Phần phương sai nhiễu chung cho cả vùng; chọn mô hình"},
    },
    "cite": "Müller & Zeller 2002 (Agricultural Economics 27) và Meyfroidt, Vu & Hoang 2013 (Global Environmental Change 23): "
            "mất rừng ở Tây Nguyên đi cùng mở rộng cà phê và dân số; tham số tự do hiệu chỉnh trên gốc lăn 1991/93/95 tới 1998 (rừng TMF + cà phê FAOSTAT), phần còn lại giữ giá trị văn liệu (docs/CALIBRATION.md).",
}


def apply(state, p, rng, ctx):
    dt = ctx.dt
    A = ctx.area_ha
    fp = ctx.to_cells(state["policy.forest_protection"])
    eff = 1.0 - p["fp_eff"] * fp
    from_coffee = state["land.coffee_new_ha"] * p["coffee_forest_share"] * eff
    z = ar1_step(state["hidden.shock_crop"], p["shock_rho"], p["shock_sd"], p["shock_w_reg"], rng, ctx)
    state["hidden.shock_crop"] = z
    from_pop = state["pop.total"] * p["ha_per_capita"] * dt * p["other_forest_share"] * eff * ctx.to_cells(multiplier(z, p["shock_sd"]))
    forest_ha = state["land.forest_frac"] * A
    crop_ha = state["land.crop_frac"] * A
    conv = np.minimum(from_coffee + from_pop, forest_ha)
    forest_ha = forest_ha - conv
    crop_ha = crop_ha + conv * p["loss_to_crop"]
    # đất canh tác không nhỏ hơn tổng diện tích cà phê đã trồng
    planted = state["land.coffee_ha"] + state["land.coffee_young"].sum(axis=2)
    need = np.minimum(np.maximum(planted - crop_ha, 0.0), forest_ha)
    forest_ha = forest_ha - need
    crop_ha = crop_ha + need
    short = np.maximum(planted - crop_ha, 0.0)       # còn thiếu sau khi đã chuyển hết rừng có thể chuyển
    if (short > 1e-6 * np.maximum(A, 1.0)).any():
        ctx.note("land.conversion.forest_exhausted",
                 "Đất canh tác nhỏ hơn diện tích cà phê đã trồng ở một số ô vì rừng đã hết (land.conversion): ràng buộc cà phê <= đất canh tác không giữ được ở các ô đó.")
    state["land.forest_frac"] = forest_ha / A
    state["land.crop_frac"] = crop_ha / A
    state["land.conversion_ha"] = conv + need
