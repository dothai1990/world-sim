# Nguồn dữ liệu cho lát cắt dọc Tây Nguyên 1986–2005

Ngày tra cứu: 2026-12-07. Quy ước: số liệu/ID **không xác nhận được trên trang chính thức** gắn `verify`. Mục "đã xác nhận" nghĩa là đã đọc trên trang chính thức trong phiên này.

Chuỗi nhân quả cần kiểm: giá cà phê thế giới -> diện tích cà phê -> nhập cư (chủ yếu Kinh) -> mất rừng / chuyển đổi đất -> mất đất tập quán của Ê Đê, Gia Rai, M'Nông, Ba Na -> căng thẳng (2001, 2004).

## 1. Bảng tổng hợp nguồn

Viết tắt: GEE = Google Earth Engine. "Phủ VN" = có Việt Nam.

### 1a. Lưới / vệ tinh

| Nguồn | URL chính thức | Năm | Độ phân giải | Định dạng | Truy cập / giấy phép / phát lại cho sinh viên | GEE | Lưu ý chất lượng |
|---|---|---|---|---|---|---|---|
| PRIO-GRID 2.0 | https://grid.prio.org | 1946–2014 (codebook v2.0, 2016); có thể đã có bản mới hơn `verify` | 0,5° toàn cầu, theo năm | CSV/shapefile/API | Mở; giấy phép `verify` (thường CC-BY kiểu học thuật) | Không | Biến theo năm gồm ánh sáng đêm DMSP, rừng (Globcover/ISAM-HYDE), số nhóm EPR bị loại trừ (từ 1946). Nhiều biến chỉ từ 1990s. Thô hơn 0,1° ta cần: chỉ dùng làm khung định danh ô, không làm nguồn chính. Danh sách biến đầy đủ phải đọc ở codebook (https://grid.prio.org/extensions/PRIO-GRID-Codebook.pdf) `verify` |
| GPW v4.11 | GEE: https://developers.google.com/earth-engine/datasets/catalog/CIESIN_GPWv411_GPW_Population_Count | 2000, 2005, 2010, 2015, 2020 (đã xác nhận) | ~1 km (30 arc-sec) (đã xác nhận) | GeoTIFF | Mở, CC-BY-4.0 (đã xác nhận trên GEE); tổng hợp phát lại được kèm trích nguồn | `CIESIN/GPWv411/GPW_Population_Count` | Không có trước 2000. Dựng từ dữ liệu điều tra theo đơn vị hành chính -> sai số cao ở vùng thưa dân |
| WorldPop | https://www.worldpop.org | 2000–2020 `verify` | 100 m / 1 km | GeoTIFF | Mở, CC-BY 4.0 `verify` | có (`WorldPop/GP/100m/pop`) `verify` | Không trước 2000, không có giá trị hơn GPW cho giai đoạn này |
| HYDE 3.3 | https://themasites.pbl.nl/tridion/en/themasites/hyde/ | 10000 BCE–2023, bước 10 năm đến 1900 rồi 10 năm/1 năm sau đó `verify` | 5 arc-min (~10 km) `verify` | ASCII grid/NetCDF | Mở (DANS) `verify` | Không | Dân số + đất canh tác/đồng cỏ lịch sử, mô hình hóa -> nội suy thô. Dùng làm nền 1986–1990 chứ không phải truth |
| DMSP-OLS (NOAA/EOG) | https://eogdata.mines.edu | 1992–2013 | ~1 km | GeoTIFF | Mở có đăng ký EOG `verify` | `NOAA/DMSP-OLS/NIGHTTIME_LIGHTS` `verify` | Bắt đầu 1992, **không phủ 1986–1991**. Bão hòa ở đô thị, kém ở nông thôn Tây Nguyên (ít điện) |
| Ánh sáng đêm hài hòa DMSP–VIIRS (Li et al. 2020) | https://figshare.com/articles/dataset/Harmonization_of_DMSP_and_VIIRS_nighttime_light_data_from_1992-2018_at_the_global_scale/9828827 (DOI 10.6084/m9.figshare.9828827) | 1992–2018 (một số bản ghi 1992–2020 `verify`) | ~1 km | GeoTIFF | Mở; giấy phép `verify` | `projects/sat-io/open-datasets/Harmonized_NTL` `verify` (đường dẫn chỉ thấy qua trang thứ ba) | Bản 1992–2024 (Cheng et al. 2026, DOI 10.25442/hku.31321315.v2, 500 m) có, chưa kiểm GEE. Đều không phủ trước 1992 |
| Hansen Global Forest Change | https://developers.google.com/earth-engine/datasets/catalog/UMD_hansen_global_forest_change_2024_v1_12 | Độ phủ 2000; mất rừng 2001–2024 (đã xác nhận) | 27,83 m (đã xác nhận) | GeoTIFF | Mở, CC-BY-4.0 (đã xác nhận) | `UMD/hansen/global_forest_change_2024_v1_12` (đã xác nhận; trang ghi đã bị thay bởi `..._2025_v1_13`) | **Chỉ từ 2000** -> chỉ chấm điểm 2001–2005, không có trạng thái 1986–1990. Chỉ cây >5 m, cà phê/cao su dưới tán có thể bị tính nhầm là rừng |
| JRC Tropical Moist Forest (TMF) | https://forobs.jrc.ec.europa.eu/TMF | 1990–2025 theo năm (từ bản sao dữ liệu; đã thấy `AnnualChange_<YYYY>`) | 30 m | GeoTIFF | Mở, tải thẳng hoặc GEE | Tài sản dạng `projects/JRC/TMF/v1_2025/...` (đã thấy `TransitionMap_Subtypes`); ID chính xác của AnnualChanges `verify` | **Nguồn tốt nhất cho mất rừng 1990–2005**. Chỉ rừng ẩm nhiệt đới; rừng khộp (dầu) Đắk Lắk phía đông/Buôn Đôn có thể bị phủ thiếu `verify`. Trước 1990 không có |
| ESA CCI Land Cover | https://www.esa-landcover-cci.org | 1992–2020 (đến 2022 `verify`) | 300 m | NetCDF/GeoTIFF | Mở (CEDA/Copernicus CDS) `verify` | ID không xác nhận được (trang GEE catalog trả 404) `verify` | Lớp đất 1992+, thô; tốt cho "cây lâu năm vs rừng" kém. Không phủ trước 1992 |
| CRU TS | https://crudata.uea.ac.uk/cru/data/hrg/ | 1901–gần đây | 0,5° | NetCDF | Mở (giấy phép CEDA OGL) `verify` | Không (có thể qua Climate Engine) | Khí hậu tháng, phủ đủ 1986–2005. Thô nhưng phù hợp biến "hạn/mưa" |
| CHIRPS | https://www.chc.ucsb.edu/data/chirps | 1981–nay | 0,05° | GeoTIFF | Mở (phạm vi công cộng) `verify` | `UCSB-CHG/CHIRPS/DAILY` `verify` | Mưa; phủ đủ 1986–2005. Tốt hơn CRU về độ phân giải |

### 1b. Ranh giới hành chính

| Nguồn | URL | Năm | Cấp | Giấy phép | Lưu ý |
|---|---|---|---|---|---|
| GADM (bản hiện hành) | https://gadm.org | Ranh giới hiện tại (không lịch sử) | tỉnh, huyện, xã `verify` | Miễn phí học thuật/phi thương mại; **tái phân phối cần xin phép** (đã xác nhận) | Không có ranh giới 1986–2005. Phải dựng lại từ huyện hiện nay gộp về tỉnh cũ |
| Bảng đối chiếu tỉnh lịch sử 1986–2025 | Không tìm thấy nguồn mở sẵn có | - | - | - | Tự dựng từ nghị quyết (xem mục 3). Mốc: tách Gia Lai–Kon Tum (1991) `verify`, tách Đắk Nông khỏi Đắk Lắk (2004) `verify`, sáp nhập còn 34 tỉnh (2025) `verify` |

### 1c. Thống kê Việt Nam

| Nguồn | URL | Năm | Cấp | Truy cập | Lưu ý |
|---|---|---|---|---|---|
| Niên giám thống kê (Cục Thống kê / NSO, trước là GSO) | https://www.nso.gov.vn/en/statistic-book/ ; ví dụ bản 1997: https://www.nso.gov.vn/en/data-and-statistics/2020/02/statistical-yearbook-1997/ | Đã xác nhận: trang riêng cho bản 1997 (một file PDF). Các bản 1986–1996 và 1998–2005 chưa xác nhận | Tỉnh | Mở, PDF (bản quét?) `verify`; không thấy Excel | Diện tích cà phê theo tỉnh có thể có trong phần nông nghiệp nhưng chưa xác nhận; phải đọc số từ PDF. Liên hệ: banbientap@nso.gov.vn (đã thấy trên trang). Bản sao bên thứ ba (vd trungtamwto.vn) không chính thức |
| Tổng điều tra 1989 / 1999 / 2009 trên IPUMS International | https://international.ipums.org/international-action/sample_details/country/vn | Đã xác nhận: 1989 (5%, 2.626.985 người), 1999 (3%, 2.368.167), 2009 (15%, 14.177.590), 2019 (8,5%, 8.236.773) | Tỉnh `verify` (huyện/thấp hơn `verify`) | Đăng ký miễn phí + chấp nhận điều khoản; **không phát lại microdata**, chỉ phát số tổng hợp | Biến dân tộc (ETHNIC/ETHNIC_VN?) và di cư (MIGRATE5/MIGRATE_PRV?) `verify` -- phải kiểm trong danh mục biến. 1989 là mốc dân số gần nhất với 1986–1990 |
| Bảng công bố điều tra: dân tộc theo tỉnh | Niên giám/ấn phẩm tổng điều tra 1989, 1999, 2009 của Cục Thống kê | 1989, 1999, 2009 | Tỉnh (có thể huyện) | Mở một phần `verify` | Nguồn truth tốt cho "tỷ lệ Kinh vs tộc thiểu số" tại tỉnh; chưa tìm thấy URL cụ thể |
| VLSS 1992–93 và 1997–98 (World Bank LSMS) | https://microdata.worldbank.org | 1992–93, 1997–98 | Vùng/tỉnh `verify` | Chưa xác nhận trong danh mục (tìm kiếm không ra); chính sách `verify` | Cỡ mẫu nhỏ ở Tây Nguyên, dùng tham khảo mức sống |
| DHS Việt Nam | https://dhsprogram.com | 1997, 2002 (1988 không chắc `verify`) | Vùng | Đăng ký, **cấm phát lại microdata** | Tây Nguyên chỉ là một vùng, ít dùng cho lưới 0,1° |

### 1d. Cà phê

| Nguồn | URL | Phạm vi | Truy cập | Lưu ý |
|---|---|---|---|---|
| World Bank Pink Sheet | https://www.worldbank.org/en/research/commodity-markets ; file: https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx (đã xác nhận có file tháng 12/2026) | Robusta và Arabica, giá tháng, từ 1960 `verify` (trang không nêu năm bắt đầu; tên cột cần mở file kiểm) | Mở (CC-BY 4.0 `verify`) | Biến giá chính. Đủ 1986–2005 |
| ICO composite / giá theo nhóm | https://ico.org | Từ 1990s `verify` | Mở một phần `verify` | Dự phòng, ICO Indicator Prices |
| FAOSTAT (Vietnam, Coffee, green) | https://www.fao.org/faostat | Diện tích thu hoạch, sản lượng, từ 1961 `verify` | Mở, CC-BY-4.0 `verify` | Chỉ cấp quốc gia. Nguồn trút: diện tích cả nước tăng ~10 lần 1990–2000 (từ ~50.000 lên ~500.000 ha; từ một bài báo ngành, `verify`) |
| Diện tích cà phê theo tỉnh Tây Nguyên | Niên giám thống kê tỉnh/Cục Thống kê; sách ngành | 1986–2005 | PDF | Chưa tìm thấy chuỗi 1990/1995 theo tỉnh. Số rời rạc: Đắk Lắk ~30.000 ha (1986) -> ~250.000 ha (2000) ở một nguồn, nguồn khác 174.000 ha (không ghi năm) -- mâu thuẫn, `verify` |

### 1e. Địa lý tộc người

| Nguồn | URL | Phủ VN | Giấy phép / lưu ý |
|---|---|---|---|
| GREG (Geo-Referencing of Ethnic Groups) | https://growup.ethz.ch/ (`verify`) | Có (bản đồ Liên Xô thập niên 1960, lớp nhóm theo vùng) `verify` | Mở học thuật `verify`; độ chi tiết ở Tây Nguyên cần xem có tách Ê Đê/Gia Rai/Ba Na/M'Nông `verify` |
| GeoEPR / EPR | https://growup.ethz.ch/ | `verify` có nhóm VN nào không | Dùng cho "tộc người bị loại trừ"; VN gần như chỉ nhóm lớn (Kinh, Hoa, Hmong...) `verify` |
| Glottolog | https://glottolog.org | Có tọa độ ngôn ngữ (điểm) | CC-BY 4.0 `verify`; điểm, không phải vùng |
| Ethnologue | https://www.ethnologue.com | Có | Trả phí/hạn chế (SPEC mục 2) |
| Bản đồ phân bố dân tộc theo huyện/xã | Từ tổng điều tra 1999/2009 (bảng theo huyện) | Có | Nguồn khả thi nhất để chia ô 0,1° theo tộc người; chưa tìm URL cụ thể `verify` |

### 1f. Xung đột / sự kiện

| Nguồn | Phủ 2001/2004 Tây Nguyên? | Ghi chú |
|---|---|---|
| UCDP GED (https://ucdp.uu.se/downloads/) | Rất có thể **không** -- đơn vị cơ bản là sự kiện bạo lực gây chết người; bản 25.1 phủ 1989–2024 (đã xác nhận phạm vi); biểu tình hầu như bị loại | `verify` bằng cách lọc country=Vietnam |
| ACLED | Không: bản hồi tố Việt Nam chỉ 2010–2015 (đã xác nhận); phủ khu vực từ 1997 `verify` | Không dùng cho 2001/2004 |
| SCAD (Social Conflict Analysis Database) | Châu Á chỉ từ 2010 `verify` | Không dùng |
| GDELT | 1979+ nhưng chất lượng dữ liệu tin 1980s–2000s thấp; Việt Nam ít được đưa tin | `verify` |
| Human Rights Watch 2002, "Repression of Montagnards: Conflicts over Land and Religion in Vietnam's Central Highlands" | Có: biểu tình 2/2001 | https://www.refworld.org/reference/countryrep/hrw/2002/en/40633 ; HRW cũng ghi giới hạn tiếp cận khu vực. **Truth sự kiện phải do con người mã hóa từ văn bản** (HRW, Amnesty, báo chí) |

## 2. Đề xuất 5–8 biến cho lát cắt dọc

| # | Biến (ô 0,1°) | Nguồn ảnh chụp (trạng thái) | Nguồn chấm điểm (truth) | Phủ 1986–1990? |
|---|---|---|---|---|
| 1 | Giá cà phê thế giới (ngoại sinh, quốc gia) | Pink Sheet Robusta/Arabica | cùng nguồn (đầu vào, không chấm) | Có |
| 2 | Diện tích cà phê theo tỉnh | Niên giám thống kê 1986–1991 (cấp tỉnh) phân bổ xuống ô theo đất nông nghiệp/độ cao | Niên giám 1995, 2000, 2005; FAOSTAT làm tổng quốc gia | Có, nếu bản PDF 1986–1990 đọc được `verify`. Rủi ro cao |
| 3 | Dân số + tỷ lệ Kinh (di cư vào) | Tổng điều tra 1989 (IPUMS 5% hoặc bảng công bố) + HYDE nền | Tổng điều tra 1999 và 2009 (dân tộc theo tỉnh/huyện), GPW 2000/2005 | Có (1989) |
| 4 | Độ che phủ rừng / mất rừng | TMF 1990 (rừng 1990) + HYDE đất canh tác nền | TMF hằng năm 1990–2005; Hansen 2001–2005 (đối chiếu chéo) | 1990 có; 1986–89 không (hồi suy) |
| 5 | Đất canh tác / chuyển đổi đất | HYDE 3.3 (thô) + ESA CCI 1992 | ESA CCI 1992–2005, TMF "chuyển rừng -> trồng" | Chỉ HYDE (thô) |
| 6 | Khí hậu (hạn, mưa) | CHIRPS 1981+, CRU TS | cùng nguồn (đầu vào) | Có |
| 7 | Bản đồ tộc người theo ô (Ê Đê, Gia Rai, M'Nông, Ba Na) | GREG + bảng dân tộc theo huyện 1989/1999 (dựng) | Tổng điều tra 1999 và 2009 theo huyện | Có (1989) nếu có bảng huyện `verify` |
| 8 | Căng thẳng/bất ổn 2001, 2004 (nội sinh: engine tự tính, chấm điểm hạn chế vì ít dữ liệu) | không có (trạng thái ẩn) | HRW 2002 + báo chí; mã hóa thủ công, **một vài điểm dữ liệu** | Không áp dụng |

Gợi ý: biến 8 chỉ dùng như kiểm tra định tính (2 sự kiện), không tính Brier.

## 3. Khoảng trống dữ liệu (1986–2000) và cách xoay

1. **Không có vệ tinh trước 1990 (TMF) / 1992 (CCI, DMSP) / 2000 (Hansen, GPW).** Cách xoay: lấy TMF 1990 làm "rừng 1990"; hồi suy 1986–1989 từ tốc độ mất rừng TMF 1990–1995; trạng thái 1986 gắn nhãn 🟡/⚪ (D6) chứ không 🟢.
2. **Cà phê cấp tỉnh/huyện 1986–2000 chưa có chuỗi số.** Cách xoay: số hóa Niên giám thống kê (bản PDF trên nso.gov.vn, nếu đủ năm); đối chiếu với FAOSTAT quốc gia; chấp nhận sai số; dùng tăng trưởng giá để tạo chuỗi hợp lý chỉ khi có nhãn ⚪.
3. **Ranh giới tỉnh lịch sử và bảng đối chiếu không có sẵn.** Cách xoay: lấy huyện GADM hiện nay, gán về tỉnh 1990 (Gia Lai–Kon Tum gộp, Đắk Lắk gồm Đắk Nông, Lâm Đồng) và 1995–2003 (Gia Lai, Kon Tum tách; Đắk Nông chưa có); lưu bảng `huyện -> tỉnh theo năm` tự dựng từ nghị quyết (vd Nghị quyết về chia tách tỉnh Gia Lai–Kon Tum 1991, Đắk Lắk/Đắk Nông 2003–04; ngày pháp lý `verify`). Huyện cũng bị chia nhỏ theo thời gian, nên dùng cấp huyện 2009 làm đơn vị gốc.
4. **Dân tộc theo huyện/xã.** IPUMS giới hạn phát lại; bảng công bố 1989/1999/2009 chưa tìm được URL. Cách xoay: xin/tìm bảng huyện của Cục Thống kê; nếu không, dùng cấp tỉnh và phân bổ xuống ô bằng GREG.
5. **Sự kiện bất ổn 2001/2004 không có trong UCDP/ACLED/SCAD.** Cách xoay: mã hóa thủ công từ HRW và báo chí, ghi rõ "truth định tính".
6. **GADM và IPUMS giới hạn tái phân phối.** Bản cho sinh viên chỉ chứa số đã gộp + trích nguồn; không kèm ranh giới GADM nguyên bản.

## 4. Việc người dùng phải làm

- Đăng ký tài khoản **IPUMS International** (miễn phí), tải mẫu 1989/1999/2009 Việt Nam; kiểm danh mục biến dân tộc, di cư, địa lý thấp nhất.
- Tài khoản **Google Earth Engine** (nếu chưa có) để chạy Hansen, GPW, CHIRPS; TMF có thể tải thẳng từ JRC.
- Tài khoản **NOAA EOG** (nếu dùng DMSP gốc `verify`).
- **Liên hệ Cục Thống kê** (banbientap@nso.gov.vn) hoặc thư viện để xin: Niên giám 1986–1996 và 1998–2005 (nếu chưa online), bảng diện tích cà phê theo tỉnh/huyện, bảng dân tộc theo huyện của 3 kỳ tổng điều tra.
- Đăng ký **World Bank Microdata** nếu dùng VLSS; **DHS** nếu dùng.
- Xin phép **GADM** nếu muốn phát lại ranh giới; hoặc chọn nguồn ranh giới mở khác (vd geoBoundaries) `verify`.
- Lọc kiểm tra UCDP GED (country=Vietnam) để xác nhận không có sự kiện Tây Nguyên 2001/2004.

## 5. Nguồn tham khảo

- PRIO-GRID: https://grid.prio.org ; codebook https://grid.prio.org/extensions/PRIO-GRID-Codebook.pdf
- Hansen GFC (GEE): https://developers.google.com/earth-engine/datasets/catalog/UMD_hansen_global_forest_change_2024_v1_12
- GPW v4.11 (GEE): https://developers.google.com/earth-engine/datasets/catalog/CIESIN_GPWv411_GPW_Population_Count
- JRC TMF: https://forobs.jrc.ec.europa.eu/TMF ; hướng dẫn GEE https://forobs.jrc.ec.europa.eu/TMF/resources/tutorial/gee (không mở được, lỗi chứng chỉ) ; bản sao https://source.coop/epoch/jrc-tmf
- Ánh sáng đêm hài hòa: https://www.nature.com/articles/s41597-020-0510-y ; https://figshare.com/articles/Harmonization_of_DMSP_and_VIIRS_nighttime_light_data_from_1992-2018_at_the_global_scale/9828827/2 ; https://essd.copernicus.org/articles/18/3449/2026/
- GADM: https://gadm.org/license.html
- IPUMS Vietnam: https://international.ipums.org/international-action/sample_details/country/vn
- World Bank Pink Sheet: https://www.worldbank.org/en/research/commodity-markets
- Niên giám NSO: https://www.nso.gov.vn/en/statistic-book/ ; https://www.nso.gov.vn/en/data-and-statistics/2020/02/statistical-yearbook-1997/
- UCDP GED: https://ucdp.uu.se/downloads/ ; ACLED Vietnam: https://acleddata.com/update-log/vietnam-2010-data-release
- HRW 2002: https://www.refworld.org/reference/countryrep/hrw/2002/en/40633
- Cà phê (số rời rạc, `verify`): https://un-redd.org/sites/default/files/2021-10/A4_Coffee_17.9%20%28280862%29.pdf ; https://ageconsearch.umn.edu/record/125170/files/Trung.pdf
