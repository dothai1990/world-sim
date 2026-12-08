"""Bất ổn: rủi ro mỗi tháng của tỉnh = logistic(căng thẳng). Vụ bất ổn là ngẫu nhiên, có mức nghiêm trọng.

decision.unrest_response (0 đối thoại - 1 cứng rắn) đổi xác suất leo thang; vụ leo thang nghiêm trọng hơn.
Cơ chế cũng tính xác suất có vụ bất ổn trong 12 tháng tới nếu căng thẳng giữ nguyên (dùng để nhận ra điểm rẽ nhánh).
"""
import numpy as np

MECH = {
    "id": "event.unrest",
    "reads": ["hidden.tension", "decision.unrest_response"],
    "writes": ["event.unrest_hazard", "event.unrest_p12", "event.unrest_sev"],
    "params": {
        "h_max": {"value": 0.20, "low": 0.10, "high": 0.35, "calibrated": False,
                  "source": "Rủi ro tối đa mỗi tháng khi căng thẳng rất cao; chưa hiệu chỉnh"},
        "k": {"value": 10.0, "low": 6.0, "high": 14.0, "calibrated": False,
              "source": "Độ dốc của đường logistic; chưa hiệu chỉnh"},
        "t0": {"value": 0.55, "low": 0.45, "high": 0.65, "calibrated": False,
               "source": "Mức căng thẳng cho một nửa rủi ro tối đa; chưa hiệu chỉnh"},
        "esc0": {"value": 0.10, "low": 0.05, "high": 0.20, "calibrated": False,
                 "source": "Xác suất leo thang khi xử lý hoàn toàn bằng đối thoại; chưa hiệu chỉnh"},
        "esc1": {"value": 0.50, "low": 0.30, "high": 0.70, "calibrated": False,
                 "source": "Xác suất leo thang tăng thêm khi xử lý hoàn toàn cứng rắn; chưa hiệu chỉnh"},
        "sev_noise": {"value": 0.15, "low": 0.05, "high": 0.25, "calibrated": False,
                      "source": "Độ lệch chuẩn của mức nghiêm trọng quanh mức căng thẳng; chưa hiệu chỉnh"},
        "esc_mult": {"value": 1.5, "low": 1.2, "high": 2.0, "calibrated": False,
                     "source": "Vụ leo thang nghiêm trọng gấp bấy nhiêu lần; chưa hiệu chỉnh"},
    },
    "cite": "Dạng logistic cho rủi ro xung đột theo biến tiềm ẩn là lựa chọn mô hình hoá thông dụng; "
            "mọi hệ số chưa hiệu chỉnh.",
}


def apply(state, p, rng, ctx):
    T = state["hidden.tension"]
    resp = state["decision.unrest_response"]
    h = p["h_max"] / (1.0 + np.exp(-p["k"] * (T - p["t0"])))
    state["event.unrest_hazard"] = h
    state["event.unrest_p12"] = 1.0 - (1.0 - h) ** 12

    occurred = rng.random(ctx.P) < h
    esc_p = np.clip(p["esc0"] + p["esc1"] * resp, 0.0, 1.0)
    escalated = occurred & (rng.random(ctx.P) < esc_p)
    sev = np.clip(T + p["sev_noise"] * rng.normal(ctx.P), 0.05, 1.0)
    sev = np.where(escalated, np.minimum(sev * p["esc_mult"], 1.0), sev)
    sev = np.where(occurred, sev, 0.0)
    state["event.unrest_sev"] = sev
    r, u = np.nonzero(occurred)
    ctx.emit("unrest", r, u, severity=sev[r, u], escalated=escalated[r, u], hazard=h[r, u])
