# Quả địa cầu và dòng thời gian nhánh: hợp đồng dữ liệu (bản 0.1, 2026-12-08)

User chốt 2026-12-08:
- Trang Bản đồ là **quả địa cầu 3D tròn, đúng tỉ lệ**, kéo để xoay, cuộn để zoom, phủ cả thế giới theo lưới ô (SPEC D5, D13).
- Trỏ chuột vào bất kỳ đâu chỉ hiện **thông tin cơ bản**: tên vùng (tỉnh/bang, nước) và tên dân tộc. Chưa có thì để trống.
- Mọi dữ liệu toàn cầu đã tải được đều đưa lên làm lớp tô màu.
- Tìm kiếm thì bay tới đúng chỗ. Nhiều nơi trùng tên thì hiện danh sách để chọn một.
- Tìm ra **Tây Nguyên** thì hiện đầy đủ thông tin như trang Bản đồ cũ: hiện trạng, các ô chi tiết, nút chạy. Hiện chỉ Tây Nguyên chạy được.
- Trang Nhánh là **dòng thời gian nằm ngang, phân nhánh toả dần ra**: nhánh gốc là trục giữa, các nhánh tách ra tại điểm nhập tác động.

Cách dựng lại dữ liệu `ui/static/globe/` (nguồn, tham số, lệnh, sha256, kiểm tra): [GLOBE-DATA.md](GLOBE-DATA.md).

## 1. Niêm phong (bắt buộc)

- Lớp toàn cầu chỉ dùng năm **≤ 2009**.
- Không mở file thô năm ≥ 2010: HYDE 2010+, ESA CCI 2010+, TMF 2010+, WorldPop 2010+.
- CHIRPS là một file nhiều năm. Chỉ đọc các lát năm ≤ 2009 theo chỉ số, không in hay tóm tắt năm sau đó.
- Không đọc `data/sealed/`.

## 2. Lưới

- Lưới toàn cầu 0,5°: rộng `W = 720`, cao `H = 360`.
- Chỉ số ô `i = row * 720 + col`.
- Hàng 0 là dải vĩ độ 90°N → 89,5°N; cột 0 là kinh độ −180° → −179,5°.
- Tâm ô: `lat = 89.75 − 0.5·row`, `lon = −179.75 + 0.5·col`.

## 3. File tĩnh (`ui/static/globe/`, do `python -m pipeline.globe` sinh ra)

Tổng dung lượng ≤ 40 MB. Mọi mảng nhị phân là little-endian và không có header.

| File | Nội dung |
|---|---|
| `meta.json` | Mô tả tất cả file và lớp bên dưới; `version`; nguồn kèm giấy phép |
| `country.u16` | Uint16[W·H]: chỉ số nước trong `names.json.countries` (+1); 0 = biển hoặc không có |
| `admin1.u16` | Uint16[W·H]: chỉ số tỉnh/bang trong `names.json.admin1` (+1); 0 = không có |
| `ethnic.u16` | Uint16[W·H·3]: tối đa 3 nhóm dân tộc (GREG) chiếm diện tích lớn nhất trong ô, chỉ số trong `names.json.ethnic` (+1); 0 = trống. Chỉ tính nhóm chính (`G1`) của từng đa giác GREG; nhóm phụ `G2`, `G3` bị bỏ (hạng 1 đến 3 là theo diện tích lấy mẫu của các đa giác nhóm chính, không phải theo nhóm phụ). Xem GLOBE-DATA.md |
| `names.json` | Ba danh sách bên dưới |
| `borders0.json` | Đường biên quốc gia: `{"lines": [[lon,lat,lon,lat,...], ...]}`, đã giản lược |
| `borders1.json` | Đường biên tỉnh/bang, cùng dạng, giản lược mạnh hơn |
| `layers/<var>_<year>.u8` | Uint8[W·H]: 0 = không có số liệu; 1..255 = mã hoá theo `meta.layers[var]` |

Ba danh sách trong `names.json`:
- `countries`: `[{iso3, name, name_en, centroid: [lon,lat], bbox: [w,s,e,n]}]`
- `admin1`: `[{name, name_en, country: <chỉ số>, centroid, bbox}]`
- `ethnic`: `[{name, name_en}]`

`bbox` là `[tây, nam, đông, bắc]`. Hình bị cắt ở kinh tuyến ±180° (Chukotka, Fiji, đảo xa của Hoa Kỳ, ...) có `tây > đông` (băng qua kinh tuyến 180°, ví dụ Chukotka `[157.7, 61.8, -169.6, 70.1]`); chỉ Nam Cực là `[-180, ..., 180]` thật sự. Người dùng bbox phải xử lý `đông < tây` (cộng 360 cho đông).

`name` là tên tiếng Việt nếu nguồn có (Natural Earth `NAME_VI`), nếu không thì lấy `name_en`.

`meta.layers[var]` có dạng:
```
{label, unit, years: [...], scale: "linear"|"log", min, max, source, method, conf: "do_duoc"|"gian_tiep"|"suy_luan"}
```
- `source` là tên ngắn hiện trên giao diện ("HYDE 3.2.1", "CHIRPS"); `method` mô tả cách tính, chỉ để tài liệu.
- Giải mã: `v = min + (b−1)/254·(max−min)`. Với `log`, khoảng min..max là của log10(giá trị).
- Lớp tối thiểu:
  - `pop_density`: HYDE popc, người/km², log, năm 1970, 1980, 1990, 2000–2009;
  - `cropland_frac`: HYDE cropland chia diện tích ô, 0–1, cùng năm với `pop_density`;
  - `precip_mm`: CHIRPS, mm/năm, năm 1990–2009, chỉ có từ 50°S tới 50°N.

## 4. Tìm kiếm: `GET /api/search?q=&limit=`

Kết quả giữ nguyên các mục cũ (địa danh trong catalog của bộ biên dịch, có trường `map`) và thêm mục toàn cầu. Mỗi mục:
```
{id, name, kind, kind_label, context, lat, lon, bbox|null, cells_url|null, region|null, others: [...]}
```
- `kind` ∈ `country | admin1 | place | ethnic | region | province`.
- `kind_label` là chữ tiếng Việt: "Nước", "Tỉnh/bang", "Thành phố", "Dân tộc", "Vùng", "Tỉnh".
- `context`: ví dụ "Tỉnh · Việt Nam" hay "Thành phố · Hoa Kỳ". Dùng để phân biệt các nơi trùng tên.
- `region`: mã vùng chạy được (`REG.TAY_NGUYEN`) nếu mục thuộc vùng đã có ảnh chụp, nếu không thì `null`.
- Dân tộc thì có `cells_url = /api/globe/ethnic_cells?id=<k>`, trả `{cells: [i,...]}` để tô các ô.
- So khớp không phân biệt dấu (hạ chữ thường, đ thành d, bỏ dấu, gộp khoảng trắng và gạch nối). Mỗi mục có tên chính (`name`) và tên khác (tên tiếng Anh `name_en`, tên GREG, các tên trong danh mục); tên khác cũng được xét.
- Trước khi so, tên và truy vấn bị bỏ các từ hành chính chung: parish, province, county, district, department, region, state, prefecture, tỉnh, quận, huyện, hạt, khu vực, vùng, bang (nếu bỏ hết thì giữ nguyên). Vì vậy "paris" không ra "Paget Parish".
- Ba mức khớp, không có khớp chứa chuỗi tuỳ ý:
  - 0: trùng hẳn tên;
  - 1: truy vấn là phần đầu của cả tên;
  - 2: mọi từ của truy vấn là phần đầu của các từ liên tiếp trong tên (tách ở dấu cách, gạch nối, dấu nháy). Ví dụ "e de" khớp "Ê Đê" (mức 0) nhưng không khớp "Valle del Cauca"; "ede" không khớp "Sweden".
  - Mức 2 chỉ được trả khi có dưới 5 kết quả mức 0 và 1.
- Mã nước (iso2, iso3, và id nước trong danh mục) chỉ khớp khi truy vấn đúng 2 hoặc 3 chữ; tính mức 1 và đứng sau các tên khớp mức 1 (nên "de" không đưa Đức lên đầu trên các tên bắt đầu bằng "De").
- Thứ tự: mức, rồi (mã nước sau), rồi vùng chạy được đứng trước, rồi nước, tỉnh, dân tộc, thành phố (đông dân trước).
- Khớp bằng tên khác thì tên đó được thêm vào cuối `context`, ví dụ "Nước · Châu Âu · Germany" khi gõ "germany", "Dân tộc · Việt Nam · Rhade".
- Tỉnh/bang và thành phố cùng tên (chuẩn hoá) có tâm cách nhau dưới 0,5° là một mục: giữ `bbox` và loại của tỉnh/bang, `kind_label` "Thành phố", `context` của thành phố (ví dụ Paris, Hà Nội). Mục trùng cả `name` lẫn `context` chỉ giữ một.
- Thành phố lấy từ Natural Earth populated places.

## 5. Giao diện quả địa cầu (`ui/static/view_map.js` + `ui/static/globe.js`)

- Dùng three.js để sẵn trong `ui/static/vendor/three/`, bản MIT chép từ `D:\output\threejs-kit\vendor\three`. Chạy được hoàn toàn không cần mạng.
- Quả cầu bán kính 1, camera phối cảnh. Kéo để xoay, có quán tính. Cuộn hoặc chụm hai ngón để zoom: từ thấy cả quả cầu tới khoảng 30 km trên màn hình. Không cho kéo lệch tâm.
- Nền là màu đất và biển nhạt, lớp tô màu vẽ lên một canvas 720×360 (hoặc to hơn) dùng làm texture. Đường biên vẽ bằng `LineSegments` nổi trên mặt cầu, đường biên tỉnh chỉ hiện khi zoom gần.
- Trỏ chuột: raycast ra vĩ độ, kinh độ, ô. Tooltip nhỏ gồm tên tỉnh/bang, tên nước, và dòng "Dân tộc: …". Chỗ nào không có thì bỏ dòng đó. Trên biển thì không hiện gì.
- Tây Nguyên: khi zoom gần, phủ các ô chi tiết của ảnh chụp (từ `/api/cells`) lên mặt cầu. Bấm vào, hoặc chọn từ ô tìm kiếm, thì mở bảng bên trái như trang Bản đồ cũ: hiện trạng, năm, nút "Nhập tác động".
- Hộp "Tô màu theo": Không, Dân số, Đất canh tác, Mưa. Có thanh năm riêng cho lớp toàn cầu, chỉ gồm các năm có trong `meta`. Có chú giải và nhãn nguồn nhỏ.
- Nút "Bản đồ phẳng" / "Quả cầu" ở góc điều khiển: quả cầu trải thành bản đồ phẳng equirectangular trong khoảng 1 giây (và ngược lại), giữ nguyên nơi đang nhìn; ở bản đồ phẳng kéo quấn vòng theo kinh độ, kẹp theo vĩ độ, zoom neo theo con trỏ, mọi chức năng khác (trỏ, tìm kiếm, lớp màu, Tây Nguyên) giữ nguyên. Chế độ được nhớ trong `localStorage`.
- Chữ trên giao diện theo skill `tu-ngu-giao-dien`.
- Chi tiết dựng lại từ đầu (three.js, camera, texture, biên, hover, ô Tây Nguyên, tìm kiếm, cách chụp ảnh): [`docs/GLOBE-UI.md`](GLOBE-UI.md).

## 6. Dòng thời gian nhánh (`ui/static/view_tree.js`)

- Trục hoành là thời gian thật, tính theo tháng từ năm bắt đầu.
- Nhánh gốc ("Không nhập gì") là một đường sáng nằm giữa.
- Mỗi nhánh tách khỏi nhánh cha tại tháng nhập tác động đầu tiên, uốn cong toả ra trên hoặc dưới. Nhánh con của nhánh con toả ra xa hơn.
- Có nhiều điểm xuất phát (vùng, năm) thì mỗi nhóm là một dòng riêng.
- Mỗi điểm nhập tác động là một nút sáng. Trỏ vào thì hiện các thao tác, bấm vào thì mở Kết quả của nhánh đó.
- Kéo để trượt, cuộn để phóng to hoặc thu nhỏ trục thời gian.
- Nền tối, đường sáng phát quang. Không dùng logo hay tên của phim nào.
- Dữ liệu lấy từ `/api/runs` có sẵn (trường cha, nhánh, ảnh chụp, các thao tác).
- Chi tiết dựng lại từ đầu (dữ liệu, thuật toán xếp làn, hình học, kiểu phát quang, chụp màn hình): [`docs/TIMELINE-UI.md`](TIMELINE-UI.md).
