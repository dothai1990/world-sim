"""Tên hiển thị tiếng Việt cho thông báo (không ảnh hưởng tính toán)."""

PROVINCE_NAMES = {
    "VN.GIA_LAI_KON_TUM": "Gia Lai - Kon Tum",
    "VN.GIA_LAI": "Gia Lai",
    "VN.KON_TUM": "Kon Tum",
    "VN.DAK_LAK": "Đắk Lắk",
    "VN.DAK_NONG": "Đắk Nông",
    "VN.LAM_DONG": "Lâm Đồng",
}

VAR_LABELS = {
    "price.coffee": "Giá cà phê thế giới",
    "price.rice": "Giá gạo thế giới",
    "price.oil": "Giá dầu thô",
    "price.fertilizer": "Giá phân bón",
    "world.gdp_growth": "Tăng trưởng kinh tế thế giới",
    "flow.aid": "Viện trợ và vay ưu đãi",
    "flow.import_subsidized": "Hàng nhập giá ưu đãi",
    "flow.export_market": "Sức mua thị trường xuất khẩu",
    "flow.fdi": "Vốn đầu tư nước ngoài",
    "flow.remittance": "Kiều hối",
    "rel.trade_barrier": "Rào cản thương mại",
    "rel.diplomatic": "Quan hệ ngoại giao",
    "policy.land_rights": "Quyền dùng đất của hộ",
    "policy.migration_freedom": "Tự do đi lại, định cư",
    "policy.private_sector": "Mức mở cho kinh tế tư nhân",
    "policy.forest_protection": "Mức bảo vệ rừng",
    "policy.public_investment": "Đầu tư công",
    "policy.minority_support": "Hỗ trợ vùng dân tộc thiểu số",
    "decision.unrest_response": "Cách xử lý bất ổn",
    "shock.storm": "Bão",
    "shock.flood": "Lũ lụt",
    "shock.drought": "Hạn hán",
    "shock.epidemic": "Dịch bệnh",
}


def prov_name(pid):
    return PROVINCE_NAMES.get(pid, pid)


def var_label(var):
    return VAR_LABELS.get(var, var)


def month_label(step, start_year):
    """Nhãn cho người đọc, vd 'tháng 7 năm 1995'. Chỉ dùng ở lớp hiển thị, không đưa vào cơ chế."""
    y = start_year + step // 12
    m = step % 12 + 1
    return f"tháng {m} năm {y}"
