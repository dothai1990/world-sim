"""Căng thẳng xã hội của tỉnh (biến ẩn, 0-1).

Tăng do: mất đất tập quán của dân tộc thiểu số, sụt thu nhập cà phê, tốc độ nhập cư. Giảm dần theo thời gian,
nhanh hơn khi có hỗ trợ vùng dân tộc thiểu số (policy.minority_support). Sau một vụ bất ổn (đọc từ bước trước):
xử lý cứng rắn làm căng thẳng tăng thêm, đối thoại làm giảm.
"""
import numpy as np

MECH = {
    "id": "hidden.tension",
    "reads": ["hidden.land_loss_rate", "econ.income_shock", "pop.inflow_rate", "policy.minority_support",
              "decision.unrest_response", "event.unrest_sev"],
    "reads_prev": ["event.unrest_sev"],
    "writes": ["hidden.tension"],
    "params": {
        "a_loss": {"value": 0.12, "low": 0.05, "high": 0.25, "calibrated": False,
                   "source": "Căng thẳng tăng mỗi năm khi tốc độ mất đất đạt mức tham chiếu; hướng theo bất bình đẳng nhóm (Cederman, Weidmann & Gleditsch 2011), chưa hiệu chỉnh"},
        "loss_ref": {"value": 0.02, "low": 0.01, "high": 0.04, "calibrated": False,
                     "source": "Tốc độ mất đất tập quán (tỷ lệ/năm) coi là mức tham chiếu; chưa hiệu chỉnh"},
        "a_income": {"value": 0.60, "low": 0.30, "high": 1.00, "calibrated": False,
                     "source": "Căng thẳng tăng mỗi năm khi doanh thu cà phê sụt 100% so với mốc; chưa hiệu chỉnh"},
        "a_migr": {"value": 0.06, "low": 0.02, "high": 0.15, "calibrated": False,
                   "source": "Căng thẳng tăng mỗi năm khi nhập cư đạt mức tham chiếu; chưa hiệu chỉnh"},
        "migr_ref": {"value": 0.05, "low": 0.03, "high": 0.08, "calibrated": False,
                     "source": "Tốc độ nhập cư (tỷ lệ dân/năm) coi là mức tham chiếu; chưa hiệu chỉnh"},
        "decay": {"value": 0.25, "low": 0.15, "high": 0.40, "calibrated": False,
                  "source": "Tốc độ nguội dần mỗi năm khi không có tác nhân; chưa hiệu chỉnh"},
        "support_half": {"value": 20.0, "low": 10.0, "high": 40.0, "calibrated": False,
                         "source": "Mức hỗ trợ (triệu USD/năm) cho một nửa hiệu quả tối đa; chưa hiệu chỉnh"},
        "support_boost": {"value": 1.5, "low": 0.8, "high": 2.5, "calibrated": False,
                          "source": "Hỗ trợ tối đa làm tốc độ nguội dần tăng thêm bấy nhiêu lần; chưa hiệu chỉnh"},
        "backlash": {"value": 0.5, "low": 0.2, "high": 0.9, "calibrated": False,
                     "source": "Thay đổi căng thẳng sau một vụ bất ổn, nhân mức nghiêm trọng và (cứng rắn - mức trung tính); chưa hiệu chỉnh"},
        "neutral": {"value": 0.4, "low": 0.3, "high": 0.5, "calibrated": False,
                    "source": "Mức xử lý bất ổn (0-1) không làm tăng cũng không làm giảm căng thẳng; chưa hiệu chỉnh"},
    },
    "cite": "Cederman, Weidmann & Gleditsch 2011, Horizontal inequalities and ethnonationalist civil war (APSR 105): "
            "bất bình đẳng giữa nhóm làm tăng nguy cơ xung đột. Dạng phương trình và số chưa hiệu chỉnh.",
}


def apply(state, p, rng, ctx):
    T = state["hidden.tension"]
    loss = np.minimum(state["hidden.land_loss_rate"] / p["loss_ref"], 2.0)
    migr = np.minimum(state["pop.inflow_rate"] / p["migr_ref"], 2.0)
    inc = p["a_loss"] * loss + p["a_income"] * state["econ.income_shock"] + p["a_migr"] * migr
    s = state["policy.minority_support"]
    dec = p["decay"] * (1.0 + p["support_boost"] * s / (s + p["support_half"]))
    T = T + ctx.dt * (inc * (1.0 - T) - dec * T)
    # xung lực sau vụ bất ổn tháng trước (event.unrest_sev đọc giá trị bước trước)
    resp = state["decision.unrest_response"]
    T = T + p["backlash"] * state["event.unrest_sev"] * (resp - p["neutral"])
    state["hidden.tension"] = np.clip(T, 0.0, 1.0)
