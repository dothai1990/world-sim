# Màn Nhánh: dòng thời gian phân nhánh (bản 7, 2026-12-08: đường giữa là "Lịch sử", nhánh sát nó là "Tái hiện", D18a-D18c)

**Bản 5 (Bài, SPEC D18): màn Nhánh chỉ vẽ cây của Bài đang mở và đọc từ `GET /api/bai/<mã>`, không đọc `GET /api/runs` nữa** (nhánh = một ref của Bài, tên nhánh hiện trên đường). **Bản 6 và 7 (SPEC D18a-D18c, mục 14)** đổi nghĩa đường giữa: đó là "Lịch sử" (số đo được, không phải một lần chạy); nhánh đầu sát nó là "Tái hiện"; nhánh rẽ phản thực tế có tên tự đặt "Nếu …". Các mục 1-13 giữ cách vẽ của bản 3-5; chữ "nhánh gốc" còn lại trong đó (nếu có) nghĩa là nhánh trực tiếp từ đường giữa, và khi khác mục 14 thì mục 14 thắng. Chi tiết lưu trữ và API của Bài ở `docs/BAI.md` và `docs/BAI-UI.md`.

Tài liệu đủ để dựng lại `ui/static/view_tree.js` giống bản hiện tại. Hợp đồng ngắn nằm ở `docs/GLOBE.md` §6; file này là bản chi tiết.

## Mục đích và lý do chọn cách làm

- Màn "Nhánh" cho thấy các nhánh của một Bài như một cây thời gian nằm ngang: "Lịch sử" (số đo được theo năm, `main`, chỉ để đối chiếu) là đường sáng ở giữa; nhánh "Tái hiện" nằm sát nó; mỗi nhánh rẽ ra tại tháng rẽ mà Bài ghi (`fork_step`) rồi chạy tới tháng dừng; nhánh rẽ từ nhánh khác thì uốn ra từ đường của cha, lồng nhau tới độ sâu tuỳ ý.
- SVG thuần, không thư viện, không bước build, chạy offline. Chọn SVG (không dùng canvas) vì trỏ chuột và bấm vào từng điểm, từng đường dùng được ngay qua `data-*` của phần tử.
- Phát quang bằng các nét chồng nhau (không dùng bộ lọc làm mờ): vẽ lại khi kéo hoặc phóng to vẫn nhẹ. Chỉ vẽ lại khi người dùng tác động (kéo, cuộn, đổi cỡ cửa sổ), gom bằng `requestAnimationFrame`; vòng `requestAnimationFrame` riêng chỉ chạy khi đang phát.
- Bản 3 thêm hai thứ, không đổi hình học các đường cong: (1) cắt lát theo chiều dọc, mỗi năm là một lát, trỏ chuột đâu thì có vạch dọc dính theo tháng và thẻ chỉ số của mọi dòng còn sống ở tháng đó (mục 11 và 12); (2) bộ phát, cho đường thời gian mọc dần từ trái sang phải từng năm (mục 13). Số liệu lấy lười từ `GET /api/series` (đã có từ bản 2); bản 3 không thêm hàm hay API nào ở `helpers.py` và `server.py`.
- Không dùng logo, tên hay hình của phim nào; chỉ giữ ý tưởng đường thời gian phân nhánh.
- Quy tắc chữ trên giao diện (tiếng Việt, đã chốt): từ phổ thông, không viết hoa cả câu, không ghi chú giải thích thừa, không mã nội bộ hay mã lần chạy, không dấu chấm than hay biểu tượng cảm xúc, trống thì để trống hoặc "—".
- Giữ chức năng của bản cây cũ: chọn hai nhánh để so sánh (Shift + bấm, thanh nhỏ ở đáy màn).
- Một Bài có đúng một điểm bắt đầu (vùng và năm cố định theo Bài), nên màn chỉ có một nhóm. Mã nhóm theo `snapshot` vẫn còn trong mã (đường đi chung cho cả dữ liệu cũ), nhưng với một Bài chỉ ra một nhóm; không còn nhiều nhóm xếp chồng như bản 3.

## Đầu vào

`GET /api/bai/<mã Bài>` (mã Bài là `S.bai`) trả `{bai, refs, branches, runs, history_head, history_stale, pass, pass_block, dev_enabled}` (định dạng đầy đủ ở `docs/BAI-UI.md` mục 5); `GET /api/bai/<mã>/main` được đọc song song (số thật của "Lịch sử", mục 14). Màn dùng `bai`, `branches` và `pass`; hàm `tlRows(bd, showHidden)` đổi mỗi nhánh có lần chạy thành một dòng `r` cho cây: `r = {...b.run, id: <mã nhánh>, rid: <lần chạy ở đầu nhánh>, name: <tên nhánh>, hidden, role: b.role, parent, fork_step, base_rid, compare_reason, can_fork}`. `main` không có dòng (không có lần chạy); nhánh chưa có lần chạy (`run: null`) cũng không. Nhánh ẩn bị bỏ khi công tắc "Hiện nhánh đã ẩn" tắt (nhánh cũ đã ẩn khi nâng Bài chỉ hiện khi bật công tắc); con của nhánh ẩn nối lên tổ tiên còn hiện (`up(b)`). Trường dùng cho mỗi dòng `r`:

| Trường | Dùng để |
|---|---|
| `id` (mã nhánh) | khoá nội bộ (không bao giờ hiện lên màn hình), `parent` của dòng khác trỏ tới nó |
| `rid` (mã lần chạy ở đầu nhánh) | hỏi chuỗi số liệu `GET /api/series?run=<rid>`, tạo địa chỉ mở kết quả |
| `name` | tên nhánh (do máy chủ tự đặt "Nếu <thay đổi đầu tiên> · từ <năm>" hoặc người dùng đặt; nhánh rẽ tiếp là "<tên cha> › <thay đổi> · từ <năm>"). Trên đường và ở dòng của thẻ cắt lát chỉ hiện đoạn cuối `lastSeg(name)` (sau dấu " › "); dòng phụ của thẻ đường và thanh so sánh ghi tên đầy đủ |
| `role` | `"history"` cho nhánh Tái hiện (xếp trước ở cùng độ sâu, luôn có nhãn tên, mốc so của mọi nhánh), `null` cho nhánh thường (`main` không có dòng) |
| `parent` | mã nhánh cha theo `refs` (đã nối lên tổ tiên còn hiện); "Lịch sử" không tính là cha; nhánh rẽ từ Tái hiện có cha là dòng Tái hiện; nhánh không có cha trong cây (cha là `main`, nhánh cũ) là nhánh trực tiếp từ đường giữa |
| `fork_step`, `stop_step` | tháng rẽ và tháng dừng, tính từ tháng 1 của `year` (bước 0 = tháng 1); `fork_step` có thì dùng, không có thì xem "Tháng rẽ" |
| `stop_reason`, `stop_label` | chữ ở thẻ điểm cuối, qua hàm `stopReasonText()` |
| `ops` | danh sách thao tác của lần chạy, mỗi thao tác một nút (xem dưới) |
| `snapshot`, `year` | điểm bắt đầu (cùng giá trị cho mọi nhánh của Bài) |
| `base_rid` | lần chạy để so kết quả: Tái hiện là `"main"` (so với số thật); nhánh khác là `b.compare_base` (đầu Tái hiện, chỉ khi hai lần chạy so được); rỗng thì nhánh không so được |
| `compare_reason` | một câu lý do khi `compare_base` rỗng (ví dụ `Không so được: khác số lần chạy.`, `Nhánh cũ, không so được với Tái hiện.`); hiện ở thẻ thay cho dòng nhắc Shift + bấm |
| `can_fork` | có hiện mục "Rẽ nhánh từ đây" ở menu không; khi là `false` mà `b.blocked` có chữ thì mục hiện mờ kèm lý do (`Thiếu dữ liệu nhập`) |
| `date` (`YYYY-MM-DD HH:MM`) | chỉ dùng khi `ops` rỗng: thẻ hiện ngày qua `fmtDate()` |
| `ts` | sắp thứ tự hai nhánh khi so sánh |

Ngoài ra, mỗi lần chạy được hỏi riêng `GET /api/series?run=<rid>&var=<biến>&level=region` (đọc `get_series` trong `ui/helpers.py`), trả `{"var","label","start_year","steps":[0,12,24,...],"p10":[],"p50":[],"p90":[]}`. `steps` là tháng tính từ tháng 1 của `year`, tính từ 0 kể cả với lần chạy nối tiếp (chuỗi mang cả phần lịch sử), thường cách nhau 12 tháng. Chỉ dùng `p50` (trung vị của bộ chạy). Ba biến dùng: `pop.total` (Số dân, người), `land.forest_frac` (Độ che phủ rừng, thang 0 đến 1), `land.coffee_ha` (Diện tích cà phê, ha). Thiếu chuỗi (404) hoặc lỗi thì hiện "—".

**Trường `ops`** (`helpers.ops_of`, gọi trong `run_row`): `[{"step": 36, "month_label": "tháng 1 năm 1994", "text": "Giá cà phê thế giới ×1,5"}, ...]`, sắp theo `step` tăng dần, mỗi thao tác một phần tử, đủ mọi thao tác (không cắt). `step` tính từ tháng 1 của `year`. `text` là câu mô tả thao tác bằng tiếng Việt phổ thông do `describe_op` sinh (tên biến + `×1,5` / `+0,1` / `−2` / `= 0,8` / `theo chuỗi`), không kèm tháng. Nguồn là đầu vào đã biên dịch trong `inputs/*.compiled.json` khớp `input_hash`. Lần chạy cũ không còn file đầu vào có `ops = []`. Tái hiện có nhiều thao tác (mọi dòng số thật).

**Tìm cha** (`tlBuild`): cha của một dòng là dòng có `id` bằng `r.parent`, không phải `main` ("Lịch sử"), khác chính nó, cùng `snapshot`. Đi ngược chuỗi cha, gặp lại chính mình (vòng lặp) thì coi như không có cha. Không có cha (kể cả `parent = main`, cha ẩn đã nối lên, hoặc cha mất) thì nhánh gắn vào đường giữa. Chỉ cha là nhánh (không phải "Lịch sử") mới tạo nhánh con. Không dùng `from_run`, `base_run` hay `compares` để tìm cha nữa.

**Nhóm** (`tlBuild`): một nhóm cho mỗi `snapshot`, sắp theo năm rồi tên vùng; một Bài chỉ ra một nhóm. Đường giữa là "Lịch sử" (`g.main`, dữ liệu `/main`, mục 14), không phải một lần chạy; `tlBuild` không còn `bases`. Nhóm không khớp Bài (Bài "Kiểm chứng" nhiều năm bắt đầu) không có `g.main`: vẽ đường giữa dạng chấm mờ (nét đứt), dài bằng tháng dừng muộn nhất của các nhánh.

**Tháng rẽ** của nhánh (`fork`) và tháng cuối (`end`):
- `first` = `step` nhỏ nhất trong `ops` (hoặc không có).
- `fork = max(start_step, fork_step ?? first ?? start_step)`. `fork_step` do Bài ghi (tháng người dùng chọn khi rẽ, hoặc tháng dừng của cha ở dữ liệu cũ) là nguồn chính; không có thì lấy thao tác đầu tiên.
- `end = max(stop_step, 1)`.
- Có cha là nhánh: `fork = min(max(fork, cha.fork), max(cha.end - 1, cha.fork))` (không rẽ trước khi cha rẽ, không rẽ sau khi cha dừng). Sau đó nếu `end <= fork` thì `end = fork + 1`.
- Đoạn uốn tính bằng tháng: `Tm = clamp((end - fork) * 0.35, 2, 8)`.

**Địa chỉ mở kết quả** của nhánh `it`: `#/bai/<S.bai>/ket-qua/<r.base_rid>/<r.rid>` (Tái hiện: `ket-qua/main/<r.rid>`). Nhánh không so được (`base_rid` rỗng: nhánh cũ, hoặc khác điểm bắt đầu, số lần chạy, mô hình, bộ tham số so với Tái hiện) thì không mở được: bấm không làm gì. Đường giữa không mở gì.

## Môi trường

- Trình duyệt: Edge/Chrome hiện đại (cần SVG, pointer events, `requestAnimationFrame`). Không phụ thuộc thư viện nào ngoài `util.js` (`h`, `svg`, `clear`, `api`, `fmtDate`, `monthLabel`, `monthShort`) và `app.js` (`S`, `regionName`).
- Máy chủ: `python ui/server.py --port 8768` (khi thử). Địa chỉ trang: `http://127.0.0.1:8768/#/bai/<mã Bài>/nhanh`; `#/nhanh` chuyển sang Bài đang mở.
- Trang chạy `main.className = 'fill'` (khung không cuộn, màn tự lo cuộn dọc bên trong). `GET /api/bai/<mã>` chậm khoảng 1 đến 1,5 giây với 13 nhánh (mỗi nhánh đọc `run_row`), nên khi chụp phải chờ.
- Bố cục DOM: `div.tl` (nền tối, cao 100%) chứa `svg.tl-axis` (trục thời gian cố định, cao 38), `div.tl-scroll` (cuộn dọc, ẩn cuộn ngang) chứa `svg.tl-svg`, `div.tl-card` (thẻ của đường, nút, điểm cuối), `div.tl-card.tl-slice` (thẻ cắt lát), `div.tl-play` (bộ phát, giữa đáy) và `div.tl-bar` (thanh so sánh, nằm trên bộ phát, cách đáy 62).
- Kiểu CSS nằm ở cuối `ui/static/app.css`, sau dòng chú thích `/* timeline */` (các lớp `.tl`, `.tl-axis`, `.tl-scroll`, `.tl-svg`, `.tl-empty`, `.tl-card`, `.tl-ch`, `.tl-cl`, `.tl-cf`, và của bản 3: `.tl-slice`, `.tl-ir`, `.tl-il`, `.tl-iv`, `.tl-id`, `.tl-cs`, `.tl-cg`, `.tl-st`, `.tl-sn`, `.tl-dot`, `.tl-nm`, `.tl-sv`, `.tl-sd`, `.tl-play`, `.tl-py`). Nền: `radial-gradient(ellipse at 30% 40%, #0e1422 0%, #07090f 60%, #05060a 100%)`.
- Tên toàn cục của file: `stopReasonText`, `tlOps`, `tlBuild`, `tlLanes`, `tlInterp`, `viewTree`, hằng `TLN`, `IND`, và các hàm nhỏ `sgnTxt`, `deltaCls`, `cap1`, `clampN`. (Không đặt tên `TL`: `charts.js` đã dùng.)

## Các bước

### 1. Hằng số (`TLN`)

`SPEED = 12 / 0.6` (20 tháng mỗi giây: 1 năm trong 0,6 giây), `SLICE_ROWS = 8` (số dòng tối đa ở thẻ cắt lát, gồm cả dòng "Lịch sử"), `APPLIED_ROWS = 4` (số thao tác tối đa ở mục "Đang áp dụng"); `LANE = 42` px giữa hai làn; `PAD_TOP = 46`, `PAD_BOT = 30` (đệm trên, dưới mỗi nhóm); `AXIS = 38` (cao trục); `EDGE_L = 30`, `EDGE_R = 210` (đệm trái, phải khi vừa khung); màu `BASE = #ffb04a`, `BASE_CORE = #ffe4ad`, chữ `INK = #cfd6e4`, chữ mờ `DIM = #8793aa`, nền `BG = #07090f`; bảng sắc `HUES = [195, 268, 152, 322, 218, 92, 356, 175]`.

### 2. Xếp làn (`tlLanes`, mỗi nhóm)

Làn là hàng ngang cách đường giữa `lane * 42` px; bên trên `side = -1`, bên dưới `side = +1`. Lần chạy đã sắp theo (độ sâu tăng dần, `fork` tăng dần): cha luôn trước con.

Bộ nhớ chiếm chỗ `occ[side][lane]` là danh sách khoảng `[a, b)` theo tháng. `free(side, lane, a, b)` đúng khi không khoảng nào cắt `(a, b)` (cắt là `a < y && b > x`).

Với mỗi nhánh: `a = fork - 0.4`, `b = end + 0.6`, `tr = fork + Tm + 0.4`.

- `strict(side, from)`: duyệt `lane = from+1, from+2, ...` (tối đa 199): nếu `free(lane, a, b)` thì trả `lane`; nếu không và `!free(lane, a, tr)` (làn này đang bị chiếm ngay lúc nhánh uốn qua) thì trả `null` (không đi xuyên qua được); ngược lại đi tiếp.
- `loose(side, from)`: làn nhỏ nhất `> from` mà `free(lane, a, b)` (bỏ qua việc cắt ngang lúc uốn).
- Nhánh con của nhánh khác: `side` = bên của cha, `from` = làn của cha; `lane = strict(...)`, thất bại thì `loose(...)`. Vậy nhánh con luôn xa đường giữa hơn cha và cùng bên.
- Nhánh trực tiếp từ đường giữa: `from = 0`; bên ưa thích `pref` luân phiên: nhánh thứ 1 là trên (-1), thứ 2 dưới (+1), thứ 3 trên... (bộ đếm tăng một lần cho mỗi nhánh trực tiếp từ đường giữa). Tính `a1 = strict(pref)` và `a2 = strict(-pref)`; chọn bên có làn nhỏ hơn, hoà thì lấy `pref`. Cả hai `null` thì `l1 = loose(pref)`, `l2 = loose(-pref)`, lấy bên nhỏ hơn (hoà thì `pref`): chấp nhận cắt ngang vì không có đường nào khác.
- Sau khi chọn: đánh dấu các làn trung gian `from+1 ... lane-1` bằng `[a, tr)` và làn đích bằng `[a, b)`.
- Số làn tối đa mỗi bên: `g.up` (bên -1), `g.down` (bên +1).

Màu: mỗi nhánh trực tiếp từ đường giữa nhận một sắc theo thứ tự xuất hiện `HUES[i % 8]`; nhánh con cùng sắc cộng `14 * (độ sâu - 1)` độ. Lõi `hsl(h 92% 74%)`, ánh `hsl(h 100% 60%)`.

Nhãn nhánh `label` = `lastSeg(r.name)` (`B.last_segment`: đoạn cuối sau dấu " › " của tên nhánh, nên nhánh rẽ tiếp chỉ ghi "<thay đổi> · từ <năm>"); tên trống thì không nhãn.

### 3. Bố cục dọc

Mỗi nhóm: `top` (cộng dồn), `cy = top + 46 + up*42` (đường giữa), `h = 46 + (up + down)*42 + 30`. Tổng cao `H` = tổng `h`. Y của một làn: `cy + side * lane * 42`.

### 4. Trục thời gian và vừa khung

- Thời gian chung tính bằng tháng từ tháng 1 của năm sớm nhất `Y0`: `t = (nhóm.year - Y0) * 12 + bước` (thời gian thật, nhóm xuất phát năm khác nhau thì lệch nhau trên trục).
- `tMin` là mốc đầu sớm nhất, `tMax` là mốc cuối muộn nhất (kể cả cuối các nhánh).
- `x(t) = (t - t0) * ppm` (`ppm` = px mỗi tháng). Vừa khung: `ppm = max(0.8, (W - 30 - 210) / (tMax - tMin))`, `t0 = tMin - 30/ppm`. `W = max(320, chiều rộng vùng cuộn)`.
- Nhãn năm ở đầu tháng 1: bước năm là số nhỏ nhất trong `[1, 2, 5, 10, 20]` thoả `bước * 12 * ppm >= 54`. Khi `ppm >= 22` hiện thêm nhãn tháng `T1`...`T12` (cỡ 10, giữa ô tháng) và năm lên hàng trên. Đường lưới dọc: tháng 1 trắng đục 0,07; các tháng khác 0,03 khi `ppm >= 11`. Chiều cao svg là `max(H, chiều cao vùng cuộn)` (`svH`) để dải nền và vạch dọc chạy hết khung. Dải nền năm: các năm có `(năm - Y0)` lẻ được tô trắng đục 0,03 (trên trục 0,04), vẽ khi một năm rộng từ 5 px; ô năm chẵn để trống nên các năm xen kẽ sáng tối. Vạch nhỏ theo tháng: khi `ppm >= 5`, mỗi tháng (không phải tháng 1) có một vạch dài 5 px ở đáy trục, trắng đục 0,22.

### 5. Hình học đường

Đường giữa: ngang từ `x(nhóm.off)` đến `x(nhóm.off + g.end)` tại `cy`.

Nhánh: tại `fx = x(off + fork)`, `ex = x(off + end)`, `ly = làn y`.
- `T = min(max(Tm * ppm, 30), (end - fork) * ppm)` px.
- `y0` = y của đường cha tại `fx` (đường giữa: `cy`; cha là nhánh: `yAt(cha, fx)`).
- Đường: `M fx,y0 C fx+T/2,y0  fx+T/2,ly  fx+T,ly  L ex,ly` (bezier bậc ba, hai điểm điều khiển cùng nửa T, nên đi ra và vào đều nằm ngang).
- `yAt(it, x)`: `x >= fx+T` thì `ly`; `x <= fx` thì `y0`; còn lại giải `u = (x-fx)/T` từ `x(s) = 1.5 s(1-s) + s³` bằng chia đôi 14 lần, rồi `y = y0 + (ly - y0) * (3s² - 2s³)`. Dùng để đặt nút trên đoạn uốn và để nhánh con rời đúng chỗ trên cha.
- Nhánh nằm hoàn toàn ngoài màn (`ex < -40` hoặc `fx > W + 40`) bị bỏ qua khi vẽ.

### 6. Kiểu phát quang

Vẽ theo lớp, gom vào các nhóm `<g>` theo thứ tự: lưới và dải nền năm, đường kẻ giữa các nhóm, `layer` (chứa ánh rộng, ánh vừa, lõi, nút, chữ, vùng bắt chuột; đây là lớp bị cắt khi phát), tên nhóm (ngoài `layer` nên luôn hiện), vạch dọc (mục 11). Không có bộ lọc SVG. Nét `stroke-linecap: round`.

| Phần tử | Ánh rộng | Ánh vừa | Lõi |
|---|---|---|---|
| Đường giữa | 22 px, màu `#ffb04a`, độ đục 0,07 | 10 px, `#ffb04a`, 0,16 | 3,4 px, `#ffe4ad`, 1 (nếu nhóm không có `g.main`: nét đứt `2 7`, độ đục 0,55) |
| Nhánh | 16 px, màu ánh, 0,07 | 7 px, màu ánh, 0,17 | 2 px, màu lõi, 0,95 |

Nút nhập tác động: hai vòng tròn mờ bán kính 12 và 7,5 (màu ánh, độ đục 0,16 và 0,34) cộng chấm trắng r = 3,8; vùng bắt chuột r = 11. Nút bắt đầu của đường giữa: vòng 13 và 8 (`#ffb04a`, 0,18 và 0,35), chấm trắng r = 4,2. Điểm cuối ("bây giờ") của mọi đường: vòng mờ r = 9 (độ đục 0,2), vòng rỗng r = 4,4 (nền `#07090f`, viền 1,8 px màu lõi; đường giữa dùng r = 4,6 viền `#ffe4ad`), vùng bắt chuột r = 10. Vùng bắt chuột của đường: nét trong suốt rộng 16 (giữa) và 14 (nhánh).

Chữ: font hệ thống cỡ 11; mọi chữ trên đường có viền nền `#07090f` rộng 3 và `paint-order: stroke` để dễ đọc. Tên nhóm (`<vùng> · bắt đầu <năm>`) ở `x = 16`, `y = top + 22`, cỡ 12 đậm, màu `#8793aa`; đường kẻ ngang `#fff` độ đục 0,08 ngăn các nhóm. "Lịch sử" (`MAIN_NAME`) màu `#ffe4ad` đậm ở `x = max(startX + 14, 16)`, `y = cy - 11`. Nhãn nhánh: màu lõi độ đục 0,9, căn phải, đặt ở `x = min(ex, W - 12) - 10`, `y = ly - 9`, cắt còn 29 ký tự cộng `…` nếu dài hơn 30; chỉ hiện khi `phải - (độ dài ký tự * 6,1) > trái + 14`, với `trái = max(fx + T, 0)`. Nhánh Tái hiện luôn có nhãn: nếu không đủ chỗ căn phải thì vẽ căn trái, đậm (600), độ đục 0,95, ở `x = max(trái, fx) + 8`, cùng `y`.

Nút của nhánh: mỗi tháng riêng của `ops` (kẹp vào `[fork, end]`) là một nút, tức một nút cho mỗi thao tác (nhiều thao tác cùng tháng thì chung một nút); `ops` rỗng thì một nút tại `fork`. Đặt tại `(x(off + s), yAt(it, x))`.

### 7. Thẻ khi trỏ chuột

Thẻ `div.tl-card` hiện cạnh con trỏ (lệch 16 px; lật sang bên kia nếu tràn; luôn nằm ngoài vạch dọc, và không chui xuống thanh phát `.tl-play` hay thanh so sánh `.tl-bar`: xem hàm `place`), nền `rgba(14,19,32,.94)`, viền trắng 0,14, bo 8, cỡ 13, `pointer-events: none`. Nội dung theo phần tử đang trỏ (thuộc tính `data-k`). Tháng dưới con trỏ `tm = floor(t0 + x/ppm)` (cùng tháng với vạch dọc), với đường và đường giữa thì kẹp vào `[fork, end]` hoặc `[0, g.end]`.
- `line` (đường nhánh): tiêu đề là tháng dưới con trỏ, viết hoa chữ đầu (vd `Tháng 6 năm 1998`), dòng phụ là tên đầy đủ của nhánh; ba dòng chỉ số của nhánh đúng tháng đó (Số dân, Độ che phủ rừng, Diện tích cà phê, mục 12), mỗi dòng gồm giá trị (`3.656.760 người`, `40,4%`, `55.613 ha`) và dưới nó hiệu: Tái hiện so với số thật (`+58.512 người so với số thật`), nhánh khác so với Tái hiện (`−0,4 điểm % so với Tái hiện`, chỉ tính khi `base_rid` bằng đầu Tái hiện), kèm dòng `Số thật <giá trị>` khi có; chưa tải xong hoặc thiếu thì `—`. Rồi mục `Đang áp dụng`: chỉ các thao tác có `step <= tháng đó`, mới nhất trước (cùng tháng thì thao tác sau đứng trước), mỗi dòng `m/yyyy · text`, tối đa 4 rồi `và N thay đổi khác`; thao tác sau tháng đó không liệt kê. **Thẻ của Tái hiện** có thêm mục `Chấm theo mục tiêu` (SPEC D18c): mỗi mục tiêu của Bài một dòng `<nhãn>: đạt` hoặc `<nhãn>: chưa` (ví dụ `Số dân: đạt`, `Độ che phủ rừng: chưa`; `trượt` khi phần kiểm tra giữ lại trượt), lấy từ `pass.targets[].label` và `.mark` của `GET /api/bai`. Chân (chữ mờ): `Rẽ từ Lịch sử tháng <m/yyyy> · chạy tới <m/yyyy>` khi dòng không có cha trong cây (Tái hiện), `Rẽ từ nhánh <đoạn cuối tên cha> tháng <m/yyyy> · chạy tới <m/yyyy>` khi cha là một nhánh (nhánh rẽ từ Tái hiện: `Rẽ từ nhánh Tái hiện ...`). Cuối là một dòng mờ: nhánh không so được thì `compare_reason` (ví dụ `Không so được: khác số lần chạy.`), nhánh so được thì `Shift + bấm để so sánh`, Tái hiện thì không có dòng này.
- `base` (đường giữa, tên `Lịch sử`): tiêu đề là tháng dưới con trỏ, dòng phụ `Lịch sử`, ba dòng chỉ số là số đo được (không có hiệu); tháng sau phần niêm phong chỉ hiện `Đang niêm phong`; chân `Số đo được tới hết <năm>` (nhóm không có `g.main`: `Bắt đầu năm <năm>`); không có dòng nhắc so sánh.
- `node` (nút): tiêu đề `monthLabel(tháng, năm)` (vd `tháng 6 năm 1993`); mỗi dòng là `text` của một thao tác rơi đúng tháng đó; `ops` rỗng thì dòng là ngày của lần chạy. Tối đa 8 dòng rồi `và N thay đổi khác`.
- `end` (điểm cuối): tiêu đề `stopReasonText(r)` (`Chạy hết` / `Dừng ở <tháng>, điểm rẽ nhánh` / `Dừng ở <tháng>, kết quả phân tán quá rộng` / `Dừng ở <tháng>`), không dòng.
- Khi con trỏ đang ở trên đường, nút hay điểm cuối thì chỉ hiện thẻ riêng của nó, thẻ cắt lát (mục 12) ẩn; ở chỗ khác thì hiện thẻ cắt lát. Không bao giờ hiện hai thẻ cùng lúc.
Không bao giờ hiện mã lần chạy.

### 8. Chọn hai lần chạy để so sánh

- Shift + bấm (hoặc Ctrl/Cmd + bấm) lên nút, điểm cuối hoặc đường: chọn lần chạy đó; bấm lại thì bỏ chọn; chọn thêm khi đã đủ hai thì bỏ lựa chọn cũ nhất. Chỉ chọn được các nhánh cùng một nhóm (cùng `snapshot`; với một Bài là mọi nhánh): bấm nhánh của nhóm khác thì bắt đầu lại lựa chọn với nhánh đó. "Lịch sử" không có lần chạy nên không chọn được; nhánh Tái hiện là mốc so (đứng trước khi so, `order2`).
- Nhánh được chọn có thêm một nét trắng đục 0,5 rộng 6 (đường giữa rộng 7) dưới lõi.
- Thanh `div.tl-bar` nổi giữa đáy màn (cách đáy 14, bo 10, nền `rgba(14,19,32,.96)`), chỉ hiện khi đã chọn:
  - một lần chọn: `Đã chọn 1` + chữ mờ `Chọn thêm một nhánh` + nút `Bỏ chọn`;
  - hai lần chọn: `So <tên B> với <tên A>` (tên đầy đủ của nhánh; cắt bằng dấu ba chấm), nút `Đổi chỗ`, nút chính `So sánh` (mở `#/bai/<mã>/ket-qua/${A.rid}/${B.rid}`), nút `Bỏ chọn`.
  - Thứ tự A/B (`order2`): Tái hiện trước. Hai nhánh: nếu một nhánh là tổ tiên (đi ngược chuỗi cha) của nhánh kia thì tổ tiên đứng trước; không thì ít thao tác hơn trước (thiếu `ops` tính là 0); rồi `ts` nhỏ hơn. `Đổi chỗ` đảo lại.
- Bấm thường (không Shift) vẫn mở Kết quả như cũ.

### 9. Kéo, cuộn, bấm

- Kéo (con trỏ nhấn rồi di quá 4 px): đổi `t0` theo `dx/ppm` và `scrollTop` theo `dy` (kéo cả hai chiều), con trỏ thành "nắm". Dùng `setPointerCapture` trên `div.tl`; chỉ bắt đầu kéo khi điểm nhấn nằm trong một `<svg>` (không cướp thanh cuộn).
- Bấm (nhấn rồi thả, di dưới 4 px) lên nút, điểm cuối hoặc đường nhánh: `location.hash = url` (có Shift/Ctrl/Cmd thì chọn so sánh, mục 8). Quyết định ở `pointerup` theo phần tử lúc nhấn (vì `click` đã bị bắt về `div.tl`). Đường giữa không mở gì.
- Cuộn chuột: phóng thu theo trục thời gian, neo ở con trỏ: `ppm' = clamp(ppm * exp(-deltaY * 0.0016), ppm_vừa_khung * 0.35, 80)`, `t0' = (t0 + x/ppm) - x/ppm'`. `deltaX` lớn hơn `deltaY` thì trượt ngang. `preventDefault` (listener không thụ động). Cuộn dọc dùng thanh cuộn hoặc kéo.
- Giới hạn trượt: `t0` trong `[tMin - (W-120)/ppm, tMax - 120/ppm]`, để luôn còn thấy nội dung.
- Nhấp đúp: về lại vừa khung và cuộn dọc về đầu. Đổi cỡ cửa sổ: vẽ lại (bỏ lắng nghe qua `S.cleanup`).

### 10. Trường hợp biên

- Bài chưa có nhánh nào đã chạy và `/main` không tải được (hoặc không có dòng nào sau khi lọc nhánh ẩn mà cũng không có "Lịch sử"): một dòng căn giữa `Chưa có nhánh nào chạy xong.` (lớp `.tl-empty`), không trục, không bộ phát; thanh công cụ (ô chọn Bài) vẫn hiện. Có `/main` thì vẫn vẽ "Lịch sử" (`tlEmptyGroup`).
- Chỉ có Tái hiện: một nhóm với đường giữa "Lịch sử", nhánh Tái hiện và các nút của nó, không nhánh khác.
- Cha mất, cha ẩn, `parent = main`: gắn vào đường giữa (cha ẩn thì nối lên tổ tiên còn hiện). Vòng cha: bỏ cha. Nhóm không có `g.main`: đường giữa chấm mờ (chỉ số của dòng "Lịch sử" là `—`, nhánh không có hiệu).
- `ops` rỗng (lần chạy cũ mất file đầu vào): một nút tại `fork`, thẻ hiện ngày; ở thẻ cắt lát tên dòng là tên nhánh.
- Lần chạy không có `snapshot`: nhóm `?`.
- Bài lưu trữ (Kiểm chứng): cây vẫn vẽ, nhưng không có nút `⋯` và không có menu bấm phải.
- Nhánh dựng từ dữ liệu cũ mà không dựng lại được biểu mẫu: menu có mục `Rẽ nhánh từ đây` mờ, dòng phụ `Thiếu dữ liệu nhập`.
- Chuỗi số liệu ngắn hơn tháng dừng (ví dụ dừng tháng 101, điểm cuối cùng ở tháng 96): giữ giá trị cuối tới 12 tháng sau điểm cuối, quá nữa thì `—`.

### 11. Cắt lát theo chiều dọc

- Mỗi năm là một lát (dải nền xen kẽ, mục 4). Trỏ chuột ở đâu trong khung (kể cả trên trục) thì có vạch dọc tại đầu tháng dưới con trỏ: nét trắng đục 0,6 rộng 1, ánh rộng 6 đục 0,1, cộng ô nền của đúng tháng đó (rộng `ppm`, trắng đục 0,05). Vạch nằm trong `curG`, một nhóm riêng, không vẽ lại khi trỏ (chỉ đổi thuộc tính), chỉ vẽ lại theo `draw()` khi kéo, phóng, phát. Trên trục có nhãn nhỏ `m/yyyy` (bo 5, nền `#0e1320`) ngay trên vạch, kẹp trong khung.
- Tháng của vạch tính từ tháng 1 của năm sớm nhất `Y0` (cùng trục chung), một dòng sống ở tháng `m` khi `g.off + fork <= m <= g.off + end` (đầu tháng, hai đầu đều tính, nên vạch đặt đúng lên nút rẽ và nút cuối); đường giữa sống khi `0 <= m - g.off <= g.end`.
- Nhóm của lát là nhóm dưới con trỏ theo chiều dọc (theo `g.top`, `g.h` và `scrollTop`); con trỏ ở trục hoặc khoảng trống thì giữ nhóm cũ. Khi chưa từng trỏ vào nhóm nào (đang phát bằng cách bấm nút), lấy nhóm có nhiều dòng sống nhất ở tháng đó.
- Đang hiện dần (`P < tMax`), con trỏ ở sau đầu phát thì không hiện vạch và thẻ (phần chưa mọc).

### 12. Thẻ cắt lát và số liệu

- `div.tl-card.tl-slice`, rộng tối đa 520. Tiêu đề: tháng của vạch (`Tháng 2 năm 1999`), dưới đó chữ mờ `<vùng> · bắt đầu <năm>`, rồi bảng: cột tên dòng (chấm màu của nhánh, hoặc `#ffe4ad` cho "Lịch sử"; tên `Lịch sử` hoặc `lastSeg(tên nhánh)`, không có thì ngày chạy; cắt bằng dấu ba chấm ở 170 px) và ba cột `Số dân (người)`, `Độ che phủ rừng`, `Diện tích cà phê (ha)`. Mỗi ô là giá trị (trắng) và dưới nó, với nhánh, hiệu (Tái hiện so với số thật, nhánh khác so với Tái hiện; `+58.512 người`, `−0,18 điểm %`, `+25.059 ha`), nhỏ cỡ 11, xanh nhạt `#8fb4f2` khi dương, cam `#f0a07a` khi âm, mờ khi 0. Dòng "Lịch sử" không có hiệu (và là `Đang niêm phong` ở phần niêm phong). "Lịch sử" luôn đứng đầu nếu còn sống; nhánh theo thứ tự `g.order` (cha trước con); tối đa `SLICE_ROWS = 8` dòng, còn lại là một dòng chân `và N nhánh khác`. Không có dòng nào sống ở tháng đó thì không hiện thẻ.
- Vị trí: bên phải con trỏ, lệch 16; tràn thì sang bên trái vạch (hàm `place`), nên không đè lên vạch. Khi theo đầu phát mà không có con trỏ thì đặt sát đỉnh khung.
- Số liệu: mỗi lần chạy lấy lười ba chuỗi `p50` (`IND`), tối đa 6 yêu cầu cùng lúc, ngăn xếp (yêu cầu mới nhất lấy trước), giữ trong bộ nhớ của lần mở màn (`sdata`). Chỉ hỏi những lần chạy đang hiện trong thẻ cộng đầu Tái hiện (mốc so của nhóm). Chưa tải hoặc lỗi hoặc ngoài khoảng thì `—`; khi một chuỗi về thì thẻ đang hiện vẽ lại (`refresh`, qua `requestAnimationFrame`).
- Giá trị tại tháng `mi = m - g.off`: nội suy tuyến tính giữa hai điểm của `steps` (`tlInterp`). Mốc so của nhóm: lần chạy ở đầu nhánh Tái hiện (`g.hist`). Hiệu = giá trị nhánh trừ giá trị Tái hiện cùng tháng (Tái hiện: trừ số thật, `mainVal`).
- Định dạng kiểu Việt: dấu chấm hàng nghìn, dấu phẩy thập phân, qua `nf()` và `pct()` của `util.js` (số dân và diện tích làm tròn nguyên; độ che phủ một chữ số thập phân; hiệu độ che phủ tính bằng điểm %, một chữ số khi từ 1 điểm trở lên, hai chữ số khi nhỏ hơn; dấu trừ là `−`).

### 13. Phát và thanh thời gian

- Bộ phát `div.tl-play` giữa đáy (nền như thanh so sánh): nút `Phát` / `Dừng`, thanh kéo (`input[type=range]`, từng tháng từ `tMin` tới `tMax`, nhãn `Thời điểm`) và năm hiện tại bên phải (`1997`).
- Đầu phát `P` là một số tháng trên trục chung. `P = tMax` nghĩa là hiện đủ (không cắt gì, trạng thái ban đầu). Ngược lại lớp `layer` bị cắt bằng `clip-path: url(#tl-clip)`, trong đó `clipPath` chứa một `rect` từ `x = -50` rộng `xOf(P) + 50`. Vì cắt cả lớp, mỗi nhánh rẽ ra đúng khi đầu phát tới tháng rẽ của nó, đường cong và nút hiện dần theo `x`; vùng bắt chuột cũng bị cắt nên không trỏ được vào phần chưa hiện. Tên nhóm nằm ngoài `layer` nên luôn hiện. Đổi `P` chỉ đổi chiều rộng của `rect` (một thuộc tính), không vẽ lại.
- `Phát`: nếu đã hiện đủ thì bắt đầu lại từ `tMin`, không thì tiếp tục từ chỗ dừng. Vòng `requestAnimationFrame`: `P += dt * TLN.SPEED` (`dt` tối đa 0,1 giây), tức 1 năm mỗi 0,6 giây; tới `tMax` thì tự dừng, hiện đủ, ẩn vạch và thẻ cắt lát. `Dừng` giữ nguyên chỗ đang tới. Chỉ có vòng này (và các lần vẽ lại do kéo, cuộn) dùng `requestAnimationFrame`; không phát thì không có vòng nào chạy.
- Vạch dọc và thẻ cắt lát đi theo đầu phát (tháng `floor(P)`) khi đang phát, đang kéo thanh, hoặc đang hiện dần mà con trỏ không ở trong khung. Đang phát mà trỏ vào đường hoặc nút thì vẫn hiện thẻ riêng của nó.
- Tự cuộn ngang theo đầu phát khi phóng to: nếu `xOf(P) > W - 90` thì `t0 = P - (W - 90)/ppm`; nếu `xOf(P) < 0` thì `t0 = P - 60/ppm` (rồi kẹp bằng `clampView`); cảnh vừa khung không bao giờ phải cuộn.
- Kéo thanh (hoặc bấm vào thanh, hoặc phím mũi tên): dừng phát, đặt `P` theo giá trị, vạch theo đầu phát; thả ra ở cuối thì ẩn vạch, thả ở giữa thì vạch và thẻ ở lại chỗ đầu phát. Muốn hiện lại đủ thì kéo thanh về cuối hoặc bấm `Phát` cho tới hết.
- `prefers-reduced-motion: reduce`: bấm `Phát` không chạy hoạt hình mà nhảy ngay tới cuối (hiện đủ); thanh kéo vẫn dùng được và nhảy ngay.
- Vẫn giữ: kéo trượt, cuộn phóng theo con trỏ, nhấp đúp về vừa khung (không đổi `P`; nhấp đúp lên bộ phát hoặc thanh so sánh thì không làm gì), thẻ khi trỏ vào nút, bấm mở Kết quả, Shift + bấm chọn so sánh và thanh đáy. Cuộn chuột hoặc nhấp trên bộ phát và thanh so sánh không phóng hay cuộn đồ thị.


**Tránh thanh đáy** (`place` trong `view_tree.js`): sau khi đặt cạnh con trỏ và lật khi tràn, lấy các thanh đang hiện (`.tl-play`, và `.tl-bar` khi không `hidden`) có khoảng ngang chồng với thẻ (đệm 4 px); nếu đáy thẻ vượt mép trên của thanh (đệm 6 px) thì thử đặt thẻ phía trên con trỏ (`y = max(4, my - h - 16)`); nếu vẫn chạm thì dời sang cạnh thanh (bên phải rồi bên trái, còn chỗ thì lấy); cuối cùng đặt ngay trên mép thanh thấp nhất (`y >= 4`). Đã đo trên dữ liệu giả: trỏ 90 điểm trên các đường khi thanh so sánh hiện thì trước khi sửa 16 thẻ chồng lên thanh, sau khi sửa 0.

**Phím trên thanh thời gian**: `scrubbing` chỉ bật bởi chuột bấm xuống thanh hoặc phím mũi tên, Page Up/Down, Home, End (không bật khi Tab). Tắt khi thả chuột bất cứ đâu (`pointerup` trên cửa sổ), thả phím, `change` hoặc mất tiêu điểm (`blur`), nên bấm Tab ra khỏi thanh không làm kẹt trạng thái kéo. Listener `pointerup` của cửa sổ được gỡ trong `S.cleanup`.

### 14. Bản 7: đường giữa là "Lịch sử", nhánh sát nó là "Tái hiện" (SPEC D18a-D18c)

Hợp đồng dữ liệu ở `docs/BAI.md` §3a, §5b, §6-§8. `viewTree` đọc song song `GET /api/bai/<id>` và `GET /api/bai/<id>/main`. Tên cố định: `MAIN_NAME = "Lịch sử"`, `HISTORY_NAME = "Tái hiện"` (`app.js`, khớp `bai.MAIN_NAME`, `bai.HISTORY_NAME`); `lastSeg` (`app.js`) tách đoạn cuối của tên nhánh theo " › ".

- **Đường giữa = `main` (số thật), tên "Lịch sử":** `tlRows` bỏ `main` (không có lần chạy); `tlBuild` không còn nhóm `bases`. Nhóm của Bài (`region`, `year` = năm bắt đầu) nhận `g.main` (dữ liệu `/main`; điểm có `p.holdout` không có số bị bỏ khỏi chuỗi), `g.sealStep = (sealed_from − g.year) × 12`, `g.end = max(g.end, (last_year − g.year + 1) × 12)`: **trục kéo tới năm cuối của main, kể cả năm niêm phong** (2019). Bài chưa có nhánh nào vẫn vẽ được main nhờ `tlEmptyGroup`. Nhóm không khớp Bài (ví dụ Bài "Kiểm chứng" nhiều năm bắt đầu) không có main: vẽ chấm đứt như cũ.
- **Vẽ:** sáng (ba lớp glow/mid/core như cũ, màu `BASE`) từ đầu tới `sealStep`; phần niêm phong (từ `sealStep` tới `end`) mờ, nét đứt `7 6`, độ trong 0,3, có vạch ngang chia và nhãn **"Đang niêm phong"** ở giữa (khi rộng hơn 120 px); nút cuối mờ. Nhãn "Lịch sử" cạnh điểm đầu. Chấm "⋯" cuối đường mở menu của "Lịch sử".
- **"Tái hiện" là nhánh đầu sát đường giữa:** `tlBuild` xếp `role === 'history'` trước ở cùng độ sâu (`rank`), nên nó nhận làn 1 bên trên; các nhánh "Nếu…" rẽ từ nó (cha là dòng Tái hiện) hoặc từ nhánh khác. Nhãn tên của Tái hiện luôn hiện trên đường của nó (mục 6). Nhánh cũ chuyển từ bản trước có tên "Không nhập gì" hoặc "Gốc (lần chạy khác)" đã bị ẩn khi nâng Bài; các nhánh cũ khác vẫn hiện nhưng không thuộc dòng Tái hiện (không rẽ, không so được). Giữ nguyên: cắt lát theo năm, phát, Shift + bấm để so sánh (Tái hiện luôn đứng trước khi so; "Lịch sử" không chọn được), rẽ lồng nhau.
- **Tên nhánh trên đường:** máy chủ tự đặt tên nhánh rẽ (`B.auto_branch_name`): "Nếu <thay đổi đầu tiên> · từ <năm>"; nhiều thay đổi "Nếu <đầu tiên> và N thay đổi khác · từ <năm>"; rẽ tiếp "<tên cha> › <thay đổi> · từ <năm>"; tối đa 80 ký tự (bỏ bớt đoạn đầu của tên cha, thay bằng "…"). Người dùng đổi tên được. Đường, thẻ cắt lát chỉ hiện `lastSeg(name)` (JS) = `B.last_segment`; dòng phụ của thẻ đường và thanh so sánh ghi tên đầy đủ. Chân thẻ ghi đoạn cuối tên cha.
- **Số trên thẻ:** `mainVal(g, k, m)` nội suy tuyến tính theo tháng giữa các điểm cuối năm (`tlInterp`); tháng sau `sealStep` trả cờ niêm phong và không có số. `indAt` trả `{v, dv, vs, real}`: dòng "Lịch sử" chỉ có số thật; Tái hiện có chênh **so với số thật**; nhánh khác có chênh **so với Tái hiện** (`baseVal` = `g.hist`) và **chỉ khi `r.base_rid` bằng đầu Tái hiện** (máy chủ đã kiểm cùng điểm bắt đầu, số lần chạy, mô hình, bộ tham số; không thì không có chênh). Thẻ đường và thẻ cắt lát ghi thêm "Số thật …" cho mỗi chỉ số của nhánh; rê vào phần niêm phong của main chỉ thấy "Đang niêm phong" (thẻ đường và dòng của thẻ cắt lát), không có số.
- **Thẻ của Tái hiện:** thêm mục **"Chấm theo mục tiêu"** (`c.sec2`): mỗi mục tiêu một dòng `<nhãn>: đạt` / `<nhãn>: chưa` (hoặc `trượt`) từ `bd.pass.targets` (`label`, `mark`; BAI.md §7). Chưa có file pass thì mọi dòng là `chưa`.
- **Nhánh không so được:** `compare_reason` thay cho dòng nhắc "Shift + bấm để so sánh" ở thẻ; bấm thường không mở Kết quả (`url` rỗng).
- **Menu (`openMenu`):** đường "Lịch sử": tiêu đề "Lịch sử" và một mục, **"Chạy Tái hiện"** (Bài chưa có) hoặc **"Chạy lại Tái hiện"** (gửi `POST .../history {replace: true}`, rồi sang màn Chạy). Nhánh Tái hiện: **"Rẽ nhánh từ đây"** và **"Chạy lại Tái hiện"**, không có Đổi tên, Ẩn, Xoá. Nhánh thường: "Rẽ nhánh từ đây", "Đổi tên", "Ẩn" (đã ẩn: "Hiện lại", "Xoá hẳn"). Nhánh cũ đã ẩn khi nâng Bài chỉ hiện khi bật "Hiện nhánh đã ẩn".
- **Chưa pass:** thanh công cụ có nhãn "Mô hình chưa pass." (`PASS_MSG`; thêm "· chế độ phát triển" khi bật). Mục "Rẽ nhánh từ đây" trong menu mờ kèm lý do theo thứ tự: "Thiếu dữ liệu nhập", "Chỉ rẽ nhánh được từ Tái hiện", "Mô hình chưa pass." (bỏ qua điều cuối khi bật chế độ phát triển). Chế độ phát triển: thẻ cây và thẻ cắt lát có dấu **"mô hình chưa pass"** (`devMark()`) cạnh tên nhánh/Bài. **Ngoài chế độ phát triển chưa có dấu từng con số** (chỉ có nhãn chung ở thanh công cụ; user sẽ xác nhận sau, không tự thêm).
- **Địa chỉ Kết quả:** nhánh thường `ket-qua/<đầu Tái hiện>/<lần chạy>` (`compare_base`); Tái hiện `ket-qua/main/<lần chạy>`.
- **Ảnh chụp:** `ui/screenshots/main_shots.py` (máy chủ thật khởi động với `--dev`): `main_sealed.png`, `main_hover_real.png`, `main_hover_sealed.png`, `history_slice.png`, `fork_greyed.png`, `dev_toggle.png`, `dev_marks.png`, `dev_results_vs_real.png`, `dev_results.png`. Các tập lệnh chỉ đọc, cổng lấy từ `WSIM_PORT`; chụp lại sau khi chạy dữ liệu thật. `timeline_shots.py` và `bai_shots.py` dùng dữ liệu giả chèn qua `page.route` (`bai_fixture`; mục "Kiểm tra" 5), chưa có nhánh Tái hiện.

## Kết quả

- `ui/static/view_tree.js`: toàn bộ màn (viết lại hoàn toàn ở bản 2; giữ hàm `stopReasonText`; bản 3 thêm cắt lát, thẻ chỉ số, bộ phát; hình học đường cong không đổi).
- `ui/helpers.py`: `describe_op`, `ops_of`, `describe_compiled` dùng lại `describe_op`, `run_row` có trường `ops` (và, từ bản 5, `fork_step`, `bai_pending`). Phần tìm kiếm và quả địa cầu không đụng tới.
- `ui/tests/test_ui.py`: `test_ops_of_lists_every_operation`, `test_run_rows_carry_ops`; `JobTests.test_no_base_run_is_refused`.
- Bản 7: `ui/static/view_tree.js`, `ui/static/app.js` (`MAIN_NAME`, `HISTORY_NAME`, `lastSeg`) cho tên, nhãn Tái hiện, thẻ, menu, `compare_reason`; `ui/bai.py` (`auto_branch_name`, `last_segment`, `default_compare`) cho tên tự đặt và nhánh để so; `ui/realdata.py` (`read_pass`: `label`, `mark`) cho mục "Chấm theo mục tiêu".
- `ui/static/app.css`: các luật `.tl*` nằm ở cuối file (đoạn bắt đầu bằng `/* timeline */`, `.tl-ch2`, `.tl-bar` và nút trong thanh, rồi đoạn "thẻ chỉ số theo tháng, thẻ cắt lát, bộ phát" của bản 3). `.tl-bar` đã dời lên `bottom: 62px` để nhường chỗ bộ phát. Bản 3 không đụng `index.html`, `app.js`, `helpers.py`, `server.py` (phần `helpers.py` của bản 2 nằm ở dòng trên).
- `ui/screenshots/timeline_shots.py`: kịch bản chụp (Playwright + Edge). Dữ liệu thật lấy từ Bài `... bắt đầu 1991` của máy chủ; dữ liệu giả là một Bài giả dựng bằng `bai_fixture(runs)` và chèn qua `page.route` cho `**/api/bai` và `**/api/bai/<mã>`.
- `ui/screenshots/timeline*.png`: ảnh chụp (bản 3 thêm `timeline_slice` thẻ cắt lát trên dữ liệu thật, `timeline_linecard` thẻ của đường, `timeline_play_mid`, `timeline_play_end`, `timeline_scrub`, `timeline_many_slice`, `timeline_many_linecard`): `timeline` (dữ liệu thật), `timeline_hover` (thẻ), `timeline_zoom` (phóng to, kéo), `timeline_reset` (nhấp đúp), `timeline_compare1`, `timeline_compare` (chọn một, chọn hai), `timeline_longcard` (thẻ 11 thao tác: 8 dòng + `và 3 thay đổi khác`), `timeline_many` và `timeline_many2` (26 nhánh, cuộn dọc), `timeline_card_bottom` (thẻ khi trỏ gần đáy, thanh so sánh đang hiện: thẻ nằm trên con trỏ, không chui xuống thanh), `timeline_empty`, `timeline_base_only`. Bản 5 chụp lại toàn bộ theo Bài.

## Kiểm tra

1. Chạy máy chủ: `python ui/server.py --port 8768` (không dừng các máy chủ ở 8765–8767).
2. Test: `python -m pytest ui/tests pipeline/tests/test_globe.py -q` (mong đợi: tất cả đạt, có thể 1 bỏ qua nếu python hệ thống không có shapely; số đạt tăng khi `ui/tests` thêm test).
3. Chụp màn hình bằng kịch bản (khuyên dùng, vì chờ được dữ liệu và trỏ chuột được): `WSIM_PORT=8771 python ui/screenshots/timeline_shots.py` (máy chủ phải có sẵn Bài `... bắt đầu 1991`, tức đã chạy `python -m ui.bai migrate` hoặc khởi động máy chủ). Các tập lệnh trong `ui/screenshots/` (`timeline_shots.py`, `bai_shots.py`, `main_shots.py`) chỉ đọc, nhắm vào máy chủ đang chạy ở cổng `WSIM_PORT`; `main_shots.py` cần máy chủ khởi động với `--dev`. Chụp lại ảnh sau khi chạy dữ liệu thật. `timeline_shots.py` mong đợi in `ok <tên>.png` cho 19 ảnh, một dòng `thẻ chồng lên thanh: không`, một dòng `reduced motion (nút, số lớp bị cắt): ['Phát', 0]` và `page errors: none`. Kịch bản còn: trỏ vào chỗ trống (thẻ cắt lát), trỏ lên một đường (thẻ của đường), bấm `Phát` rồi chụp lúc 4,2 giây (giữa chừng) và khi nút về `Phát` (cuối), bấm vào thanh thời gian, và mở trang với `reduced_motion="reduce"` để kiểm tra `Phát` nhảy tới cuối. Với dữ liệu giả (`fixture_many` rồi `bai_fixture`), `page.route("**/api/series*")` sinh chuỗi giả cho từng lần chạy (`fake_series`), `page.route("**/api/bai")` và `page.route("**/api/bai/<mã giả>")` trả danh sách Bài và Bài giả, chỉ trong trình duyệt thử. Kịch bản mở Edge (`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`, `headless=True`, cửa sổ 1366x900) qua Playwright, đặt `localStorage['wsim.bai']`, tải `http://127.0.0.1:<cổng>/#/bai/<mã>/nhanh`, chờ `.tl-svg` hoặc `.tl-empty`, chụp.
4. Lệnh `msedge` trực tiếp, nếu cần: `"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --headless=new --disable-gpu --hide-scrollbars --user-data-dir=<thư mục tạm> --window-size=1366,900 --timeout=5000 --screenshot=<đường dẫn.png> http://127.0.0.1:8768/#/bai/<mã Bài>/nhanh`. Chụp ngay khi trang tải xong nên có thể chỉ thấy "Đang tải" (API chậm); thêm `--virtual-time-budget=...` đã thử và làm trình duyệt treo ở máy này, nên không dùng. Dùng kịch bản Playwright thay thế.
5. Dữ liệu giả nhiều nhánh: hàm `fixture_many()` trong `timeline_shots.py`, sinh bằng `random.Random(7)`, 26 nhánh (nhánh trực tiếp từ đường giữa và nhánh con) trong `REG.TAY_NGUYEN@1991` (rẽ ngẫu nhiên tháng 2–110, dài 14–90 tháng, 35% là nhánh con của một nhánh có trước, 1–3 thao tác mỗi nhánh từ 5 tên biến), cộng một nhánh có cha không tồn tại (`lost`, nối vào đường giữa). Nhóm 1999 của bản 3 đã bỏ vì một Bài chỉ có một điểm bắt đầu. Dữ liệu giả có sẵn trường `ops` (hàm `mk_ops`); nhánh thứ 4 có 11 thao tác để thử thẻ cắt ở 8 dòng. `bai_fixture(runs)` đổi danh sách lần chạy thành Bài giả (`main` "Lịch sử" không có lần chạy; lần chạy gốc của dữ liệu cũ thành một nhánh giả vai trò cũ; mỗi lần chạy còn lại một nhánh, mã nhánh = mã lần chạy; chưa có nhánh Tái hiện, mô hình chưa pass). Hình dạng giả này chưa theo sát dữ liệu thật hiện hành; cập nhật cùng lúc chụp lại ảnh, chèn bằng `page.route` chỉ trong trình duyệt thử, không ghi vào kho mã, `bai/` hay `runs/`.
6. Cần nhìn (bản 3): dải nền năm xen kẽ sáng tối, vạch dọc dính tháng kèm nhãn `m/yyyy` trên trục, thẻ cắt lát có tới 8 dòng cộng `và N nhánh khác`, không đè lên vạch (lật sang trái khi sát mép phải), thẻ của đường có tháng ở tiêu đề, ba chỉ số kèm hiệu, mục `Đang áp dụng` chỉ có thao tác đã tới, không có dòng `Dừng ở …, điểm rẽ nhánh`; khi phát giữa chừng chỉ phần bên trái đầu phát hiện, vạch đi theo, nhóm nhánh rẽ đúng tháng; hết phát thì mọi thứ hiện đủ và nút về `Phát`.
7. Cần nhìn (bản 2): đường giữa vàng cam sáng, nhánh có sắc lạnh xen kẽ trên dưới, nút sáng tại các điểm nhập, thẻ hiện đúng chữ khi trỏ, phóng to hiện nhãn tháng, nhấp đúp trở về cảnh đầu, màn trống chỉ một dòng, Shift + bấm hai nhánh thì hiện thanh `So sánh` ở đáy.
8. Cần nhìn (bản 7): đường giữa ghi "Lịch sử", nhánh Tái hiện sát nó và luôn có nhãn tên, nhánh "Nếu …" chỉ ghi đoạn cuối tên, thẻ Tái hiện có mục "Chấm theo mục tiêu", thẻ nhánh không so được ghi lý do thay cho "Shift + bấm để so sánh", menu "Lịch sử" có "Chạy Tái hiện" hoặc "Chạy lại Tái hiện".
9. Test của bản 7 (chỉ tên): `ui/tests/test_bai_main.py` (`PassFileTests` gồm `overall` tính trên mục tiêu của Bài và điều kiện hai dấu vân tay, `MigrateV2Tests`, `GatingTests` gồm cổng nhập thêm, `RoleBranchTests` gồm chạy lại thay thế, `CompareBaseTests`, `ParentRunRulesTests`, `NamesTests`, `AutoNameTests`, `NeverOpensSealedStoreTests`), `ui/tests/test_bai.py` (test dừng giữa chừng khi nâng Bài và khi gom lần chạy), `ui/tests/test_history_inputs.py` (nhãn "Theo lịch sử"), `ui/tests/test_ui.py` (`JobTests.test_no_base_run_is_refused`), `calibration/tests/test_sealed_refs.py`.

## Lưu ý

- Khi rất nhiều nhánh rẽ cùng thời điểm, các nhánh sau phải cắt ngang đường khác để đến làn trống (xem `loose`); nhánh con cùng rẽ một lúc tạo bó đường cong chồng gần nhau. Kết quả vẫn đọc được với 26 nhánh nhưng không hoàn toàn không cắt nhau.
- Chọn so sánh cần phím Shift (trên cảm ứng chưa có cách chọn); nút và đường chưa dùng được bằng bàn phím (chỉ chuột, cảm ứng qua pointer events). Chưa có ảnh chụp kiểm tra cảm ứng.
- `GET /api/bai/<mã>` chậm (khoảng 1 đến 1,5 giây): màn hiện "Đang tải" trong lúc chờ.
- Nhãn của nhiều nhánh chuyển từ dữ liệu cũ na ná nhau (tên lấy từ mô tả thao tác, trùng thì thêm ngày giờ); đổi tên bằng menu hoặc phân biệt bằng thẻ khi trỏ. Ở thẻ cắt lát các dòng có cùng nhãn chỉ khác nhau bằng chấm màu và số liệu. Nhánh mới tạo có tên tự đặt (đoạn cuối trên đường) nên ít trùng.
- Ngoài chế độ phát triển, màn Nhánh chỉ có nhãn chung "Mô hình chưa pass." ở thanh công cụ; chưa có dấu cạnh từng con số (chờ user xác nhận).
- Nhánh cũ nằm ngoài dòng của Tái hiện không so được (thẻ ghi lý do, bấm thường không mở Kết quả).
- Thẻ cắt lát chỉ hiện 8 dòng đầu theo thứ tự cha trước con; khi nhiều nhánh sống cùng lúc, các nhánh còn lại nằm ở dòng `và N nhánh khác`.
- Chuỗi số liệu lấy theo năm nên giữa hai điểm là nội suy tuyến tính, không phải số thật theo từng tháng; chuỗi ngắn hơn tháng dừng chỉ giữ giá trị cuối tới 12 tháng. Mỗi lần mở màn tải lại chuỗi (tối đa ba yêu cầu cho mỗi lần chạy đang hiện).
- Vạch dọc nằm ở đầu tháng nên lệch tối đa một tháng so với đầu phát (đường cắt mượt theo `P`, vạch theo `floor(P)`); khi phóng to nhiều, độ lệch thấy được.
- Thanh thời gian và nút phát chưa có phím tắt riêng ngoài phím của ô chọn mặc định; chưa thử trên cảm ứng.
