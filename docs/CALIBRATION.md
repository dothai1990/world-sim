# Hiệu chỉnh và backtest kiểm tra giữ lại (Tây Nguyên), bản trung thực

Mã: `calibration/` (sàng lọc `screen.py`, tìm kiếm `search.py`, khoá tham số + nhiễu + nới dải `finalize.py`, bảng huấn luyện `heldout.py`, **kiểm tra giữ lại `peek.py`**, đăng ký trước `preregister.py` + `preregister.yaml`, năm niêm phong `sealed.yaml`, test `calibration/tests`).
Trạng thái hiện tại (sau review Opus lần hai): **cửa sổ 1999–2005 đã cháy** (bị nhìn ở bản đầu và ở v2, xem mục 9) và từ nay là dữ liệu huấn luyện; cửa sổ kiểm tra giữ lại tiếp theo là **2010–2019**, chạy một lần theo đăng ký trước ở `calibration/preregister.yaml` (mục 11).
Kết quả và nhật ký: `calibration/out/`; bản cũ (đã rút lại) nằm ở `calibration/out/v1_flawed/`. Đầu vào: `inputs/backtest-1991|1993|1995|1999.yaml` (chế độ kiểm chứng, chỉ nạp giá cà phê Robusta thật).

## 1. Bản hiệu chỉnh đầu đã sai ở đâu (review Opus), đã rút lại

1. **Rò rỉ qua số nội suy.** Số thật của số dân và đất canh tác 1991–1999 là nội suy tuyến tính giữa HYDE 1990 và HYDE 2000, nên "số huấn luyện" mang giá trị 2000, nằm trong cửa sổ kiểm tra.
   `truthguard` chỉ lọc theo `year` và kiểm tra rò rỉ **sau** khi lọc (nên không bao giờ báo được). Tham số số dân bị ép vào chuỗi HYDE phẳng đó (tăng tự nhiên 0,9%/năm, nhập cư cơ sở 0,01).
2. **Năm lịch trong cơ chế** (`ctx.year − REF_YEAR` ở `pop.natural_growth`), trái SPEC D14.
3. **`pre_growth`** là một hằng số toàn cục hiệu chỉnh để cà phê khớp, không phải dữ liệu.
4. **Tham số số dân nằm ở biên khoảng** (dấu hiệu bị ép khớp số sai), nhiều tham số khác cũng sát biên.
5. **Mục tiêu và thiết kế**: hiệu chỉnh 24 tham số trên số grey; tiên nghiệm yếu (0,02); một gốc duy nhất @1991.
6. **Độ phủ 0–29%**: dải p10–p90 quá hẹp, chưa có cơ chế bất định có cấu trúc.
7. Lặt vặt: `spread_flags` mất khi chạy tiếp, chú thích lỗi thời, `land.conversion` im lặng khi rừng hết.

Bảng kết quả bản đầu (số dân 1,9%, đất canh tác 4,4%, rừng 1,4%...) vì thế **không dùng được**. Lần nhìn kiểm tra giữ lại của bản đó (dòng đầu `calibration/out/peeks.jsonl`, run `17e467adf4c9`) không tính vào bản này nhưng cùng cửa sổ 1999–2005, xem mục 9.

## 2. Đã sửa gì (theo mục review)

| Mục | Thay đổi |
|---|---|
| 1 Rò rỉ nội suy | `data/truth/*.parquet` có thêm `anchor_lo`, `anchor_hi` (đo được: cả hai = năm; HYDE 1991–1999: 1990 và 2000). `truthguard.load_truth_capped` **kiểm tra bản thô trước khi lọc** (thiếu cột anchor, anchor sai thứ tự, nội suy không nhãn grey là `TruthLeak`), rồi bỏ mọi dòng có `anchor_hi ≥ cutoff`, rồi kiểm tra lại. Test với chuỗi nội suy giả (`calibration/tests/test_no_leak.py`). `scoring` đánh dấu dòng nội suy xuyên cửa sổ trong `score.json` (`n_interpolated`, `baseline_interpolated`, `interpolated_through_window`, kèm ghi chú). **Kiểm tra ảnh chụp**: @Y chỉ dùng mốc HYDE ≤ Y−1 (ngoại suy từ 1980–1990 cho @1992…@2000, nhãn grey); không có chỗ nào nội suy tới mốc 2000; `meta.json` ghi anchor, test `anchor_hi ≤ Y−1`. Không phải sửa ảnh chụp; ghi lại ở `docs/DATA.md`. |
| 2 D14 | `Context` không còn `year`, `start_year`. `pop.natural_growth` viết lại: biến trạng thái `pop.natural_growth_rate` (cấp tỉnh; ảnh chụp cho giá trị đầu từ `data/ref/natural_increase_tay_nguyen.csv`, mốc ≤ Y−1, grey) kéo về `g_eq(thu nhập bình quân đầu người)` với tốc độ `lam`; chênh lệch Kinh/khác bằng `kinh_rel`. Test: không file nào trong `engine/mechanisms` nhắc `year`/`start_year`/`REF_YEAR`/hằng số kiểu năm (`engine/tests/test_no_calendar.py`). |
| 3 `pre_growth` | Bỏ. Ảnh chụp có `land.coffee_young_ha` (cà phê chưa cho trái) = `land.coffee_ha × (H(Y−1)/H(Y−4) − 1)` chặn [0,1], từ FAOSTAT ≤ Y−1, phân theo cà phê hiện có (ô độ thích hợp ≤ 0,2 cũng có phần). Vòng đệm 36 tháng điền theo profile mũ (đợt càng gần càng lớn, g = ln(1 + tỷ lệ)/3 năm). |
| 4 Tham số dân số | Đặt từ văn liệu/điều tra (mục 5), **không khớp HYDE**, `calibrated: false`; tìm kiếm không có chúng làm biến. `docs/research/vn-demography-tay-nguyen.md`. |
| 5 Mục tiêu/thiết kế | Chỉ huấn luyện trên số đo trực tiếp (không nội suy), green/yellow, mọi mốc < 1999: rừng (TMF, green, hằng năm) và cà phê (FAOSTAT cả nước, đo hằng năm). Số dân/đất canh tác: **không có tín hiệu huấn luyện** (chỉ mốc đo 1990). Gốc lăn @1991, @1993, @1995 chấm tới 1998. Tiên nghiệm Gauss (sd = một phần tư khoảng, `PRIOR_WEIGHT` 0,5). Sàng lọc độ nhạy (mục 4): chỉ 4 tham số tự do. |
| 6 Bất định | Nhiễu bền AR(1) (ρ = 0,7/năm, phần vùng chung 0,5) cấp tỉnh lên tăng tự nhiên, nhập cư, mở đất canh tác, trồng cà phê; số ngẫu nhiên cố định mỗi bước. `shock_sd` của hai kênh có tín hiệu chỉnh trên độ phủ huấn luyện; nới dải p10–p90 theo chân trời bằng hàm lũy thừa w(h) = a·h^b khớp trơn trên mọi phần dư của từng biến (`calibration/widening.json`, mục 6), bật mặc định ở `scoring` (báo SONG SONG với dải gốc) và dải hiện trạng (`compare.status`, chỉ biến đã có w), **tắt** ở `compare.diff` (bật bằng `--widen`). |
| 7 Lặt vặt | `spread_flags` lưu trong checkpoint và khôi phục khi chạy tiếp (test); sửa chú thích `econ_coffee_income.py` (mức sụt tính trên diện tích đang cho trái); `land.conversion` ghi ghi chú vào `summary.notes` khi rừng hết mà đất canh tác < cà phê đã trồng (test). |

## 3. Chia dữ liệu và số thật đủ tiêu chuẩn (SPEC D4)

- **Huấn luyện**: gốc lăn @1991, @1993, @1995, đều chấm tới 1998. **Kiểm tra giữ lại**: @1999, chấm 1999–2005, chỉ nhìn qua `calibration/peek.py`.
- Đầu vào của engine chỉ có giá cà phê Robusta thật làm đòn bẩy (trung bình năm đặt giữa năm, nối thẳng), như trước. Đòn bẩy khác (chính sách, hạn hán, xử lý bất ổn) ở mặc định; mưa thật không vào engine (không phải đòn bẩy).
- Số thật huấn luyện (qua `truthguard`, `measured_only`, green/yellow, mọi mốc < 1999):

| Biến | Có tín hiệu huấn luyện? | Lý do |
|---|---|---|
| Rừng (TMF) | **có**, 3 gốc x 8/6/4 năm, ô/tỉnh/vùng | green, đo hằng năm |
| Cà phê (FAOSTAT cả nước) | **có**, vùng | đo hằng năm; số vùng = cả nước x (ảnh chụp / số năm xuất phát) nên **chỉ tốc độ tăng tương đối** được chấm (giả định tỷ lệ vùng/cả nước cố định, `verify`); xếp loại grey/tham khảo |
| Số dân (HYDE) | không | 1991–1999 nội suy (anchor_hi = 2000), chỉ mốc đo 1990 |
| Đất canh tác (HYDE) | không | như trên |
| Số dân WorldPop | không | chỉ từ 2000, không có năm xuất phát |

Nói thẳng: **số dân và đất canh tác không thể hiệu chỉnh hay chấm trung thực trên dữ liệu hiện có**; mọi con số của chúng là hệ quả của tham số văn liệu.

## 4. Sàng lọc độ nhạy: tham số nào dữ liệu nhận dạng được

`python -m calibration.screen` (kết quả `calibration/out/screen.json`): đặt từng tham số ở đầu mút khoảng đầu, giữ phần còn lại, đo thay đổi của tỷ lệ sai số / giữ nguyên của rừng và cà phê (độ nhạy < 0,03 ở cả hai là không nhận dạng được).

- **Không nhận dạng được (cố định ở giá trị đầu)**: mọi tham số số dân (`base_rate`, `kappa`, `y_base`, `y_origin`, `g_cap`, `g_floor`, `y_half`, `lam`, `kinh_rel`; độ nhạy ≤ 0,01), `abandon_rate`, `f_max`, `forest_access`, `ha_per_worker`, `labour_share`, `seed_ha`, `shift_share`, `coffee_forest_share`, `loss_to_crop` (chỉ ảnh hưởng đất canh tác, không có số huấn luyện), `k_dry`, `k_wet`, `k_drought`, `suit_floor`, `tau_ref`.
- **Nhận dạng được nhưng trùng chức năng**: `cost_ha`, `y0`, `farmgate`, `roi_ref` (cùng đặt mức lợi nhuận), `ha_per_capita` và `other_forest_share` (chỉ tích của chúng đo được). Chọn một đại diện mỗi cặp (`cost_ha`; `ha_per_capita`), phần còn lại giữ giá trị đầu.
- **Tự do (4)**: `land.coffee_expansion.growth_rate`, `.cost_ha`, `.tau_expect`, `land.conversion.ha_per_capita`. Khoảng tìm = khoảng đầu (văn liệu/bản gốc), `calibration/priors_v2.json`.

## 5. Bảng tham số và nguồn

Giá trị đang dùng (`python -m calibration.make_doc_tables`, bản đầy đủ `calibration/out/doc_tables.txt`); `verify` = chưa đối chiếu nguyên văn.

**Số dân (văn liệu, không hiệu chỉnh)**

| Tham số | Giá trị (khoảng) | Nguồn |
|---|---|---|
| `g_cap` tăng tự nhiên khi chưa có thu nhập | 2,8%/năm (2,2–3,4) | ước lượng 1989 ~2,9%: CDR cả nước 1989 7,3‰ (GSO 2010 Bảng 5.2), CBR vùng giả định ~38‰; `verify` |
| `g_floor` | 1,1%/năm (0,8–1,4) | cả nước 1999 CBR 19,9‰ − CDR 5,6‰ = 1,4% (GSO 2010 Bảng 4.4/5.2) trừ chênh vùng; `verify` |
| `y_half` | 150 USD/người/năm (80–300) | số minh hoạ; với thu nhập mô phỏng 60–85 USD/người, g_eq ≈ 2,3%; không nhận dạng được |
| `lam` | 0,10/năm (0,05–0,2) | TFR Tây Nguyên 3,56 (1999) → 2,65 (2009) (GSO 2010 Bảng 4.2); `verify` |
| `kinh_rel` | 0,75 (0,6–0,9) | TFR đô thị 1,67 so nông thôn 2,57 năm 1999 (Bảng 4.1); `verify` |
| `migration.base_rate` | 0,06 (0,04–0,08) | đặt để dòng nhập cư thuần đầu mô phỏng ~2–3%/năm (mô phỏng cho 2,5%): tăng dân số vùng 1989–1999 ~5,1%/năm (bài tạp chí 2015, `verify`) trừ tăng tự nhiên ~2,5%; Hardy 2003 |
| `migration.kappa`, `y_base`, `y_origin` | 1; 120; 250 | giá trị đầu của bản gốc, số minh hoạ, không nhận dạng được |
| `shock_sd` (tăng tự nhiên, nhập cư) | 0,10; 0,30 | độ không chắc chắn của ước lượng; **không có số huấn luyện** để chỉnh |

Điều kiện tham chiếu: điều tra 1999 Tây Nguyên 4.059.928 người, 2009 5.107.437 (2,3%/năm, chủ yếu nhập cư) (GSO 2010 Bảng 3.5). Số đọc được và ước lượng suy ra: `docs/research/vn-demography-tay-nguyen.md`.

**Đã hiệu chỉnh trên gốc lăn** (khoảng = giá trị ± 1 sd tiên nghiệm)

| Tham số | Đầu | Mới | low–high | Ghi chú |
|---|---|---|---|---|
| `coffee_expansion.cost_ha` | 1400 | 1362,5 | 1212–1512 | gần giá trị đầu |
| `coffee_expansion.growth_rate` | 0,22 | 0,2294 | 0,179–0,279 | gần giá trị đầu |
| `coffee_expansion.tau_expect` | 1,0 | 0,953 | 0,578–1,328 | gần giá trị đầu |
| `conversion.ha_per_capita` | 0,02 | 0,0238 | 0,0151–0,0326 | gần giá trị đầu |
| `conversion.shock_sd`, `coffee_expansion.shock_sd` | 0,25 | 0,5 | 0–0,5 | độ rộng chỉnh theo độ phủ, chạm trần (mục 6) |

Dữ liệu chỉ đẩy tham số vài % khỏi giá trị đầu (không tham số nào chạm biên): huấn luyện rừng + cà phê hầu như không phân biệt được các giá trị trong khoảng văn liệu. Tham số khác: `doc_tables.txt` (`calibrated: false`).

## 6. Mục tiêu, nhiễu, nới dải

- Mục tiêu: J = Σ_biến max(q_rel, sàn) / persist_rel (rừng sàn 0,01; cà phê 0,05; trọng số 1) + 0,5 x mean(((x − v0) / sd0)²) trên 4 tham số tự do, vùng + tỉnh, R=8, tham số cố định. 404 thử nghiệm (LHS 150 + compass search 4 điểm). J: 0,683 (giá trị đầu) → 0,631. Rừng: sai số/giữ nguyên 0,26 → 0,19; cà phê 0,42 → 0,40.
  Chạy lại: `python -m calibration.search --lhs 150 --starts 4 --workers 8`, `python -m calibration.finalize` (tiếp tục được).
- Nhiễu: hai kênh có tín hiệu (mở đất canh tác, trồng cà phê) nhân chung hệ số c lên sd đầu (0,25), chọn c trên lưới 0–2 theo độ phủ huấn luyện (R=30, lấy mẫu tham số): độ phủ chỉ từ 0,23 (c=0) lên 0,31 (c=2). Chọn c=2 (sd 0,5 = cận trên). **Nhiễu cấu trúc không sửa được độ phủ**: lỗi huấn luyện là lệch hệ thống (nhất là cà phê, độ phủ ≤ 11%), không phải thiếu độ toả. Hai kênh dân số giữ sd đầu.
  **Lưu ý (M4): c = 2 nằm đúng đầu mút lưới**, nên chưa biết độ phủ còn tăng nữa hay không khi nhiễu lớn hơn; "c=2 tối ưu" chưa được chứng minh, chỉ là "tốt nhất trong lưới". Lưới đã được nới trong cấu hình cho LẦN HIỆU CHỈNH SAU (`calibration/config.py` `NOISE_GRID` = 0 … 2, 3, 4; `finalize.py` đọc lưới này). **Chưa chạy lại hiệu chỉnh**; số liệu ở đây vẫn là c = 2 trên lưới cũ. Nếu c = 3–4 được chọn, cần xem `multiplier()` của hai cơ chế có chặn sd lớn không.
- Nới dải (kiểu conformal, cộng thêm), thay cho phân vị 0,8 theo từng năm (bản cũ, bậc thang, ít điểm mỗi bậc): với mỗi biến, khớp trơn **w(h) = a·h^b** trên MỌI phần dư r = |số thật − p50 của thay đổi| / |p50| của biến, gộp qua chân trời. b = hệ số góc hồi quy log r theo log h (cắt vào [0, 2]); a chọn để đúng 80% phần dư nằm dưới a·h^b. Nửa độ rộng mỗi phía ≥ w(h)·|p50|; w(0) = 0 (dải ở t = 0 không nới). Chỉ nới cấp vùng và tỉnh; cấp ô không nới.
  Biến có **ít hơn 8 phần dư** thì không nới và ghi "chưa đủ số để nới dải". **Không còn mức mặc định chung**: biến không có số huấn luyện (số dân, đất canh tác) KHÔNG được nới (dải gốc của máy, thường quá hẹp); dải hiện trạng ghi cờ từng biến (`base.widened_by_var`).
  Kết quả (`python -m calibration.finalize --widening-only`, tham số engine hiện có, R=30, phần dư lưu ở `calibration/out/train_residuals.csv`): rừng a = 0,0110, b = 0,84, **n = 82** phần dư (14/14/14/14/9/9/4/4 theo năm 1…8; vùng + tỉnh cùng đường đi nên không độc lập); cà phê a = 0,177, b = 0,45, **n = 18** (3/3/3/3/2/2/1/1; chỉ cấp vùng) — đủ ngưỡng 8 nhưng rất mỏng, w của cà phê chỉ là gần đúng. Độ phủ huấn luyện gộp: 26% (thô) → 79% (nới, **trong mẫu**, chỉ để kiểm tra mã). Bản cũ: rừng w 1,2% … 5,4%, cà phê 13% … 44%, chung 2,6% … 15%.
  **Các số nới dải ở mục 8–9 (86%, 68%, 36%…) tính bằng artefact CŨ (schema 0.2, phân vị theo năm + mức chung)**; chưa tính lại bằng hàm lũy thừa (cửa sổ đã cháy, không có ý nghĩa kiểm tra nữa). Artefact hiện tại: `calibration/widening.json` (schema 0.3).
- **Hai dải trong `score.json` (B3).** Mỗi nhóm có `qscore_raw` / `coverage_raw` (dải gốc của máy; `qscore`, `coverage` giữ nguyên nghĩa này) và `qscore_widened` / `coverage_widened` (dải đã nới, `null` ở biến chưa có w và ở cấp ô). `score.md` cột "Sai số" và "Trong khoảng 80%" là dải gốc; hai cột riêng "(dải nới)" nằm bên phải. Mọi chữ "Sai số" trong tài liệu này (bảng mục 7–9) là dải gốc trừ khi ghi "nới". p50 và sai số mức không đổi theo dải.

## 7. Kết quả huấn luyện (R=30, `--no-pause`; `calibration/out/train_start*_table.md`)

Rừng (TMF, main), vùng / tỉnh, sai số thay đổi (điểm % tỷ lệ che phủ) so với giữ nguyên: @1991 0,7% / 1,0% vs 9,3% / 9,5%; @1993 0,9% / 1,6% vs 8,1% / 7,0%; @1995 1,5% / 1,8% vs 7,2% / 6,2%. Độ phủ thô vùng 88% / 50% / 0%, sau nới 100% / 100% / 75%.
Cà phê (vùng, tham khảo): 38,8% / 19,7% / 31,8% vs giữ nguyên 102% / 72% / 66%; độ phủ thô 0–33%, sau nới 50–83%.
Số dân và đất canh tác ở bảng huấn luyện chỉ để báo cáo (loại tham khảo, số thật nội suy, không dùng để hiệu chỉnh): số dân sai 12–23% so với HYDE phẳng (mô hình theo văn liệu tăng nhanh hơn HYDE nhiều).

## 8. Kết quả kiểm tra giữ lại: bắt đầu @1999, chấm 1999–2005, R=30, `--no-pause` (run `ddb1c90766bb`)

Chạy bằng `python -m calibration.peek` (một lần chạy engine; khâu lập bảng lỗi lần đầu nên lập lại bảng trên cùng thư mục bằng `--run-dir`, không chạy lại engine). Bảng đầy đủ: `calibration/out/peek_1999_held-out_1999-2005_table.md`.
"Sai số thay đổi" = qscore của thay đổi từ lúc bắt đầu / số ảnh chụp (số đếm) hoặc mức tuyệt đối (tỷ lệ 0–1: điểm %); "Sai số mức" = Σ|p50 − số thật| / Σ số thật; "Giữ nguyên" = đoán đứng yên, cùng thước đo. Độ phủ thô = dải của máy; nới = dải sau `widening.json` bản CŨ (schema 0.2; huấn luyện ≤ 1998, nên là độ phủ ngoài mẫu).
"Xuất phát nội suy" = số thật năm 1998 là nội suy mang mốc 2000 (`baseline_interpolated`).

| Biến | Nguồn | Mức | Loại | n (nội suy) | Sai số thay đổi | Sai số mức | Giữ nguyên | Độ phủ thô | Độ phủ nới | Xuất phát nội suy |
|---|---|---|---|---|---|---|---|---|---|---|
| Số dân | HYDE | vùng | tham khảo | 7 (1) | 18,6% | 25,2% | 2,7% | 0% | 0% | có |
| Số dân | HYDE | tỉnh | tham khảo | 28 (4) | 18,7% | 25,4% | 2,8% | 0% | 0% | có |
| Rừng | TMF | vùng | main | 7 (0) | 1,6% | 2,6% | 9,1% | 29% | 86% | không |
| Rừng | TMF | tỉnh | main | 28 (0) | 1,7% | 2,3% | 7,7% | 57% | 68% | không |
| Rừng | TMF | ô | main | 3199 (0) | 6,7% | 7,6% | 9,1% | 14% | 36% | không |
| Đất canh tác | HYDE | vùng | tham khảo | 7 (1) | 1,8% | 21,4% | 11,4% | 71% | 86% | có |
| Đất canh tác | HYDE | tỉnh | tham khảo | 28 (4) | 3,4% | 21,1% | 11,5% | 50% | 64% | có |
| Cà phê | FAOSTAT cả nước x tỷ lệ | vùng | tham khảo | 7 (0) | 30,9% | 16,9% | 106,5% | 0% | 86% | không |

Bảng "mốc đo đầu tiên" (so số đo với số đo: điểm xuất phát là mốc HYDE 2000 ở cả hai phía; mô hình lấy hiệu từng lần chạy): số dân vùng/tỉnh 2001–2005: 13,9% / 13,9% vs giữ nguyên 3,4%, độ phủ thô 0%; đất canh tác vùng/tỉnh: 0,8% / 0,8% vs giữ nguyên 2,1% / 1,9%, độ phủ thô 0% / 35%.

Số dòng đo được và nội suy: rừng TMF mọi dòng đo được (green). HYDE: 1999 là nội suy, 2000–2005 đo được (yellow), nhưng điểm xuất phát (1998) là nội suy nên **mọi dòng HYDE nằm ở loại tham khảo**. FAOSTAT: các năm đo được nhưng quy về vùng bằng tỷ lệ giả định (grey). `score.md` có ghi chú "số thật nội suy xuyên cửa sổ chấm".

Đọc bảng:
- **Rừng (green, đo được)**: sai số thay đổi 1,6% (vùng), 1,7% (tỉnh); sai số mức 2,6% và 2,3%; thắng giữ nguyên (9,1% / 7,7%). Đây là kết quả duy nhất đủ độ tin cậy. Mô hình mất rừng chậm hơn số thật (cuối 2005 p50 0,337 so với 0,319). Độ phủ thô 29% (vùng), 57% (tỉnh); sau nới (artefact cũ) 86% và 68%.
  **Đọc đúng con số rừng (M3).**
  - *Sai số so với mức và so với giữ nguyên.* Sai số thay đổi vùng 1,6% (điểm % tỷ lệ che phủ) so với 9,1% của "giữ nguyên" là **1,6/9,1 ≈ 18% sai số của cách không đổi** (kỹ năng ≈ 82%); đừng đọc 1,6% một mình, vì mức rừng ~0,34 nên "sai số mức 2,6%" là tương đối, còn mức thay đổi chỉ là vài điểm %.
  - *Độ phủ nới vùng 86% = 6/7 điểm lồng nhau trên MỘT đường đi* (vùng: một đơn vị, 7 năm 1999–2005 là một chuỗi tự tương quan). Cỡ mẫu hiệu dụng ≈ 1; khoảng tin cậy 90% thô của 6/7 (Clopper–Pearson) là 0,48–0,99, và còn rộng hơn khi tính tự tương quan. Độ phủ 86% **không chứng minh** dải đúng 80%; nó chỉ nói rằng dải nới không vô lý trên đường đi đó.
  - Các số tỉnh (28 điểm) và ô (3199 điểm) cùng đường đi hoặc ghép chặt theo không gian, không độc lập; nhiều điểm không làm tăng bằng chứng tương ứng.
- **Số dân**: sai. Mô hình tăng từ 3,47 triệu (ảnh chụp @1999, HYDE ngoại suy) lên 4,91 triệu năm 2005 (~5,1%/năm); HYDE 2000–2005 +1,1%/năm, WorldPop +2,3%/năm, điều tra 1999→2009 +2,3%/năm. Trong mô phỏng, nhập cư thuần đứng yên ~2,5%/năm cả giai đoạn (điều tra: ~0,5%/năm sau 1999; cơ chế nhập cư không có lực nào làm giảm dòng này, giá cà phê thấp 2000–2003 không đủ) và tăng tự nhiên chỉ giảm từ 2,9% xuống 2,6% (g_eq ≈ 2,3% nhưng `lam` = 0,10/năm kéo chậm; ảnh chụp @1999 chỉ có mốc 1989 vì mốc 1999 chưa có ở thời điểm 1999). Tham số văn liệu 1989–1999 (tổng 5,1%/năm) không áp được cho 2000–2005. **Đây là kết quả trung thực của một cấu trúc chưa đủ**, không điều chỉnh sau khi nhìn.
- **Đất canh tác**: sai số thay đổi 1,8% / 3,4% (điểm %), nhưng chuỗi số thật HYDE nội suy tới 1999 và ảnh chụp @1999 (ngoại suy 1980–1990) thấp hơn số thật ~20%; sai số mức 21% do ảnh chụp, không do tham số. Bảng mốc đo đầu tiên: 0,8% (điểm %) 2001–2005, tốt hơn giữ nguyên (2,1%), nhưng mô hình chỉ tăng ~0,017 trong khi HYDE tăng ~0,030.
- **Cà phê**: 30,9% thay đổi so với 106,5% giữ nguyên, sai số mức 16,9%. Số thật nhảy từ 202 nghìn ha (1999) lên 358 nghìn (2000) trong một năm (gián đoạn chuỗi FAOSTAT hoặc đổi định nghĩa, `verify`); mô hình tăng tới 311 nghìn (2002) rồi giảm (giá thấp), thấp hơn số thật mọi năm sau 1999. Chỉ có số cả nước, chưa có số tỉnh.
- Ghi chú về nguồn tham số: dòng `source` của `y_half` trong `pop_natural_growth.py` nói "chọn để g_eq ~2,2%"; kiểm tra sau khi nhìn cho g_eq ≈ 2,3% ở thu nhập mô phỏng. Không sửa chữ đó để giữ nguyên dấu vân tay mô hình đã nhìn.

## 9. Đã đạt ≤ 5% chưa? Trung thực theo từng biến

Tiêu chí của người dùng: sai số tương đối ≤ 5% ở vùng và tỉnh trên các năm giữ lại. Chỉ gọi là "đạt" khi số thật đo được và điểm xuất phát đo được.

| Biến | Thay đổi vùng / tỉnh | Mức vùng / tỉnh | Kết luận |
|---|---|---|---|
| Rừng (TMF) | 1,6% / 1,7% | 2,6% / 2,3% | **Đạt, trung thực** (green, đo được, chấm ngoài mẫu) |
| Đất canh tác (HYDE) | 1,8% / 3,4% | 21% / 21% | **Không chấm trung thực được**: số thật nội suy tới 1999, xuất phát nội suy. Mốc đo đầu tiên (HYDE 2000): thay đổi 0,8% (đạt số học) nhưng mô hình chỉ tăng ~0,017 so với ~0,030 của HYDE; mức lệch 21% do ảnh chụp @1999 |
| Số dân (HYDE) | 18,6% / 18,7% | 25% / 25% | **Không đạt** (mốc đo đầu tiên: 13,9%): mô hình tăng gấp đôi tốc độ điều tra; HYDE phẳng sai nhiều so với điều tra nên so với HYDE cũng không đáng tin |
| Cà phê (FAOSTAT) | 30,9% (vùng) | 16,9% | **Không đạt**: bước nhảy chuỗi FAOSTAT 2000, chưa có số tỉnh, tỷ lệ vùng/cả nước chưa kiểm chứng |

Độ phủ p10–p90 mục tiêu ~80%: rừng thô 29% / 57%, nới 86% / 68% (vùng/tỉnh); số dân 0% (thô và nới bằng mức chung cũ; nay số dân không được nới, xem mục 6); đất canh tác thô 71% / 50%; cà phê thô 0%, nới 86% (7 điểm vùng). **Chưa đạt ở số dân; rừng và cà phê chỉ đạt nhờ nới dải sau, không nhờ nhiễu cấu trúc.**

Số lần nhìn kiểm tra giữ lại với hiệu chỉnh này (v2) trước review lần hai: **1** (run `ddb1c90766bb`, `calibration/out/peeks.jsonl`, `"calib": "v2"`). Khâu lập bảng lỗi một lần ngay sau khi engine chạy xong; sửa lỗi mã chấm (không đụng mô hình/tham số) và lập bảng lại trên cùng thư mục bằng `peek.py --run-dir`, không chạy lại engine. `peek.py` từ chối lần nhìn thứ hai nếu không có `--i-know` (có test).
Ghi trung thực (cập nhật sau review lần hai): cửa sổ 1999–2005 đã bị nhìn ở bản đầu (1 lần, dòng đầu `peeks.jsonl`, không có khoá `calib`), ở v2 (1 lần), và lúc khám phá dữ liệu các bảng 1999–2005 đã hiện ra. **Cửa sổ 1999–2005 đã cháy cho số dân và cà phê** (và cả rừng, đất canh tác): nó từ nay là **dữ liệu huấn luyện**, không phải kiểm tra; mọi kết quả ở mục 8 là kết quả của lần nhìn đã xong, không phải bằng chứng ngoài mẫu cho bất kỳ hiệu chỉnh nào sau này. Cách `peek.py` cũ có thể bị qua mặt (khoá `calib`, dòng v1 không có `start`, cờ `--i-know`, `heldout --which test --run-dir`, bảng huấn luyện đọc số không chặn anchor) đã được đóng: xem mục 11.

**Tham số và dữ liệu bị nhiễm (đã biết).** Các giá trị sau được đặt từ văn liệu/điều tra có chứa thông tin của khoảng 1999–2009, nên cửa sổ 1999–2005 không còn là kiểm tra độc lập cho số dân:
- `lam` (từ TFR Tây Nguyên 1999–2009, GSO 2010 Bảng 4.2);
- `g_floor` (từ CBR/CDR cả nước năm 1999);
- `kinh_rel` (từ TFR 1999 đô thị/nông thôn);
- `y_half` (đặt để g_eq khớp mốc 1999; kiểm tra sau khi nhìn cho 2,3%);
- mục tiêu nhập cư thuần 1999–2009 trong `docs/research/vn-demography-tay-nguyen.md` (dùng để đặt `migration.base_rate`);
- dòng tăng tự nhiên 1989 trong `data/ref/natural_increase_tay_nguyen.csv` mượn tỷ lệ của năm 1999.
Rừng và cà phê có hiệu chỉnh trên số < 1999 (qua `truthguard`) và không dùng số 1999–2005; riêng cà phê FAOSTAT cả nước có bước nhảy 2000 mà người phát triển đã thấy khi khám phá.

## 10. Hạn chế còn lại và dữ liệu cần lấy

- **Số dân**: HYDE không dùng được làm số thật 1990s (1990: 3,3 triệu cao hơn điều tra suy ra ~2,5 triệu; 2000: 3,33 triệu thấp hơn điều tra 4,06 triệu). Cần **tổng điều tra 1989, 1999, 2009 theo tỉnh** (số dân, di cư 5 năm, sinh/chết 12 tháng) để có mốc đo được thay HYDE và đặt tăng tự nhiên, nhập cư từng tỉnh. Cơ chế nhập cư cần thêm lực làm giảm dòng khi cơ hội đất cạn (chưa có).
- **Đất canh tác**: cần số đất nông nghiệp/cây lâu năm theo tỉnh (Niên giám, điều tra nông nghiệp) hoặc ESA CCI 1992+ để có mốc đo; HYDE chỉ có mốc 1990 và 2000.
- **Cà phê**: cần **diện tích cà phê theo tỉnh 1990–2005** (Niên giám thống kê tỉnh, Tổng cục Thống kê) thay phân bổ grey, và xác minh tỷ lệ Tây Nguyên (0,75, giả định) và bước nhảy FAOSTAT 2000.
- Tăng tự nhiên hiện là ước lượng grey (±0,4 điểm); cần bảng tăng tự nhiên theo địa phương của Niên giám.
- Nhiễu cấu trúc không sửa được độ phủ ở rừng/cà phê (lệch hệ thống); độ phủ ngoài mẫu nhờ nới dải (w_h ước lượng trên 3 gốc, ít dữ liệu).
- Mưa thật không vào engine; căng thẳng và bất ổn chưa hiệu chỉnh (chưa có `events.csv`).
- Chưa kiểm tra độ nhạy theo hạt giống của kết quả huấn luyện (R=8, một bộ số ngẫu nhiên chung).

## 11. Kiểm tra giữ lại tiếp theo: niêm phong và đăng ký trước (sau review Opus lần hai)

Lỗ hổng cũ (L4): guard của `peek.py` chỉ đếm dòng nhật ký có `"calib": "v2"` cùng `start`, nên dòng v1 (không có `calib`, không có `start`) không tính, `--i-know` bỏ qua hoàn toàn, `heldout --which test --run-dir` chấm thẳng cửa sổ kiểm tra, và bảng huấn luyện (`heldout.table`) đọc số thật với `cutoff=None`.

Đã làm:
- **Chặn theo các năm chấm.** `peek.py` từ chối nếu các năm chấm giao với các năm chấm của BẤT KỲ dòng nhật ký nào trước đó, mọi phiên bản hiệu chỉnh; dòng không ghi năm (v1) coi là 1999–2005. Không còn cờ bỏ qua. Mỗi lần nhìn ghi **dòng intent TRƯỚC khi chạy engine** (dấu vân tay mô hình, mã băm tham số khai báo, mã băm nới dải, mã băm và nội dung ngưỡng), rồi dòng result; lần dở dang (có intent, chưa có result) vẫn tính là đã nhìn và chỉ hoàn tất được bằng `--run-dir`.
- **Đăng ký trước** `calibration/preregister.yaml`: cửa sổ 2010–2019 và ngưỡng: sai số mức ≤ 5%; kỹ năng so với giữ nguyên và so với xu hướng > 0 (mọi dòng vùng/tỉnh, loại `main`); độ phủ gộp trong [0,70; 0,90] (dải nới), báo kèm khoảng Wilson 95% (theo mọi điểm và theo riêng điểm cấp vùng). `python -m calibration.preregister` ghi dấu vân tay mô hình, mã băm tham số, mã băm nới dải và mã băm ngưỡng; `peek` từ chối nếu chưa đăng ký hoặc khác phần đã đăng ký. **Hiện chưa đăng ký** (`registered: null`): phải chạy lệnh này sau khi chốt thay đổi cấu trúc mô hình và hiệu chỉnh lại, trước khi nhìn. Không đăng ký lại được sau khi đã có lần nhìn trong cửa sổ.
- **Niêm phong.** Số thật 2010–2019 nằm ở `data/sealed/truth/` (do pipeline ghi); `calibration/sealed.yaml` (`sealed_from: 2010`). Chỉ `peek.py` đọc kho này (test grep toàn bộ engine, scoring, compare, ui, input-compiler và phần còn lại của calibration; chỉ cho phép `sealed_from`/`sealed_to`/`sealed.yaml` ở nơi cần biết năm khoá). `scoring.score` từ chối chấm lần chạy có năm ≥ `sealed_from`. `heldout --which test` bị từ chối.
- **Bảng huấn luyện qua `truthguard`** (cutoff = `TEST_START`, bỏ cả dòng nội suy có `anchor_hi` ≥ 1999): người phát triển không còn thấy số HYDE 1991–1998 nội suy mang mốc 2000. Hệ quả: số dân và đất canh tác không còn dòng nào trong bảng huấn luyện (trước đây chỉ để báo cáo).
- Chưa làm: thay đổi cấu trúc mô hình (nhập cư cần lực làm giảm dòng, số dân), hiệu chỉnh lại với dữ liệu 1999–2005 làm huấn luyện, lưới nhiễu mới, đăng ký trước. Thứ tự: sửa cấu trúc → hiệu chỉnh lại (lưới `NOISE_GRID` mới) → `finalize` → `python -m calibration.preregister` → `python -m calibration.peek --start 2010 --end 2019` (một lần).

## 11a. File pass `calibration/pass/<pack>/<region>.json` (SPEC D18b, D18c; đặc tả, chưa có bản ghi nào)

**Chỉ `calibration/peek.py` được ghi file này** (ngay sau khi chấm phần kiểm tra giữ lại và ghi dòng `result` vào nhật ký `peeks.jsonl`, theo cùng cách ghi nguyên tử). Phần giao diện chỉ đọc (`ui/realdata.py`). Đây là bản đặc tả; chưa chạy `peek` nên chưa có file nào và mọi mô hình đang ở trạng thái chờ.

```
{"pack": "tay-nguyen-ca-phe", "region": "REG.TAY_NGUYEN", "model_fingerprint": "<dấu vân tay mô hình lúc chấm>",
 "targets": {"<mã biến>": {"train": "pass|fail|null", "joint": "pass|fail|null", "holdout": "pass|fail|null",
                           "threshold": 0.05, "metric": "<tên số đo>", "baselines_beaten": true, "attempts": 1, "ts": <thời điểm>}},
 "overall": "pass|fail|pending"}
```
- `train`: mục tiêu (một mô hình train riêng, các mục tiêu khác lấy số thật làm đầu vào) đã đạt ngưỡng ở mọi năm trước phần niêm phong, chạy liền một mạch từ năm bắt đầu. `joint`: đạt khi chạy chung mọi mục tiêu. `holdout`: kết quả chấm phần niêm phong (đúng một lần theo D21: 5 năm mới nhất có số liệu); đây là khoá dữ liệu của file, không phải tên kho. Ba giai đoạn theo thứ tự `train`, `joint`, `holdout` (`realdata.STAGES`). Ghi `null` nếu chưa tới giai đoạn.
- `threshold` = max(5%, độ lệch giữa các nguồn số liệu của mục tiêu), đã đăng ký trước (`preregister.yaml`); `metric` mô tả số đo (ví dụ "sai số mức"); `baselines_beaten` = tốt hơn rõ rệt cả hai cách đoán ngây thơ (giữ nguyên, kéo theo xu hướng cũ); `attempts` = số lần chấm đã ghi cho mục tiêu này (kể cả trượt); `ts` = thời điểm lần chấm gần nhất.
- **File phải liệt kê đủ mọi mục tiêu của Bài** (`bai.json.targets`; mặc định là danh sách chỉ số trong `compare/indicators.yaml`). Mục tiêu nào không có trong file coi như chưa chấm: Bài đó ở trạng thái `pending`, dù các mục tiêu còn lại đã pass.
- `overall`: `pass` khi MỌI mục tiêu có `train`, `joint`, `holdout` đều `pass` và `baselines_beaten`; `fail` khi có mục tiêu `holdout = fail` (phần niêm phong đó coi như đã dùng, chờ cửa sổ mới, D21); còn lại `pending`. `peek` phải ghi `overall` đúng như công thức này, tính trên các mục tiêu có trong file; người đọc (`ui/realdata.py::read_pass`) không tin `overall` của file mà tính lại trên các mục tiêu của Bài (`compute_overall(targets, target_ids)`), và coi file có `overall` lệch với chính các mục tiêu của nó là hỏng (chờ).
- `holdout = pass` chỉ hợp lệ khi `train` và `joint` đã `pass` và `baselines_beaten: true`.
- **Hiệu lực theo dấu vân tay.** Pass chỉ có hiệu lực khi `model_fingerprint` của file và dấu vân tay mô hình hiện tại (`H.fingerprint()`) đều có (không `null`, không rỗng) và bằng nhau. Không thì `overall` thành `pending`, `stale: true` và `reason` = "Mô hình đã đổi, cần chấm lại." (kết quả `GET /api/pass`).
- Mỗi mục tiêu trong kết quả `GET /api/pass` mang thêm `label` (tên chỉ số) và `mark` ("đạt" | "trượt" | "chưa"; "đạt" khi qua cả ba giai đoạn và thắng hai cách đoán ngây thơ, "trượt" khi `holdout = fail`); màn Nhánh hiện chúng ở thẻ của nhánh Tái hiện (SPEC D18c).
- Cửa sổ chấm và quy trình: §11; ngưỡng đăng ký trước: `calibration/preregister.yaml`. Hệ quả giao diện: chỉ khi `overall = pass` mới rẽ nhánh phản thực tế từ "Tái hiện" (docs/BAI.md §8).
