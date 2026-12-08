# Bài và nhánh theo Git: hợp đồng (bản 0.4, 2026-12-08, SPEC D18, D18a, D18b, D18c, D21)

**Bản 0.4 (user chốt 2026-12-08, SPEC D18a, D18b, D18c):** `main` là **dòng số thật** (số đo được theo năm) tên **"Lịch sử"**, không phải một lần chạy. Nhánh đầu tiên rẽ từ nó là **"Tái hiện"** (nạp số thật làm đầu vào; luôn tồn tại; là nhánh để train mô hình). Nhánh mốc riêng của bản 0.2 đã bỏ hẳn: tác động của một nhánh luôn là nhánh "Nếu…" trừ "Tái hiện". Rẽ nhánh phản thực tế chỉ được từ "Tái hiện" và con cháu của nó, và chỉ khi mô hình **pass**; nhánh rẽ có tên tự đặt "Nếu <thay đổi đầu tiên> · từ <năm>" (§5b). Mã của hợp đồng này nằm ở `ui/bai.py` (hằng `MAIN_NAME`, `HISTORY_NAME`). Xem §6 (Lịch sử và Tái hiện), §7 (file pass), §8 (luật chặn và chế độ phát triển), §3a (nâng Bài cũ lên 0.3).

Đây là hợp đồng. Bản cài đặt chi tiết (định dạng file có ví dụ, quy tắc chuyển dữ liệu, ví dụ API, luồng giao diện, kiểm tra) nằm ở `docs/BAI-UI.md`; mã ở `ui/bai.py`.

## 1. Ánh xạ Git → World-Sim

| Git | World-Sim | Ghi chú |
|---|---|---|
| repo | **Bài** | Một thử nghiệm độc lập: tên, phạm vi, năm bắt đầu, chế độ |
| `main` | **"Lịch sử"** (`B.MAIN_NAME`): dòng số đo được theo năm, không phải lần chạy (`kind: "history"`, `head: null`) | Tạo cùng Bài, không chạy gì. Chỉ đọc; không đổi tên, ẩn, xoá được |
| nhánh đầu tiên rẽ từ `main` | **"Tái hiện"** (`refs.history_branch`, `B.HISTORY_NAME`) | Ảnh chụp bắt đầu + đầu vào số thật; tạo và chạy tự động khi tạo Bài; không đổi tên, ẩn, xoá được. Bài chuyển từ dữ liệu cũ có thể chưa có (menu "Lịch sử": "Chạy Tái hiện") |
| nhánh rẽ phản thực tế | nhánh **"Nếu…"** | Rẽ từ "Tái hiện" hoặc con cháu của nó; tên tự đặt (§5b), đổi tên được. Tác động = nhánh này − "Tái hiện". Không còn nhánh mốc riêng |
| commit | Một lần chạy (`runs/<run_id>`) | `run_id` là mã băm nội dung, như cũ. Cha là `from_run` (`null` với main) |
| object store | `runs/` | Dùng chung cho mọi bài. Một lần chạy có thể nằm trong nhiều bài |
| branch / ref | Nhánh có tên | Trỏ tới commit mới nhất của nhánh |
| `commit` trên nhánh | "Nhập thêm" (chỉ trên nhánh thuộc dòng của "Tái hiện", không phải chính "Tái hiện" và không phải "Lịch sử"; §8) | Commit mới có cha là đầu nhánh, rồi ref nhánh trỏ sang commit mới |
| `checkout -b` từ một commit | "Rẽ nhánh từ đây" | Nhánh mới từ commit X, tại tháng k |
| `log` | Dòng thời gian (trang Nhánh) | |
| `diff` | So sánh (D16) | |
| `branch -d` | Ẩn nhánh | Khôi phục được. Xoá thật phải xác nhận, và chỉ xoá ref, không xoá `runs/` |
| `merge` | **Không có** | Hai thế giới không gộp được |
| `cherry-pick` | "Chép tác động" (làm sau) | Chép thao tác của nhánh A sang nhánh B, tạo commit mới |

## 2. Lưu trữ (`bai/<bai_id>/`)

Mọi file JSON đều ghi theo kiểu nguyên tử: ghi ra file tạm có tên riêng (tiến trình, số ngẫu nhiên) rồi đổi tên; trên Windows, đổi tên bị `PermissionError` (file đang được mở) thì thử lại vài lần ngắn.

**Khoá ghi (bản 0.3).** Mọi thao tác ghi vào `bai/` (kể cả đọc `refs.json` để ghi và `migrate`) nằm trong một khoá hai tầng: khoá luồng trong tiến trình và file khoá `bai/.lock` giữa các tiến trình. File khoá tạo kiểu `O_EXCL`; chờ tối đa 60 giây (rồi báo `Bài đang được máy khác ghi, hãy thử lại sau ít giây.`, mã 409); khoá cũ hơn 120 giây coi là của tiến trình đã chết và bị phá. Đọc `bai.json`/`refs.json` cũng qua khoá (không thấy hai file lệch nhau giữa hai lần ghi). Thứ tự ghi khi một lần chạy vào Bài: **`refs.json` trước, `log.jsonl` và runmeta sau**, nên dừng giữa chừng thì ref vẫn có và lần chuyển sau gom phần thiếu.

**`bai.json`**
```
{schema: "wsim-bai/0.3", id, name, scope: [region_id], start_year,
 snapshots: {region_id: snapshot_id}, mode, created, archived: false,
 pack: "tay-nguyen-ca-phe", targets: [var_id, ...]}
```
- `pack` (bản 0.2): mã gói mô hình Bài dùng (chuẩn bị cho gói mô hình cắm thêm; chỉ lưu và trả về, giao diện chưa dùng). Mặc định, kể cả Bài đã chuyển từ dữ liệu cũ: `tay-nguyen-ca-phe`.
- `targets` (bản 0.2): danh sách mã biến chỉ số Bài theo dõi. Mặc định lấy đúng danh sách chỉ số giao diện đang dùng, đọc từ `compare/indicators.yaml` (không chép lại một bản thứ hai). Bài cũ thiếu hai trường này thì đọc ra mặc định.
- `bai_id` = chữ không dấu rút từ tên, nối với 6 ký tự hex ngẫu nhiên, ví dụ `ca-phe-tay-nguyen-1991-3fa9c1`.

**`refs.json`**
```
{branches: {<branch_id>: {name, head: run_id|null, base: run_id|null, fork_run: run_id|null,
 fork_step: int|null, parent: <branch_id>|null, created, hidden: false}}, main: <branch_id>,
 history_branch: <branch_id>|null}
```

- **Bản 0.3:** `branches.main` có `kind: "history"`, `name: "Lịch sử"` (`get_bai` luôn trả đúng tên này), `head: null`, `base: null` và không bao giờ nhận lần chạy (`commit_run` từ chối). `history_branch` trỏ tới nhánh Tái hiện (hoặc `null` nếu chưa có). Nhánh Tái hiện có tên cố định "Tái hiện": không đổi tên, không ẩn, không xoá được; `parent: "main"`, `fork_run: null`, `fork_step: 0`. Không còn khoá `baseline` (bản 0.2 có; `migrate_v2` bỏ, §3a). Chạy lại Tái hiện thì nhánh cũ ở lại thành nhánh thường tên "Tái hiện (cũ)" (§6).
- Đọc Bài bản 0.1 chưa chuyển: `_load` coi `history_branch` là `null` (không ghi lại); `migrate_v2` mới ghi.

- `parent` (bản 0.2): nhánh cha (nhánh nào đã được rẽ ra). `null` với main. Nhánh có thể rẽ từ nhánh bất kỳ, lồng nhau tới độ sâu tuỳ ý (xem §5a). `fork_run` là commit của cha lúc rẽ, `fork_step` là tháng rẽ (bước tính từ tháng 1 của năm bắt đầu).

**`log.jsonl`**: nhật ký chỉ ghi thêm, không sửa dòng cũ.
- Mỗi dòng gồm `{ts, op, branch, run, detail}`.
- `op` ∈ `create_bai | create_branch | commit | rename | hide | unhide | delete_ref | migrate_v2`.

**`ui/runmeta/<run_id>.json`** có sẵn. Thêm danh sách `bai: [bai_id]` để tra ngược. Bản 0.3 thêm: `bai_pending: {bai, branch}` (dấu "đang chờ ghi vào Bài", ghi trước khi ghi commit và xoá khi ghi xong; còn lại nghĩa là việc ghi bị lỗi, `migrate` đưa lần chạy về đúng Bài và nhánh đó), `fork_step` (tháng rẽ) và `from_run` = lần chạy cha cho lần chạy của một nhánh rẽ (để chuyển dữ liệu dựng lại đúng cha và tháng rẽ).

**Tên.** Tên Bài không trùng nhau (không phân biệt hoa thường): trùng thì thêm ` (2)`, ` (3)`. Tên nhánh không trùng trong một Bài, cũng như vậy. Mã nhánh không bị cắt kiểu có thể đụng nhau: mã lần chạy dài quá 60 ký tự thì cắt kèm băm của cả mã.

## 3. Chuyển dữ liệu cũ (chạy một lần, chạy lại cũng ra như cũ)

Phần này là bước 1 (gom lần chạy chưa thuộc Bài), chạy sau bước nâng Bài cũ (§3a). Bản 0.4 bỏ nhánh mốc (D18c): lần chạy gốc cũ (không đầu vào) thành **nhánh thường đã ẩn** (không xoá, `runs/` không đụng). Bài mới do bước này dựng có `main` là số thật.

- Gom các lần chạy cũ trong `runs/` theo ảnh chụp, mỗi ảnh chụp (vùng, năm) thành một bài, tên là "Tây Nguyên · bắt đầu <năm>".
- Lần chạy gốc (`is_base`) mới nhất thành nhánh thường **đã ẩn** "Không nhập gì" (cha `main`) nếu Bài chưa có nhánh mang tên đó; các lần còn lại thành nhánh đã ẩn "Không nhập gì (lần chạy khác)" (cha là nhánh "Không nhập gì" đầu tiên). Lần chạy không phải lần chạy gốc và không rẽ từ nhánh nào là con của nhánh ẩn đó nếu nó có, không thì con của `main`; `base` của nó chỉ là đầu nhánh Tái hiện (không có thì `null`), không còn lùi về nhánh mốc.
- Mỗi lần chạy có thao tác thành một nhánh. Cha lấy từ `from_run` hoặc `base_run`; tháng rẽ lấy từ `fork_step` của runmeta nếu có (lần chạy của nhánh rẽ), không thì tháng dừng của cha. Tên nhánh lấy từ mô tả thao tác; không có mô tả thì đọc từ đầu vào đã biên dịch, rồi từ ngày chạy ("Lần chạy 07/12 13:57"), không bao giờ là "—" (tên "—" của lần chuyển cũ được đặt lại, tên người dùng đặt thì giữ).
- Lần chạy có dấu `bai_pending` (việc ghi vào Bài lúc chạy bị lỗi) vào lại đúng Bài, và đúng nhánh nếu dấu có nhánh còn tồn tại (dời đầu nhánh), không thì thành nhánh mới; Bài không còn thì rơi về cách gom thường.
- Lần chạy của backtest hoặc hiệu chỉnh (`kind` hoặc đầu vào trong `inputs/backtest-*`) vào bài riêng "Kiểm chứng", có `archived: true`. Bài này không hiện mặc định.
- **An toàn khi dừng giữa chừng:** `log.jsonl` ghi trước (qua `_log_once`: bỏ qua dòng mà log đã có đúng cùng (op, nhánh, lần chạy, chi tiết), nên chạy lại không ghi trùng và log luôn dựng lại được), rồi `refs.json`, runmeta cuối. Ghi log trước là an toàn vì `known_runs` (tập lần chạy đã thuộc Bài, dùng để biết lần chạy nào còn phải gom) chỉ tính commit trong log của nhánh còn tồn tại trong `refs` hoặc đã bị xoá cố ý (`delete_ref`); commit của một nhánh không có trong `refs` và chưa từng bị xoá là dấu vết lần chuyển dở dang nên không tính, lần chuyển sau gom lại lần chạy đó. Thư mục Bài dở dang (chưa có `bai.json`, file ghi sau cùng) được làm tiếp; `_make_bai` ghi `refs.json`, rồi `create_bai` vào log, rồi `bai.json`. Có test chèn lỗi ở từng điểm ghi rồi chạy lại: `ui/tests/test_bai.py` (`test_crash_mid_migration_then_rerun_gathers_everything`, `test_crash_mid_migration_leaves_a_complete_log_after_rerun`).

## 3a. Nâng Bài bản 0.1 và 0.2 lên 0.3 (`migrate_v2`, SPEC D18a, D18c)

Chạy tự động ở đầu `migrate()` (khi máy chủ khởi động và `python -m ui.bai migrate`). Với mỗi Bài có `schema != "wsim-bai/0.3"`, hoặc refs thiếu `history_branch`, hoặc refs còn khoá `baseline`:
1. **Sao lưu một lần cho cả đợt:** chép `bai/` sang `bai.bak-<YYYYMMDD-HHMMSS>/` (bỏ `.lock`, `*.tmp`) trước khi sửa bất kỳ Bài nào; không có Bài nào cần chuyển thì không sao lưu.
2. `main` đổi tên "Lịch sử" (`kind: "history"`, `head: null`); khoá `refs.baseline` bị bỏ.
3. **Chỉ Bài 0.1:** lần chạy ở đầu `main` cũ (nếu có) thành nhánh thường **đã ẩn** "Không nhập gì" (cha `main`, `fork_step 0`); các nhánh khác từng treo vào `main` cũ nối sang nhánh này. `main` chưa từng có lần chạy (ví dụ Bài 1990 cũ) thì không có nhánh đó.
4. **Chỉ Bài 0.1, chọn nhánh Tái hiện** (`_history_candidate`): một nhánh đủ điều kiện khi cha là `main` hoặc không có, `fork_run` rỗng, `fork_step` 0, ảnh chụp của lần chạy bằng ảnh chụp của Bài, và các dòng biểu mẫu **đúng bằng** `H.history_inputs` của năm bắt đầu đó tới năm chạy tới của chính lần chạy (`B.is_history_form`: cùng tập (đòn bẩy, giá trị, năm, tháng, thao tác, nơi áp dụng), cùng số dòng, không đòn bẩy nào thừa, có ít nhất một dòng số thật). Nhiều ứng viên thì lấy nhánh có `stop_step` lớn nhất, hoà thì R (số lần chạy) lớn hơn, hoà nữa thì lần chạy mới nhất. Đổi tên "Tái hiện", `parent main`, `fork_step 0`, ghi `refs.history_branch`. Không có ứng viên thì `null`: menu "Lịch sử" có "Chạy Tái hiện".
5. **Bài 0.2:** nhánh vai trò tên "Mô phỏng lịch sử" đổi tên "Tái hiện".
6. **Ẩn nhánh của khái niệm đã bỏ:** mọi nhánh có tên bắt đầu bằng "Không nhập gì" hoặc "Gốc (lần chạy khác)" (kể cả nhánh mốc cũ `refs.baseline`) thành đã ẩn; không xoá, `runs/` và `ui/runmeta/` không đụng. Chỉ làm trong lần nâng cấp này, nên người dùng bỏ ẩn sau đó không bị ghi đè.
7. **Thứ tự ghi an toàn:** `log.jsonl` trước (qua `_log_once`: không ghi trùng; commit của nhánh chưa có trong `refs` không tính vào `known_runs`, nên ghi log trước là an toàn), rồi `refs.json` (không còn khoá `baseline`, có khoá `history_branch` = phần refs xong), rồi dòng `migrate_v2` trong log, rồi `bai.json` với `schema: "wsim-bai/0.3"` **ghi sau cùng**. Dừng giữa chừng ở bất kỳ lần ghi nào rồi chạy lại cho ra `refs.json` giống hệt và đúng cùng các dòng log (không thiếu, không trùng; test `test_crash_at_any_write_then_rerun_gives_same_refs_and_the_same_log`). Đã xong thì chạy lại không đổi byte nào và không sao lưu thêm. Không đụng `runs/` hay `ui/runmeta/`.
8. Tóm tắt `migrate_v2` trả về: `{bai_migrated, legacy_hidden, history_found, backup}` (`backup` = đường dẫn thư mục sao lưu, hoặc `null`).
9. Sau bước này `migrate()` gom lần chạy chưa thuộc Bài (§3). Nhánh nằm ngoài dòng của Tái hiện (nhánh cũ) vẫn xem được nhưng `compare_base` là `null` kèm lý do "Nhánh cũ, không so được với Tái hiện." (`B.LEGACY_COMPARE_MSG`, §5b).

Kết quả trên dữ liệu thật (2026-12-08; sao lưu `bai.bak-20261208-165606/` và `bai.bak-20261208-165608/`): Bài "bắt đầu 1991": `main` đổi tên "Lịch sử", khoá `baseline` bỏ, hai nhánh "Không nhập gì" (`373f7835d7da`) và "Gốc (lần chạy khác)" (`1eb4ccfd4987`) thành đã ẩn (không xoá), nhánh `r-dbbaab9a9182` (lần chạy "Theo lịch sử") đổi tên "Tái hiện". Bài "bắt đầu 1990" và "Kiểm chứng": `main` đổi tên, không có nhánh Tái hiện.

**Tái hiện đủ chiều dài trên dữ liệu thật (2026-12-08, qua API và việc chạy nền của máy chủ, không viết tay vào `bai/`).** Bài "bắt đầu 1991": `POST /api/bai/tay-nguyen-bat-dau-1991-9e0d55/history {"replace": true}` (R = 30 mặc định của giao diện, tới 2005): lần chạy mới `c7c31e66b1ea`, R 30, dừng ở tháng 180 (hết 2005, `stop_reason until`), mô hình `00e4b586`; thành nhánh `tai-hien` "Tái hiện"; nhánh cũ `r-dbbaab9a9182` (R 10, tới 1993) ở lại thành nhánh thường "Tái hiện (cũ)". Bài "bắt đầu 1990" (chưa có Tái hiện): `POST /api/bai/tay-nguyen-bat-dau-1990-fb25e6/history {}`: lần chạy `365b3d458f87`, R 30, dừng ở tháng 192 (hết 2005), mô hình `00e4b586`; thành nhánh `tai-hien` "Tái hiện". Cả hai chạy liền một mạch bằng `_run_through` (tự qua điểm dừng bằng checkpoint). Sao lưu `bai/` trước khi đổi dữ liệu thật: `bai.bak-20261208-165606/` (chép tay) và `bai.bak-20261208-165608/` (do `migrate_v2`).

## 4. API (thêm mới, giữ API cũ)

| Lệnh | Việc |
|---|---|
| `GET /api/bai` | Danh sách bài (`id`, `name`, `scope`, `start_year`, số nhánh, lần sửa cuối, `archived`) |
| `POST /api/bai` `{name, region, year}` | Tạo bài (main = số thật, không chạy gì) rồi chạy nhánh **"Tái hiện"** (§6). Kiểm tra hết (số lần chạy, năm, tên, nơi, năm kết thúc) và giữ được chỗ chạy **trước khi** tạo thư mục Bài, nên lỗi không để lại Bài trống. Tên trùng thì thêm ` (2)`. Nếu vùng chưa chạy được thì trả lỗi một câu |
| `GET /api/bai/<id>` | `bai.json` + `refs` + danh sách lần chạy của bài (dạng `run_row`, kèm `branch`) |
| `POST /api/bai/<id>/branch` `{name, from_run, fork_step, from_branch}` | Tạo nhánh theo luật §8. `from_run` phải là commit của nhánh cha `from_branch` (không thì `Nhánh đã chọn không chứa lần chạy này.`, `B.NOT_IN_BRANCH_MSG`); có `from_branch` mà không `from_run` thì rẽ từ đầu nhánh **đó** (không phải đầu Tái hiện), nhánh chưa có lần chạy thì `Chạy xong nhánh này trước khi rẽ nhánh.` |
| `POST /api/bai/<id>/rename`, `/hide`, `/unhide` | Đổi tên, ẩn, hiện lại nhánh. "Lịch sử" và "Tái hiện" không đổi tên, ẩn, xoá được (`Tên này cố định, không đổi được.`, `Lịch sử không ẩn được.`, `Tái hiện không ẩn được.`) |
| `POST /api/run` | Nhận thêm `bai` (**bắt buộc**: thiếu thì `Hãy mở một Bài trước khi chạy.`) và `branch`. Chạy xong thì ghi commit, dời ref nhánh tới lần chạy mới và ghi `log`. Luật nhánh ở §5a, §8 |
| `POST /api/bai/<id>/delete_ref` `{branch, confirm: true}` | Xoá ref nhánh (chỉ `refs.json`, không đụng `runs/`); không xoá `main` và nhánh "Tái hiện"; thiếu `confirm: true` thì từ chối |
| `GET /api/bai/<id>/main` | Số thật theo năm của các chỉ số Bài theo dõi (§6) |
| `POST /api/bai/<id>/history` `{runs?, until_year?, replace?}` | Chạy nhánh "Tái hiện" cho Bài chưa có (§6); trả `{job, bai}`. `replace: true` (chỉ đúng literal `true`) chạy lại một Tái hiện mới và thay nhánh cũ (§6); đã có Tái hiện mà không `replace` thì `Bài này đã có Tái hiện.` |
| `GET /api/pass?pack=&region=` | Trạng thái pass (§7). Thiếu file: mọi mục tiêu chờ |
| `GET /api/config` | `{dev: bool}`: máy chủ có chạy với `--dev` không (§8) |
| `GET /api/bai/<id>/fork?branch=<nhánh>&step=<tháng>[&dev=1]` | Dữ liệu cho "Rẽ nhánh từ đây" và "Nhập thêm" (bỏ `step` = từ điểm dừng): commit cha, tháng rẽ, các dòng thừa hưởng, số lần chạy và năm chạy tới của cha (§5a) |

`POST /api/bai` nhận thêm `pack` và `targets` (tuỳ chọn, mặc định như §2), `runs` (mặc định 30), `until_year` (mặc định năm cuối máy chạy được, `MAX_YEAR`). `POST /api/run`, `POST /api/bai/<id>/branch` và `GET .../fork` nhận thêm `dev` (§8). `GET /api/bai/<id>` trả thêm: ở mỗi nhánh `role` ("main" | "history" | null), `compare_base` (lần chạy để so mặc định) và `compare_reason` (một câu khi không so được), `fork_block` (lý do cứng không rẽ từ nhánh này được: nhánh không thuộc dòng của Tái hiện), `can_extend` (gồm điều kiện thuộc dòng của Tái hiện, §8) và `extend_blocked` (câu lý do, không có dấu chấm cuối); ở cấp Bài `history_head`, `history_stale` (đầu Tái hiện chạy bằng mô hình có dấu vân tay khác mô hình hiện tại), `pass` (§7), `pass_block` (chưa pass) và `dev_enabled`. Quy tắc chọn `compare_base` ở §5b. `POST /api/run` với `bai`: `branch` có sẵn thì commit tiếp trên nhánh đó ("Nhập thêm"): **bắt buộc** `from_run` đúng bằng đầu nhánh (không thì `Nhập thêm cần bắt đầu từ lần chạy mới nhất của nhánh.`), và số lần chạy bằng của lần chạy đó; lưu trữ cũng kiểm lại (`commit_run(expect_head=...)`) nên đầu nhánh đã đổi thì không ghi đè. Không có `branch` thì tạo nhánh mới (`branch_name`, tuỳ chọn `fork_run`, `fork_step`, `from_branch`); luật của nhánh rẽ ở §5a, §8. Không nêu `branch_name` thì máy chủ đặt tên tự động (§5b).

## 4a. Khi nào ghi commit, huỷ và lỗi (bản 0.3)

- **Thời điểm.** `jobs.py` gọi `on_commit` ngay sau khi lần chạy của nhánh đã xong và đã ghi runmeta (trước bước so sánh); lần chạy dừng ở điểm rẽ nhánh (`paused`) cũng được ghi. Tạo Bài: ghi nhánh Tái hiện sau khi nó chạy xong (`bai_pending` có `role: "history"`; việc ghi lỗi thì `migrate` dựng lại nhánh vai trò đó). Ghi xong mới sang so sánh, nên nhánh đã có trong Bài khi người dùng thấy kết quả.
- **Huỷ.** Bấm "Huỷ" trước lúc ghi thì không ghi gì, báo `Đã huỷ.`. Sau khi ghi xong, lệnh huỷ **không còn tác dụng** (lần chạy làm nốt bước so sánh và báo xong): không bao giờ báo "Đã huỷ." cho một nhánh đã được tạo.
- **Ghi lỗi.** Ghi vào Bài lỗi (khoá bận, `PermissionError`...) thì thử lại 3 lần ngắn. Vẫn lỗi: lần chạy vẫn xong, `job.result.commit_error` ghi một câu ngắn (`Chạy xong nhưng chưa ghi được vào Bài. Lần mở máy sau sẽ ghi lại.`), màn Chạy hiện câu đó thay vì tự chuyển trang, và `bai_pending` trong runmeta (ghi trước khi thử) để `migrate` lúc khởi động đưa lần chạy về đúng Bài và nhánh (§3).

## 5. Giao diện

- **Thanh trên cùng:** tên bài đang mở, bấm vào để chọn bài khác hoặc tạo bài mới. Bài đang mở lưu ở `localStorage` và trên URL (`#/bai/<id>/...`).
- **Bản đồ:**
  - Ở vùng chạy được, bảng bên trái có nút "Bài mới tại đây".
  - Ở vùng chưa chạy được, chỉ hiện thông tin. Nút đó không hiện, hoặc hiện mờ kèm chữ "Chưa chạy được".
- **Nhập:** luôn nhập cho một nhánh của bài đang mở.
  - Không có nhánh để nhập thêm hay rẽ thì Nhập tự rẽ từ "Tái hiện" (mặc định tháng 1 của năm thứ hai, đổi năm ngay ở màn Nhập; tháng cụ thể chọn trên dòng thời gian). Chưa có Tái hiện thì màn Nhập hiện "Chưa có Tái hiện." kèm nút "Chạy Tái hiện"; Tái hiện chạy bằng mô hình cũ (`history_stale`) thì hiện "Tái hiện đã chạy bằng mô hình cũ, hãy chạy lại." kèm nút "Chạy lại Tái hiện".
  - "Nhập thêm" thì commit tiếp trên nhánh đang chọn. Có hai lối vào (ô "Nhánh" ở màn Nhập, nút "Nhập thêm" ở màn Tạm dừng), cùng một đường (`continueFrom`) nên cùng luật.
  - "Rẽ nhánh từ đây" mở từ dòng thời gian; số lần chạy khoá bằng của nhánh cha.
- **Nhánh:** chỉ hiện cây của bài đang mở (một nhóm). Có ô chọn bài.
  - Bấm vào nhánh thì mở Kết quả của nhánh đó, so với nhánh "Tái hiện" (chính nhánh Tái hiện thì so với số thật "Lịch sử").
  - Menu nhỏ trên nhánh: Đổi tên, Rẽ nhánh từ đây, Ẩn. Mục "Rẽ nhánh từ đây" hiện mờ kèm lý do: "Thiếu dữ liệu nhập", "Chỉ rẽ nhánh được từ Tái hiện" (nhánh cũ ngoài dòng của Tái hiện) hoặc "Mô hình chưa pass." (chế độ phát triển bỏ qua điều cuối). Menu của "Tái hiện": "Rẽ nhánh từ đây" và "Chạy lại Tái hiện" (không đổi tên, ẩn, xoá). Menu của "Lịch sử": chỉ một mục, "Chạy Tái hiện" khi chưa có, "Chạy lại Tái hiện" khi đã có.
  - Có công tắc "Hiện nhánh đã ẩn" (nhánh cũ đã ẩn khi nâng Bài, §3a, chỉ hiện khi bật công tắc này).
  - Tên trên đường là đoạn cuối của tên nhánh (`B.last_segment`, JS `lastSeg`); tên đầy đủ ở tiêu đề phụ của thẻ. Tái hiện luôn có nhãn tên trên đường của nó.
  - Thẻ của "Tái hiện" có thêm mục "Chấm theo mục tiêu": mỗi chỉ số một dòng "<nhãn>: đạt" hoặc "<nhãn>: chưa" (SPEC D18c; từ `pass.targets[].label/mark` trong `GET /api/bai`). Thẻ của nhánh khác hiện lý do không so được (`compare_reason`) thay cho gợi ý "Shift + bấm để so sánh" khi có.
- **Kết quả:** trong bài đang mở. Khi một bài có nhiều vùng thì có thêm tab theo vùng (làm sau).
- Chữ trên giao diện theo skill `tu-ngu-giao-dien`.
  - Dùng đúng các từ: "Bài", "Nhánh", "Lịch sử" (main), "Tái hiện" (nhánh đầu), "Nếu…" (nhánh rẽ). Không còn chữ "Nhánh gốc" hay tên nhánh mốc. Nhãn "Theo lịch sử" (nhãn của biểu mẫu, `history_flag`) là chuyện khác, vẫn giữ.
  - Công tắc Bài lưu trữ ở menu Bài: "Hiện bài đã cất" (không dùng "Kiểm chứng", vì đó là tên một chế độ chạy).
  - Không hiện `bai_id` hay `run_id`.

## 5a. Rẽ nhánh từ bất kỳ commit nào, lồng nhau (bản 0.2)

Như `git checkout -b <nhánh mới> <commit>`: "Rẽ nhánh từ đây" dùng được ở mọi nhánh thuộc dòng của "Tái hiện" (nó, nhánh, nhánh của nhánh, ...) và ở mọi tháng trên đường đó, theo luật §8.

- Nhánh con **thừa hưởng mọi dòng nhập của đường cha bắt đầu trước tháng rẽ `k`** (bước `< k`). Dòng của cha bắt đầu từ tháng `k` trở đi **không** thừa hưởng. Dòng chuỗi (`series`) bắt đầu trước `k` giữ nguyên cả dòng (còn mốc từ tháng `k` thì chuỗi vẫn chạy theo nhánh cha; màn Nhập ghi một dòng mờ báo điều đó). Người dùng thêm dòng mới từ tháng `k`.
- **"Bắt đầu" của một dòng = bước trong bản biên dịch của chính dòng đó** (đúng như `compile.py`: dòng chuỗi có mốc đầu sớm hơn `t` thì bắt đầu ở mốc đầu), không đọc lại từ chữ trên biểu mẫu. Dòng không biên dịch được thì giữ (an toàn). Số dòng không mang theo (`dropped`) được báo cho người dùng.
- Lần chạy mới là một commit trên nhánh mới: `fork_run` = commit cha, `fork_step` = `k`, `parent` = nhánh cha. Máy chủ từ chối nếu các dòng của con trước tháng `k` không giống hệt cha (1 và 1.0 coi là cùng một số).
- **Số lần chạy, tháng kết thúc, nguồn (bản 0.3).** Con chỉ trùng bit với cha khi chạy đúng số lần chạy `R` của cha, nên `api_run` từ chối: `R` khác `R` của lần chạy cha (`Nhánh rẽ giữ nguyên số lần chạy của nhánh cha (N lần).`; màn Nhập khoá ô "Số lần chạy" bằng `R` của cha); năm kết thúc không sau tháng rẽ; `fork_step` lớn hơn tháng cha đã chạy tới; `from_branch` không sở hữu `fork_run`, hoặc nhánh mới có `from_run` mà không có `fork_run` và `from_run` không phải commit của `from_branch` (cả hai: `Nhánh đã chọn không chứa lần chạy này.`, `B.NOT_IN_BRANCH_MSG`; `B.create_branch` cũng kiểm như vậy). `create_branch` có `from_branch` mà không `from_run` thì rẽ từ đầu nhánh đó (nhánh chưa có lần chạy: `Chạy xong nhánh này trước khi rẽ nhánh.`). `fork_info` trả `runs`, `stop_step`, `until`, `until_year` của cha; màn Nhập đặt "Chạy đến năm" mặc định bằng năm cha chạy tới (nên nhãn "Theo lịch sử" còn khớp).
- Cách chạy: **chạy lại từ đầu** với các dòng thừa hưởng cộng dòng mới (không dùng checkpoint/resume, vì checkpoint chỉ có ở điểm dừng của cha, không ở tháng bất kỳ). Seed của lần chạy thứ i chỉ phụ thuộc ảnh chụp, mô hình và i (SPEC D16, ENGINE-CONTRACT), mỗi cơ chế ở mỗi bước có luồng ngẫu nhiên riêng; nên con **trùng từng bit với cha tới tháng rẽ** và chỉ khác từ đó. Có test (`ui/tests/test_bai.py`, `CommonRandomNumbersTests`) chạy engine thật cho main → A (rẽ 1993) → A1 (rẽ 1995 từ A) → A1a (rẽ 1997 từ A1).
- Ví dụ: A có hai dòng (cà phê ×1,3 từ 1/1993; tự do đi lại = 0,9 từ 1/1996). Rẽ A1 ở 1/1995 thì A1 mang dòng cà phê, không mang dòng 1/1996; A1 thêm dòng quyền đất từ 1/1995 và dòng 1/1998. Rẽ A1a từ A1 ở 1/1997 thì A1a mang cà phê và quyền đất, không mang dòng 1/1998. `refs.json`: `a1.parent = "a"`, `a1.fork_run = <đầu của A>`, `a1.fork_step = 48`; `a1a.parent = "a1"`, `a1a.fork_step = 72`.
- Nhánh cha đi tiếp (có thêm commit "Nhập thêm") không làm đổi quan hệ cha con; xoá ref một nhánh thì con của nó nối lên cha của nó.
- Nhánh chỉ rẽ hoặc nhập thêm được khi lần chạy ở đầu nhánh còn dữ liệu nhập: biểu mẫu đã lưu (`runmeta.form`) hoặc dựng lại từ `inputs/*.compiled.json` (nhánh chuyển từ dữ liệu cũ). Dựng lại chỉ nhận khi biên dịch lại các dòng dựng được ra đúng các thao tác cũ (dòng nối giữa khối nước và nước được suy ngược về khối nước khớp thành viên); không dựng được thì `blocked = "Thiếu dữ liệu nhập"` và mục menu hiện mờ kèm lý do.
- "Nhập thêm" dùng cùng `fork_info` (không có `step` = điểm dừng): các dòng bắt đầu từ điểm dừng trở đi không mang theo, số lần chạy khoá bằng của nhánh. Nhập thêm dùng **cùng cổng dòng Tái hiện như rẽ nhánh** (§8): chỉ trên nhánh thuộc dòng của Tái hiện, không phải chính Tái hiện.

## 5b. Tên nhánh tự đặt và nhánh để so (SPEC D18c)

**Tên tự đặt** (`B.auto_branch_name(compiled, start_year, fork_step, parent_name, limit=80)`, gọi ở `api_run` khi nhánh mới không có `branch_name`; tên người dùng nhập thì giữ nguyên):
- Thay đổi của nhánh = các thao tác đã biên dịch có `step >= fork_step` (dòng thừa hưởng của cha không tính); không có thì lấy mọi thao tác. Mỗi thay đổi được mô tả bằng `H.describe_op`.
- Cha là Tái hiện hoặc `main`: `Nếu <thay đổi đầu tiên> · từ <năm>`; nhiều thay đổi: `Nếu <đầu tiên> và N thay đổi khác · từ <năm>` (N = số thay đổi − 1). Năm = năm của thay đổi đầu tiên (bước nhỏ nhất). Không có thay đổi nào: `Nếu không đổi gì · từ <năm của tháng rẽ>`.
- Rẽ tiếp từ một nhánh khác: `<tên cha> › <thay đổi> · từ <năm>` (ngăn cách `B.SEP` = ` › `, không có chữ "Nếu").
- Tối đa 80 ký tự: trước hết bỏ các đoạn đầu của tên cha và thay bằng "…", vẫn dài thì cắt phần thay đổi (thêm "…"), giữ nguyên đuôi ` · từ <năm>`. Trùng tên trong Bài thì thêm ` (2)`.
- `run_target` trả `parent_name` = tên nhánh cha (`None` khi cha là Tái hiện hoặc `main`). Người dùng đổi tên được sau đó. Dòng thời gian chỉ hiện đoạn cuối; thẻ hiện tên đầy đủ.

**Nhánh để so mặc định** (`B.default_compare`, `B.compare_status`; `get_bai` trả `compare_base` và `compare_reason` cho từng nhánh):
- "Lịch sử" và "Tái hiện" không có nhánh để so (Tái hiện so với số thật).
- Nhánh thuộc dòng của Tái hiện so với **đầu Tái hiện**, nhưng chỉ khi hai lần chạy cùng ảnh chụp bắt đầu (mã băm), cùng số lần chạy R, cùng `model_fingerprint` và cùng `params_hash`. Không thì `compare_base: null` kèm `compare_reason` là một trong, theo thứ tự kiểm: `Không so được: khác điểm bắt đầu.`, `Không so được: khác số lần chạy.`, `Không so được: mô hình đã đổi.`, `Không so được: khác bộ tham số.`; hoặc `Không so được: thiếu lần chạy để so.` (không đọc được tóm tắt của một trong hai) và `Không so được: chưa có mốc để so.` (chưa có Tái hiện hoặc Tái hiện chưa chạy).
- Nhánh ngoài dòng của Tái hiện (nhánh cũ chuyển từ bản trước): `null` kèm `Nhánh cũ, không so được với Tái hiện.`.
- Màn Nhánh chỉ tính chênh "so với Tái hiện" trên thẻ khi `base_rid` bằng đầu Tái hiện.

## 6. `main` = Lịch sử và nhánh Tái hiện (SPEC D18a, D18c)

- **Dữ liệu của `main`** (`GET /api/bai/<id>/main`, `ui/realdata.py::main_line`): với mỗi chỉ số trong `bai.json.targets` (theo thứ tự), chuỗi số đo được theo năm ở **cấp vùng**:
  `{bai, region, start_year, sealed_from, sealed_to, last_year, targets: [{var, label, unit, conf, source, scaled, has_data, points: [{year, value, conf, holdout: false} | {year, value: null, holdout: true}]}]}`.
  - Số thật nạp qua `calibration.truthguard.load_truth_capped(data/truth, var, cutoff = sealed_from)` (cổng sẵn có: bỏ cả dòng nội suy mang mốc từ năm niêm phong, kiểm tra cột `anchor_*`). Một đơn vị (vùng, rồi `VN`, rồi mã nhỏ nhất) và một nguồn (nguồn có nhiều năm nhất, bỏ hậu tố "(nội suy)") để đường liền một mặt bằng. Số chỉ có cấp cả nước (diện tích cà phê) quy về vùng theo tỷ lệ vùng/cả nước của ảnh chụp ở năm (bắt đầu − 1) như bộ chấm (SCORING.md): `scaled: true`, nhãn `grey`.
  - `conf` của chỉ số = nhãn phổ biến nhất trong các điểm (hoà thì nhãn kém tin hơn); từng điểm cũng có `conf`.
  - **Niêm phong:** cửa sổ `[sealed_from, sealed_to]` chỉ đọc từ `calibration/sealed.yaml` qua `scoring.data.holdout_start()`/`holdout_end()` (hai con số). Mỗi năm trong cửa sổ trả `{year, value: null, holdout: true}` (chỉ cho chỉ số có số thật), **không bao giờ có số**. Khoá dữ liệu tên `holdout` (không phải `sealed`), cả ở API này lẫn file pass (§7) và `view_tree.js`/`view_results.js` (`p.holdout`). Mã này không mở kho số thật niêm phong. Kiểm bằng hai lớp: `calibration/tests/test_sealed_refs.py` (biểu thức chặt `sealed(_from|_to|\.yaml)`: chữ "sealed" chỉ được xuất hiện dưới dạng `sealed_from`, `sealed_to`, `sealed.yaml`, và chỉ trong `calibration/peek.py` và `pipeline/` mới được nhắc kho), và `ui/tests/test_bai_main.py` (`Spy` theo dõi mọi lần mở file, kể cả `pyarrow.parquet.read_table/ParquetFile/read_metadata/read_schema` và `pandas`, chạy trên mọi `GET /api/bai/*` và `/api/pass`: `NeverOpensSealedStoreTests`; có test riêng chứng minh Spy bắt được mở trực tiếp). Chỉ số chưa có số thật (`pop.kinh_share`, `econ.coffee_income`, `pop.inflow_rate`, `event.unrest_p12`, `hidden.tension`): `has_data: false`, `points: []`. Thiếu `sealed.yaml` thì lỗi 500 một câu, không đoán.
  - Năm Y là trạng thái 31/12/Y, nên điểm của năm Y nằm ở bước (Y − năm bắt đầu + 1) × 12 như bộ chấm.
- **Tạo Bài** (`POST /api/bai`): tạo Bài, rồi tự chạy nhánh "Tái hiện" = ảnh chụp bắt đầu + mọi dòng số thật của `H.history_inputs()` (giá cà phê thật...; xem HISTORY-INPUTS.md), R = giá trị người dùng chọn (mặc định 30), chạy tới `until_year` (mặc định `MAX_YEAR`), tự qua các điểm dừng (D8) bằng checkpoint. Job chỉ có một pha ("branch"), không có lần chạy để so và không so sánh (`no_base`). Vùng chưa có nguồn số thật nào thì nhánh chạy không có đầu vào (biểu mẫu rỗng, không nhãn "Theo lịch sử"). Nhánh được ghi bằng `commit_run(..., new_branch={"role": "history"})`. Job rẽ nhánh có các pha "branch" và "compare"; thiếu `base_run` (chưa có Tái hiện) mà không phải job Tái hiện thì job báo `Chưa có Tái hiện để so, hãy chạy Tái hiện trước.`.
- **Chạy lại Tái hiện** (`POST .../history` với `replace: true`; menu "Chạy Tái hiện" trên dòng "Lịch sử" hoặc "Chạy lại Tái hiện" trên dòng "Lịch sử" và dòng Tái hiện): chạy một lần mới với R = `runs` của yêu cầu hoặc mặc định của giao diện (30, không dùng lại R cũ), `until_year` mặc định `MAX_YEAR` (2005). Xong thì `commit_run(new_branch={"role": "history", "replace": true})` đặt lần chạy mới làm nhánh Tái hiện; nhánh cũ ở lại thành nhánh **thường, không ẩn**, tên "Tái hiện (cũ)" ("Tái hiện (cũ) (2)"... nếu lặp lại); log ghi `rename` (chi tiết `role: "history_old"`) rồi `create_branch`, `commit`. Lần chạy mới ra đúng mã đang là đầu Tái hiện thì không đổi gì. Chưa có Tái hiện thì `replace` chỉ tạo mới. Không `replace` mà đã có: `Bài này đã có Tái hiện.`. Nhánh treo dưới Tái hiện cũ không còn thuộc dòng của Tái hiện mới (không rẽ, không nhập thêm được; so với Tái hiện cũng không được). `get_bai.history_stale` = đầu Tái hiện có `model_fingerprint` khác mô hình hiện tại; khi đó màn Nhập chặn bằng "Tái hiện đã chạy bằng mô hình cũ, hãy chạy lại." kèm nút "Chạy lại Tái hiện".
- **Nhãn "Theo lịch sử"** (`H.history_flag`): giữ nhãn khi mọi dòng số thật còn nguyên và **không có dòng không-rỗng nào khác** các dòng số thật (không chỉ dòng đòn bẩy đã phủ: dòng thêm cho đòn bẩy nào cũng làm mất nhãn). Dòng rỗng (chưa chọn đòn bẩy, không có `var`) bị bỏ qua. Là nhãn ghi chú: lỗi gì cũng trả `None`, không làm hỏng lần chạy.
- **Nhánh rẽ phải so được với Tái hiện** (`server._same_as_history`, gọi trong `run_target` cho nhánh phản thực tế mới, trước mọi job): R khác R của đầu Tái hiện thì `Nhánh mới giữ nguyên số lần chạy của Tái hiện (N lần).`; `model_fingerprint` của Tái hiện khác mô hình hiện tại thì `Mô hình đã đổi từ lúc chạy Tái hiện, hãy chạy lại.` (`B.STALE_HISTORY_MSG`).
- **Tác động (D18b mục 7, D18c):** so sánh mặc định của một nhánh = nhánh − "Tái hiện" (cùng mô hình, cùng chuỗi ngẫu nhiên D16): lần chạy rẽ không chạy lại lần chạy để so, `base_run` = đầu Tái hiện khi `compare_base` có (§5b). Không còn nhánh mốc riêng. "So với thực tế" = Tái hiện so với `main`: địa chỉ Kết quả `#/bai/<id>/ket-qua/main/<lần chạy>` (biểu đồ mô hình so với số thật và bảng điểm `/api/score`). Mọi biểu đồ so sánh vẽ thêm đường số thật nét đứt.

## 7. File pass (SPEC D18b, D18c)

Một mô hình là (gói × vùng). Trạng thái pass nằm ở `calibration/pass/<pack>/<region>.json`, **chỉ do bước chấm kiểm tra giữ lại (`calibration/peek.py`) ghi** (đặc tả ở CALIBRATION.md §11a; chưa có bản ghi nào, hôm nay mọi mô hình chưa pass). Ở đây chỉ đọc (`ui/realdata.py`):

```
{pack, region, model_fingerprint, targets: {<var>: {train: pass|fail|null, joint: pass|fail|null, holdout: pass|fail|null,
  threshold, metric, baselines_beaten: bool, attempts: n, ts}}, overall: pass|fail|pending}
```
- Ba giai đoạn theo thứ tự `train`, `joint`, `holdout` (`realdata.STAGES`). `train` = mục tiêu đạt khi train riêng; `joint` = đạt khi chạy chung mọi mục tiêu; `holdout` = kết quả phần kiểm tra giữ lại (chấm đúng một lần). `threshold` = max(5%, độ lệch giữa các nguồn), đăng ký trước; `baselines_beaten` = tốt hơn rõ rệt hai cách đoán ngây thơ; `attempts` = số lần thử đã ghi (kể cả trượt).
- **`overall` tính trên các mục tiêu của Bài** (`compute_overall(targets, target_ids)`; `read_pass` tính lại, không tin `overall` của file): `pass` chỉ khi MỌI mục tiêu của Bài có `train`, `joint`, `holdout` đều `pass` và `baselines_beaten`; mục tiêu không có trong file coi như chưa chấm nên `pending`; `fail` nếu có mục tiêu `holdout = fail`; còn lại `pending`. Vì thế file pass phải liệt kê đủ mọi mục tiêu của Bài (mặc định `compare/indicators.yaml`), nếu không Bài vẫn `pending`.
- Kiểm tra khi đọc (`validate_pass_doc`): giá trị giai đoạn chỉ pass/fail/null; `holdout = pass` cần `train` và `joint` đã pass và `baselines_beaten: true`; `threshold` không âm; `attempts` nguyên không âm; `pack`/`region` khớp đường dẫn; `overall` của file khớp tính lại trên chính các mục tiêu của file.
- **Dấu vân tay:** pass chỉ có hiệu lực khi `model_fingerprint` của file và `H.fingerprint()` hiện tại đều có (không `null`, không rỗng) và bằng nhau. Không thì `overall: "pending"`, `stale: true`, `reason: "Mô hình đã đổi, cần chấm lại."`.
- `GET /api/pass?pack=&region=` trả `{pack, region, model_fingerprint, targets, overall, exists, stale, reason, invalid}`; mỗi mục tiêu thêm `label` (`H.var_label`) và `mark` (`realdata.target_mark`: "đạt" | "trượt" | "chưa"). Đường này tính trên danh sách mục tiêu mặc định (`compare/indicators.yaml`); `GET /api/bai/<id>` trả `pass` tính trên `targets` của chính Bài. Thiếu file: `exists: false`, `overall: "pending"`, mọi giai đoạn `null`. File hỏng hoặc sai định dạng: `pending` kèm `invalid` (ghi log, không báo lỗi). Tên gói/vùng được kiểm (không `..`, không dấu `/`).

## 8. Luật chặn rẽ nhánh và chế độ phát triển (SPEC D18b mục 7, 8, D18c)

- **Chỉ rẽ từ nhánh Tái hiện (hoặc con cháu của nó, rẽ lồng nhau) và chỉ khi `overall == pass`.** Máy chủ từ chối bằng một câu: `Chỉ rẽ nhánh được từ Tái hiện.` (`main`, nhánh cũ ngoài dòng của Tái hiện, hoặc không nêu nhánh cha) và `Mô hình chưa pass, chưa rẽ nhánh được.`. **"Nhập thêm" dùng cùng cổng dòng Tái hiện:** chỉ trên nhánh thuộc dòng của Tái hiện, không phải chính Tái hiện; không thì `Chỉ nhập thêm được trên nhánh rẽ từ Tái hiện.` (`B.NO_EXTEND_MSG`) hoặc `Tái hiện không nhập thêm được.`; rồi cổng pass như rẽ nhánh. `get_bai.can_extend` gồm điều kiện thuộc dòng (`in_chain`) và `extend_blocked` mang câu lý do không có dấu chấm cuối. Áp ở `POST /api/run`, `POST /api/bai/<id>/branch` và `GET .../fork`; bị từ chối thì không ghi gì và không chạy engine. Lưu trữ (`B.create_branch`, `commit_run`) không tự áp luật này: luật ở lớp máy chủ (`B.check_fork_allowed(..., extend=)`).
- **Lần chạy cha phải thuộc nhánh cha đã chọn** (`POST .../branch` với `from_branch` + `from_run`, `run_target` cho nhánh mới có `from_run` mà không có `fork_run`, và `B.create_branch`): không thì `Nhánh đã chọn không chứa lần chạy này.`. `POST /api/run` không có `bai` thì `Hãy mở một Bài trước khi chạy.` (các đường nội bộ chạy Tái hiện không đi qua `api_run`).
- Giao diện làm mờ "Rẽ nhánh từ đây" / "Nhập thêm" kèm lý do ("Mô hình chưa pass.") nhưng máy chủ luôn kiểm lại.
- **Chế độ phát triển:** `python ui/server.py --dev` đặt `ui/bai.py::DEV = True`. Chỉ khi đó menu Bài có công tắc "Chế độ phát triển" (lưu theo trình duyệt ở `localStorage` `wsim.dev`). Bật công tắc thì giao diện gửi `dev: true` (mọi lần gửi `POST /api/run`, kể cả "Chạy tiếp ngẫu nhiên" ở màn Chạy); khi chưa pass và `dev: true` thì máy chủ cho rẽ hoặc nhập thêm: **chỉ bỏ điều kiện pass**, vẫn phải thuộc dòng của Tái hiện (cùng một quy tắc cho rẽ và nhập thêm). Chế độ này làm mọi chỗ hiện số của mô hình (thẻ cây, thẻ cắt lát, thẻ chỉ số, biểu đồ, bảng so sánh, bản đồ chênh) kèm dấu "mô hình chưa pass". Yêu cầu mang `dev: true` khi máy chủ không chạy với `--dev` bị từ chối, kể cả khi mô hình đã pass: `Chế độ phát triển chưa bật trên máy chủ, hãy chạy máy chủ với --dev.`. Chỉ nhận đúng `true` (chuỗi "true" không tính). Ngoài chế độ phát triển, thanh công cụ vẫn hiện nhãn "Mô hình chưa pass." (`PASS_MSG`) khi chưa pass; **chưa có dấu từng số** ngoài chế độ phát triển (chờ user xác nhận).

## 9. Làm sau, cùng D17

- Phạm vi nhiều vùng trong một bài, kèm nút "Thêm vùng".
- Khoá vùng: vùng bị khoá phát lại đúng diễn biến của main, có kiểm tra giống hệt từng bit.
- Chép tác động (cherry-pick).
