# Theo lịch sử và Thông số nhánh gốc (màn Nhập, bản 2, 2026-12-08)

**Bản 2, theo Bài (SPEC D18, `docs/BAI-UI.md`).** Màn Nhập luôn nhập cho một nhánh của Bài đang mở. Nơi và năm bắt đầu **do Bài quyết định**: `S.region` và `S.year` lấy từ `bai.scope[0]` và `bai.start_year` mỗi lần mở màn (không còn chọn ở bản đồ, không còn nút "Đổi"; Bài khác nơi hoặc năm thì bỏ biểu mẫu cũ). Hệ quả cho hai nút:

- Nhánh mới: "Theo lịch sử" và "Thông số nhánh gốc" chạy đúng như mô tả dưới đây, với nơi và năm của Bài.
- "Nhập thêm" vào một nhánh có sẵn và "Rẽ nhánh từ đây": nút "Theo lịch sử" ẩn (các dòng khoá, dòng số thật của lần nhập trước đã mang nhãn nguồn `src`). Nhãn "Theo lịch sử" **được giữ**: máy chủ trả `history` của biểu mẫu đã lưu cùng các dòng (kể cả `src`), màn Nhập đặt lại `F.history` và `F.histKey`, `apiForm()` gửi `history` và `src` của từng dòng, và `api_run` tính lại nhãn bằng `history_flag` (một lần nữa theo biểu mẫu thật, không tin cờ do trình duyệt gửi). Nhánh rẽ mặc định chạy tới đúng năm của cha (`until_year` trong `fork_info`) nên chuỗi số thật vẫn khớp và nhãn còn; đổi "Chạy đến năm" làm lệch chuỗi thì nhãn tự mất.
- Dòng chuỗi số thật bắt đầu trước tháng rẽ được giữ nguyên cả dòng, nên vẫn tiếp tục chạy sau tháng rẽ theo nhánh cha; dòng đó hiện thêm một dòng mờ `Dòng này tiếp tục theo nhánh cha sau tháng rẽ` (khi nhập thêm: `... sau điểm dừng`).
- Lần chạy từ "Theo lịch sử" được ghi vào một nhánh của Bài như mọi lần chạy khác.

Tài liệu đủ để dựng lại hai nút trên màn Nhập: "Theo lịch sử" và "Thông số nhánh gốc". Mã nằm ở `ui/helpers.py` (mục cuối file), `ui/server.py`, `ui/bai.py` (`fork_info`), `ui/static/app.js` (`continueFrom`), `ui/static/view_form.js`, `ui/static/form.css`; kiểm tra ở `ui/tests/test_history_inputs.py` và `ui/tests/test_bai.py`; ảnh chụp bằng `ui/screenshots/form_shots.py`.

## Mục đích và lý do chọn cách làm

- **Theo lịch sử**: một nút điền sẵn biểu mẫu bằng mọi đòn bẩy đã có số thật, từ năm bắt đầu đến năm kết thúc đã chọn, để chạy ra thì gần với điều đã xảy ra (bắt đầu 1991, chạy tiếp thì 1993 giống 1993 thật). Hiện chỉ giá cà phê thế giới có số thật (`data/truth/price.coffee.parquet`, World Bank Pink Sheet, Robusta, 1986–2019). Đòn bẩy khác giữ mức mặc định của engine và được liệt kê dưới tiêu đề "Chưa có số thật" để người dùng tự nhập.
- Chạy được ở chế độ Kiểm chứng (SPEC D10): đây là số do người dùng chủ động nạp, đúng tinh thần "mọi thứ bên ngoài do người dùng nhập". Giá cà phê là biến ngoại sinh (D2) nên không bị niêm phong.
- Chọn **sổ đăng ký đòn bẩy -> nguồn số thật** (dữ liệu, không phải `if` rải rác) để số thật mới (hạn hán từ CHIRPS đến 2009, các chính sách) chỉ cần thêm một mục, giao diện không phải sửa: máy chủ trả "các dòng đã điền" và "danh sách chưa có số thật", giao diện chỉ vẽ.
- Cùng cách dựng chuỗi với các file `inputs/backtest-*.yaml` (trung bình năm đặt giữa năm, nối thẳng). Không sửa các file đó; một test bắt buộc chúng khớp bộ sinh (mục Kiểm tra).
- **Thông số nhánh gốc**: bảng mọi đòn bẩy với giá trị lúc bắt đầu, đơn vị, và việc máy làm khi không nhập. Mọi chữ và số do máy chủ trả (`GET /api/base_params`), giao diện không có số cứng.
- Nhãn nhánh: nhánh chạy từ "Theo lịch sử" có mô tả bắt đầu bằng "Theo lịch sử: ", để Nhánh và Kết quả hiện rõ.
- Quy tắc chữ giao diện (đã chốt): từ phổ thông, nhãn là danh từ, nút là động từ, không ghi chú giải thích thừa, không mã nội bộ trên màn hình, không dấu chấm than hay biểu tượng cảm xúc.

## Đầu vào

**Sổ đăng ký** `HISTORY_SOURCES` trong `ui/helpers.py`: `{mã đòn bẩy: mục}`. Mục:

| Khoá | Ý nghĩa |
|---|---|
| `loader` | tên kiểu nạp trong `HISTORY_LOADERS` (hiện có `truth_annual`: file parquet dạng `data/truth`, cột `unit_id`, `year`, `value`) |
| `path` | đường dẫn file (tính từ gốc dự án) |
| `unit_id` | `"WORLD"` hoặc `"REGION"` (lấy dòng của vùng bắt đầu) |
| `target` | nơi ghi vào biểu mẫu: `"WORLD"` hoặc `"REGION"` (mã vùng bắt đầu) |
| `op`, `interp` | cách đổi của dòng biểu mẫu (`series`, `linear` hoặc `step`) |
| `exogenous` | `True` = ngoại sinh, được qua năm niêm phong; mặc định coi là không ngoại sinh |
| `tag` | nhãn nguồn hiện trên dòng, vd `Số thật · World Bank` |

Mục hiện có:

```python
"price.coffee": {"loader": "truth_annual", "path": "data/truth/price.coffee.parquet", "unit_id": "WORLD", "target": "WORLD",
                 "op": "series", "interp": "linear", "exogenous": True, "tag": "Số thật · World Bank"}
```

**Hằng số**: `SEAL_YEAR = 2010` (từ năm này là vùng niêm phong), `HISTORY_MONTH = 7` (giữa năm), `MAX_YEAR = 2005` (năm chạy tối đa của giao diện, SPEC D12). Giao diện không ghi cứng 2005: máy chủ trả `max_year` trong `GET /api/catalog`, `view_form.js` đọc `S.catalog.max_year`. Câu báo năm bắt đầu quá giới hạn chỉ có một, hàm `start_year_message()`: "Chọn năm bắt đầu từ 2005 trở về trước." (dùng ở `history_inputs`, `base_params`, `api_run`, `create_bai` và dòng báo trên biểu mẫu). Từ bản 2, một Bài không thể có năm bắt đầu quá giới hạn (tạo Bài đã từ chối), nên dòng báo ở biểu mẫu chỉ còn là chốt chặn.

**Quy tắc dựng chuỗi** (khớp `inputs/backtest-*.yaml`): với mỗi năm `y` từ năm bắt đầu tới năm kết thúc mà nguồn có số, một mốc `y-07` bằng trung bình năm `y`. Dòng biểu mẫu: `year` = năm của mốc đầu, `month` = `7`, `op` = `series`, `interp` = `linear`, `value` = `1991-07: 1,0708; 1992-07: 0,94; ...` (dấu phẩy thập phân kiểu Việt Nam; không dùng dấu chấm vì `1.158` bị hiểu là một nghìn trăm năm mươi tám). Trước mốc đầu máy giữ giá trị của ảnh chụp (giá năm bắt đầu trừ 1); sau mốc cuối giữ giá trị mốc cuối.

**Niêm phong (luật cứng)**: không bao giờ đọc `data/sealed/` hay file thô của năm từ 2010 trở đi. `history_points` cắt năm cuối ở `MAX_YEAR` với mọi nguồn, và với nguồn không khai `exogenous` thì cắt ở `SEAL_YEAR - 1`; loader còn truyền `filters=[year>=y0, year<=hi]` cho `pandas.read_parquet` (pyarrow bỏ các nhóm dòng ngoài khoảng theo thống kê và lọc từng dòng ngay lúc đọc), rồi `history_points` lọc thêm một lần nữa. Bảo đảm là kết quả trả ra không có dòng năm niêm phong; file vẫn được mở, và một nhóm dòng chứa cả năm trong lẫn ngoài khoảng có thể được đọc trọn trước khi lọc, nên không đặt vào `data/truth` file có lẫn dữ liệu niêm phong. `base_params` từ chối ảnh chụp có năm > `MAX_YEAR`.

## Môi trường

- Python 3 với `pandas`, `pyarrow`, `pyyaml`; không thư viện mới. Chạy: `python ui/server.py --port <cổng>`.
- Giao diện: `ui/static/view_form.js` (nút, dòng, bảng), `ui/static/form.css` (liên kết trong `index.html` ngay sau `app.css`), không bước build.
- Ảnh chụp: Playwright + Edge (`ui/screenshots/form_shots.py`, biến `WSIM_PORT`).

## Các bước

**API (đều GET, trả JSON, lỗi là `{"error": "một câu"}`):**

1. `GET /api/history_inputs?region=<mã vùng>&year=<năm bắt đầu>&until=<năm kết thúc>` (`until` bỏ trống = năm bắt đầu + 9; cắt ở `MAX_YEAR`). Trả:
   ```json
   {"region": "REG.TAY_NGUYEN", "year": 1991, "until": 1998,
    "operations": [{"year": 1991, "month": "7", "var": "price.coffee", "op": "series",
                    "value": "1991-07: 1,0708; 1992-07: 0,94; ...", "duration": "", "interp": "linear",
                    "target": "WORLD", "targetName": "Thế giới", "edge_from": "", "edge_fromName": "", "edge_to": "", "edge_toName": "",
                    "src": "Số thật · World Bank"}],
    "missing": [{"var": "policy.land_rights", "label": "Quyền dùng đất của hộ", "unit": "0–1", "help": "Mức hộ dân được yên tâm canh tác và giữ đất của mình."}, ...]}
   ```
   `operations` có đúng dạng một dòng của `S.form.rows` (cùng khoá `year, month, var, op, value, duration, interp, target, targetName, edge_*`) thêm `src` là nhãn nguồn. `missing` là mọi đòn bẩy engine (`kind: lever`) chưa có số thật (nguồn không có, hoặc không có số trong khoảng năm); `help` là một câu nói thường về đòn bẩy, lấy từ khoá `help` của `input-compiler/catalog.yaml` (tuỳ chọn, hiện có đủ cho 7 đòn bẩy), giao diện dùng làm lời chú của nút. Lỗi: năm bắt đầu > `MAX_YEAR`, năm kết thúc < năm bắt đầu, vùng không có.
2. `GET /api/base_params?snapshot=<mã ảnh chụp>` (vd `REG.TAY_NGUYEN@1991`). Trả `{"snapshot", "place", "year", "items": [{"var", "label", "unit", "value", "value_text", "how", "history"}]}`:
   - `label`: tên trong `input-compiler/catalog.yaml`; `unit`: đơn vị trong `engine/vars/<biến>.yaml`.
   - `value`: giá trị trong ảnh chụp (`world.json` cho cấp thế giới; cột cùng tên trong `provinces.parquet` cho cấp tỉnh, lấy trung vị), nếu không có thì `default` của biến; `value_text` dạng số Việt Nam.
   - `how`: việc máy làm khi không nhập. Engine (`engine/levers.py`, `base_values`) giữ nguyên giá trị gốc suốt lần chạy, nên: biến cấp thế giới có trong ảnh chụp thì "Giữ nguyên mức năm <năm bắt đầu - 1>" (ảnh chụp @Y chỉ dựng từ dữ liệu đến Y-1); còn lại "Giữ nguyên như lúc bắt đầu".
   - `history`: biến có trong sổ đăng ký.

**Giao diện (`view_form.js`):**

3. Thanh nút trên bảng dòng: "Theo lịch sử" (ẩn khi đang "Nhập thêm" hoặc "Rẽ nhánh từ đây") và "Thông số nhánh gốc".
4. "Theo lịch sử": gọi API 1 với `S.region`, `S.year`, `F.untilYear`; chỉ thay các dòng có nhãn nguồn (`src`) và dòng trống bằng `operations`; mọi dòng người dùng tự nhập (kể cả dòng cho cùng đòn bẩy, và dòng đã sửa nên mất nhãn) giữ nguyên; ghi `F.missing`, `F.history = {until}`, `F.histKey`. Đổi "Chạy đến năm" khi `F.history` còn (và không đang "Nhập thêm" hay "Rẽ nhánh từ đây", vì các dòng số thật đã khoá) thì tự điền lại theo đúng quy tắc đó. Nơi và năm bắt đầu do Bài quyết định nên không đổi trong màn; chuyển sang Bài khác (hoặc `F.histKey` lệch `<vùng>@<năm>`) thì bỏ `F.history`, `F.missing` và nhãn nguồn.
5. Dòng có `src` hiện nhãn nhỏ dưới ô biến. Sửa bất kỳ ô nào của dòng đó (hoặc xoá) thì mất nhãn và `F.history` (hàm `edited`).
6. Mục "Chưa có số thật": các nút tên đòn bẩy (chưa có dòng nào cho biến đó). Bấm thì thêm dòng với biến đó, cách đổi đầu tiên, nơi là vùng bắt đầu (biến thế giới thì cố định). Lời chú của nút là `help` của đòn bẩy (một câu nói thường), không phải đơn vị.
7. "Thông số nhánh gốc": bảng cột Tên, Lúc bắt đầu, Đơn vị, Khi không nhập, tải một lần từ API 2; nút "Đóng".
8. Khi chạy, `apiForm()` gửi thêm `history` (`F.history`) và `src` của từng dòng (nhãn nguồn đi theo dòng, nên biểu mẫu lưu lại vẫn biết dòng nào là số thật). Máy chủ (`api_run`) gọi `history_flag(form, until_year)`: tính lại số thật cho năm kết thúc thật và chỉ giữ nhãn khi (a) mọi dòng số thật còn nguyên (cùng `var, value, year, month, op`) và (b) không có dòng nào khác nhắm vào đòn bẩy mà số thật đã phủ (dòng của đòn bẩy không có số thật, hoặc dòng trống, không ảnh hưởng); không thì ghi `history: null`. Nhãn chỉ là ghi chú nên `history_flag` bắt mọi `Exception` (ghi log, trả `None`), không bao giờ làm hỏng một lần chạy. Biểu mẫu (kèm `history` và `src`) lưu vào `ui/runmeta/<mã>.json` ở khoá `form`; "Nhập thêm" và "Rẽ nhánh từ đây" đọc lại đúng biểu mẫu đó (`fork_info`: `rows`, `history`, `until_year`), nên nhãn đi tiếp qua các lần chạy.
8b. Năm bắt đầu > `max_year`: với Bài thì không xảy ra (bản đồ cho chọn tới 2010 nhưng `create_bai` từ chối năm quá 2005, nên không có Bài như vậy). Chốt chặn vẫn giữ: nếu một Bài giả có năm đó (ảnh `form_start_2008.png` chụp bằng Bài giả qua `page.route`), biểu mẫu hiện đúng một dòng "Chọn năm bắt đầu từ 2005 trở về trước." và khoá "Chạy", "Theo lịch sử", "Thông số nhánh gốc"; `api_run` cũng trả đúng câu đó.
9. `run_desc(summary, meta)`: nếu `meta.kind == "branch"` và `meta.form.history` thì mô tả = `"Theo lịch sử: " + mô tả thường`. `run_row` đã gọi `run_desc` nên Nhánh và Kết quả tự hiện.

**Thêm một số thật mới** (vd hạn hán CHIRPS đến 2009):

a. Có file nguồn dạng `data/truth` hoặc viết một hàm nạp `fn(entry, region, y0, y1) -> [(năm, giá trị)]` và đăng ký vào `HISTORY_LOADERS`. Hàm phải tự lọc `year <= y1` ngay lúc đọc.
b. Thêm mục vào `HISTORY_SOURCES` (mã đòn bẩy phải có trong `engine/vars` với `kind: lever` và trong `catalog.yaml`). Nguồn ở vùng nước ngoài hay có dữ liệu sau 2009 thì để `exogenous` là `False` (mặc định) để bị cắt trước 2010; chỉ đặt `True` khi biến thật sự ngoại sinh và đã được duyệt.
c. Chạy `python -m pytest ui/tests -q`; thêm test khớp nguồn như `test_1991_matches_backtest_yaml`.
d. Giao diện, API không phải sửa: dòng mới tự xuất hiện, biến rời khỏi "Chưa có số thật".

## Kết quả

- Nhập 1991 + "Theo lịch sử" + chạy đến 1993, 10 lần: hoàn tất (nhánh gốc có sẵn, nhánh chạy 8 giây). Mô tả nhánh: "Theo lịch sử: Giá cà phê thế giới theo chuỗi từ 7/1991". Trung vị vùng cuối 1993 (bước 36) so với số thật 1993: số dân 3,820 triệu so với 3,282 triệu (lệch +16%; số thật là nội suy HYDE, độ tin cậy thấp); độ che phủ rừng 0,4273 so với 0,4244 (lệch +0,3 điểm %). Nhánh gốc cùng bước: 3,822 triệu và 0,4269.
- Ảnh: `ui/screenshots/form_history.png`, `ui/screenshots/form_base_params.png`, `ui/screenshots/form_start_2008.png` (Bài giả), và từ bản 2 `ui/screenshots/form_fork.png` ("Rẽ nhánh từ đây": số lần chạy khoá "Giống nhánh cha", dòng khoá, dòng chuỗi tiếp tục theo nhánh cha, câu báo dòng không mang theo).

## Kiểm tra

- `python -m pytest ui/tests -q` xanh, gồm `ui/tests/test_history_inputs.py`: chuỗi 1991 khớp `inputs/backtest-1991.yaml`; mọi `backtest-1991|1993|1995|1999.yaml` khớp bộ sinh; biểu mẫu điền sẵn biên dịch ra đúng `interventions` của `backtest-1991.compiled.json`; `operations` + `missing` phủ đủ 7 đòn bẩy; năm kết thúc bị cắt; niêm phong (nguồn không ngoại sinh không cho ra năm >= 2010 và không đọc dòng đó, nguồn ngoại sinh không vượt `MAX_YEAR`); `base_params` đủ 7 đòn bẩy, không lộ mã biến, từ chối ảnh chụp @2010; `history_flag` mất khi sửa dòng, đổi năm kết thúc, hoặc có dòng người dùng cho đòn bẩy đã phủ (giữ khi dòng thuộc đòn bẩy khác), và trả `None` khi nạp số thật lỗi bất kỳ; mọi nơi dùng chung một câu báo năm bắt đầu > 2005 và `catalog` trả `max_year`; `missing` có `help` nói thường; tiền tố mô tả.
- Tay: máy chủ cổng riêng đã có Bài `... bắt đầu 1991` (`python -m ui.bai migrate` hoặc khởi động máy chủ); `WSIM_PORT=<cổng> python ui/screenshots/form_shots.py` mở `#/bai/<mã>/nhap` của Bài đó, in số dòng, nhãn, các nút "Chưa có số thật", bảng; đổi "Chạy đến năm" sau khi thêm một dòng hạn hán thì chỉ dòng có nhãn nguồn bị thay, dòng hạn hán còn; "Rẽ nhánh từ đây" (nhánh có dòng chuỗi) thì ô "Số lần chạy" khoá và có dòng "tiếp tục theo nhánh cha"; Bài giả năm 2008 (chèn bằng `page.route` vào `GET /api/bai/<mã>`) thì ba nút bị khoá (ảnh `form_start_2008.png`); không lỗi trang. Script không tạo Bài và không chạy engine.

## Lưu ý

- **Bản 0.2 của Bài (2026-12-08):** nhánh "Mô phỏng lịch sử" được tạo tự động khi tạo Bài bằng chính `history_inputs()` ở trên (`ui/bai.py::history_form`, `ui/server.py::history_params`): cùng nguồn số thật, R mặc định, chạy tới `MAX_YEAR`; xem docs/BAI.md §6. "Thông số nhánh gốc" trên màn Nhập nay tên "Thông số lúc bắt đầu".

- Màn Chạy (`view_run.js`) khi tạm dừng ở điểm rẽ nhánh có hai lối, và cả hai cùng **giữ** nhãn: "Nhập thêm" gọi `continueFrom(<nhánh>)` (cùng hàm với ô "Nhánh" ở màn Nhập, nên cùng luật: nhánh phải còn dữ liệu nhập và điểm dừng), đọc lại biểu mẫu đã lưu của đầu nhánh từ máy chủ (kèm `history`, `src`) rồi mở màn Nhập với các dòng khoá; "Chạy tiếp ngẫu nhiên" gửi lại `form` cũ (có `history`). Cuối cùng máy chủ luôn tính lại bằng `history_flag`, nên thêm dòng cho đòn bẩy mà số thật đã phủ (hoặc đổi năm kết thúc cho lệch chuỗi) thì nhãn tự mất.
- "Nhập thêm" chỉ mang các dòng bắt đầu trước điểm dừng; dòng bắt đầu từ điểm dừng trở đi không mang theo (màn Nhập báo `Không mang theo N dòng bắt đầu từ <tháng> trở đi.`).
- Nhãn gắn theo biểu mẫu nên một lần chạy có đầu vào trùng mã băm với lần chạy tay dùng chung thư mục kết quả; lần chạy sau ghi đè `meta.form`, nhãn theo lần chạy gần nhất.
- SPEC D10 nói "giữ xu hướng trước đó", nhưng engine hiện giữ phẳng giá trị gốc (`base_values`); chiếu xu hướng chưa làm (người dùng sẽ quyết). Lời nhắc "Cần biết" của bộ biên dịch (`compile.py`: "... chưa nhập, máy giữ nguyên mức năm <năm bắt đầu - 1>.") và bảng "Thông số nhánh gốc" đều nói theo engine. Khi engine có xu hướng thật thì sửa cả hai (`compile.py`, `how` trong `base_params`).
- Giá trị lúc bắt đầu của đòn bẩy cấp tỉnh có cột riêng trong ảnh chụp là trung vị các tỉnh; hiện chưa có đòn bẩy nào như vậy (chính sách lấy `default`).
