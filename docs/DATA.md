# Dữ liệu lát cắt Tây Nguyên 1990–2010 (huấn luyện) và 2010–2019 (niêm phong)

Dựng bằng một lệnh, chạy lại được sau khi bị ngắt (ghi nguyên tử, dấu hoàn tất trong `data/.state`):

```
.venv\Scripts\python -m pipeline.build          # tải + dựng
.venv\Scripts\python -m pipeline.build --skip-download
.venv\Scripts\python -m pytest pipeline\tests   # kiểm tra theo hợp đồng
```

Kết quả: `data/ref/` (bảng tham chiếu), `data/snapshots/REG.TAY_NGUYEN@1990…2010/` (457 ô 0,1°; **không có @2011…@2019**), `data/truth/` (số thật huấn luyện, tới 2009), `data/sealed/` (số thật 2010–2019, niêm phong).
Nguồn, URL, ngày tải, giấy phép, sha256: `data/raw/SOURCES.md`. File này do nhiều pipeline ghi: `pipeline.build` dựng các mục của nó và giữ nguyên mục của pipeline khác (vd `natural_earth` của `pipeline.globe`, xem docs/GLOBE-DATA.md).

Quy ước (hợp đồng §1): ảnh chụp `@Y` là trạng thái **01/01/Y**, chỉ dựng từ dữ liệu **tới hết Y−1**; `meta.json` ghi `variables.<biến>.source_year` (luôn < Y, có test). Ngoại lệ có chủ đích: rừng `@1990` ngoại suy lùi từ xu hướng TMF 1990–1995 (TMF không có 1989), nhãn `yellow`. Ranh giới tỉnh theo ngày 01/01/Y. Ô thuộc vùng nếu tâm ô nằm trong hợp của 5 tỉnh GADM 4.1 (đúng 4 tỉnh cũ năm 1990, 5 tỉnh từ 2004; vùng không đổi). `lat`, `lon` là góc tây-nam đã làm tròn 1 chữ số; khi tính lại `cell_id` bằng công thức hợp đồng nên cộng sai số nhỏ (1e-9) trước khi lấy floor.

## Niêm phong 2010–2019 (cửa sổ kiểm tra mù)

2010–2019 là cửa sổ kiểm tra mù kế tiếp: **không ai được nhìn giá trị của các năm này** (kể cả người dựng).

1. **Huấn luyện**: ảnh chụp `@1990…@2010` (`@2010` dùng dữ liệu tới 2009) và số thật `data/truth/` tới **2009**.
2. **Niêm phong**: số thật 2010–2019 của mọi biến nội sinh chỉ ở `data/sealed/truth/<biến>.parquet` (cùng lược đồ với `data/truth`, `anchor_lo = anchor_hi = năm`). `data/sealed/README.md` ghi nội dung, sha256, ngày dựng và quy tắc **"chỉ `calibration/peek.py` được đọc"**; `data/sealed/MANIFEST.json` ghi sha256, số dòng, khoảng năm, số ô rỗng và số phép kiểm đạt. Đặc trưng theo ô trung gian của năm >= 2010 nằm ở `data/sealed/.work/` (cùng quy tắc), không ở `data/.state`.
3. **Không dựng `@2011…@2019`** (cần dữ liệu >= 2010). Test chặn.
4. **Không in/ghi log/vẽ/tóm tắt giá trị năm >= 2010**: log chỉ có số dòng, khoảng năm, tên cột, số ô rỗng, số phép kiểm đạt/không đạt, sha256.
5. **Không nội suy qua đường niêm phong**: dòng huấn luyện không nội suy tới mốc >= 2010. Lần dựng này không cần dòng nào phải ngoại suy: mọi nguồn có từng năm tới 2009 (HYDE 3.2.1 có từng năm tới 2017, nên số 2006–2009 là mốc trực tiếp, không nội suy tới HYDE 2010). Quy tắc nếu sau này thiếu mốc: giữ giá trị cũ hoặc ngoại suy từ mốc <= 2009, nhãn yellow/grey, `anchor_hi <= 2009`.
6. File thô `data/raw/*` năm >= 2010 là đầu vào của pipeline; danh sách (`data/raw/SOURCES.md`) chỉ có tên, dung lượng, sha256.
7. **Ngoại lệ có chủ đích, không bị che**: `price.coffee` (World Bank Pink Sheet, Robusta) giữ cả chuỗi tới **2019** trong `data/truth/price.coffee.parquet` (và `data/ref/coffee_price_yearly.csv`) vì giá là đòn bẩy ngoại sinh do người dùng đưa vào làm đầu vào, không phải mục tiêu chấm. Hai test về năm >= 2010 trong `pipeline/tests` loại riêng biến này. `clim.precip_anom` (ngoại sinh nhưng không phải đòn bẩy đầu vào) **được niêm phong**.
8. `data/ref/faostat_coffee_area_vn.csv` và `faostat_coffee_prod_vn.csv` chỉ giữ tới 2009; số 2010–2019 chỉ ở `data/sealed`.

Vai trò file: `calibration/peek.py` là bộ đọc duy nhất của `data/sealed/` (do phần hiệu chỉnh viết); pipeline chỉ ghi.

## Bảng nguồn: năm phủ và trạng thái

| Nguồn | Biến | Huấn luyện (truth, ảnh chụp) | Niêm phong | Nhãn | Trạng thái |
|---|---|---|---|---|---|
| JRC TMF AnnualChange v1_2025 | `land.forest_frac` | 1990–2009 (ảnh chụp @1991…@2010 dùng năm Y−1) | 2010–2019 | green | đã tải, đã dựng |
| WorldPop 1 km (Aggregated) | `pop.total` (**nguồn số dân thật chính từ 2000**) | 2000–2009 | 2010–2019 | yellow | đã tải, đã dựng |
| HYDE 3.2.1 | `pop.total` (nguồn phụ), `land.crop_frac`; vẫn là nguồn của **ảnh chụp** | 1990 và 2000–2009 từng năm; 1991–1999 nội suy 1990→2000 (grey, `anchor_hi = 2000`); ảnh chụp @1991…@2010 | 2010–2017 (HYDE dừng ở 2017) | yellow (nội suy: grey) | đã dựng; HYDE 3.3 vẫn bị chặn bot |
| ESA CCI land cover (v2.0.7cds 1992–2015, v2.1.1 2016–2019) | `land.crop_frac` (nguồn thứ hai, cột `source` bắt đầu bằng `ESA`) | 1992–2009 | 2010–2019 | yellow | đã tải (không cần tài khoản, xem dưới), đã dựng |
| CHIRPS v2 annual | `clim.precip_anom` (khí hậu nền cố định 1981–2005 cho số thật; ảnh chụp nền 1981…Y−1) | 1981–2009 | 2010–2019 | green | đã dựng |
| FAOSTAT QCL (cả nước, cà phê xanh) | `land.coffee_ha` (diện tích thu hoạch), `econ.coffee_prod_t` (sản lượng, tấn; chưa có biến engine tương ứng) | 1986–2009 | 2010–2019 | green (cả nước; xuống vùng: grey) | đã dựng |
| World Bank Pink Sheet | `price.coffee` (Robusta) | 1986–2019, **không bị che** (đòn bẩy ngoại sinh) | — | green | đã dựng |
| GADM 4.1 | ranh giới tỉnh | `data/ref/province_by_year.csv` 1990–2019 (5 tỉnh từ 2004, không đổi tới 2019 `verify`) | — | — | đã dựng |
| GREG | tỷ lệ dân tộc (phương pháp giữ nguyên) | @1990…@2010 | — | grey | **chưa có** điều tra dân số 2009 (và 1989/1999); xem "Người dùng còn phải cung cấp" |
| SRTM 90 m | `land.coffee_suit` | tĩnh | — | yellow | giữ nguyên |
| Tăng tự nhiên | `pop.natural_growth_rate` | mốc 1989 và 1999, `anchor_lo`/`anchor_hi`, lọc `anchor_hi <= Y−1` | — | grey | dòng 1989 đã sửa (xem dưới) |

**Dân số: ảnh chụp vẫn lấy HYDE, số thật chính là WorldPop.** HYDE thấp hơn WorldPop khoảng 20% năm 2000, nên engine bắt đầu từ mức HYDE và so với WorldPop sẽ lệch mức. Chưa đổi ảnh chụp sang WorldPop vì sẽ làm gãy chuỗi @2000→@2001 và đổi hash mọi ảnh chụp; việc này cần quyết định của người dùng (xem phần hiệu chỉnh).

**ESA CCI land cover (không cần tài khoản).** Pipeline đọc COG công khai của Planetary Computer (token ẩn danh) và cắt cửa sổ quanh vùng thành `data/raw/esa_cci_lc/lccs_class_<năm>.tif`. Cách thay thế nếu Planetary Computer đổi hoặc ngừng: tải tay từ CDS: (1) lập tài khoản Copernicus Climate Data Store và chấp nhận giấy phép "Satellite land cover"; (2) lấy khóa API ở trang hồ sơ, ghi vào `%USERPROFILE%\.cdsapirc` (`url: https://cds.climate.copernicus.eu/api` và `key: <khóa>`); (3) `pip install cdsapi` rồi yêu cầu dataset `satellite-land-cover`, `variable=all`, `year` 1992…2019 (`version=v2_0_7cds` cho 1992–2015, `v2_1_1` cho 2016–2019), `format=zip`; (4) cắt lớp `lccs_class` quanh vùng (kinh độ 106,9–109,3, vĩ độ 10,6–15,8) thành GeoTIFF uint8 `data/raw/esa_cci_lc/lccs_class_<năm>.tif` (0 = không dữ liệu); (5) chạy lại `python -m pipeline.build --skip-download`. Lớp cây trồng: 10, 11, 12, 20 = 1; 30 = 0,75; 40 = 0,25 (xem `docs/research/open-data-2006-2019.md`). Có thể gãy chuỗi ở 2015→2016 (đổi phiên bản).

## Sửa tăng tự nhiên 1989 (rò rỉ vào @1990–@1999)

Dòng 1989 của `data/ref/natural_increase_tay_nguyen.csv` từng mượn "TFR vùng/cả nước ~1,5 như 1999", tức thông tin 1999 trong ảnh chụp @1990–@1999. Đã suy lại từ số của Tổng điều tra 1989: TFR Tây Nguyên 5,97 và GFR 179,1 (so với 3,80 và 121,8 cả nước), CDR cả nước 7,3‰ ⇒ tăng tự nhiên ~3,67%/năm (cũ 2,9%), grey, `verify`; chi tiết và nguồn ở `docs/research/vn-demography-tay-nguyen.md` mục 3b. Cột mới `anchor_lo`/`anchor_hi`; `pipeline/snapshot.py:natural_increase_for` chỉ dùng dòng có `anchor_hi <= Y−1`. Ảnh chụp @1990…@1999 được dựng lại (hash đổi), các ảnh chụp khác không đổi.

## Từng biến

| Biến | Dựng từ | Nhãn | Điểm yếu |
|---|---|---|---|
| `land.forest_frac` | JRC TMF AnnualChange cuối năm Y−1, điểm ảnh 30 m, lớp 1+2+4 (nguyên sinh, suy thoái, tái sinh) chia theo điểm ảnh hợp lệ; `@1990` ngoại suy lùi từ 1990–1995 | green (`@1990`: yellow) | TMF chỉ phủ rừng ẩm nhiệt đới: rừng khộp (Đắk Lắk, Đắk Nông phía đông) và rừng thông có thể bị tính thiếu, nên tỷ lệ che phủ thấp hơn số liệu chính thức (khoảng 45% năm 1990, 32% năm 2005 cho cả vùng). Cây lâu năm như cà phê dưới tán có thể bị tính là rừng |
| `land.crop_frac` | HYDE 3.2.1 `cropland` (5 phút ~9 km) chia lại về ô 0,1°; mốc HYDE mới nhất ≤ Y−1 (HYDE có 1970, 1980, 1990, rồi 2000–2017 từng năm; ảnh chụp chỉ dùng tới 2009); nếu cách quá 1 năm thì ngoại suy tuyến tính từ hai mốc cuối trong quá khứ (nhãn grey); giới hạn để rừng + đất canh tác ≤ 1 | yellow (ngoại suy: grey) | Mô hình, thô hơn ô. Ngoại suy 1970→1980→1990 cho cả `@1990`–`@2000` nên dân số `@1990` (3,46 triệu) cao hơn `@1991` (3,26 triệu): lỗi của HYDE, không phải lỗi dựng |
| `pop.total` | HYDE 3.2.1 `popc`, cùng cách chia lại và ngoại suy từ quá khứ | yellow (ngoại suy: grey) | HYDE thấp hơn điều tra và WorldPop năm 2000 (3,33 triệu so với 4,06 triệu điều tra 1999 và 4,13 triệu WorldPop) và tăng chậm hơn (WorldPop 2000→2005: +12%, HYDE: +6%, điều tra 1999→2009: +26%); năm 1990 HYDE (3,3 triệu) lại **cao** hơn mức điều tra suy ra (~2,5 triệu). Cần thay bằng số điều tra dân số 1989/1999 |
| `pop.kinh_share`, `groups.parquet` | GREG (bản đồ Liên Xô thập niên 1960): tỷ lệ diện tích từng nhóm trong ô | grey | GREG là địa lý trước làn sóng di dân; tỷ lệ Kinh toàn vùng chỉ ~5% và không đổi theo năm, thấp hơn nhiều so với thực tế thập niên 1990. Các nhóm GREG chưa có mã trong gazetteer (Ma, Sedang, Cham, Raglai, Sre…) gộp vào `ETH.OTHER`; Mnông và Brao gộp thành `ETH.MNONG` |
| `land.coffee_ha` | FAOSTAT diện tích thu hoạch cà phê xanh cả nước năm Y−1 x 0,75 (tỷ lệ Tây Nguyên, giả định `verify`), phân bổ xuống ô theo trọng số đất canh tác (ha) x độ thích hợp², trần 80% đất canh tác của ô (hợp đồng: cà phê ≤ đất canh tác) | grey | Chưa có số cấp tỉnh. Kết quả lệch: Kon Tum năm 2000 ra ~41 nghìn ha (thực tế nhỏ hơn nhiều), Đắk Lắk ra ~138 nghìn ha (thực tế lớn hơn). Chỉ dùng được cho tổng vùng và xu hướng |
| `land.coffee_young_ha` | `land.coffee_ha` x (H(Y−1)/H(Y−4) − 1), H = FAOSTAT diện tích thu hoạch cả nước, chặn trong [0, 1]; cắt để cà phê + chưa cho trái ≤ đất canh tác của ô | grey | Ước lượng: giữ nguyên tốc độ tăng gộp 3 năm trước ngày bắt đầu (cây vối cho trái sau ~3 năm). Quá cao @1991 (H nhảy 43% năm 1990, trần 1,0 chạm), quá thấp @2001 (số FAOSTAT 2000 nhảy 77%, chạm trần). Không có số thật chấm riêng |
| `pop.natural_growth_rate` (`provinces.parquet`) | `data/ref/natural_increase_tay_nguyen.csv`: mốc 1989 (~2,9%/năm) cho @1990–@1999, mốc 1999 (~2,2%/năm) cho @2000+; giữ nguyên mốc gần nhất ≤ Y−1 | grey | Ước lượng từ chỉ số cả nước và TFR vùng, **không phải số đo** (xem `docs/research/vn-demography-tay-nguyen.md`); mọi tỉnh cùng một giá trị. `verify` bằng Niên giám thống kê / điều tra theo tỉnh |
| `land.coffee_suit` (tĩnh) | Độ cao SRTM 90 m (CGIAR): 0 dưới 150 m, 1 từ 400 đến 1300 m, 0 từ 1700 m; mưa năm TB 1981–1989 (CHIRPS; kết thúc trước ảnh chụp đầu tiên, nên tĩnh và không rò rỉ): 0 dưới 800 mm, 1 từ 1400 đến 2800 mm, 0,3 ở 4000 mm; lấy tích hai điểm | yellow | Quy tắc đơn giản, không có đất. Quá rộng: hơn một nửa số ô đạt 1,0 |
| `clim.precip_anom` | CHIRPS v2 mưa năm Y−1; (mưa năm Y−1 − TB) / độ lệch chuẩn, khí hậu nền 1981…Y−1 của ô | green | `@1990` chỉ có 9 năm nền (1981–1989). Năm 2000 rất ướt (khoảng +3 độ lệch chuẩn) là số thật, thấy ở `@2001` |
| `price.coffee` (world.json) | World Bank Pink Sheet, Robusta, TB 12 tháng của năm Y−1, USD/kg danh nghĩa | green | Chọn Robusta vì Việt Nam chủ yếu trồng Robusta; Arabica nằm trong `data/ref/coffee_price_yearly.csv` |

`provinces.parquet` chứa `pop.total` và `land.coffee_ha` cộng từ các ô của tỉnh (cùng mã biến với mức ô; `meta.json` ghi `also_in`). Tỉnh theo ranh giới năm đó, dùng `data/ref/province_by_year.csv`.

## Ranh giới tỉnh theo năm

GADM 4.1 (trước sáp nhập 2025). Theo ngày 01/01/Y: Gia Lai – Kon Tum còn gộp ở `@1990`, `@1991` và tách từ `@1992` (gazetteer ghi 1991-08). Đắk Nông tách khỏi Đắk Lắk từ `@2004` (gazetteer ghi 2004-01). Cả hai ngày là `verify`: chưa đối chiếu với nghị quyết gốc. GADM không có ranh giới lịch sử nên các tỉnh cũ dựng bằng cách gộp tỉnh hiện nay.

## Kiểm tra rò rỉ qua số nội suy (ảnh chụp và số thật)

Ảnh chụp @Y không được dùng giá trị nội suy mà mốc cuối khoảng nằm ở năm ≥ Y. Kiểm tra pipeline: số dân và đất canh tác HYDE @1991…@1999 dùng mốc HYDE 1990 (và 1980 để ngoại suy), tức `anchor_hi` ≤ 1990 ≤ Y−1;
chưa bao giờ nội suy tới mốc 2000 (nội suy HYDE 1990→2000 chỉ có trong số thật). `meta.json` ghi `anchor_lo`/`anchor_hi` cho hai biến này và `tests` kiểm tra `anchor_hi ≤ Y−1`, nhãn grey khi ngoại suy; không phát hiện trường hợp nào phải sửa trong ảnh chụp.
Ngoại lệ chưa xử lý (ghi để biết): JRC TMF AnnualChange phân loại bằng cả chuỗi thời gian Landsat, nên trạng thái rừng năm Y−1 có thể đã dùng ảnh sau Y−1; ảnh chụp @Y lấy lớp năm Y−1 coi như đo được, `verify` với JRC.

## Số liệu thật (`data/truth/`)

Mỗi dòng có thêm `anchor_lo`, `anchor_hi`: năm các mốc đo được mà giá trị dựa vào. Dòng đo được: cả hai bằng `year`. HYDE 1991–1999 (nội suy): `anchor_lo = 1990`, `anchor_hi = 2000`, nhãn grey.
`calibration/truthguard.py` bỏ mọi dòng có `anchor_hi` ≥ năm bắt đầu cửa sổ kiểm tra, nên số 1991–1998 của số dân và đất canh tác không vào huấn luyện (chúng mang mốc 2000).

**Truth năm Y là trạng thái cuối năm Y (31/12/Y)**; engine so nó với ảnh chụp `@(Y+1)`. Vì vậy mức tỉnh dùng ranh giới ngày 31/12/Y (= 01/01/(Y+1)), và truth giữ giá trị thật từng năm (HYDE 1991–1999 vẫn nội suy, nhãn grey; mưa chuẩn hóa theo khí hậu 1981–2005, không rò rỉ vì truth không vào engine).

- Rừng, đất canh tác, mưa, dân số: mức ô, tỉnh, vùng, 1990–2009 (tỉnh theo ranh giới năm đó; trung bình theo diện tích, dân số là tổng). Cùng nguồn với ảnh chụp nên chỉ dùng để chấm các năm sau năm bắt đầu.
- `pop.total` có hai nguồn trong cột `source`: HYDE (cả giai đoạn, 1991–1999 nội suy nhãn grey) và WorldPop 1 km (2000–2009; **nguồn chính từ 2000**, yellow). Khi chấm cần chọn một nguồn. `land.crop_frac` cũng có hai nguồn: HYDE và ESA CCI land cover (1992–2009, yellow).
- `land.coffee_ha`: chỉ cấp cả nước (`level=region`, `unit_id=VN`), 1986–2009, FAOSTAT; `econ.coffee_prod_t` (sản lượng, tấn) cùng cấp, chưa có biến engine. `price.coffee`: `level=region`, `unit_id=WORLD`, 1986–**2019** (không bị che, xem phần niêm phong). Hợp đồng chỉ có ba mức nên dùng tạm cách này.
- `events.csv` chỉ có dòng tiêu đề, mã hóa tay về sau.

## Nguồn đã bỏ qua hoặc thay thế

- HYDE 3.3: máy chủ đòi vượt bài kiểm tra bot, không giải. Thay bằng HYDE 3.2.1 (DANS, CC0). File `baseline.zip` 5,3 GB vượt giới hạn 3 GB nên chỉ lấy 18 phần tử cần dùng (khoảng 160 MB) bằng HTTP Range.
- JRC TMF tải trực tiếp: máy chủ JRC lỗi chứng chỉ TLS. Dùng bản sao COG trên source.coop (Epoch).
- GPW v4 (cần tài khoản NASA Earthdata): bỏ; WorldPop dùng thay cho 2000–2019.
- ESA CCI qua CDS (cần tài khoản): bỏ; dùng COG công khai của Planetary Computer, xem trên.
- Niên giám thống kê (PDF, tải tay) và IPUMS (cần đăng ký): chưa lấy.
- Giấy phép SRTM, WorldPop, Pink Sheet chưa đọc được nguyên văn trên trang (`verify` trong SOURCES.md). GADM không cho tái phân phối: không đưa ranh giới GADM nguyên bản cho sinh viên.

## Người dùng còn phải cung cấp

0. **Tổng điều tra 1989, 1999, 2009 và 2019 theo tỉnh** (số dân, tỷ lệ Kinh và dân tộc, số sinh/chết 12 tháng, di cư 5 năm) và **Niên giám thống kê của Tổng cục Thống kê: diện tích cà phê theo tỉnh 1990–2019** (thay phân bổ grey từ số cả nước). Điều tra 2009 chưa có trong pipeline: tỷ lệ dân tộc vẫn lấy GREG (thập niên 1960) có kéo theo mốc 1989/1999 nếu bạn cung cấp (`data/ref/kinh_share_anchors.csv`); mốc 2009 chỉ được dùng cho ảnh chụp @2010 trở đi, mốc 2019 là dữ liệu niêm phong (nhập vào `data/sealed` qua chủ sở hữu pipeline, không vào `data/ref`).

1. IPUMS International Việt Nam 1989 và 1999 (tải sau khi đăng ký): tỷ lệ Kinh theo tỉnh. Ghi vào `data/ref/kinh_share_anchors.csv` với cột `gadm_gid_1,year,kinh_share` (GID_1 hiện nay, ví dụ VNM.15_1 là Đắk Lắk); chạy lại với `--force-snapshots` thì pipeline kéo tỷ lệ Kinh theo số đó (chỉ áp cho ảnh chụp có năm > năm điều tra, giữ mốc gần nhất).
2. Niên giám thống kê: diện tích cà phê theo tỉnh 1986–2019 (và dân số tỉnh; năm >= 2010 là dữ liệu niêm phong) để thay phân bổ `grey` hiện tại.
3. Xác nhận ngày tách tỉnh (1991, 2004) và tỷ lệ cà phê Tây Nguyên trong cả nước (0,75).
4. Mã dân tộc cho các nhóm đang gộp vào `ETH.OTHER` nếu cần (gazetteer hiện chưa có Cơ Ho, Sedang, Ma, Chăm, Raglai…).
5. Mã hóa tay `events.csv`.
6. Tổng điều tra 1989 và 1999 theo tỉnh (số dân, số sinh/chết 12 tháng, di cư 5 năm) và Niên giám thống kê bảng "tỷ lệ tăng tự nhiên theo địa phương": thay `data/ref/natural_increase_tay_nguyen.csv` (hiện là ước lượng, grey) và cho mốc dân số đo được thay HYDE.
