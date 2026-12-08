"""Thu nhập từ cà phê = diện tích cho trái x năng suất x giá cà phê (phần nông dân nhận).

Năng suất giảm khi mưa thiếu (clim.precip_anom âm) và khi có hạn (shock.drought). land.coffee_ha đã là diện tích
cho trái (cây trồng trong 36 tháng gần nhất nằm ở land.coffee_young, chưa tính thu nhập). Cơ chế cũng tính mức sụt doanh thu mỗi ha so với mốc trượt hai năm
(econ.income_shock), dùng cho căng thẳng xã hội.
"""
import numpy as np

MECH = {
    "id": "econ.coffee_income",
    "reads": ["land.coffee_ha", "land.coffee_suit", "clim.precip_anom",
              "shock.drought", "price.coffee"],
    "reads_prev": ["land.coffee_ha"],
    "writes": ["econ.coffee_yield", "econ.coffee_revenue_ha", "econ.coffee_income",
               "econ.income_ref", "econ.income_shock"],
    "params": {
        "y0": {"value": 1800.0, "low": 1500.0, "high": 2200.0, "calibrated": False,
        "source": "Năng suất cà phê vối Tây Nguyên cỡ 1,5-2,5 tấn/ha (số liệu ngành, ước lượng thô)"},
        "suit_floor": {"value": 0.3, "low": 0.2, "high": 0.5, "calibrated": False,
        "source": "Phần năng suất còn lại ở ô có độ thích hợp bằng 0"},
        "farmgate": {"value": 0.7, "low": 0.6, "high": 0.8, "calibrated": False,
        "source": "Phần giá thế giới nông dân nhận sau chi phí thương mại và vận chuyển"},
        "k_dry": {"value": 0.1, "low": 0.05, "high": 0.2, "calibrated": False,
        "source": "Giảm năng suất mỗi độ lệch chuẩn mưa thiếu"},
        "k_wet": {"value": 0.02, "low": 0.0, "high": 0.05, "calibrated": False,
        "source": "Tăng năng suất mỗi độ lệch chuẩn mưa dư"},
        "k_drought": {"value": 0.1, "low": 0.05, "high": 0.2, "calibrated": False,
        "source": "Giảm năng suất mỗi cấp hạn hán (1-5)"},
        "tau_ref": {"value": 2.0, "low": 1.0, "high": 4.0, "calibrated": False,
        "source": "Thời hằng (năm) của mốc doanh thu để tính mức sụt"},
    },
    "cite": "Cấu trúc thu nhập = diện tích x năng suất x giá là định nghĩa; hệ số theo hướng của các khảo sát cà phê "
            "Tây Nguyên (Meyfroidt, Vu & Hoang 2013, Global Environmental Change 23), tham số giữ giá trị văn liệu, dữ liệu huấn luyện không nhận dạng được y0 tách khỏi cost_ha (docs/CALIBRATION.md).",
}


def apply(state, p, rng, ctx):
    suit = state["land.coffee_suit"]
    anom = state["clim.precip_anom"]
    price = state["price.coffee"]          # (R, 1)
    drought = ctx.to_cells(state["shock.drought"])

    weather = 1.0 - p["k_dry"] * np.maximum(-anom, 0.0) + p["k_wet"] * np.maximum(anom, 0.0)
    dfac = 1.0 - p["k_drought"] * drought
    yld = p["y0"] * (p["suit_floor"] + (1 - p["suit_floor"]) * suit) * np.clip(weather, 0.2, 1.2) * np.clip(dfac, 0.1, 1.0)
    rev_ha = yld * price * p["farmgate"]

    coffee = state["land.coffee_ha"]
    mature = coffee                                   # land.coffee_ha = diện tích đang cho trái
    state["econ.coffee_yield"] = yld
    state["econ.coffee_revenue_ha"] = rev_ha
    state["econ.coffee_income"] = mature * rev_ha

    # mức sụt doanh thu mỗi ha: tính trên diện tích ĐANG CHO TRÁI (land.coffee_ha), vì cây chưa cho trái (land.coffee_young) chưa có doanh thu
    cof_p = ctx.to_prov(coffee)
    rev_p = ctx.to_prov(coffee * rev_ha) / np.maximum(cof_p, 1e-9)
    has = cof_p > 1.0
    ref = state["econ.income_ref"]
    ref_new = np.where((ref <= 0) & has, rev_p, ref)
    shock = np.where(has & (ref_new > 0), 1.0 - rev_p / np.maximum(ref_new, 1e-9), 0.0)
    state["econ.income_shock"] = np.clip(shock, 0.0, 1.0)
    state["econ.income_ref"] = np.where(has, ref_new + (rev_p - ref_new) * ctx.dt / p["tau_ref"], ref_new)
