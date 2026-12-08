# Chấm điểm backtest (`scoring/`)

So kết quả ensemble của engine với số liệu thật (`data/truth/`). Gói `scoring/` tách khỏi engine: engine không nhập nó và không đọc `data/truth/` (có test kiểm tra).

## Chạy

```
python -m scoring.score runs/<mã> [--truth data/truth] [--snapshots data/snapshots]
```

Ghi `runs/<mã>/score.md` (cho người đọc) và `runs/<mã>/score.json` (đầy đủ số, có mã biến), rồi in bảng ngắn. Ghi nguyên tử, chạy lại ra đúng file cũ.
Lần chạy cũ không có `intervened_vars` trong `summary.json` thì thêm `--input inputs/<x>.compiled.json`.
Kiểm tra: `python -m pytest scoring`.

## Chấm cái gì

Chỉ phần nội sinh (SPEC D2). Không chấm, và ghi lý do trong kết quả: đòn bẩy và biến cố định; biến mà đầu vào của lần chạy đã tác động tới;
biến có `exogenous: true` (nhiễu thời tiết); biến ẩn; biến chưa có số thật; biến chưa có số ở ảnh chụp bắt đầu; nguồn số thật không có giá trị năm trước khi bắt đầu.

- **Năm chấm**: số thật năm Y là trạng thái 31/12/Y, đúng bằng bước (Y − năm bắt đầu + 1) × 12 của engine. Chấm các năm Y ≥ năm bắt đầu mà bước đó nằm trong phần đã chạy; không chấm chính ảnh chụp bắt đầu. "Năm thứ k" là k = Y − năm bắt đầu + 1.
- **Chấm mức thay đổi, không chấm mức nền.** Mỗi nguồn số thật có mặt bằng riêng (HYDE thấp hơn WorldPop khoảng 20%) và ảnh chụp bắt đầu không nhất thiết trùng với nó. Vì vậy với từng (biến, nguồn):
  - Máy: thay đổi = giá trị mô hình − giá trị ảnh chụp bắt đầu (cả p10, p50, p90).
  - Số thật: thay đổi = số năm Y − số thật năm (bắt đầu − 1) **của cùng nguồn**. Nguồn không có số năm đó thì bỏ, ghi "Nguồn này không có số năm trước khi bắt đầu".
  - "Giữ nguyên" dự báo thay đổi bằng 0. "Xu hướng" là đường thẳng khớp trên các năm trước năm bắt đầu của cùng nguồn.
  - Cộng thêm một mức nền cố định vào cả nguồn số thật thì điểm không đổi (có test). Độ lệch mức nền `|số thật năm bắt đầu − 1 − ảnh chụp|` ghi trong `score.json` (`level_gap`) và nhắc ở "Lưu ý" khi vượt 5% (số đếm) hoặc 0,02 (tỷ lệ).
- **Cấp**: cả vùng, tỉnh, ô lưới. Số thật cấp tỉnh được dựng lại từ số thật cấp ô theo ranh giới của ảnh chụp bắt đầu (cộng với số dân và diện tích cà phê, trung bình theo diện tích ô với tỷ lệ), vì tỉnh tách sau năm bắt đầu thì engine vẫn chạy theo tỉnh cũ. Cấp ô được gộp bằng trung bình, không liệt kê từng ô. Nguồn chỉ có số cấp tỉnh thì chấm ở cấp tỉnh.
- **Số thật có hai nguồn** (vd số dân: HYDE và WorldPop) được chấm riêng, mỗi nguồn một dòng.
- **Số thật chỉ có cấp cả nước** (diện tích cà phê): quy về vùng theo tỷ lệ vùng/cả nước của ảnh chụp ở năm ngay trước năm bắt đầu (giả định tỷ lệ không đổi), chấm ở cấp vùng và xếp vào phần tham khảo.
- Không chấm lần chạy trên ảnh chụp giả lập (`data/snapshots_synth`): số thật không so được với điểm xuất phát giả.

## Số thật nội suy và nới dải

- Số thật có cột `anchor_lo`, `anchor_hi` (năm các mốc đo được mà giá trị dựa vào; file cũ không có cột thì coi là đo trực tiếp). Dòng có `anchor_lo < anchor_hi` và `anchor_hi` > (năm bắt đầu − 1) là **nội suy xuyên cửa sổ chấm**: `score.json` ghi `n_interpolated`, `baseline_interpolated` (điểm xuất phát năm bắt đầu − 1 là nội suy) và `interpolated_through_window` ở từng mức/nhóm và ở từng biến, kèm một ghi chú. Phép chấm không đổi (vẫn tách main/reference theo nhãn tin cậy); chỉ thêm thông tin.
- Mặc định bộ chấm tính **thêm** dải **nới** theo chân trời nếu có `calibration/widening.json` (`scoring/widen.py`; w(h) = a·h^b theo biến, cộng thêm, p50 không đổi); `--no-widen` để không tính. **Dải gốc luôn được chấm**; dải nới chỉ cho biến đã có w huấn luyện và chỉ cấp vùng, tỉnh (cấp ô và biến chưa có w: `null`). `score.json` có mục `widening` (`widened_vars`, `unwidened_vars`).
- **Hai bộ số, tên rõ ràng.** Ở mỗi nhóm `overall` và mỗi `by_lead`: `qscore_raw`, `coverage_raw`, `below`, `above` (dải gốc; `qscore` và `coverage` là bí danh của hai số đầu) và `qscore_widened`, `coverage_widened`, `below_widened`, `above_widened`, `skill_persistence_widened`, `skill_trend_widened` (dải nới). Cột "Sai số" và "Trong khoảng 80%" của `score.md` là dải **gốc**; thêm hai cột "(dải nới)" khi có nới.
- **Hai con số của cửa sổ:** `scoring.data.holdout_start()` (khoá `sealed_from`) và `holdout_end()` (khoá `sealed_to`, thêm 2026-12-08 cho `main` ở giao diện: cần biết năm cuối để hiện các năm đang niêm phong, không có số). Cả hai chỉ đọc con số trong `calibration/sealed.yaml`.
- **Niêm phong.** `scoring.score` từ chối chấm lần chạy có năm chấm từ `sealed_from` trở đi (`calibration/sealed.yaml`, hiện 2010): số thật các năm đó chỉ `calibration/peek.py` được đọc (SPEC D4). Lệnh trả mã 1 và một câu tiếng Việt.

## Chỉ số

- **Sai số** (dải gốc) = 2 × trung bình tổn thất pinball ở các mức 0,1 / 0,5 / 0,9 (xấp xỉ CRPS từ p10, p50, p90), tính trên mức thay đổi. Với dự báo một điểm thì đúng bằng |sai lệch|, nên so được với các cách đoán đơn giản.
  Số dân và diện tích cà phê báo theo tỷ lệ gộp: tổng sai số ÷ tổng |số ảnh chụp bắt đầu| của các đơn vị và năm trong nhóm (không lấy trung bình các tỷ lệ từng đơn vị, nên ô nhỏ không kéo lệch). Mẫu số là số ảnh chụp, không phải số thật, để không phụ thuộc mặt bằng của nguồn. Độ che phủ rừng và đất canh tác giữ nguyên (thang 0–1).
- **Trong khoảng 80%** (dải gốc): tỷ lệ thay đổi thật nằm giữa p10 và p90 của máy sau khi trừ số ảnh chụp (lý tưởng 80%). `score.json` còn ghi tỷ lệ dưới p10 và trên p90 để xem lệch về phía nào.
- **So với giữ nguyên / xu hướng**: 1 − sai số của máy / sai số của mức cơ sở. Dương là tốt hơn. Bỏ ("không có") khi mức cơ sở nhỏ hơn 1% mức thay đổi trung bình của số thật (chia cho số rất nhỏ thì vô nghĩa). Trong bảng theo số năm, chỉ hiện khi năm đó có ít nhất 3 đơn vị, còn lại ghi "—" và vẫn hiện sai số. Xu hướng bỏ khi nguồn có dưới 3 năm trước năm bắt đầu.
- **Độ tin cậy số thật (D6)**: số green và yellow là kết quả chính; số grey (nội suy, suy luận) xếp riêng thành "tham khảo", không trộn. Tỉnh và vùng lấy mức thấp nhất của các ô cấu thành; một ô chỉ vào kết quả chính khi cả tỉnh và cả vùng của nó trong năm đó cũng đủ tin cậy. Vì phân vị của máy chỉ có cho tổng cả tỉnh, cả vùng nên không thể dựng tỉnh từ riêng các ô tin cậy.
- **Sự kiện bất ổn**: điểm Brier theo (tỉnh, năm), xác suất dự báo = tỷ lệ lần chạy có ít nhất một sự kiện bất ổn ở tỉnh đó trong năm.
  - `data/truth/events_meta.json` ghi khoảng năm đã mã hóa đầy đủ `{"coverage_from", "coverage_to", "note"}`. Chỉ chấm các năm trong khoảng đó; trong khoảng, tỉnh-năm không có dòng nào là quan sát 0. `coverage_from = null` nghĩa là chưa mã hóa: in "Chưa có dữ liệu sự kiện thật để chấm" (hiện đang như vậy).
  - Mức cơ sở (khí hậu) = tần suất tỉnh-năm có sự kiện trong [coverage_from, năm bắt đầu − 1]; không có khoảng đó thì không có mức cơ sở.
  - Mã tỉnh trong sự kiện thật được quy về tỉnh của lần chạy qua `data/ref/province_by_year.csv`. Sự kiện trước năm bắt đầu của tỉnh cũ về sau tách thành nhiều tỉnh được tính cho từng tỉnh con (có ghi chú); sau năm bắt đầu mà không gán được vào đúng một tỉnh thì bỏ và đếm.

## Đọc score.md

1. **Kết quả chính**: mỗi dòng một biến ở một cấp. "Sai số" (mức thay đổi từ lúc bắt đầu) càng nhỏ càng tốt; "Trong khoảng 80%" càng gần 80% càng tốt (thấp hơn nhiều là máy quá tự tin); "tốt hơn X%" là đã thắng cách đoán đơn giản, "kém hơn" hoặc "sai gấp N lần" là thua.
2. **Theo số năm**: sai số thường tăng theo năm; nếu tăng nhanh thì chân trời tin cậy ngắn.
3. **Tham khảo**: cùng bảng, cho số thật độ tin cậy thấp. Không kết luận từ đây.
4. **Không chấm** và **Lưu ý**: xem trước khi tin vào bảng, nhất là số năm ít và độ lệch mặt bằng giữa nguồn số thật và ảnh chụp, giả định đã nạp giá cà phê thật làm đầu vào, nguồn số thật trùng nguồn ảnh chụp (sai số đo mô hình so với dữ liệu, chưa phải so với thực tế ngoài đời).
