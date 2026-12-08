"""Nới dải p10-p90 theo chân trời từ phần dư huấn luyện (kiểu conformal), là một sản phẩm của hiệu chỉnh: calibration/widening.json.

Dải nới (cộng thêm, không nhân): nửa độ rộng mỗi phía = max(nửa độ rộng của máy, w x |p50|), w = w(biến, số năm kể từ lúc bắt đầu h) >= 0:
lo' = p50 - max(p50 - p10, w x |p50|), hi' = p50 + max(p90 - p50, w x |p50|). Dạng nhân (k x nửa độ rộng) không dùng được vì khi ensemble gần như
không toả (dải hẹp bằng 0) thì k phải rất lớn và vô nghĩa.
w(h) = a x h^b theo từng biến (calibration/finalize.py khớp trơn trên MỌI phần dư của biến, gộp qua chân trời, không phải từng phân vị theo năm); h = 0 thì w = 0
(tại thời điểm bắt đầu dải có độ rộng 0, không nới).
Biến không có w đã huấn luyện (chưa đủ số để nới dải, hoặc không có số huấn luyện: số dân, đất canh tác) thì KHÔNG nới: không có mức mặc định.
Chỉ nới cấp vùng và tỉnh (độ rộng huấn luyện trên hai cấp này); cấp ô không nới.
Mặc định BẬT ở chấm điểm và dải hiện trạng; TẮT ở so nhánh (hiệu theo cặp cùng chuỗi ngẫu nhiên không cần nới).
Không có file thì không nới và nói rõ.
"""
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "calibration" / "widening.json"


def load(path=None):
    """Trả về artefact (dict) hoặc None nếu chưa có / hỏng."""
    p = Path(path) if path else DEFAULT_PATH
    try:
        art = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return art if art.get("schema") == "wsim-widening/0.3" else None


def trained(art, var):
    """Biến có w(h) đã huấn luyện (đủ số phần dư) không?"""
    return bool(art) and isinstance(art.get("w", {}).get(var), dict) and "a" in art["w"][var]


def factor(art, var, lead):
    """w >= 0 cho (biến, năm kể từ lúc bắt đầu) = a x h^b. 0 nếu chưa huấn luyện biến này hoặc h <= 0; h vượt chân trời huấn luyện thì ngoại suy theo cùng hàm mũ."""
    if not trained(art, var) or int(lead) <= 0:
        return 0.0
    c = art["w"][var]
    return float(c["a"]) * float(int(lead)) ** float(c["b"])


def apply(p10, p50, p90, var, lead, art):
    """Nới dải; p10/p50/p90 là mảng (hoặc số) cùng hình, lead số nguyên hoặc mảng cùng hình."""
    p10, p50, p90 = (np.asarray(x, float) for x in (p10, p50, p90))
    if not art:
        return p10, p50, p90
    lead_a = np.asarray(lead)
    if lead_a.ndim == 0:
        k = factor(art, var, int(lead_a))
    else:
        k = np.vectorize(lambda h: factor(art, var, int(h)))(lead_a)
    floor = k * np.abs(p50)
    return p50 - np.maximum(p50 - p10, floor), p50, p50 + np.maximum(p90 - p50, floor)
