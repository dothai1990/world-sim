# World-Sim

**Mô phỏng nhân quả có xác suất, dùng để học**: chọn một vùng và một năm trong lịch sử, đổi một vài điều kiện (giá cà phê thế giới, chính sách đất đai, mức tự do đi lại…), rồi xem thế giới có thể đã diễn biến khác đi thế nào.

Mỗi thử nghiệm là một **Bài**, quản lý nhánh giống một repo Git:
- `main` là dòng lịch sử thật.
- Mỗi lần đổi điều kiện là một nhánh rẽ.
- Nhánh rẽ được so với nhánh mô phỏng lịch sử bằng cùng chuỗi số ngẫu nhiên.

![Quả địa cầu](docs/images/globe_whole.png)

## Ý tưởng chính

- **Không có kịch bản dựng sẵn.**
  - Người dùng tự nhập các thao tác trên biến số: biến nào, ở đâu, đổi bao nhiêu, từ tháng nào.
  - Engine tự tính hậu quả: dân số, di cư, đất rừng, cây trồng, thu nhập, rủi ro bất ổn…
- **Kết quả là phân phối, không phải một con số.**
  - Mỗi nhánh chạy nhiều lần.
  - Kết quả là khoảng 10–90% kèm số lần chạy cùng chiều, ví dụ "cùng chiều 27/30".
- **Mô hình phải tái hiện được lịch sử trước rồi mới được dùng để rẽ nhánh.**
  - Nhánh mô phỏng lịch sử phải chạy liền một mạch và ra gần với số thật: sai số ≤ 5% và tốt hơn các cách đoán ngây thơ.
  - Sau đó phải đạt trên một khoảng năm **niêm phong**, chỉ được chấm một lần.
- **Mọi con số đều có nhãn tin cậy:** đo được, gián tiếp, suy luận.

## Giao diện

**Bản đồ thế giới.**
- Quả địa cầu 3D, kéo để xoay, cuộn để zoom. Có thể trải ra thành bản đồ phẳng.
- Trỏ chuột ra tên tỉnh/bang, tên nước, dân tộc.
- Tô màu được theo dân số, đất canh tác, lượng mưa (HYDE, CHIRPS, GREG, Natural Earth).

| Vùng đang mô phỏng, tô theo dân tộc | Chuyển quả cầu sang bản đồ phẳng |
|---|---|
| ![Tây Nguyên](docs/images/globe_layer_pop.png) | ![Bản đồ phẳng](docs/images/globe_flat_mid.png) |

**Nhánh.**
- Dòng thời gian nằm ngang, các nhánh toả ra từ tháng nhập tác động.
- Trỏ chuột vào một nhánh để xem số liệu của đúng tháng đó so với gốc.
- Bấm Phát để xem các nhánh mọc dần qua từng năm.

![Dòng thời gian nhánh](docs/images/timeline_many.png)

![Thẻ theo tháng](docs/images/timeline_linecard.png)

**Nhập.**
- Thêm thao tác theo thời điểm, biến, nơi chịu tác động và cách đổi.
- Nút "Theo lịch sử" tự điền các tham số đã có số thật.

![Nhập](docs/images/form_history.png)

**Kết quả.**
- Thẻ tác động cho từng chỉ số, biểu đồ theo thời gian, bản đồ phần chênh, chuỗi lan truyền, kết quả theo dân tộc.
- Phần "So với thực tế" chấm nhánh mô phỏng lịch sử so với số thật.

| Tác động | So với thực tế |
|---|---|
| ![Kết quả](docs/images/results_top.png) | ![Chấm điểm](docs/images/score.png) |

## Tình trạng hiện tại (12/2026)

| Phần | Tình trạng |
|---|---|
| Vùng chạy được | Tây Nguyên (Việt Nam), 1990–2005, bước tháng, ô lưới chi tiết |
| Dữ liệu toàn cầu để xem | Ranh giới, dân tộc, dân số, đất canh tác, mưa, tới 2009 |
| Kiểm chứng | Độ che phủ rừng khớp tốt. Dân số còn lệch khoảng 16–19% vì cơ chế nhập cư chưa đúng, đang sửa. Chưa mục tiêu nào **pass** trên khoảng niêm phong 2010–2019 |
| Sắp làm | Tách bốn lớp (core, bản đồ, nghiệp vụ, gói mô hình); tỉnh lân cận và đường nối giữa các vùng; tab làm việc với Agent để dựng gói mô hình mới và nạp dữ liệu |

## Chạy thử

Yêu cầu Python 3.10, numpy, pandas, pyarrow, PyYAML.

```
python ui/server.py --port 8766
```

Mở http://127.0.0.1:8766. Máy chủ chỉ nghe trên máy mình.

Phần dựng dữ liệu cần thêm môi trường riêng (`.venv`) và tải khoảng 6–7 GB dữ liệu mở. Xem `docs/DATA.md` và `data/raw/SOURCES.md`.

## Tài liệu

| File | Nội dung |
|---|---|
| `docs/SPEC.md` | Mọi quyết định thiết kế đã chốt (D1–D21) |
| `docs/ENGINE-CONTRACT.md` | Hợp đồng giữa dữ liệu và engine |
| `docs/DATA.md`, `data/raw/SOURCES.md` | Nguồn dữ liệu, giấy phép, sha256, quy tắc niêm phong |
| `docs/SCORING.md`, `docs/CALIBRATION.md` | Chấm điểm, hiệu chỉnh |
| `docs/COMPARE.md` | So nhánh |
| `docs/BAI.md` | Bài và nhánh theo Git |
| `docs/GLOBE*.md`, `docs/TIMELINE-UI.md`, `docs/HISTORY-INPUTS.md` | Giao diện |

Tài liệu viết theo nguyên tắc **dựng lại được**: một người (hoặc agent) chỉ đọc tài liệu là dựng lại được gần như y hệt.

## Nguồn dữ liệu chính

HYDE 3.2.1, WorldPop, JRC TMF, ESA CCI Land Cover, CHIRPS v2, FAOSTAT, World Bank Pink Sheet, GREG, Natural Earth, GADM. Giấy phép từng nguồn ghi trong `data/raw/SOURCES.md`.
