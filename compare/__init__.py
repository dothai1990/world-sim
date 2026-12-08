"""So hai nhánh cùng điểm bắt đầu (SPEC D16): thẻ tác động, dòng thời gian, bản đồ, chuỗi lan truyền, theo dân tộc, rủi ro bất ổn.

Gói này chỉ đọc kết quả của engine (summary.json, members.npz, events.parquet) và mô hình (vars + cơ chế để lấy đồ thị đọc/ghi).
Tài liệu: docs/COMPARE.md.
"""

COMPARE_SCHEMA = "wsim-compare/0.1"
STATUS_SCHEMA = "wsim-status/0.1"


class CompareError(Exception):
    """Lỗi có thể gặp khi dùng sai đầu vào; thông báo viết sẵn bằng tiếng Việt cho người dùng."""
