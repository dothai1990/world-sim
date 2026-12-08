# Nhân khẩu Tây Nguyên 1989–2009: số dùng làm tham số dân số

Ngày tra cứu: 2026-12-07. Quy ước: số **chưa đối chiếu với nguyên văn tổng điều tra** gắn `verify`. Mục đích: đặt tham số dân số của engine
(`pop.natural_growth`, `pop.migration`) từ số điều tra/văn liệu, **không** khớp vào HYDE (xem `docs/CALIBRATION.md`).

## 1. Số đã đọc trực tiếp

Nguồn A = GSO/Ban chỉ đạo Tổng điều tra, "The 2009 Vietnam Population and Housing Census: Major Findings" (Hà Nội, 6/2010), bản PDF đã tải:
https://unstats.un.org/unsd/demographic/sources/census/wphc/Viet%20Nam/Vietnam-Findings.pdf (đọc bảng bằng pdftotext).

| Số | Giá trị | Chỗ trong nguồn A |
|---|---|---|
| Dân số Tây Nguyên 1999 (điều tra 1/4/1999) | 4.059.928 | Bảng 3.5 |
| Dân số Tây Nguyên 2009 | 5.107.437 | Bảng 3.5 |
| Tăng dân số bình quân 1999–2009, Tây Nguyên | 2,3%/năm; văn bản gán chủ yếu cho nhập cư | Bảng 3.5 và đoạn văn quanh nó |
| TFR cả nước 1998–99 | 2,33 | Bảng 4.1 |
| TFR Tây Nguyên 1998–99 (2000, 2001, 2002, 2003, 2004, 2005) | 3,56 (3,15, 3,06, 3,06, 3,07, 2,82, 2,77) | Bảng 4.2 (bản PDF có vài hàng bị lệch/lặp; `verify` các năm sau 1999) |
| CBR cả nước 1999 | 19,9 trên 1000 | Bảng 4.4 |
| CDR cả nước 1989, 1999, 2009 | 7,3; 5,6; 6,8 trên 1000 | Bảng 5.2 |
| Tỷ lệ thiếu sót điều tra 1999 Tây Nguyên | trùng 1,5%, sót 2,0% | trang 18 |

Nguồn B = UNFPA, "Internal migration in Viet Nam: the current situation" (bản PDF đã tải):
https://vietnam.unfpa.org/sites/default/files/pub-pdf/Internal%20Migration_Current%20situation_e_0.pdf
- Giai đoạn 1994–1999 có ~4,5 triệu người đổi nơi ở; "luồng di cư lớn tới vùng công nghiệp phía Bắc và Đông Nam Bộ và tới các vùng nông nghiệp ở Tây Nguyên"; Tây Nguyên là điểm đến chính của di cư có chính phủ hỗ trợ. Bản đồ tỷ suất di cư thuần giữa các tỉnh (đơn vị trên 1000) chỉ là hình, không đọc được số.

Nguồn C = UNFPA Việt Nam: TFR cả nước giảm từ 3,80 (1989) xuống 2,09 (2019): https://vietnam.unfpa.org/en/node/55288 (qua trang tìm kiếm; `verify` nguyên văn).

## 2. Số đọc gián tiếp (`verify`)

- Tăng dân số bình quân Tây Nguyên **1979–1989 = 5,2%/năm, 1989–1999 = 5,1%/năm, 1999–2009 = 2,3%/năm** (chủ yếu tăng cơ học): trích từ một bài tạp chí 2015
  (https://a.vjst.vn/Images/Tapchi/2015/8A/so8A-2015-33.pdf, đọc qua tóm tắt tìm kiếm, `verify` bản gốc). Suy ra dân số 1989 cỡ 2,5 triệu (4,06/1,051^10), không phải 3,3 triệu như HYDE 1990.
- HRW 2002 (https://www.hrw.org/reports/2002/vietnam/viet0402-06.htm): tỷ lệ người Kinh ở vùng tăng từ ~5% (1940) lên ~66% (1989)? Bản tóm tắt tìm kiếm nói "5% đến 66%"; dùng như bối cảnh, `verify`.

## 3. Ước lượng suy ra (không phải số đo) → `data/ref/natural_increase_tay_nguyen.csv`

Không tìm được tỷ suất sinh/chết thô hay tăng tự nhiên **riêng Tây Nguyên** cho 1989 và 1999 trên nguồn mở truy cập được (cần Niên giám thống kê 2000 hoặc báo cáo "Mức sinh và mức chết ở Việt Nam" của GSO/UNFPA). Ước lượng:

| Mốc | CBR | CDR | Tăng tự nhiên | Cách suy |
|---|---|---|---|---|
| 1989 | ~44‰ (cũ ~38‰, đã thay: xem 3b) | ~7,3‰ | ~3,67%/năm (cũ 2,9%) | Số Tổng điều tra 1989: TFR vùng 5,97, GFR vùng 179,1 (xem mục 3b); không còn dùng tỷ lệ 1999 |
| 1999 | ~28‰ | ~6‰ | ~2,2%/năm | CBR cả nước 19,9‰ x (TFR 3,56/2,33 giảm nhẹ vì cấu trúc tuổi) ≈ 28‰; CDR vùng ≈ cả nước 5,6–6‰ |

Độ bất định ±0,4 điểm % mỗi mốc. Dùng làm **giá trị ban đầu** của `pop.natural_growth_rate` (nhãn grey) và làm điểm tâm khoảng tham số `g_cap`, `g_floor`.

### 3b. Sửa dòng 1989 (2026-12-07): bỏ giả định "tỷ lệ TFR vùng/cả nước ≈ 1,5 như 1999"

Dòng 1989 cũ mượn tỷ lệ TFR vùng/cả nước của 1999, tức dùng thông tin 1999 cho ảnh chụp @1990–@1999 (rò rỉ). Tìm được số của **chính Tổng điều tra 1989** (mẫu 3%) theo vùng,
đăng trong ấn phẩm GSO/UNFPA về Điều tra dân số và nhà ở giữa kỳ 2014:
"Mức sinh ở Việt Nam: những khác biệt, xu hướng và yếu tố tác động" (Hà Nội, 2016), https://www.nso.gov.vn/wp-content/uploads/2019/03/Tieng-Viet_Muc-Sinh-O-Viet-Nam-GD-1989-2014.compressed.pdf
(PDF đã tải và đọc bằng pdftotext; chữ tiếng Việt bị lỗi mã hóa nhưng chữ số đọc được, hàng bảng bị lệch nhãn nên xác định hàng bằng đối chiếu với số nêu trong văn bản).

| Số | Giá trị | Chỗ trong nguồn |
|---|---|---|
| TFR Tây Nguyên, Tổng điều tra 1989 | **5,97** (văn bản: "gần 6 con"; 1999: 3,78; 2009: 2,65; 2014: 2,30) | Bảng P.1 (phụ lục), đoạn 2.2.2 |
| TFR cả nước 1989 | 3,80 (Kinh 3,60) | Bảng P.1, đoạn 2.2.1 |
| Tỷ suất sinh chung (GFR) Tây Nguyên 1989 | **179,1** trên 1000 phụ nữ 15–49 | Bảng 1 (hàng thứ tư của khối "Vùng") |
| GFR cả nước 1989 | 121,8 | Bảng 1 |
| CDR cả nước 1989 | 7,3 trên 1000 | GSO, 2009 Census Major Findings Bảng 5.2 (đã ghi ở mục 1) |

Suy ra (vẫn là **ước lượng**, grey, `verify`):
- CBR cả nước 1989 ≈ GFR 121,8‰ × tỷ trọng phụ nữ 15–49 trong dân số (≈ 0,25, `verify`) ≈ 30‰.
- CBR Tây Nguyên 1989 ≈ 30‰ × 179,1/121,8 ≈ **44‰** (giả định tỷ trọng phụ nữ 15–49 như cả nước; dân số vùng trẻ hơn nên có thể hơi cao).
- CDR Tây Nguyên 1989: chưa có số riêng; dùng số cả nước **7,3‰** (năm 2009 CDR vùng 6,1‰ thấp hơn cả nước 6,8‰ nên có thể hơi thấp hơn).
- Tăng tự nhiên 1989 ≈ (44 − 7,3)/1000 = **3,67%/năm** (cũ: 2,9%). Độ bất định ±0,5 điểm %.

Kiểm chéo: TFR 5,97 gấp 1,57 lần cả nước; GFR gấp 1,47 lần: cùng cỡ. Dòng 1999 (2,2%) vẫn dùng TFR 3,56 từ Major Findings; bảng P.1 ghi 3,78 cho 1999 (phương pháp khác): `verify`, chưa đổi vì không phải việc đang sửa.
Số GSO/UNFPA này là số của cuộc điều tra 1989 (kỳ tham chiếu 1989) nhưng ấn phẩm in 2016: nếu cần chặt hơn, tải Niên giám thống kê 1990/1991 (số in thời 1989-1990) thay thế. Nếu hết cách, phương án dự phòng là số cả nước 1989 (CBR ~30‰, CDR 7,3‰ → ~2,3%/năm) nhãn grey `verify`.

Nguồn đã thử mà không có số vùng 1989: UNFPA 2008 (chỉ 2006–2008), PRB scorecard, Vietnam DHS 1988 (không thấy bảng vùng qua tìm kiếm), 2009 Census Fertility and Mortality monograph (https://vietnam.un.org/en/download/814/4126: có TFR vùng 2009 nhưng không có vùng 1989).

## 4. Di cư thuần suy ra

Tăng dân số 1989–1999 5,1%/năm − tăng tự nhiên 1989–1999 (trung bình ~2,55%) ≈ **2,5%/năm nhập cư thuần đầu thập niên 1990**;
1999–2009: 2,3% − tăng tự nhiên (~1,9% trung bình, TFR 3,56 → 2,65) ≈ **0,4–0,6%/năm**. Hai số này là mục tiêu "hợp lý" của dòng nhập cư mô hình ở đầu mỗi giai đoạn (không dùng để khớp), `verify` bằng bảng di cư 1999 của GSO.

## 5. Cái nên tìm tiếp

1. Tổng điều tra 1989 và 1999 theo tỉnh (dân số, dân tộc, sinh/chết 12 tháng trước điều tra): thay HYDE làm mốc dân số và cho ra tăng tự nhiên từng tỉnh.
2. Niên giám thống kê 1990–2005, bảng "tỷ suất sinh thô / tỷ lệ tăng tự nhiên theo địa phương".
3. Bảng di cư giữa các tỉnh 1999 (di cư 5 năm 1994–1999) để đặt thẳng tỷ suất nhập cư thuần từng tỉnh.
