"""Hàm dùng chung cho các cơ chế dân số: đổi số người theo nhóm rồi cập nhật tổng và tỷ lệ."""
import numpy as np


def add_people(state, ctx, delta):
    """delta: (R, N, G) số người thêm (hoặc bớt) theo nhóm. Cập nhật pop.total, pop.group_share, pop.kinh_share."""
    pop = state["pop.total"]
    share = state["pop.group_share"]
    counts = share * pop[:, :, None] + delta
    counts = np.maximum(counts, 0.0)
    total = counts.sum(axis=2)
    safe = np.maximum(total, 1e-9)
    state["pop.total"] = total
    state["pop.group_share"] = counts / safe[:, :, None]
    if ctx.kinh_idx is not None:
        state["pop.kinh_share"] = counts[:, :, ctx.kinh_idx] / safe
