# data/sealed: số thật 2010-2019 bị niêm phong

**Chỉ `calibration/peek.py` được đọc thư mục này.** Không ai khác (người, agent, notebook, test, script vẽ hình) được mở file ở đây,
in, ghi log, vẽ hay tóm tắt bất kỳ giá trị nào của năm >= 2010. Cửa sổ 2010-2019 là phần kiểm tra mù của lần hiệu chỉnh kế tiếp.
Pipeline chỉ ghi vào đây; kiểm tra chỉ được báo số dòng, khoảng năm, tên cột, số ô rỗng, số phép kiểm đạt/không đạt và sha256.

Dựng ngày (UTC): 2026-12-07T10:24:31Z. Dựng lại: `.venv\Scripts\python -m pipeline.build` (tiếp tục được sau khi bị ngắt); dựng lại riêng phần này: thêm `--force-sealed`.

## Có gì ở đây

`truth/<biến>.parquet`: cùng lược đồ với `data/truth` (`level, unit_id, year, value, source, conf, anchor_lo, anchor_hi`), mọi dòng `anchor_lo = anchor_hi = year`
(đo trực tiếp từng năm, không nội suy), truth năm Y = trạng thái cuối năm Y, tỉnh theo ranh giới 31/12/Y. Mã sha256, số dòng, khoảng năm, số ô rỗng và số phép kiểm: `MANIFEST.json`.

| File | Số dòng | Năm | Nguồn (số dòng, năm) | sha256 (8 ký tự đầu) |
|---|---|---|---|---|
| truth/land.forest_frac.parquet | 4630 | 2010-2019 | JRC TMF AnnualChange (v1_2025) (4630, 2010-2019) | 418b0350 |
| truth/land.crop_frac.parquet | 8334 | 2010-2019 | ESA CCI land cover cropland (LCCS 10/11/12/20 = 1; 30 = 0,75; 40 = 0,25) (4630, 2010-2019); HYDE 3.2.1 cropland (3704, 2010-2017) | 2b2c5b93 |
| truth/clim.precip_anom.parquet | 4630 | 2010-2019 | CHIRPS v2 mưa năm (4630, 2010-2019) | 28a212fa |
| truth/pop.total.parquet | 8334 | 2010-2019 | HYDE 3.2.1 popc (3704, 2010-2017); WorldPop 1 km (4630, 2010-2019) | b4bacab4 |
| truth/land.coffee_ha.parquet | 10 | 2010-2019 | FAOSTAT diện tích thu hoạch cà phê xanh, cả nước (10, 2010-2019) | a2e2f0a1 |
| truth/econ.coffee_prod_t.parquet | 10 | 2010-2019 | FAOSTAT sản lượng cà phê xanh, cả nước (10, 2010-2019) | 0a00ca3e |

`.work/features/*.parquet`: đặc trưng theo ô trung gian của năm >= 2010 (TMF, CHIRPS, HYDE, WorldPop, ESA CCI). Bản nháp dựng lại được; cùng quy tắc "chỉ peek.py được đọc", không nằm trong MANIFEST.

## Không có ở đây

- Ảnh chụp @2011..@2019: không dựng, vì cần dữ liệu >= 2010. Chỉ có @2010 (dữ liệu tới 2009) ở `data/snapshots`.
- `price.coffee` 2010-2019: nằm ở `data/truth/price.coffee.parquet`, vì giá là đòn bẩy ngoại sinh do người dùng đưa vào làm đầu vào, không phải mục tiêu bị che.
- Số liệu tỉnh của cà phê (chưa có; xem docs/DATA.md "Người dùng còn phải cung cấp").

## Quy tắc niêm phong khi dựng

1. Không nội suy dòng huấn luyện tới mốc >= 2010. Dòng nào thiếu mốc thì giữ giá trị cũ hoặc ngoại suy từ mốc <= 2009 và gắn nhãn yellow/grey kèm `anchor_hi <= 2009` (lần dựng này không cần dòng nào như vậy: mọi nguồn đều có từng năm tới 2009).
2. Khí hậu nền của mưa chuẩn hóa là 1981-2005 cho mọi năm, kể cả năm niêm phong.
3. File thô `data/raw/*` của năm >= 2010 là đầu vào của pipeline, không mở ra xem.
