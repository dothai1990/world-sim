"""Đất tập quán của dân tộc thiểu số bị mất ở những ô có chuyển đổi rừng.

Phần đất chuyển đổi thuộc về đồng bào thiểu số tỷ lệ với phần dân số thiểu số trong ô; policy.land_rights
(quyền dùng đất của hộ) bảo vệ một phần. Kết quả: số ha mất cộng dồn mỗi ô, và tốc độ mất (so với đất tập quán
của đồng bào trong tỉnh) làm đầu vào cho căng thẳng.
"""
import numpy as np

MECH = {
    "id": "hidden.land_loss_minority",
    "reads": ["land.conversion_ha", "pop.kinh_share", "land.forest_frac", "land.crop_frac", "policy.land_rights"],
    "reads_prev": ["pop.kinh_share"],
    "writes": ["hidden.land_loss_minority", "hidden.land_loss_rate"],
    "params": {
        "protect_eff": {"value": 0.8, "low": 0.5, "high": 1.0, "calibrated": False,
                        "source": "Mức bảo vệ tối đa của quyền dùng đất khi policy.land_rights = 1; hướng theo Do & Iyer 2008, chưa hiệu chỉnh"},
    },
    "cite": "Giả định cấu trúc: mất đất tập quán ~ chuyển đổi rừng x tỷ lệ thiểu số x (1 - bảo vệ pháp lý). "
            "Hướng tác động của quyền đất theo Do & Iyer 2008 (Economic Development and Cultural Change 56); chưa hiệu chỉnh.",
}


def apply(state, p, rng, ctx):
    minority = 1.0 - state["pop.kinh_share"]
    protect = p["protect_eff"] * ctx.to_cells(state["policy.land_rights"])
    lost = state["land.conversion_ha"] * minority * (1.0 - protect)
    state["hidden.land_loss_minority"] = state["hidden.land_loss_minority"] + lost
    base_ha = minority * ctx.area_ha * (state["land.forest_frac"] + state["land.crop_frac"])
    lost_p = ctx.to_prov(lost)
    base_p = ctx.to_prov(base_ha)
    state["hidden.land_loss_rate"] = lost_p / np.maximum(base_p, 1.0) / ctx.dt
