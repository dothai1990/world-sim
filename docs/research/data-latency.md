# Độ trễ và độ mới của các nguồn dữ liệu (data latency)

Ngày tra cứu: 2026-12-07. Nguồn chính thức được ưu tiên; chỗ nào không mở được trang chính thức (nhiều trang EOG/JRC/SEDAC báo lỗi chứng chỉ khi tải) thì ghi `verify`. Ô "Đã xác nhận?" chỉ là "có" khi số liệu trong hàng đến từ trang chính thức hoặc kho chính thức của nhà phát hành. Ghi chú trong ngoặc cho biết phần nào còn thiếu.

## 1. Bảng

| Nguồn | Tần suất cập nhật | Dữ liệu mới nhất tới | Phiên bản / ngày phát hành | Độ trễ điển hình | Đã xác nhận? | URL |
|---|---|---|---|---|---|---|
| JRC Tropical Moist Forest (TMF) | Hằng năm, thường tháng 3-4 (theo FAQ của JRC) | Năm 2025 (annual change 1990-2025, Landsat tới 2025) | v1_2025; ngày chính xác không thấy | ~3-4 tháng sau cuối năm | có | https://forobs.jrc.ec.europa.eu/TMF/data.php |
| Hansen Global Forest Change (UMD/GLAD) | Hằng năm | Mất rừng năm 2025 (2000-2025) | v1.13 (GEE: `UMD/hansen/global_forest_change_2025_v1_13`); ngày phát hành không có trên trang GEE | Khoảng vài tháng tới 1 năm sau kỳ dữ liệu (`verify` ngày) | có (phiên bản/kỳ); ngày `verify` | https://developers.google.com/earth-engine/datasets/catalog/UMD_hansen_global_forest_change_2025_v1_13 |
| ESA CCI Land Cover / C3S Land Cover | Hằng năm (CDS ghi ngày cập nhật 2026-11-19) | Trang CDS chỉ ghi "1992 đến nay"; không nêu năm cuối. Ước tính 2024 hoặc 2025 `verify` | v2.0.7cds (1992-2015); v2.1.1 (từ 2016). CCI gốc dừng ở 2020, C3S nối tiếp | ~1 năm (CDS ghi "one year delay") | `verify` | https://cds.climate.copernicus.eu/datasets/satellite-land-cover |
| HYDE | Không định kỳ, mỗi vài năm | HYDE 3.5: tới 2024 (trang Utrecht) hoặc 2025 (trang DCEHN), hai nguồn mâu thuẫn | HYDE 3.5, bài báo phiên bản còn "in prep"; HYDE 3.3 là bản đã công bố ổn định. Ngày `verify` | Không áp dụng (mô hình tái dựng, kỳ cuối là ước lượng) | `verify` | https://public.yoda.uu.nl/geo/UU01/F45D44.html |
| CHIRPS (v2 / v3) | v3: bản sơ bộ sau 2 ngày mỗi pentad; bản cuối hằng tháng (tuần thứ 3 của tháng sau). v2 tiếp tục sản xuất hết 2026 | Gần hiện tại (1981-nay, 60N-60S) | CHIRPS v3 thay v2.0; v2 sẽ ngừng sau 2026 | 2 ngày (sơ bộ) / ~3 tuần (bản cuối) | có | https://www.chc.ucsb.edu/data/chirps3 |
| CRU TS | Khoảng 1 lần/năm (v4.06 5/2022, v4.07 4/2023, v4.08 6/2024, v4.09 3/2025, v4.10 6/2026) | Tháng 12/2025 (1901-2025) | v4.10, 25/06/2026 | ~6 tháng sau cuối năm | có | https://crudata.uea.ac.uk/cru/data/hrg/ |
| VIIRS nighttime lights, EOG annual VNL | Hằng năm | Năm 2024 (theo catalog GEE; không tìm thấy 2025) | VNL v2.2 (annual); ngày phát hành `verify` | ~1 năm trở lên `verify` | `verify` (trang EOG không tải được) | https://eogdata.mines.edu/products/vnl/ |
| VIIRS nighttime lights, EOG monthly | Hằng tháng | Chưa xác nhận được tháng cuối; thường gần hiện tại `verify` | Nhánh v2.1 (monthly); `verify` | Vài tuần tới 2 tháng `verify` | `verify` | https://eogdata.mines.edu/products/vnl/ |
| Harmonized DMSP-VIIRS | Không định kỳ, do nhóm nghiên cứu cập nhật | Bản gốc Li et al.: 1992-2018 (figshare, bản 8 năm 2023). Bản nối dài: Cheng et al. ESSD 2026 (1992-2024, 500 m hằng tháng); một bản Zenodo 06/2026 ghi 1992-2025 chưa kiểm | figshare 9828827 (Li 2020); ESSD 18, 3449 (2026) | 1-2 năm | `verify` | https://essd.copernicus.org/articles/18/3449/2026/ |
| GPW (Gridded Population of the World) | Đã ngừng (không có bản sau v4.11) | Mốc tham chiếu 2000, 2005, 2010, 2015, 2020 | GPWv4.11, tháng 11/2020 | Không áp dụng (đóng băng) | có | https://www.earthdata.nasa.gov/data/projects/gpw |
| WorldPop | Theo đợt (R2025A là bản mới của dự án Global 2015-2030) | 2015-2030 (có cả năm tương lai, là mô hình hóa) | R2025A v1, ghi rõ là bản alpha | Theo năm của tổng dân số quốc gia dùng để ép khớp (UN WPP 2024) | có | https://hub.worldpop.org/geodata/listing?id=135 |
| PRIO-GRID | Không định kỳ | 1885-2024 | v3.0.0 alpha (cập nhật 18/09/2025); có bản beta v3.0 năm 2026, chưa thấy bản cuối | ~1 năm | `verify` | https://www.prio.org/data/40 |
| GADM | Không định kỳ | Không áp dụng (ranh giới hiện hành) | 4.1 (Wikipedia ghi 16/07/2022; trang GADM không ghi ngày) | Không có kế hoạch rõ | có (phiên bản); ngày `verify` | https://gadm.org/download_world.html |
| geoBoundaries | Bản số lớn ít khi ra; có API "current" cập nhật liên tục | Ranh giới hiện hành | v6.0.0 "Modeg", 14/09/2023 | Thay đổi nhỏ tức thời qua API, bản số chậm | có | https://www.github.com/wmgeolab/geoBoundaries/releases |
| GREG | Đã ngừng, tĩnh | Bản đồ dân tộc thời Liên Xô (Atlas Narodov Mira, 1964), gắn nhãn 1946-2010 | Weidmann, Rød, Cederman 2010 (JPR); không có số phiên bản chính thức | Không áp dụng (đóng băng) | có | https://icr.ethz.ch/data/greg/ |
| EPR / GeoEPR | Không định kỳ, vài năm một lần | Không xác nhận được bản mới nhất; EPR-O v2.0 (2024) tới 2019; lõi EPR thường tới ~2021 `verify` | Dataset Family 2014 (tới 2013), các bản sau `verify`; kho dữ liệu GROWup | 2-4 năm | `verify` | https://growup.ethz.ch |
| Glottolog | 1-2 bản/năm | Phân loại ngôn ngữ hiện hành | 5.3, 02/03/2026 (5.2 ngày 27/05/2025, 5.2.1 ngày 11/06/2025) | Không áp dụng | có | https://glottolog.org/ |
| Ethnologue | Hằng năm, ra vào tháng 2 | Hiện hành | Ấn bản 29, 21/02/2026 (7.170 ngôn ngữ). Ấn bản in cuối cùng; bản trực tuyến thu phí | Không áp dụng | có | https://www.ethnologue.com/ethnoblog/welcome-29th-edition/ |
| World Bank Pink Sheet | Hằng tháng (đầu tháng) | Tháng 11/2026 | Ấn bản 12/2026 (đăng 2/12/2026); kỳ sau 05/01/2027 | ~2-5 ngày | có | https://www.worldbank.org/en/research/commodity-markets |
| World Bank WDI | Hằng quý (2026: 24/02, 08/04, 01/07, 08/10) | Phần lớn chỉ số tới 2024; tài khoản quốc gia và dân số 2025 đã vào từ bản 07/2026 | Bản 10/2026 (đăng 08/10/2026) là bản thấy được; bản 12/2026 chưa kiểm | 1-2 năm cho đa số chỉ số, vài tháng cho GDP và dân số | có | https://datatopics.worldbank.org/world-development-indicators/ |
| FAOSTAT (crops, QCL) | Hằng năm, cuối năm | Năm 2024 (đăng 31/12/2025); bản có 2025 lên lịch tháng 12/2026 | Đợt 12/2025; đợt 12/2026 "Crops and livestock products (Production)" chưa có ngày cụ thể | ~12 tháng | có | https://www.fao.org/statistics/upcoming-data-releases/en |
| UN Comtrade | Liên tục theo từng nước báo cáo; không có lịch cố định | Năm trước thường chưa đủ; nước báo cáo muộn thêm dần. Hàng năm từ 1962, hàng tháng từ 2000 | Không có phiên bản (cơ sở dữ liệu sống) | Chính thức: sơ bộ trong năm, số cuối vào cuối năm sau; ước 1-2 năm cho đủ nước `verify` | `verify` (con số trễ chưa thấy trên trang chính thức) | https://comtrade.un.org/DataAvailability |
| UN WPP | 2 năm/lần | Ước lượng tới 2023, dự báo tới 2100 (WPP 2024) `verify` mốc năm chia | WPP 2024, ra ngày 11/07/2024 (ấn bản thứ 28). Không thấy bản 2026 | Ước lượng thật có độ trễ ~1 năm | có | https://population.un.org/wpp/ |
| V-Dem | Hằng năm, tháng 3 | Năm 2025 (1789-2025; 179 nước có điểm 2025, tính tại 31/12) | v16, 03/2026 | ~3 tháng | có | https://v-dem.net/data/the-v-dem-dataset/ |
| Maddison Project | Mỗi 2-3 năm (2013, 2018, 2020, 2023) | Bản 2023 (khoảng tới 2022 `verify`) | MPD 2023; không có bản 2026 | 1-2 năm | có (bản); kỳ cuối `verify` | https://www.rug.nl/ggdc/historicaldevelopment/maddison/releases/ |
| Penn World Table | Vài năm/bản | 2023 (185 nước, 1950-2023) | PWT 11.0, 07/10/2025 (FRED ghi 28/10/2025) | ~2 năm | có | https://www.rug.nl/ggdc/productivity/pwt/pwt-releases/pwt110 |
| UCDP GED (hằng năm) | Hằng năm, giữa năm | Năm 2025 (1989-2025) | GED 26.1; ngày phát hành không có trên trang | ~6 tháng | có | https://ucdp.uu.se/downloads/ |
| UCDP Candidate Events | Hằng tháng | Tháng 9/2026 (bản 26.0.10 đăng 10/2026; bản tích lũy 26.01.26.09 cho 01-09/2026) | 26.0.10, 10/2026 | ~1 tháng | có | https://ucdp.uu.se/downloads/ |
| ACLED | Hằng tuần (thứ hai/thứ ba); tài khoản có quyền cao hơn nhận dữ liệu hằng ngày cho vài nơi | Gần hiện tại, độ trễ khác nhau theo nước | Cơ sở dữ liệu sống, có update log | ~1 tuần (có nước trễ tới ~6 tháng, ví dụ nguồn đối tác) | có | https://acleddata.com/use-access/when-are-acled-data-updated |
| GDELT | 15 phút (GDELT 2.0); GDELT 5 đã báo trước nhưng chưa xác nhận ra mắt | Gần thời gian thực | GDELT 2.0 (từ 2015); bản sao trên AWS ghi "không còn cập nhật" | 15 phút (kể cả bản sao AWS có thể dừng) | `verify` (chưa mở trang gdeltproject.org) | https://www.gdeltproject.org/data.html |
| GSO/NSO Niên giám thống kê | Hằng năm | Số liệu năm 2025 | Niên giám 2025, đăng khoảng 10/08/2026 (có phụ lục 34 tỉnh sau sắp xếp từ 63) | ~7-8 tháng | có | https://www.nso.gov.vn/default/2026/07/nien-giam-thong-ke-2025/ |
| Điều tra dân số Việt Nam qua IPUMS International | Mỗi mẫu theo kỳ tổng điều tra | Mẫu có thấy: 1989 (5%), 1999 (3%), 2009 (15%). Chưa thấy mẫu 2019 | Không có phiên bản chung | 10+ năm (kỳ 2019 chưa thấy trên IPUMS) | `verify` | https://international.ipums.org/international/ |
| VHLSS | Hằng năm (năm chẵn đầy đủ module, năm lẻ rút gọn) | Vòng 2024 (kết quả chính thức) | "Kết quả khảo sát mức sống dân cư Việt Nam 2024", đăng 31/03/2026; số sơ bộ 01/2025. Vòng 2025/2026 chưa thấy | ~15 tháng cho kết quả chính thức | có | https://www.nso.gov.vn/en/data-and-statistics/2026/03/results-of-the-viet-nam-household-living-standards-survey-2024/ |

Số hàng còn `verify`: 10 trên 32 (ESA CCI, HYDE, VNL annual, VNL monthly, harmonized DMSP-VIIRS, PRIO-GRID, EPR/GeoEPR, Comtrade, GDELT, IPUMS Việt Nam). Ngoài ra có vài ô con `verify` (ngày phát hành Hansen, ngày GADM, kỳ cuối Maddison, mốc năm chia của WPP) nằm trong các hàng đã ghi "có".

## 2. Nhận xét

**Gần thời gian thực (ngày tới vài tuần)**
- GDELT (15 phút), ACLED (hằng tuần), UCDP Candidate (hằng tháng, trễ ~1 tháng), CHIRPS v3 (2 ngày tới 3 tuần), Pink Sheet (hằng tháng, 2-5 ngày), VIIRS hằng tháng (trễ vài tuần, `verify`).

**Trễ khoảng 1-2 năm (cập nhật hằng năm, kỳ cuối là năm t-1 hoặc t-2)**
- Trễ ngắn (3-8 tháng, kỳ cuối 2025): TMF, Hansen, CRU TS, V-Dem, UCDP GED, Niên giám thống kê 2025.
- Trễ khoảng 1 năm (kỳ cuối 2024): WDI (đa số chỉ số), FAOSTAT, VNL annual, PRIO-GRID, WPP (ước lượng tới 2023), ESA CCI/C3S (có lẽ 2024-2025 `verify`), harmonized nightlights.
- Trễ khoảng 2 năm hoặc hơn: PWT 11.0 (tới 2023), Maddison 2023, Comtrade (đủ nước), VHLSS (kết quả chính thức 2024), EPR/GeoEPR, IPUMS Việt Nam (mẫu cuối 2009).

**Đóng băng hoặc ngừng cập nhật**
- GPW (v4.11, mốc 2020), GREG (bản đồ 1964), CCI Land Cover gốc (dừng 2020, nay do C3S nối tiếp), CHIRPS v2 (dừng sau 2026, thay bằng v3), HYDE 3.3 (ổn định, 3.5 chưa xuất bản bài báo), Ethnologue bản in (bản 29 là bản in cuối). Mẫu IPUMS 1989, 1999, 2009 cố định. GADM 4.1 và geoBoundaries 6.0.0 là ranh giới "đứng yên", chỉ geoBoundaries có API cập nhật nhỏ.

**Hệ quả cho trình mô phỏng muốn chụp ảnh tới "hôm nay"**
- Snapshot đầy đủ muộn nhất mà không phải dự đoán lớp nào: năm 2023. Cái ghìm là PWT 11.0 (2023), WPP (ước lượng thật tới 2023) và Maddison (khoảng 2022, `verify`).
- Snapshot năm 2024 làm được nếu chấp nhận ước lượng nhỏ cho một vài lớp kinh tế (PWT, Maddison nối thêm 1 năm bằng tăng trưởng GDP từ WDI). Các lớp không gian tới 2024-2025 (TMF, Hansen, VNL 2024, PRIO-GRID, CRU, WorldPop) và các lớp chính trị, xung đột (V-Dem, UCDP tới 2025) đều đủ.
- Để chạm "hôm nay" (cuối 2026): lớp tự nhiên và xung đột có thể lấy gần thực (CHIRPS, CRU tới 2025, UCDP Candidate, ACLED, GDELT, Pink Sheet cho giá hàng hóa). Những lớp phải nowcast hoặc ngoại suy cho 2025-2026: dân số theo lưới (dùng WorldPop R2025A, đã có 2025-2030 nhưng là mô hình), GDP/PWT/Maddison, thương mại Comtrade, sản lượng nông nghiệp (FAOSTAT 2025 sắp có 12/2026), phân bố dân tộc/ngôn ngữ (tĩnh, giữ nguyên), land cover (ESA CCI/C3S, lấy năm gần nhất và giữ), ánh sáng ban đêm (VNL 2025 chưa thấy), và với Việt Nam: VHLSS 2025+, điều tra dân số (mẫu IPUMS cũ nhất 2009, kỳ 2019 chưa có trên IPUMS) cần ước lượng từ niên giám 2025.
- Khuyến nghị: gắn mỗi lớp một cờ `observed / nowcast / frozen` và một "năm quan sát cuối" riêng trong metadata snapshot, thay vì ép mọi lớp về một năm chung.
