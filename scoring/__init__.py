"""Chấm điểm backtest: so kết quả ensemble của engine với số liệu thật (data/truth).

Gói này tách hẳn khỏi engine: engine không được nhập (import) gói này, gói này chỉ đọc file kết quả
của một lần chạy (summary.json, series.parquet, events.parquet), ảnh chụp bắt đầu và kho số liệu thật.
"""

SCORE_SCHEMA = "wsim-score/0.1"


class ScoreError(Exception):
    """Lỗi có thể gặp khi dùng sai đầu vào; thông báo viết sẵn bằng tiếng Việt cho người dùng."""
