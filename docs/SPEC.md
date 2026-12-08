# World-Sim — SPEC (nháp v0, 2026-12-07)

Công cụ giáo dục trực quan cho sinh viên: mô phỏng nhân quả thế giới theo xác suất,
"du hành thời gian" vào bất kỳ (vùng, năm) nào, nạp sự kiện, xem hậu quả, so với lịch sử thật.

## 1. Quyết định đã chốt

| # | Quyết định |
|---|---|
| D1 | Mục đích: nghiên cứu/dự báo, dùng chính làm công cụ giáo dục trực quan cho sinh viên. |
| D2 | Mô phỏng **nhân quả có điều kiện**: sự kiện ngẫu nhiên/cá nhân (bầu cử, đảo chính, quyết định lãnh đạo, thiên tai, dịch...) là **ngoại sinh**, người dùng nạp vào; kinh tế, dân số, di cư, rủi ro xung đột, quan hệ nhóm là **nội sinh**, mô hình tự tính. Chỉ chấm điểm phần nội sinh. |
| D3 | Không đòi khớp sự kiện cụ thể; backtest = so **phân phối** (chạy ensemble) với lịch sử thật (Brier, calibration, CRPS). |
| D4 | Tham số cơ chế ước lượng trên 1950–1990, kiểm tra trên 1990–nay (chống học thuộc). LLM không làm lõi tính toán (rò rỉ lịch sử, hộp đen); chỉ dùng viết lời kể và trích sự kiện từ văn bản (có người duyệt). |
| D5 | Độ phủ: mô phỏng trên **lưới ô** (~0,5°, kiểu PRIO-GRID, ~64k ô đất liền); tộc người gắn vào ô qua bản đồ (GREG, GeoEPR, Glottolog/Ethnologue). |
| D6 | Mỗi vùng/tộc người có **nhãn tin cậy**: 🟢 đã kiểm chứng · 🟡 gián tiếp (vệ tinh / theo cụm) · ⚪ chỉ suy luận. |
| D7 | Tộc người nhỏ được kiểm chứng **theo cụm** (gộp các nhóm cùng chịu một cơ chế), không xét riêng lẻ. |
| D8 | **Du hành thời gian**: chọn (vùng, năm) → nạp ảnh chụp thật → warm-up 3–5 năm theo sự kiện thật → người dùng nạp điều kiện → chạy từng bước → tự dừng ở "chân trời tin cậy" (ensemble toả rộng / gặp điểm rẽ nhánh / hết dữ liệu) → hỏi nạp thêm hay dừng. Ở điểm rẽ nhánh chỉ có 2 lựa chọn: người dùng tự nhập, hoặc để máy bốc ngẫu nhiên (không có nút "lấy kết quả thật", xem D14). |
| D9 | Bắt đầu lại một vùng đã chạy: **mặc định từ dữ liệu thật** của năm chọn; có nút **"tiếp tục nhánh của tôi"**. |
| D10 | **Hai chế độ biên.** `verify` – Kiểm chứng (mặc định khi backtest): sau năm bắt đầu thế giới ngoài vùng không dùng dữ liệu thật; mọi thứ bên ngoài do người dùng nhập, chưa nhập thì giữ xu hướng trước đó. `explore` – Khám phá: ngoài vùng phát lại lịch sử thật, ghi rõ trên màn hình. Cảnh báo khi sự kiện nạp vào đủ lớn để lẽ ra làm đổi thế giới bên ngoài. |
| D11 | **Dòng thời gian theo logic Git**: mỗi phiên là một nhánh; lưu điểm xuất phát (hash ảnh chụp), danh sách sự kiện nạp, seed → chạy lại ra đúng kết quả. Hỗ trợ chia nhánh, so nhánh, so với lịch sử thật. |
| D12 | **MVP = Việt Nam**, bắt đầu bằng **lát cắt dọc Tây Nguyên**: **backtest bắt đầu mặc định từ 1991** (ảnh chụp @1991 dựng hoàn toàn từ dữ liệu ≤ 1990); ảnh chụp @1990 chỉ dùng chạy khởi động, nhãn tin cậy thấp (rừng hồi suy từ TMF 1990–1995, dân số lệch); chạy tới 2005, 8 biến; thêm biến theo đợt (đợt 0: lát cắt · đợt 1: cả Việt Nam 30–40 biến · đợt 2: thế giới 100+). |
| D13 | **Giao diện bản đồ** nhiều mức zoom (thế giới → nước → tỉnh → ô); lưới ô là nền tính toán, hiển thị dạng lớp màu, bật/tắt đường lưới. **Ô tìm kiếm** theo địa danh, vùng, tỉnh, dân tộc (có/không dấu), hiểu ranh giới theo năm đang xem (vd "Tây Nguyên" năm 1995 = 4 tỉnh cũ; "Ê Đê" → tô các ô có đồng bào cư trú). |
| D14 | **Không có kịch bản sẵn.** Đầu vào là các thao tác chung trên trạng thái/tham số (nơi/ai × biến/đòn bẩy × mức thay đổi × thời điểm), không phải danh sách sự kiện lịch sử có tên. Engine **bị cách ly**: không truy cập dữ liệu thật sau năm bắt đầu; kho lịch sử thật chỉ dùng cho mô-đun so sánh, chạy sau. Kết quả engine sinh ra cũng là trạng thái/sự kiện chung, không mang tên sự kiện lịch sử. Mỗi đầu vào là một bản ghi có cấu trúc `{t, target, edge?, var, op: scale|add|set|series, value, duration?}`; mô tả bằng lời chỉ là nhãn cho người đọc, engine không đọc. Bộ biên dịch: `input-compiler/compile.py`, hướng dẫn `docs/INPUT.md`. Nhập văn bản tự do (nếu có) qua bộ dịch → chỉ dịch đúng hành động đã nêu → người dùng duyệt → engine chỉ nhận thao tác có cấu trúc. |
| D15 | **Mỗi biến, mỗi cơ chế là một mô-đun riêng** (file khai báo: tên, đơn vị, nhãn tin cậy, nguồn ảnh chụp, nguồn chấm điểm, cơ chế vào/ra kèm trích dẫn). Thêm biến = thêm file, engine tự nhận, không sửa lõi. Hợp đồng chi tiết: `docs/ENGINE-CONTRACT.md`. |
| D16 | **Thể hiện tác động = so hai nhánh cùng điểm bắt đầu** (nhánh gốc và nhánh có tham số), dùng **cùng chuỗi ngẫu nhiên**: seed lần chạy i chỉ tính từ hash ảnh chụp, dấu vân tay mô hình và i (mã nhánh vẫn gồm hash đầu vào); mỗi cơ chế ở mỗi bước có luồng ngẫu nhiên riêng để hai nhánh không lệch nhịp. Trước khi nhập: bảng hiện trạng 6–8 chỉ số chính kèm nhãn tin cậy và dải dự báo nhánh gốc. Sau khi chạy: (1) thẻ tác động: trước → sau, mức chênh và số lần chạy cùng chiều (vd 27/30); (2) biểu đồ theo thời gian hai dải + vạch lúc nhập; (3) bản đồ phần chênh theo ô; (4) chuỗi lan truyền: các biến xếp theo thời điểm bắt đầu lệch rõ, nối theo quan hệ đọc/ghi của cơ chế; (5) tác động theo dân tộc (gộp nhóm nhỏ theo D7). Mô-đun `compare/`, tài liệu `docs/COMPARE.md`. |
| D18 | (user chốt 2026-12-08) **Mỗi thử nghiệm là một "Bài", quản lý nhánh theo đúng lý thuyết repo của Git.** Bài = repo: tên, phạm vi (danh sách vùng), năm bắt đầu, chế độ; mỗi bài có cây nhánh riêng, độc lập với bài khác. Nhánh gốc "Không nhập gì" = `main`, tạo tự động khi tạo bài. Một lần chạy = commit, định danh bằng mã băm nội dung (`run_id`, đã có), có cha (`from_run`); "Nhập thêm" = commit tiếp trên cùng nhánh; "Rẽ nhánh từ đây" = nhánh mới từ một commit tại một tháng; tên nhánh = ref trỏ tới commit mới nhất; dòng thời gian = `log`; so sánh = `diff` (D16); xoá nhánh = ẩn (khôi phục được), xoá thật phải xác nhận. **Không có merge** (hai thế giới không gộp được); thay bằng "chép tác động" (kiểu cherry-pick) tạo commit mới. Lần chạy lưu chung một kho theo mã băm (như `.git/objects`), bài chỉ giữ ref và nhật ký. Giao diện luôn ở trong một bài: thanh trên cùng ghi tên bài, trang Nhánh/Kết quả chỉ thấy bài đang mở, "Bài mới tại đây" từ bản đồ. Phạm vi nhiều vùng và "khoá vùng" (vùng phát lại đúng diễn biến nhánh gốc) được định nghĩa ở đây nhưng engine làm sau, cùng D17. Hợp đồng: `docs/BAI.md`. |
| D19 | (user chốt 2026-12-08) **Bốn lớp tách rời:** (1) **Core** (thuật toán: chạy bước, tập hợp lần chạy, số ngẫu nhiên chung, lưu/chạy tiếp, nhãn tin cậy, chấm điểm, so nhánh) không biết vùng hay chủ đề nào; (2) **Bản đồ** (lưới, ranh giới, dân tộc, quả địa cầu, tìm kiếm); (3) **Nghiệp vụ** (Bài theo Git, D18; giao diện nhập/xem); (4) **Gói mô hình** thay được và làm giàu dần: mục tiêu (chỉ số theo dõi và chấm điểm), biến, tham số/đòn bẩy, cơ chế, nguồn dữ liệu, cách dựng ảnh chụp, hiệu chỉnh, niêm phong, nhãn tin cậy. Mỗi Bài chọn một gói; gói `tay-nguyen-ca-phe` là gói đầu tiên (số dân, rừng, cà phê). Bài mới có mục tiêu chưa có trong core (vd chính trị, thu nhập bình quân, diện tích dịch vụ) phải nạp gói mới trước; core kiểm tra đủ cơ chế và dữ liệu cho mọi mục tiêu, thiếu thì báo "chưa chạy được" kèm danh sách phần thiếu. Tái cấu trúc thư mục `core/ geo/ workbench/ packs/<gói>/` không được đổi kết quả (các lần chạy cũ ra giống hệt từng bit). Hợp đồng gói: `docs/PACK.md`. |
| D18a | (user chốt 2026-12-08, sửa D18) **`main` = dòng lịch sử thật** (chuỗi số liệu đo được theo năm tới hiện tại), không phải một lần chạy. Mọi nhánh mô phỏng rẽ từ `main` tại năm bắt đầu (ảnh chụp = `main` tại 1/1 năm đó). "Không nhập gì" là một nhánh mốc bình thường để đo tác động. **Quy tắc kiểm chứng:** một mô hình (gói × vùng) được coi là đúng khi nhánh "Theo lịch sử" (nhập tham số thật) chạy ra gần giống `main` ở các năm sau, theo ngưỡng đăng ký trước, trên phần niêm phong chấm một lần. Kiểm chứng tính **theo từng mục tiêu**: mục tiêu đã đạt thì nhánh rẽ được so và hiện bình thường; mục tiêu chưa đạt thì vẫn chạy được nhưng mọi chỗ hiện số đều ghi "mô hình chưa đạt" và không dùng để kết luận. Phần `main` đang niêm phong hiện mờ, ghi "Đang niêm phong", không có số. |
| D18b | (user chốt 2026-12-08, thay phần "kiểm chứng theo từng mục tiêu" của D18a) **Quy trình pass của một mô hình (gói × vùng):** (1) Từ `main` tạo trước **nhánh mô phỏng lịch sử** (nạp tham số thật). (2) **Mỗi mục tiêu là một mô hình train riêng** (chỉnh tham số cơ chế của nó, các mục tiêu khác lấy số thật làm đầu vào) cho tới khi đạt; mục tiêu chưa đạt thì train tiếp riêng. (3) Sau đó phải đạt khi **chạy chung** mọi mục tiêu. (4) Cách chấm: **chạy liền một mạch** từ năm bắt đầu tới hết dữ liệu, không nắn lại giữa chừng. (5) **Đạt** = sai số ≤ ngưỡng ở mọi năm **và** tốt hơn rõ rệt hai cách đoán ngây thơ (giữ nguyên; kéo theo xu hướng cũ). Ngưỡng mỗi mục tiêu = max(5%, độ lệch giữa các nguồn số liệu của mục tiêu đó), đăng ký trước. (6) Train chỉ trên các năm trước phần niêm phong; đạt hết thì chấm phần niêm phong (5 năm, D21) **đúng một lần**; đạt nốt mới là **pass**. Trượt thì train lại, phần niêm phong đó coi như đã dùng, chờ cửa sổ niêm phong mới. Mọi lần thử đều ghi lại, kể cả lần trượt. (7) **Chỉ khi toàn bộ mục tiêu pass** mới được rẽ nhánh từ nhánh mô phỏng lịch sử, ở năm bất kỳ, để tạo dòng thời gian mới. Tác động = nhánh rẽ − nhánh mô phỏng lịch sử (cùng mô hình, cùng chuỗi ngẫu nhiên D16); `main` hiện để đối chiếu. (8) **Chế độ phát triển** (user đồng ý 2026-12-08): công tắc chỉ người phát triển bật được (không có trên giao diện học sinh); khi bật vẫn rẽ nhánh được lúc mô hình chưa pass để xây và thử, nhưng mọi chỗ hiện số đều ghi rõ "mô hình chưa pass". |
| D18c | (user chốt 2026-12-08) **Tên và vai trò cố định trong mọi Bài:** **"Lịch sử"** (= `main`, số liệu thật, chỉ đọc, không ai sửa/xoá/đổi tên được, chỉ để đối chiếu); **"Tái hiện"** (nhánh mô phỏng lịch sử dùng để train; luôn tồn tại, không xoá/đổi tên được; mỗi mục tiêu là một mô hình, mục tiêu nào pass thì đánh dấu đạt, pass hết thì chạy gộp kiểm tra lần cuối); các nhánh rẽ từ "Tái hiện" tên tự đặt **"Nếu <thay đổi đầu tiên> · từ <năm>"** (nhiều thay đổi: "Nếu <đầu tiên> và N thay đổi khác · từ <năm>"; rẽ tiếp: "<tên cha> › <thay đổi> · từ <năm>", dòng thời gian chỉ hiện phần cuối), người dùng đổi tên được. **Bỏ hẳn khái niệm "Không nhập gì"**: tác động = nhánh "Nếu…" − "Tái hiện"; các lần chạy cũ mang tên đó thành nhánh thường đã ẩn. |
| D20 | (user chốt 2026-12-08) **Tab "Agent"** trong giao diện, gọi Claude Code của người dùng ở chế độ không giao diện (`claude -p`, không khoá API riêng). Việc chính: (1) dựng gói mô hình mới (đề xuất mục tiêu, biến, cơ chế kèm trích dẫn, nguồn dữ liệu → bản nháp gói theo `docs/PACK.md` → `pack validate`); (2) tìm và nạp dữ liệu (danh sách nguồn kèm link, giấy phép, phủ năm → tải, làm sạch, ghi `SOURCES.md`, dựng chuỗi theo năm). Mỗi việc là một thẻ việc người dùng duyệt. Agent chỉ ghi vào thư mục nháp của gói và `data/raw/`, không đọc phần niêm phong, không tự chấm phần niêm phong, không xoá dữ liệu. Ở chế độ kiểm chứng agent chỉ gợi ý kênh tác động, không gợi ý con số sau năm bắt đầu. |
| D21 | (user chốt 2026-12-08) **Dữ liệu:** với mỗi vùng nghiên cứu, thu thập càng nhiều càng tốt theo từng năm tới hiện tại làm dữ liệu cho `main`; cần biến mới thì tìm và tải tiếp theo cùng nguyên tắc. **Niêm phong cuốn chiếu:** luôn giữ 5 năm mới nhất có số liệu làm phần chấm một lần; chấm xong thì mở niêm phong phần đó và niêm phong 5 năm mới hơn khi có số liệu. Cửa sổ hiện tại 2010–2019 giữ nguyên cho tới khi chấm. |

## 2. Kho ảnh chụp thế giới thật (đang bàn)

Ảnh chụp = **bảng trạng thái có cấu trúc** tại một thời điểm (không phải ảnh). Ảnh vệ tinh chỉ là một nguồn để điền biến.

**4 loại đối tượng:** ô lưới (~64k) · tộc người (~10k) · quốc gia/chính quyền (~200) · quan hệ (cạnh nối các đối tượng).

| Lớp | Biến ví dụ | Nguồn chính | Loại |
|---|---|---|---|
| Môi trường | khí hậu, hạn hán, rừng, đất canh tác, tài nguyên | CRU, Hansen, HYDE, PRIO-GRID, PETRODATA/DIADATA | đo được |
| Dân số | số dân, tuổi, đô thị hóa, tử vong, di cư | UN WPP, GPW, IPUMS, DHS | đo được |
| Kinh tế | GDP, thu nhập, nghèo, cơ cấu, điện | Maddison, PWT, WDI, ánh sáng đêm, G-Econ | đo/suy ra |
| Quyền lực & thể chế | chế độ, lãnh đạo, bầu cử, đảo chính, năng lực nhà nước | V-Dem, Archigos, NELDA, Powell & Thyne, COW-NMC | đo được |
| Xã hội & tộc người | quy mô, quyền lực, ngôn ngữ, tôn giáo, loại trừ, đồng tộc xuyên biên giới | EPR/GeoEPR(+TEK), GREG, Glottolog, Ethnologue | đo/bản đồ |
| Quan hệ (cạnh) | thương mại, liên minh, viện trợ, di cư song phương, xung đột | COW Trade, UN Comtrade, ATOP, AidData, UN DESA migrant stock, UCDP dyadic | đo được |
| Trạng thái ẩn | bất mãn, chính danh, căng thẳng nhóm, kỳ vọng | — | ước lượng bằng warm-up (D8) |

Mỗi biến lưu kèm **nguồn** và **nhãn tin cậy** (D6). Phạm vi đầy đủ 1990–nay; 1960–1989 chỉ tầng quốc gia + ô thô (dùng ước lượng cơ chế).

**Dung lượng (ước tính, cần verify):** dữ liệu thô 20–50 GB (cộng gộp vệ tinh trên Google Earth Engine) hoặc 200–500 GB (tải về máy);
kho ảnh chụp đã dựng ~vài GB; mỗi nhánh vài KB. Khó nhất là chuẩn hóa định danh (mã nước, mã tộc người, ranh giới đổi theo thời gian).

**Rủi ro giấy phép:** Ethnologue (trả phí), ACLED, DHS, IPUMS hạn chế phát lại → bản cho sinh viên chỉ chứa số đã cộng gộp + trích nguồn.

Chi tiết từng nguồn: `docs/research/data-sources.md` (chưa lập).

## 3. Ca thử đợt 2: Việt Nam xuất khẩu thuốc sang Ấn Độ

Mục đích: kiểm tra hệ thống xử lý được thương mại **theo mặt hàng** và điểm đến **cấp bang/thành phố** ở nước khác.

**Đầu vào (quyết định phía Việt Nam):** `trade.export_volume` (liều/năm), `trade.export_price` (USD/liều),
`trade.quality_cert` (0–1), `trade.channel` (0 đấu thầu công – 1 nhà thuốc tư); mỗi mục có `edge` (Việt Nam → bang/thành phố Ấn Độ)
và dòng mới `product:` theo mã HS (vd HS300460 thuốc sốt rét, HS300410/300420 kháng sinh, HS300490 loại khác gồm thuốc cảm, hạ sốt).

**Đầu ra (engine tự tính, không được nhập):** lượng bán được thật, thị phần, doanh thu và việc làm ngành dược Việt Nam theo tỉnh,
nhập nguyên liệu dược (cả từ Ấn Độ), giá thuốc và số ca bệnh quanh điểm nhập, phản ứng bảo hộ của Ấn Độ (điểm rẽ nhánh D8),
thương mại hai chiều theo mặt hàng, chỉ số quan hệ kinh tế Việt Nam – Ấn Độ.

**Lớp trạng thái cần thêm (mô-đun D15):** nhu cầu (gánh nặng bệnh theo bang, thu nhập, dân số) · cạnh tranh (giá, sản lượng thuốc nội địa Ấn Độ theo mặt hàng)
· rào cản (cấp phép nhập thuốc, thuế theo mặt hàng) · sản xuất Việt Nam (công suất, việc làm, nguyên liệu nhập) · quan hệ (thương mại theo mặt hàng, cán cân, ngoại giao).

**Việc cần chừa sẵn từ đợt 1:** chiều `product` trong bộ biên dịch đầu vào và trong biến dòng chảy; địa danh cấp dưới quốc gia cho nước ngoài.

**Nguồn chấm điểm:** UN Comtrade (HS 6 số, song phương), số liệu sốt rét theo bang của Ấn Độ, khảo sát giá thuốc WHO/HAI.

## 4. Còn mở

- Chi tiết MVP Việt Nam: lưới ô (đề xuất 0,1°), khung ranh giới tỉnh theo thời gian, chuỗi nhân quả mẫu.
- Danh sách biến nội sinh, danh sách cơ chế + nguồn nghiên cứu.
- Công nghệ (lưu trữ, engine, giao diện).
- Giấy phép dữ liệu khi phát cho sinh viên.
