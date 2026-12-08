"""Cấu hình hiệu chỉnh: chia huấn luyện / kiểm tra, biến chấm, tham số được hiệu chỉnh và khoảng tìm kiếm.

Chia (SPEC D4): huấn luyện = số thật các năm 1991-1998 (bắt đầu @1991); kiểm tra giữ lại = 1999-2005 (bắt đầu @1999).
Mã hiệu chỉnh KHÔNG ĐƯỢC đọc số thật từ năm TEST_START trở đi (có test: calibration/tests).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "calibration" / "out"
SNAPSHOTS = ROOT / "data" / "snapshots"
TRUTH = ROOT / "data" / "truth"
VARS_DIR = ROOT / "engine" / "vars"
MECH_DIR = ROOT / "engine" / "mechanisms"

TRAIN_START = 1991
TRAIN_END = 1998            # năm cuối được chấm khi huấn luyện
TEST_START = 1999           # số thật từ năm này trở đi bị cấm với mã hiệu chỉnh
TEST_END = 2005
TRAIN_INPUT = ROOT / "inputs" / "backtest-1991.compiled.json"
TEST_INPUT = ROOT / "inputs" / "backtest-1999.compiled.json"

# biến báo cáo ở bảng huấn luyện / kiểm tra (cấp vùng + tỉnh; ô chỉ để báo cáo)
TARGET_VARS = ("pop.total", "land.forest_frac", "land.crop_frac", "land.coffee_ha")
LEVELS = ("region", "province")
# biến có tín hiệu huấn luyện: số thật đo trực tiếp (không nội suy), green/yellow, mọi mốc < TEST_START.
# Rừng (JRC TMF, green, hằng năm) và diện tích cà phê (FAOSTAT cả nước, đo hằng năm; quy về vùng bằng tỷ lệ cố định nên chỉ tốc độ tăng tương đối
# được chấm). Số dân và đất canh tác (HYDE) chỉ có mốc đo 1990 trước 1999 (1991-1999 nội suy tới mốc 2000): không có tín hiệu, không hiệu chỉnh.
TRAIN_VARS = ("land.forest_frac", "land.coffee_ha")
TRAIN_ORIGINS = (1991, 1993, 1995)      # gốc lăn: bắt đầu @1991, @1993, @1995, đều chấm tới TRAIN_END
WEIGHTS = {"land.forest_frac": 1.0, "land.coffee_ha": 1.0}
FLOOR_ERR = {"land.forest_frac": 0.01, "land.coffee_ha": 0.05}   # sai số dưới mức này (0-1 với rừng, tương đối với cà phê) không tính thêm điểm
COVERAGE_TARGET = 0.8
PRIORS = ROOT / "calibration" / "priors_v2.json"        # khoảng và giá trị đầu từ văn liệu/giá trị gốc, KHÔNG phải kết quả hiệu chỉnh trước
PRIOR_WEIGHT = 0.5          # J += PRIOR_WEIGHT * mean(((x - v0) / sd0)^2), sd0 = (high - low) / 4: tham số dữ liệu không nhận dạng được ở lại gần v0
SEARCH_RUNS = 8             # số lần chạy mỗi thử nghiệm khi tìm kiếm (tham số cố định)

# ---- tham số tự do (dữ liệu có nhận dạng được: xem docs/CALIBRATION.md mục sàng lọc độ nhạy). Mọi tham số khác ở giá trị đầu (calibrated=False). ----
# Kết quả sàng lọc: calibration/out/screen.json. Cặp gần trùng chức năng (cost_ha/y0/farmgate/roi_ref; ha_per_capita/other_forest_share) chọn một đại diện.
FREE = [
    ("land.coffee_expansion", "growth_rate"), ("land.coffee_expansion", "cost_ha"), ("land.coffee_expansion", "tau_expect"),
    ("land.conversion", "ha_per_capita"),
]
# nhiễu ngẫu nhiên: độ rộng chỉnh theo phần dư huấn luyện (finalize.py), không tối ưu bằng tìm kiếm
SHOCK_PARAMS = [("pop.natural_growth", "shock_sd"), ("pop.migration", "shock_sd"),
                ("land.conversion", "shock_sd"), ("land.coffee_expansion", "shock_sd")]

# lưới hệ số nhiễu c (nhân lên sd đầu 0,25 của hai kênh có tín hiệu) cho LẦN HIỆU CHỈNH SAU. Lần v2 chọn c = 2 là đầu mút cũ của lưới ([0, ... , 2]) nên chưa biết
# tối ưu có nằm ngoài không; lưới mới thêm 3 và 4 (sd 0,75 và 1,0). Chưa chạy lại hiệu chỉnh (docs/CALIBRATION.md mục 6).
NOISE_GRID = [0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0]
