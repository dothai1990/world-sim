# So nhánh (`compare/`)

So hai lần chạy cùng điểm bắt đầu (SPEC D16) để thấy một thay đổi đầu vào kéo theo điều gì. Gói `compare/` chỉ đọc kết quả của engine
(`summary.json`, `members.npz`, `events.parquet`) và mô hình (đồ thị đọc/ghi của cơ chế); không đụng vào `data/truth/`.

## Chạy

```
python -m engine.run inputs/<gốc>.compiled.json --snapshots data/snapshots --runs 30 --until 168
python -m engine.run inputs/<nhánh>.compiled.json --snapshots data/snapshots --runs 30 --until 168
python -m compare.diff runs/<mã gốc> runs/<mã nhánh>
python -m compare.status data/snapshots/<VÙNG>@<NĂM> [--base runs/<mã gốc>]
```

`compare.diff` ghi vào `runs/<nhánh>/`: `compare-<mã gốc>.json` (đủ số, có mã biến), `compare-<mã gốc>.md` (cho người đọc) và
`compare-<mã gốc>-map.parquet` (bản đồ theo ô); bản cũ của cùng nhánh gốc bị xoá trước khi ghi. Ghi nguyên tử, chạy lại ra đúng từng byte.
Chỉ so các bước cả hai nhánh cùng chạy tới (nhánh nào dừng sớm vì điểm rẽ nhánh thì ghi ở mục Lưu ý).

Lệnh dừng với một câu tiếng Việt khi hai nhánh: là cùng một thư mục; khác ảnh chụp bắt đầu, dấu vân tay mô hình, số lần chạy hoặc thời điểm bắt đầu;
khác `params_hash` (bộ tham số đã lấy mẫu, vd một nhánh chạy `--fixed-params`); hoặc không giống hệt từng bit ở mọi giá trị từng lần chạy tới hết bước nhập
của thao tác khác nhau sớm nhất ("Hai nhánh không dùng cùng chuỗi ngẫu nhiên, hãy chạy lại cả hai.").

`compare.status` ghi `status/<tên ảnh chụp>/status.json` (không ghi vào thư mục ảnh chụp vì mã kiểm tra của ảnh chụp tính trên mọi file trong đó; đổi nơi ghi bằng `--out`)
và in bảng hiện trạng: các chỉ số chính có trong ảnh chụp, cả vùng và từng tỉnh, kèm độ tin cậy (đo được / gián tiếp / suy luận; tỉnh và vùng lấy mức thấp nhất của các ô).
Thêm `--base` để có dải dự báo của nhánh gốc ở mốc năm cuối ("nếu không ai làm gì"); nhánh gốc phải cùng ảnh chụp và cùng mô hình hiện tại.

Kiểm tra: `python -m pytest compare`. Nhánh phải chạy bằng engine có `members.npz` và seed theo D16 (ENGINE-CONTRACT mục 5); kết quả chạy cũ cần chạy lại.

## Cách so

Với mỗi lần chạy i lấy (nhánh − gốc) rồi mới tính khoảng p10, p50, p90 qua các lần chạy i. Vì hai nhánh dùng cùng chuỗi ngẫu nhiên, mọi thứ trước lúc
đầu vào khác nhau giống hệt từng bit; chênh lệch chỉ do phần đầu vào khác nhau. Bản ghi ở "tháng s" là trạng thái sau bước engine s−1, nên thao tác nhập ở tháng k
hiện ra từ tháng k+1.

## Hai câu hỏi cho mỗi chênh lệch

Chênh lệch rất nhỏ vẫn có thể ổn định qua các lần chạy (cùng chuỗi ngẫu nhiên), nên "chắc chắn cùng chiều" chưa có nghĩa là "đáng nói". Hai cột riêng:

- **Cùng chiều**: số lần chạy có chênh lệch cùng dấu với giá trị giữa (vd 27/30). Từ 80% trở lên là nhất quán.
- **Đáng kể**: |giá trị giữa của chênh lệch| lớn hơn mức tối thiểu theo cỡ của chỉ số (bảng dưới).

"Rõ ràng" (dùng cho dấu * trong bảng theo năm và cho chuỗi lan truyền) = vừa nhất quán vừa đáng kể.

## Các phần của kết quả

- **Hai nhánh khác nhau ở đâu**: thao tác có ở một nhánh mà nhánh kia không có (so theo nội dung hai đầu vào đã biên dịch). Đây là các vạch trên biểu đồ theo thời gian.
  Thao tác mà engine chưa có cơ chế dùng thì được nhắc ở Lưu ý.
- **Thẻ tác động**: mỗi chỉ số một dòng, cả vùng và từng tỉnh, ở mốc năm cuối cùng cả hai nhánh cùng chạy tới, kèm bảng theo từng năm.
  Cột: giá trị giữa (p50) của nhánh gốc, chênh lệch theo cặp (giữa và khoảng 10–90%), cùng chiều, đáng kể. Giá trị giữa của nhánh kia có trong json, không đưa vào bảng
  để khỏi lấy hai cột trừ nhau (chênh lệch theo cặp khác hiệu hai giá trị giữa). Danh sách chỉ số ở `compare/indicators.yaml`; nhãn lấy từ `engine/vars`.
  Căng thẳng xã hội là chỉ số nội bộ của mô hình, không đo được ngoài đời. Chỉ số ghi "tỉnh cao nhất" lấy tỉnh đứng đầu ở mỗi nhánh, tỉnh đó có thể khác nhau.
- **Dòng thời gian** (chỉ trong json): dải p10/p50/p90 của hai nhánh ở mọi bước, cả vùng và từng tỉnh.
- **Bản đồ** (chỉ trong parquet): mỗi (biến cấp ô, ô, mốc năm) có `diff_p50` (trung vị chênh lệch theo cặp) và `same_sign` (tỷ lệ lần chạy cùng dấu với trung vị).
- **Chuỗi lan truyền**: với mỗi biến, tháng đầu tiên chênh lệch rõ ràng và giữ rõ ràng ít nhất 3 tháng liền. Biến xếp theo tháng đó (cùng tháng thì theo thứ tự chạy của cơ chế ghi biến).
  Nối hai biến khi cơ chế đọc biến nguồn và ghi biến đích, cả hai có mặt trong chuỗi, và nguồn lệch sớm hơn đích; hoặc cùng tháng nhưng cơ chế ghi nguồn chạy trước cơ chế nối
  hai biến và cạnh không đọc giá trị bước trước (`reads_prev`). Độ trễ là hiệu hai tháng. Đòn bẩy đã đổi là gốc, ở tháng k+1 của thao tác nhập ở tháng k.
  Trong md mỗi biến thụt vào dưới biến nguồn gần nhất; biến không nối với ai được in riêng ở dòng "chưa nối được", không bị bỏ. Có chuỗi cả vùng và chuỗi từng tỉnh (json); md in chuỗi cả vùng,
  thêm chuỗi của tỉnh bị nhắm riêng, hoặc của tỉnh thay đổi tương đối lớn nhất khi chuỗi cả vùng chỉ có gốc. Đây là quan hệ trong đồ thị cơ chế, không phải bằng chứng nhân quả ngoài đời.
- **Theo dân tộc**: chênh lệch số dân từng dân tộc, cả vùng (json có thêm từng tỉnh). Dân tộc dưới 1% số dân cả vùng lúc bắt đầu và nhóm "dân tộc khác" của ảnh chụp
  gộp thành "Nhóm khác" (cộng theo từng lần chạy). Hiện gộp theo cỡ vì mọi nhóm thiểu số đang chung cơ chế; khi cơ chế khác nhau theo nhóm thì gộp theo cơ chế (SPEC D7).
- **Rủi ro bất ổn**: ghép từng lần chạy. Với mỗi tỉnh và cả vùng, mỗi năm (cửa sổ 12 tháng từ đầu năm): nhánh này so với nhánh gốc có thêm X lần chạy có ít nhất một vụ bất ổn và bớt Y lần chạy;
  cùng với thay đổi giá trị giữa của nguy cơ mỗi tháng trung bình 12 tháng (`event.unrest_hazard`) kèm số lần chạy cùng chiều. Tỷ lệ riêng của từng nhánh có trong json.
  Chỉ tính các cửa sổ nằm trọn trong phần hai nhánh cùng chạy.

## Ngưỡng (`compare/thresholds.yaml`)

| Ngưỡng | Giá trị | Ý nghĩa |
|---|---|---|
| `same_sign_min` | 0,8 | Nhất quán: ít nhất 80% lần chạy cùng chiều |
| `size.fraction` | abs 0,005; rel 0,10 | Biến tỷ lệ (thang 0–1): đáng kể khi \|chênh lệch giữa\| > max(0,005; 10% × giá trị nhánh gốc) |
| `size.probability` | abs 0,002; rel 0,10 | Xác suất sự kiện (`probability_vars`): cùng cách, ngưỡng tuyệt đối thấp hơn |
| `size.count` | rel 0,01; scale_share 0,002 | Số đếm, tiền, diện tích...: > max(1% × giá trị nhánh gốc, thang tuyệt đối của biến) |
| `size.count_abs` | theo biến | Thang tuyệt đối: số dân 100 người, diện tích cà phê 10 ha, thu nhập cà phê 10.000 USD/năm, tốc độ nhập cư 0,0005. Biến chưa khai dùng 0,2% × đỉnh \|nhánh gốc\| trên cả chuỗi, để gốc gần 0 thì thay đổi li ti không bị tính là đáng kể |
| `persist_steps` | 3 | Số tháng liền phải giữ "rõ ràng" để tính là bắt đầu lệch |
| `pool_below_share` | 0,01 | Dân tộc dưới mức này thì gộp vào "Nhóm khác" |
| `unrest_window_months` | 12 | Cửa sổ của rủi ro bất ổn |
| `province_default_aggregation` | mean | Cách gộp tỉnh lên vùng cho biến cấp tỉnh không có trong `indicators.yaml` |

Chênh lệch chưa vừa nhất quán vừa đáng kể thì chưa nên kết luận từ đó.

## Nới dải theo chân trời (tuỳ chọn)

`python -m compare.diff <gốc> <nhánh> --widen` nới dải p10-p90 của từng nhánh trong `timeline` theo `calibration/widening.json` (`scoring/widen.py`; w(h) = a·h^b theo biến, cộng thêm, p50 không đổi); kết quả ghi `widened_bands: true`.
Bước 0 có chân trời 0 nên dải bằng 0 ở t = 0 vẫn bằng 0; biến chưa có w đã huấn luyện không được nới.
**Mặc định tắt**: hiệu theo cặp (thẻ tác động, `d_p10`…`d_p90`) dùng cùng chuỗi ngẫu nhiên nên không cần nới và không bao giờ bị nới.
`python -m compare.status ... --base` (dải "nếu không ai làm gì") thì **bật mặc định** (`--no-widen` để tắt), nhưng **chỉ nới biến đã có w huấn luyện** (hiện: độ che phủ rừng, diện tích cà phê); không có mức mặc định cho biến khác (số dân, đất canh tác: dải gốc, thường quá hẹp) và không nới cấp ô.
`status.json` ghi `base.widened_by_var` ({biến: true/false}) và `base.widened` (giữ cho tương thích: true chỉ khi MỌI biến đang hiện đều được nới). Bảng chữ thêm một dòng liệt kê chỉ số chưa được hiệu chỉnh.
