# Dữ liệu quả địa cầu: cách dựng lại (bản 1, 2026-12-08)

Tài liệu này đủ để một người (hay một agent) chỉ đọc nó rồi dựng lại `ui/static/globe/` giống 95-100% (mọi file nhị phân và JSON ra trùng từng byte nếu cùng đầu vào và cùng phiên bản thư viện). Hợp đồng dữ liệu (định dạng file, API tìm kiếm) nằm ở [GLOBE.md](GLOBE.md); ghi chú nguồn nằm ở [research/globe-data.md](research/globe-data.md).

## Mục đích và lý do chọn cách làm

Giao diện quả địa cầu 3D (GLOBE.md) cần dữ liệu toàn thế giới ở lưới 0,5° (720×360 ô): ô thuộc nước nào, tỉnh/bang nào, nhóm dân tộc nào, và ba lớp tô màu (dân số, đất canh tác, mưa) theo năm. Chỉ dùng nguồn mở, cho phép phát lại.

- Nước, tỉnh/bang, thành phố: Natural Earth (public domain). Không dùng GADM vì giấy phép cấm tái phân phối.
- Dân tộc: GREG (đã có trong `data/raw/greg_eth`), diện tích mỗi nhóm trong ô; chỉ giữ ba nhóm lớn nhất để file nhỏ (1,5 MB).
- Lớp tô màu: HYDE 3.2.1 (dân số, đất canh tác) và CHIRPS v2 (mưa) đã tải sẵn; gộp từ 5 phút (HYDE) và 0,05° (CHIRPS) về 0,5° bằng khối nguyên 6×6 và 10×10 nên không cần nội suy.
- Tô đa giác lên ảnh nguyên bằng `rasterio.features.rasterize` rồi lấy giá trị chiếm nhiều nhất trong 5×5 điểm mẫu mỗi ô (nước, tỉnh) hoặc 10×10 (dân tộc). Cách này không cần cài thêm gì (rasterio, shapely, netCDF4 đã có trong `.venv`) và chạy vài phút.
- Đường biên: hợp (union) đường biên mọi đa giác để cạnh chung chỉ có một lần, nối lại (line merge), giản lược Douglas-Peucker.
- Niêm phong (GLOBE.md mục 1): chỉ mở HYDE và CHIRPS năm <= 2009. Hàm `_guard_year` chặn mọi năm >= 2010; lát CHIRPS chọn theo chỉ số của trục thời gian và chỉ các năm 1990-2009.
- Mã nguồn: `pipeline/globe.py`. Chạy lại cùng lệnh thì bỏ qua đơn vị đã xong (dấu hoàn tất `data/.state/globe__*.done`); mọi file ghi nguyên tử (file tạm rồi đổi tên).

## Đầu vào

Danh sách đầy đủ, ngày tải, giấy phép: [../data/raw/SOURCES.md](../data/raw/SOURCES.md). Tóm tắt phần dùng ở đây (tất cả dưới `data/raw/`, không đưa lên git):

| Nguồn | Thư mục | Giấy phép (theo SOURCES.md) | Dùng cho |
|---|---|---|---|
| Natural Earth 10m cultural, bản 5.1.1 (admin-0, admin-1) và 5.1.2 (populated places) | `natural_earth/` | Public domain | nước, tỉnh/bang, thành phố, đường biên, tên tiếng Việt (NAME_VI) |
| GREG (Weidmann, Rød, Cederman 2010, J. Peace Research 47(4)) | `greg_eth/GREG.zip` | Trang nguồn không nêu giấy phép; phải trích dẫn | nhóm dân tộc |
| HYDE 3.2.1 (DANS, doi 10.17026/dans-25g-gez3) | `hyde_321/` | CC0-1.0 | dân số `popc`, đất canh tác `cropland` |
| CHIRPS v2.0 annual | `chirps_v2/chirps-v2.0.annual.nc` | public domain (CC0) | mưa năm |

Natural Earth tải bằng chính `python -m pipeline.globe` từ `https://naturalearth.s3.amazonaws.com/10m_cultural/<tên>.zip` (cùng nội dung với `https://naciscdn.org/naturalearth/10m/cultural/<tên>.zip`); ba file còn lại đã có từ `python -m pipeline.build`.

**Địa chỉ cố định phiên bản của Natural Earth** (đã kiểm bằng HEAD, trả 200, 2026-12-08): link S3 và naciscdn ở trên luôn là bản mới nhất, nên sau này có thể ra nội dung khác. Bản đã dùng nằm trong kho Git `nvkelso/natural-earth-vector` theo thẻ phiên bản, dưới dạng các phần của shapefile (không có file zip trong kho): admin-0 và admin-1 ở thẻ `v5.1.1`, populated places ở thẻ `v5.1.2`. Ví dụ `https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.1/10m_cultural/ne_10m_admin_0_countries.shp` (cùng thư mục: `.shx`, `.dbf`, `.prj`, `.cpg`; admin-1 là `ne_10m_admin_1_states_provinces.*` ở `v5.1.1`; thành phố là `ne_10m_populated_places.*` ở `v5.1.2`). Cũng có cả cây theo thẻ: `https://github.com/nvkelso/natural-earth-vector/archive/refs/tags/v5.1.1.zip` và `.../v5.1.2.zip`. Muốn dùng đường này: tải các phần của từng lớp, nén chúng vào một file zip đặt tên như bảng dưới (các phần nằm ở gốc zip) rồi để vào `data/raw/natural_earth/`. Sha256 trong bảng là của zip S3; zip tự nén sẽ có sha256 khác dù nội dung các phần giống (chưa so từng byte các phần).

Dung lượng và sha256 của các file thật sự đọc (file HYDE chỉ liệt kê năm được phép dùng):

| File | URL | Ngày tải (UTC) | Byte | sha256 |
|---|---|---|---|---|
| GREG.zip | https://icr.ethz.ch/data/greg/GREG.zip | 2026-12-07T04:29:43Z | 7535135 | 6423624f603e34d4bc52d39698ecc18d9fca9b55d3aa46c4490c6af47f7089e7 |
| chirps-v2.0.annual.nc | https://data.chc.ucsb.edu/products/CHIRPS/v2.0/global_annual/netcdf/chirps-v2.0.annual.nc | 2026-12-07T04:28:18Z | 631527463 | 1308b635307bc68f1872485c318ef6a7c65731f19f71f8df727a1b0d600d3621 |

Lưu ý về CHIRPS: file `.nc` annual được nhà cung cấp tạo lại mỗi năm (thêm năm mới, có thể sửa số cũ) nên cùng URL về sau cho file khác. Sha256 trên là của bản sao cục bộ đã dùng (đây là bản chuẩn để so); không tải lại được đúng bản đó từ URL này. Muốn dựng lại đúng từng byte phải dùng bản sao cục bộ này (sao lưu trước khi xoá `data/raw/`). Dùng file tải về sau thì lớp `precip_mm` có thể khác, các lớp khác không đổi.

| File | URL | Ngày tải (UTC) | Byte | sha256 |
|---|---|---|---|---|
| ne_10m_admin_0_countries.zip | https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip | 2026-12-08T02:50:14Z | 4930492 | ce1ac7036499a0edd641fbc093cd209a98f96a49d2eca8480aaacad35138a7f6 |
| ne_10m_admin_1_states_provinces.zip | https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_1_states_provinces.zip | 2026-12-08T02:50:15Z | 14909524 | efc59726337323058f9446210adc96673179cd344e053666ee3d28cb58ba2b05 |
| ne_10m_populated_places.zip | https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_populated_places.zip | 2026-12-08T02:50:15Z | 2811199 | cd149186f03d2603e0410da399b980a4357d0ac32d3a2305a49ed3dffcc41d7b |

HYDE (URL gốc: `https://archaeology.datastations.nl/api/access/datafile/5490328`, phần tử `baseline/asc/<năm>AD_pop/popc_<năm>AD.asc` và `baseline/asc/<năm>AD_lu/cropland<năm>AD.asc`; lưới 4320×2160, ô 5 phút, nodata -9999):

| File | Ngày tải (UTC) | Byte | sha256 |
|---|---|---|---|
| popc_1970AD.asc | 2026-12-07T04:44:24Z | 78917428 | 41600a6d1a68479efad63a41703ae2de844e8f826122e7befea2a749632525f6 |
| cropland1970AD.asc | 2026-12-07T04:43:40Z | 61508954 | eb82b23ed814be1a1638d834c55455a481a27fc2e59be0baf86aa442e8cede14 |
| popc_1980AD.asc | 2026-12-07T04:44:49Z | 78907082 | 3324226885eded89880fa3680a7958e92e72c669b10e8e22b6a3ddb61297a751 |
| cropland1980AD.asc | 2026-12-07T04:43:56Z | 61483680 | b07dd39ceb13a3046a0439d3f260a302f684f1904b59b8556bae1cea5bf116b3 |
| popc_1990AD.asc | 2026-12-07T04:15:08Z | 78912322 | 49bbb643d8909417fd1138fc1d5db937461cb72556aaf4a48adc5da9b693fb08 |
| cropland1990AD.asc | 2026-12-07T04:12:58Z | 61463448 | 48f74e533fc6b926a3cb03168c566c2fc3d0bd3c47729cf99f9954e5fc2b4446 |
| popc_2000AD.asc | 2026-12-07T04:15:35Z | 78912127 | 5331a82e35b78637893f664183dfbb858010afa298bf7fdb349b1cac05e7fad9 |
| cropland2000AD.asc | 2026-12-07T04:13:14Z | 61432240 | 150f3ffcf6e3d3c3dc8455af30104cf633344d53983d7f87f1874ee90d7dc946 |
| popc_2001AD.asc | 2026-12-07T04:15:59Z | 78912477 | 2ca56629f66c1cf63548c086f4c0765793e467688716218938ebf74400bdb4e7 |
| cropland2001AD.asc | 2026-12-07T04:13:30Z | 61435615 | 53fcc15b5964eb369896c4df8e0837f903865f65610f05377e0fab2a503e3ff4 |
| popc_2002AD.asc | 2026-12-07T04:16:26Z | 78912975 | e77d87c3da4bfb75e9e557845811de33506364a27770970b6795c7b8bfbff328 |
| cropland2002AD.asc | 2026-12-07T04:13:45Z | 61443451 | 91f416f283fa17ebaef3694b7ccc52efaa7c1cdeabffb676009e469e12a85214 |
| popc_2003AD.asc | 2026-12-07T04:16:48Z | 78912694 | 745985143f102ca95754ef7adc98079399ce22192acf6f60119ff3572643ccee |
| cropland2003AD.asc | 2026-12-07T04:14:04Z | 61427690 | ce27fab238a5eb85adc20aba6f3f0f2d668356bfbd4e24cb7de7bb181bcbb979 |
| popc_2004AD.asc | 2026-12-07T04:17:14Z | 78912564 | c8996c199a7193da48141da86095a4837dc8a0c78f33f13863a4a4b0704b7571 |
| cropland2004AD.asc | 2026-12-07T04:14:21Z | 61426316 | c74ea7430517223da525e8d13876364231a13c15390bb3407554b32d62210a5c |
| popc_2005AD.asc | 2026-12-07T04:17:45Z | 78913869 | 99a2c1b09e520dcaf21a5cc4e19f0d05c29199190fb3787338e7d77f8b3e8765 |
| cropland2005AD.asc | 2026-12-07T04:14:39Z | 61367809 | db07c3bca30e396ec1a168f78f41f095b1ad8aec448175e9359bd8fefce4e515 |
| popc_2006AD.asc | 2026-12-07T10:16:49Z | 78913877 | c45f5b5a0d7549dbf3661a7ffb3a2099fdca7d63641b10d00ee36a603ce10fbd |
| cropland2006AD.asc | 2026-12-07T10:12:19Z | 61361900 | ef14db0da62245abf5e23002494a4483208716710224ca6a5df4a3c6f5f08aca |
| popc_2007AD.asc | 2026-12-07T10:17:15Z | 78915293 | 619efec9feda7ea8532b7b83ad5ac577541ec316d42f9df467ef32112f93f533 |
| cropland2007AD.asc | 2026-12-07T10:12:45Z | 61370242 | 64948723d98107561efc370e1504b87bf01657004b75e8e6db9731af4d1edc31 |
| popc_2008AD.asc | 2026-12-07T10:17:50Z | 78916278 | 367a7ab6c60e970d3a9b9f4c255b047fda8760a0601f2eb1e8806aa55059b087 |
| cropland2008AD.asc | 2026-12-07T10:13:04Z | 61392591 | 84647054588dec4c8852a232abb3665754f9be33f46027500fa77aa11c21c556 |
| popc_2009AD.asc | 2026-12-07T10:18:20Z | 78919904 | b9d4a6e292592a1bac3303c05d579b4480a04e0ed04404c51f45c3e74dbff325 |
| cropland2009AD.asc | 2026-12-07T10:13:26Z | 61393022 | 1bcd114a37691953baf11c66fff418959c32bd03550ba940f07b5624c2bcabf8 |

Các file HYDE, CHIRPS, WorldPop... năm >= 2010 có trong `data/raw/` nhưng KHÔNG được mở.

## Môi trường

- Windows 11, Git Bash. Python 3.10.0 (cả python hệ thống lẫn `.venv` của dự án).
- Dựng dữ liệu: chạy bằng `.venv` (có geopandas 1.1.4, shapely 2.1.2 [GEOS 3.13.1], netCDF4 1.7.4, rasterio 1.4.4, pyogrio 0.13.0, numpy 2.2.6, pandas 2.3.3, requests 2.34.2, zipfile-deflate64 0.2.0). Lệnh `python -m pipeline.globe` bằng python hệ thống tự gọi lại bằng `.venv` khi thiếu các thư viện đó (hàm `_ensure_env`).
- Test: python hệ thống (numpy 2.2.6, pytest 9.1.1, PyYAML 6.0.2). File `pipeline/tests/test_globe.py` chỉ cần numpy; giao diện và `ui/tests` cũng chạy bằng python hệ thống.
- Không cần Pillow, scipy hay GDAL cài riêng.

## Các bước

Thư mục làm việc: gốc dự án (`D:\output\world-sim`). Đặt `PYTHONIOENCODING=utf-8`.

```
python -m pipeline.globe            # toàn bộ, theo thứ tự dưới đây; chạy lại thì bỏ qua đơn vị đã xong (~6 giây)
python -m pipeline.globe --force    # dựng lại mọi đơn vị (khoảng 3,5 phút trên máy phát triển)
python -m pipeline.globe --manifest # in file, byte, sha256 của ui/static/globe
```

Thứ tự trong `main()` và kết quả của từng bước (đơn vị hoàn tất = `data/.state/<tên>.done`):

1. **Tải Natural Earth** (`raw__natural_earth__<file>`): ba file zip vào `data/raw/natural_earth/`, kiểm dung lượng bằng HEAD, ghi URL/byte/sha256 vào dấu hoàn tất, rồi thêm mục `## natural_earth` vào `data/raw/SOURCES.md` (thay mục cũ nếu có).
2. **Nước và tỉnh/bang** (`globe__admin`) -> `country.u16`, `admin1.u16`, và bản tạm `data/.state/globe/names_countries.json`, `names_admin1.json`.
   - Đọc `ne_10m_admin_0_countries` (258 đối tượng, giữ hết kể cả vùng tranh chấp, đảo, Nam Cực) và `ne_10m_admin_1_states_provinces` (4596). Sửa hình học hỏng bằng `shapely.make_valid`.
   - Chỉ số nước = vị trí trong tệp Natural Earth (từ 0) + 1 khi ghi ra; tỉnh/bang cũng vậy.
   - Tên: `name` = cột `NAME_VI` (admin-0) hoặc `name_vi` (admin-1) nếu không rỗng; nếu rỗng thì `NAME_EN`/`name_en`; nếu rỗng nữa thì `NAME`/`name`. `name_en` = `NAME_EN`/`name_en`, thiếu thì `NAME`/`name`. Natural Earth 5.1.1 hầu như luôn có `NAME_VI` (nhiều nơi trùng tên tiếng Anh).
   - `iso3` = `ADM0_A3`; `iso2` = `ISO_A2_EH` (nếu `-99` thì `ISO_A2`, nếu vẫn `-99` thì null); thêm `continent` (cột CONTINENT) và `fips` (cột FIPS_10) làm trường phụ.
   - Nước của tỉnh/bang: khớp `adm0_a3` (admin-1) với `ADM0_A3` (admin-0); không khớp thì -1 (thực tế không xảy ra).
   - `centroid` = trọng tâm đa giác lớn nhất (theo diện tích độ²); nếu trọng tâm nằm ngoài đa giác thì lấy `representative_point`. `bbox` [tây, nam, đông, bắc] = hộp bao của các đa giác có diện tích >= 10% đa giác lớn nhất (tránh hải ngoại kéo bbox qua kinh tuyến 180), làm tròn 3 số lẻ. Nếu bbox như vậy rộng hơn 180° kinh độ (hình bị cắt ở ±180°: Chukotka, Fiji miền Đông, đảo xa Hoa Kỳ, nhóm GREG Chukchi và Iloko) thì tính lại trên kinh độ 0..360: đa giác có đông ≤ 0 được cộng 360; nếu kết quả hẹp hơn thì dùng, đổi tây hoặc đông > 180 về khoảng −180..180, nên bbox có `tây > đông` (Chukotka: `[157.691, 61.815, -169.641, 70.142]`). Nếu không hẹp hơn (Nam Cực) thì giữ `[-180, ..., 180]`. Hàm `_geom_info`; `centroid` không đổi.
   - Tô đa giác: `rasterio.features.rasterize`, lưới 3600×1800 (0,1° mỗi điểm, `RASTER_SCALE=5`), `transform = from_bounds(-180,-90,180,90,3600,1800)`, `all_touched=False` (lấy mẫu tại tâm điểm ảnh), `dtype=int32`, đa giác sắp theo diện tích giảm dần (lớn tô trước, nhỏ đè lên). Mỗi đa giác của MultiPolygon tô riêng.
   - Mỗi ô = khối 5×5 điểm mẫu. Nước của ô = id nước xuất hiện nhiều nhất trong các điểm mẫu khác 0 (hoà thì id nhỏ nhất), nhưng ô chỉ tính là đất khi có >= 3/25 điểm mẫu có nước (`MIN_LAND_SAMPLES`). Ô khác thì 0.
   - Nước nhỏ không chiếm ô nào: đặt vào ô chứa điểm đại diện (centroid ở trên) nếu ô đó đang là 0.
   - Tỉnh/bang: bỏ các điểm mẫu có tỉnh không thuộc nước của ô, lấy id nhiều nhất trong phần còn lại (cùng luật hoà), chỉ ghi khi ô có nước. Tỉnh nhỏ chưa chiếm ô nào: đặt vào ô của điểm đại diện nếu ô đó đang 0 và cùng nước.
   - Ghi little-endian Uint16, thứ tự ô `i = row*720 + col`, hàng 0 là 90°N.
   - Kết quả: 90740 ô có nước, 90735 ô có tỉnh; 241/258 nước và 3087/4596 tỉnh/bang chiếm được ít nhất một ô.
3. **Dân tộc** (`globe__ethnic`) -> `ethnic.u16`, `data/.state/globe/names_ethnic.json`.
   - Đọc `GREG.zip` (8969 đa giác, EPSG:4326) bằng `geopandas.read_file("zip://...")`; bỏ dòng thiếu `G1ID` hoặc `G1SHORTNAM`; `make_valid`.
   - Nhóm = `G1ID` (nhóm chính của đa giác), 913 nhóm. Quyết định: nhóm phụ `G2`/`G3` của GREG bị bỏ (không đưa vào `ethnic.u16`), nên ba hạng trong ô là ba nhóm chính lớn nhất theo số điểm mẫu của các đa giác, không phải nhóm phụ; đa giác nhiều dân tộc xen lẫn chỉ hiện nhóm chính. Lý do: giữ file nhỏ và bản đồ đơn giản; thêm G2/G3 là việc riêng nếu cần. Nhóm sắp theo `G1ID`, sắp theo `G1ID` tăng dần, chỉ số = vị trí + 1.
   - `name_en` = `G1LONGNAM` (thiếu thì `G1SHORTNAM`); `greg` = `G1SHORTNAM`; `name` = tên tiếng Việt qua bảng `VI_ETHNIC` (khoá = `G1SHORTNAM`), còn lại giữ `G1SHORTNAM` (tên riêng theo nguồn). Bảng gồm: Vietnamese -> Kinh, Ede -> Ê Đê, Jarai -> Gia Rai, Mnong and Brao -> M'Nông và Brao, Banar -> Ba Na, Muong -> Mường, Cham -> Chăm, Yao -> Dao, Miao -> H'Mông, Tay -> Tày, Nung and Giai -> Nùng và Giáy, "Thai (incl. Thai Nea, Thai Pho)" -> Thái, Khmers -> Khmer, Lao -> Lào, Lu -> Lự, Khmu -> Khơ Mú, Sedang -> Xơ Đăng, Sre -> Cơ Ho Srê, Ma -> Mạ, Stieng -> Xtiêng, Raglai -> Ra Glai, Vankieu -> Vân Kiều, Khatu -> Cơ Tu, Caolan -> Cao Lan, "Cham Re" -> Hrê. Chỉ đặt tên khi nhóm GREG ở Việt Nam, Lào, Campuchia rõ ràng là dân tộc đó; nhóm không chắc (ví dụ Ve/Jeh, Lati, Boloven, Phuteng) giữ tên GREG.
   - Nước chính của nhóm: `FIPS_CNTRY` có tổng diện tích đa giác lớn nhất, đổi sang chỉ số nước qua `FIPS_10` của Natural Earth (-1 nếu không khớp). `centroid`/`bbox` tính như ở bước 2 trên hợp mọi đa giác của nhóm.
   - Tô: lưới 7200×3600 (0,05°, `GREG_SCALE=10`), 100 điểm mẫu mỗi ô, cùng luật tô như bước 2. Đếm số điểm mẫu theo (ô, nhóm). Nhóm chỉ được ghi khi có >= 2/100 điểm mẫu (`MIN_ETHNIC_SAMPLES`, tức 2% diện tích ô). Mỗi ô giữ tối đa 3 nhóm, xếp theo số điểm mẫu giảm dần, hoà thì id nhỏ trước; chỗ thừa là 0. Ô không có đa giác GREG để trống (không lấy nhóm gần nhất).
   - Kết quả: 60537 ô có ít nhất một nhóm.
4. **Thành phố** (`globe__places`) -> `places.json` (file thêm ngoài GLOBE.md mục 3): 7342 điểm của `ne_10m_populated_places`; hàng `[name, name_en (rỗng nếu trùng name), lon, lat, pop, country, admin1]`, `pop` = `POP_MAX`, `country` = chỉ số nước theo `ADM0_A3`, `admin1` = chỉ số tỉnh/bang chứa điểm (`shapely.STRtree.query(predicate="within")`, ưu tiên tỉnh cùng nước nếu chồng lấn; -1 nếu không có). Tên theo luật `NAME_VI` -> `NAME_EN` -> `NAME` như trên.
5. **Đường biên** (`globe__borders0`, `globe__borders1`) -> `borders0.json` (admin-0), `borders1.json` (admin-1). Với mọi đa giác: `make_valid`, lấy `boundary`, `unary_union` (cạnh chung chỉ còn một lần), `line_merge`, rồi `shapely.simplify(tolerance, preserve_topology=False)` từng đường (Douglas-Peucker): dung sai 0,03° cho borders0, 0,06° cho borders1. Toạ độ làm tròn 3 số lẻ, ghi phẳng `[lon,lat,lon,lat,...]`. Kết quả: 4201 đường (1,16 MB) và 16101 đường (1,28 MB).
6. **Lớp HYDE** (`globe__layer__<var>_<năm>`), năm 1970, 1980, 1990, 2000-2009: đọc `popc_<năm>AD.asc` và `cropland<năm>AD.asc` bằng `pandas.read_csv(skiprows=6, sep=r"\s+", dtype=float32)`; kiểm lưới 4320×2160, ô 1/12 độ.
   - Điểm HYDE hợp lệ = khác `nodata_value` (-9999); điểm không hợp lệ tính 0. Gộp khối nguyên 6×6 điểm 5 phút thành ô 0,5°.
   - Diện tích điểm 5 phút: hình cầu bán kính 6371,0088 km, `R²·Δλ·(sin φ_bắc − sin φ_nam)`. Ô 0,5° tính tương tự cho `full_area`.
   - `pop_density`: tổng `popc` / tổng diện tích các điểm hợp lệ trong ô (diện tích đất theo mặt nạ HYDE), chỉ ghi khi ô có >= 1 điểm hợp lệ. Lượng tử hoá log10, `min=-2`, `max=4.5` (giá trị dưới 0,01 người/km² ép về 0,01).
   - `cropland_frac`: tổng `cropland` (km²) / diện tích cả ô 0,5°, kẹp vào [0,1]; cùng mặt nạ. Tuyến tính, `min=0`, `max=1`.
   - Byte = `1 + round(clip((v − min)/(max − min), 0, 1)·254)`; 0 = không có số liệu. Giải mã `v = min + (b−1)/254·(max−min)` (log thì lấy 10^v). Cả hai lớp đều có số liệu ở 66275 ô (mọi năm).
7. **Lớp CHIRPS** (`globe__layer__precip_mm_<năm>`), năm 1990-2009: `netCDF4.Dataset("chirps-v2.0.annual.nc")`, biến `precip` (thời gian × 2000 vĩ độ × 7200 kinh độ, ô 0,05°, vĩ độ tăng từ −49,975, kinh độ từ −179,975, fill −9999). Chỉ số thời gian lấy từ `num2date` của biến `time` (ngày kể từ 1980-1-1; chỉ số 0 = 1981); chỉ đọc lát có năm trong danh sách (<= 2009).
   - Giá trị âm/fill coi là thiếu; lật trục vĩ độ (hàng 0 là 50°N); khối nguyên 10×10 điểm -> ô 0,5° nằm ở hàng 80..279 của lưới toàn cầu. Trung bình các điểm hợp lệ; ô chỉ ghi khi có >= 25/100 điểm hợp lệ (`n >= 25`), còn lại 0.
   - Tuyến tính, `min=0`, `max=6000` mm/năm (kẹp; 11 ô năm 2000 chạm trần). 40404 ô có số liệu mỗi năm.
8. **Tên và meta** (`globe__names_meta`; mỗi lớp có `source` ngắn "HYDE 3.2.1" / "CHIRPS" hiện trên giao diện và `method` mô tả cách tính) -> `names.json` (ghép `countries`, `admin1`, `ethnic` từ ba file tạm) và `meta.json` (mô tả file, lớp, nguồn+giấy phép; không có dấu thời gian nên dựng lại cho ra cùng byte).

JSON ghi `ensure_ascii=False`, UTF-8, dòng cuối có xuống dòng; `meta.json` thụt 1 khoảng trắng, các file khác gọn (`separators=(",", ":")`).

### Tìm kiếm (không phải bước dựng; ở `ui/helpers.py`)

`search_places` giữ nguyên mục danh mục của bộ biên dịch (trường `map`, `valid`, `from`, `to`) và thêm trường `context, lat, lon, bbox, cells_url, region`.

- Chỉ mục toàn cầu dựng một lần từ `names.json` + `places.json`, giữ trong bộ nhớ (~3 giây lần đầu). Khoá cache gồm mtime của hai file đó, mtime `catalog.yaml` và `gazetteer.yaml`, và danh sách ảnh chụp `(id, hash)` từ `list_snapshots()`: ảnh chụp vùng mới thì thẻ `region` có ngay, không cần khởi động lại. Mỗi mục: `id` `GC.<iso3>` (nước), `GA.<k>` (tỉnh/bang), `GP.<k>` (thành phố), `GE.<k>` (dân tộc, `k` = chỉ số 0-based trong `names.ethnic`); `kind` ∈ country, admin1, place, ethnic (danh mục: region, province, ethnic, country...); `kind_label` Nước / Tỉnh/bang / Thành phố / Dân tộc / Vùng / Tỉnh.
- `context`: nước = "Nước · <châu>" (Châu Á, Châu Âu, Châu Phi, Bắc Mỹ, Nam Mỹ, Châu Đại Dương, Châu Nam Cực); tỉnh/bang = "Tỉnh/bang · <nước>"; thành phố = "Thành phố · <tỉnh/bang>, <nước>" (bỏ tỉnh/bang nếu trùng tên thành phố); dân tộc = "Dân tộc · <nước chính>"; danh mục: vùng/tỉnh = "Vùng/Tỉnh · Việt Nam". Khớp bằng tên khác thì thêm " · <tên đó>" vào cuối.
- So khớp không phân biệt dấu bằng `norm` của bộ biên dịch (`input-compiler/compile.py`: hạ chữ thường, đ->d, bỏ dấu, bỏ nháy, gộp khoảng trắng/gạch). Hàm `_form` cho mỗi tên ba dạng: chuỗi liền (`norm`), danh sách từ (tách ở dấu cách, gạch nối, dấu nháy) và danh sách từ sau khi bỏ từ hành chính chung (`GENERIC_ADMIN`: parish, province, county, district, department, region, state, prefecture, tinh, quan, huyen, hat, khu vuc, vung, bang; nếu bỏ hết thì giữ nguyên). Hàm `_level`: mức 0 = chuỗi liền trùng hoặc dạng đã bỏ từ chung trùng; mức 1 = chuỗi liền (hoặc dạng đã bỏ từ chung) của tên bắt đầu bằng truy vấn; mức 2 = mọi từ của truy vấn (đã bỏ từ chung) là phần đầu của các từ liền nhau trong tên. Không có khớp chứa chuỗi tuỳ ý. Tên xét: tên chính, `name_en`, tên GREG (dân tộc), các tên của mục danh mục. Mã nước (iso2, iso3; id danh mục dài ≤ 3 và không có dấu chấm) chỉ khớp khi truy vấn dài đúng 2–3 ký tự, tính mức 1 và đứng sau mọi tên khớp mức 1.
- Thứ tự: (mức, cờ mã nước, hạng loại, ...): hạng 0 = vùng chạy được (danh mục có `map`), 1 = nước/khối, 2 = tỉnh/bang/vùng không chạy, 3 = dân tộc, 4 = thành phố; trong cùng hạng: mục danh mục còn hiệu lực trước, rồi thành phố đông dân (`POP_MAX`) trước, rồi tên ngắn trước. Mức 2 chỉ giữ khi có dưới 5 kết quả mức 0 và 1 (sau khi bỏ trùng).
- Gộp: mục tỉnh/bang và thành phố cùng tên chuẩn hoá, tâm cách nhau dưới 0,5° (khoảng cách Euclid theo độ) thành một mục, làm ngay khi dựng chỉ mục (`_merge_city_admin1`; thành phố đông dân xét trước, mỗi tỉnh/bang chỉ gộp một thành phố): id, `kind` và `bbox` của tỉnh/bang, `kind_label` và `context` của thành phố, `pop` của thành phố, tên khác hợp lại. Ví dụ Paris (`context` "Thành phố · Pháp"), Hà Nội. Sau khi sắp, mục trùng cả `name` và `context` chỉ giữ mục đầu.
- Trộn với danh mục: mục toàn cầu bị bỏ nếu trùng một mục danh mục: nước (id danh mục = `iso2`, hoặc trùng tên), tỉnh Việt Nam (tên trùng hoặc `name_en` trùng, kể cả hai nửa của "Gia Lai - Kon Tum"; hàm `_admin_has_name`), dân tộc (bảng `GREG_OF_CATALOG` trong `ui/helpers.py`: ETH.KINH Vietnamese, ETH.EDE Ede, ETH.JRAI Jarai, ETH.MNONG "Mnong and Brao", ETH.BAHNAR Banar, ETH.HMONG Miao, ETH.KHMER Khmers, ETH.TAY Tay, ETH.THAI "Thai (incl. Thai Nea, Thai Pho)"; hoặc trùng tên). Mục danh mục lấy `lat/lon/bbox/cells_url/context` từ mục toàn cầu tương ứng; vùng lấy bbox hợp của thành viên, tâm = tâm bbox. Tỉnh/bang và thành phố nằm trong tỉnh của vùng chạy được (Tây Nguyên) có `region = "REG.TAY_NGUYEN"` (lấy từ `map_index`); dân tộc trong danh mục có ảnh chụp (Ê Đê...) cũng có `region` nên chọn mở bảng Tây Nguyên và vẫn có `cells_url` để tô các ô.
- Khi có tham số `kinds` thì chỉ trả mục danh mục (biểu mẫu nhập tác động dùng cách này; cùng luật mức khớp); không có `kinds` thì thêm mục toàn cầu (chỉ khi truy vấn không rỗng). Tham số `year` chỉ lọc mục danh mục.
- Route `GET /api/globe/ethnic_cells?id=<k>` trả `{"cells": [i, ...]}` (các ô có nhóm k trong 3 nhóm lớn nhất); `id` không phải số -> 400, ngoài khoảng -> 404.
- File tĩnh `ui/static/globe/**` được máy chủ phát sẵn; `.u16`, `.u8` không có kiểu MIME đã biết nên ra `application/octet-stream`, `.json` ra `application/json; charset=utf-8`.

## Kết quả

`ui/static/globe/` (18052527 byte = 18.1 MB; hợp đồng <= 40 MB). Danh sách (sinh bởi `python -m pipeline.globe --manifest`):

| File | Byte | sha256 |
|---|---|---|
| admin1.u16 | 518400 | 7363adec0d9b9dc316c739c412e9eff34a3301e1ae7958d1e95746e4261ca41d |
| borders0.json | 1161092 | 0437174db3ff47f469fdf19505e55a5993d72c60f3b9fef2fc82395cd08f073d |
| borders1.json | 1276978 | 282a15c68b9480bc130da1f8bc6a0b862d53d96b5709a2a36190be40eb7d6efd |
| country.u16 | 518400 | eb932a4f2daae0908b8f9afe626750041a49453e72258584caf09661d084a693 |
| ethnic.u16 | 1555200 | 1adbdc98218ea539333b986ee0e164cab6283397b92b6b5b58594196a741e7c6 |
| layers/cropland_frac_1970.u8 | 259200 | f394dcfb804543325bade01f7869f5db19faaa7976fff42a04364b722830742e |
| layers/cropland_frac_1980.u8 | 259200 | 1ae2a728b94d73251fc0b00910fcbdac06d79370147c1c0e1a5b99b31fff1906 |
| layers/cropland_frac_1990.u8 | 259200 | 0d51f00437b84f379375a014e101158b75c8022cd10c672b53153b5b54c3b8a9 |
| layers/cropland_frac_2000.u8 | 259200 | c2130d459601bec5e895113851a548208829dbb88cffcb65bc727eafa875ca52 |
| layers/cropland_frac_2001.u8 | 259200 | 8dec4f1c31d9971268b1e0939e01a767eca313f3352a8d19cd053f6567e09c66 |
| layers/cropland_frac_2002.u8 | 259200 | 4abd10ac70467fb1865e59e1f6787e27bd8e05f05355388a738024f7d6ec7d16 |
| layers/cropland_frac_2003.u8 | 259200 | cace1722b66905e1cf6af114fccc2792b2fc9800a13bf327973aaa0047667ef9 |
| layers/cropland_frac_2004.u8 | 259200 | 46df73450011eea0c1973baeb72c044fcc1244e66c7f73dabe99c24572c4b222 |
| layers/cropland_frac_2005.u8 | 259200 | 0284f47733f140dc9f8b768d51d8a83e42e09925e5566b9ea623104882625824 |
| layers/cropland_frac_2006.u8 | 259200 | 5db4fc50fc06f96895d46c9a4117cb3a61a799f19601416df3490e7b3ceedd5b |
| layers/cropland_frac_2007.u8 | 259200 | c58999ae3ea17a91708c0c725194b10353ecb0b149c530898c90dbb40e7ebc09 |
| layers/cropland_frac_2008.u8 | 259200 | 96d45be412c2d9707a468ebe2228aa16cda743e2d361513e6066ecfd4f950aca |
| layers/cropland_frac_2009.u8 | 259200 | 67c976953066361680d2249486c242931852813ac771311c71eb6bfe441fe76b |
| layers/pop_density_1970.u8 | 259200 | 35147c5fa169bbc09f9a7cb75777ed633239ae3586a01c135465d0022abb2c78 |
| layers/pop_density_1980.u8 | 259200 | 3077bbd0d66ffb82ff8bde243d220ba83195facf147d284a4c7f2505b8a58979 |
| layers/pop_density_1990.u8 | 259200 | aaae404aa7efe74fa964b4abae6e17dd268ae080ee6bc2cf94a0eb0a1876a182 |
| layers/pop_density_2000.u8 | 259200 | a9fce4788ebd9515d66cc077ce25c61f760c5d41dedf7db4815c48a03a5d801d |
| layers/pop_density_2001.u8 | 259200 | 07892f0c72b83c33984a45773fc4da59812dc7bd81bbdf08f421f4ea96f9ce39 |
| layers/pop_density_2002.u8 | 259200 | efd1aec2c39aebdc47798adb0559dccffd319481ffd7dc8570ee08d5398aaf36 |
| layers/pop_density_2003.u8 | 259200 | 6426152e580b52e7568922fb9c0295b3faf3d528f9c0b120f57fc0d7a5a615e4 |
| layers/pop_density_2004.u8 | 259200 | c03edbeb211e99fe14b9d4777029330fc48ae37f5f9917dbda4fa7b51372045a |
| layers/pop_density_2005.u8 | 259200 | 1e4882997cacdff162590a17db02df383e187e4bbe6bb9017809c00a2654c72f |
| layers/pop_density_2006.u8 | 259200 | 3445faeebaf5c2f4a20ea5a573a9ed80bbb403dd4ed36c58746e0ad7a3eaf157 |
| layers/pop_density_2007.u8 | 259200 | d10f2dea41fcd4c10a6f03a4388d9e8ebd76396280771a2d54b3c024d2effc64 |
| layers/pop_density_2008.u8 | 259200 | be46591904e5a00ca25460d8a264e71bc261bd8431d9128d7566eec6bf9f83ec |
| layers/pop_density_2009.u8 | 259200 | ae695397ed85941e9796b8b52813ab598cbf9321ee1c91fd2fc84f158896ccc7 |
| layers/precip_mm_1990.u8 | 259200 | 5d7dc6dc8ef056804f7d7e9fc9684506f605398763e913d4c365251161ff986e |
| layers/precip_mm_1991.u8 | 259200 | a5e6b06b63d5b440e20b4eda993b0d1f98a3aa0cf4c9ecee258804f8c4c4801e |
| layers/precip_mm_1992.u8 | 259200 | f292bb43c18efcbc90c174c63838e7087a0925d5286643532244307b3eca00c3 |
| layers/precip_mm_1993.u8 | 259200 | acedacb33ac10b5f2c9a112e625de5a7948a3c40595eddebb13882c4cf0c8a24 |
| layers/precip_mm_1994.u8 | 259200 | 74005577c3483292502c2c443f238552b483032e55fd58179d6dc70f185b0152 |
| layers/precip_mm_1995.u8 | 259200 | 6e7fac27078542c34674186688bbe329a018a00585b159d9389134d2c1fda6ce |
| layers/precip_mm_1996.u8 | 259200 | 071b5eb41c695e4eb5d02b1c8c9c153587848b9be27792913fa49118d53b94ae |
| layers/precip_mm_1997.u8 | 259200 | 047ca72a849baadf4d91fde756f279d9b73f02ab29acf06023e45a3a38980b76 |
| layers/precip_mm_1998.u8 | 259200 | c2f9cb0148fe6b9d7ac090aee6bb1a5ae91c47639eb7574dd399972394456c2b |
| layers/precip_mm_1999.u8 | 259200 | 794938cf28e472f963ceaadfafa7de8637a9aa5a943823140c389b464631097a |
| layers/precip_mm_2000.u8 | 259200 | 8ceb10e97024534a7c769f7b0e01ea9c969d5f82d57d4e751e48aa1d9882134c |
| layers/precip_mm_2001.u8 | 259200 | e67e3fb9a0055708e01466c79643e4e7fad0969d3a8dc64987dbf0b6d866bb78 |
| layers/precip_mm_2002.u8 | 259200 | 98bee75aae043e49363e554dde6121ca63fcb42359cafe704dee992a8af179c9 |
| layers/precip_mm_2003.u8 | 259200 | c956e0f0998174bedd3f4e08dde482a6e6b9d1866dd6ced9c1033851feade024 |
| layers/precip_mm_2004.u8 | 259200 | fd58f4f6ff3b81e94b36b1d32b0ec7dd8fb50b75fa6335e82c62248110466a32 |
| layers/precip_mm_2005.u8 | 259200 | 06e2dcc01740fb868934155b77168d6053a637b2ca63ef708afd84a756f23a10 |
| layers/precip_mm_2006.u8 | 259200 | 6cbf45de254e1cabab842dad9c673199a1dc83a36a64fbfa5c951b8ece9f294d |
| layers/precip_mm_2007.u8 | 259200 | 228a4d2eaaffdd7a163101b2d97608e535fbafd5134973389f3e08e34a90a97a |
| layers/precip_mm_2008.u8 | 259200 | f93d1183f0e6b42f7630db54879aa60df69e441836a130c5d39fb3ef074b2ca3 |
| layers/precip_mm_2009.u8 | 259200 | 1c37cd17b1e9ea91313cf92d265c62cbd55660f663a7c85ffc58ee160f8a7152 |
| meta.json | 3366 | de1c9a1b6c15aeaa9464ffee2e0c56a5c6fd3a6b3f177f3cbf44f00dca2e2106 |
| names.json | 746895 | b7c277e613eb3d757bd2a9ed412d674174452fc1e391d0e4f9cfc85994d87c25 |
| places.json | 348996 | 3dc00620b60696fe4d12feb851790697e6ff55eb267990578576c65f749d5b4f |

Lớp: `pop_density_<năm>` và `cropland_frac_<năm>` cho 1970, 1980, 1990, 2000-2009; `precip_mm_<năm>` cho 1990-2009 (13 + 13 + 20 = 46 file, mỗi file 259200 byte). Phần phụ ngoài GLOBE.md mục 3: `places.json`, các trường `iso2/continent/fips` (nước), `greg/country/centroid/bbox` (dân tộc), `bytes` trong `meta.json.files`.

## Kiểm tra

```
python -m pytest pipeline/tests/test_globe.py ui/tests -q
```

Kết quả mong đợi: `65 passed, 1 skipped` bằng python hệ thống (`ui/tests` 52 = 33 test của giao diện + 19 test tìm kiếm/máy chủ trong `ui/tests/test_globe_search.py`; `pipeline/tests/test_globe.py` 14, trong đó test `_geom_info` cần shapely nên bỏ qua trên python hệ thống và đạt trong `.venv`). Toàn bộ `.venv\Scripts\python -m pytest pipeline/tests -q` cho `224 passed`. Test bỏ qua (skip) nếu `ui/static/globe` chưa dựng.

Kết quả chính để so sánh khi dựng lại:

- Ô Hà Nội (21,03°N 105,85°E) là chỉ số 99211 (hàng 137, cột 571): nước Việt Nam, tỉnh Hà Nội, nhóm dân tộc Kinh, Mường, Dao.
- Ô Buôn Ma Thuột (12,67°N 108,04°E): Việt Nam, Đắk Lắk, nhóm Ê Đê và M'Nông và Brao.
- Chukotka (`names.admin1`, tên "Khu tự trị Chukotka"): `bbox` `[157.691, 61.815, -169.641, 70.142]` (tây > đông), `centroid` `[170.656, 66.441]`; bay tới đúng quanh kinh tuyến 180°.
- Ô Pleiku (14,35°N 108,0°E): Gia Lai, nhóm Ba Na, Gia Rai.
- 258 nước, 4596 tỉnh/bang, 913 nhóm dân tộc, 7342 thành phố; 90740 ô có nước, 90735 ô có tỉnh, 60537 ô có nhóm dân tộc.
- `pop_density_2000`: 66275 ô có số liệu, nhỏ nhất 0,01, lớn nhất 7688,24 người/km² sau giải mã; `cropland_frac_2000` lớn nhất 0,992; `precip_mm_2000` 40404 ô, 0-6000 mm.
- Tìm "tay nguyen" -> mục đầu `REG.TAY_NGUYEN`; "viet nam" -> `VN` (một mục nước duy nhất); "springfield" -> 5 thành phố, mỗi cái một `context` (Massachusetts, Missouri, Illinois, Ohio, Oregon); "e de" -> `ETH.EDE` đầu tiên, có `cells_url=/api/globe/ethnic_cells?id=238` và `region=REG.TAY_NGUYEN`, không có mục Colombia; "ede" -> `ETH.EDE` đầu, không có Thuỵ Điển; "paris" -> một mục "Paris" (`Thành phố · Pháp`), không có giáo xứ Bermuda; "ha noi" -> một mục "Hà Nội" (`Thành phố · Việt Nam`); "de" -> các tên bắt đầu bằng "De" (Denmark, Delhi, ...) trước Đức (mã nước); "germany" -> Đức với `context` "Nước · Châu Âu · Germany".
- Dựng lại bằng `--force` rồi `--manifest` phải cho cùng sha256 ở bảng trên (cùng phiên bản thư viện).

## Lưu ý

- Ô 0,5° là thô: ô ven biển lấy nước chiếm nhiều điểm mẫu nhất (ô Singapore ra Malaysia/Johor); nước và đảo nhỏ có thể không có ô nào (17 nước, 1509 tỉnh/bang không chiếm ô nào ở lưới này, dù vẫn có trong `names.json` và tìm kiếm được).
- Ranh giới là theo Natural Earth (quan điểm riêng ở vùng tranh chấp). Tỉnh Việt Nam theo bản 5.1.1 (63 đơn vị, trong đó một số mang tên vùng như "Đông Bắc"; Hà Nội đã gộp Hà Tây).
- GREG là bản đồ dân tộc thập niên 1960 (Atlas Narodov Mira), không phản ánh di dân sau đó; nhóm Việt Nam gọi là "Vietnamese" và hiển thị "Kinh". Giấy phép GREG không ghi trên trang nguồn: ta chỉ phát lại raster ba nhóm mỗi ô, và phải trích dẫn bài báo.
- Mật độ dân số dùng diện tích đất theo mặt nạ HYDE (khác `cropland_frac` chia diện tích cả ô). Ô nhiều biển có mật độ cao hơn so với chia cho cả ô.
- CHIRPS chỉ phủ 50°S-50°N; lát năm >= 2010 không đọc. Lớp mưa có độ phân giải 0,05° gộp 10×10.
- `data/raw/SOURCES.md` do hai pipeline cùng ghi: `pipeline/download.py` (`write_sources_md`) dựng lại các mục nguồn của nó và mục "Bỏ qua" nhưng GIỮ NGUYÊN mọi mục `## <id>` khác (hàm `foreign_sections`), nên `python -m pipeline.build` không làm mất mục `natural_earth`; `pipeline.globe` thay đúng mục của nó. Test: `pipeline/tests/test_sources_md.py` (thư mục tạm, không tải gì).
- Python hệ thống không có geopandas/shapely/netCDF4/zipfile_deflate64: đừng nhập `pipeline.common` từ đó (các hàm chỉ-numpy ở đầu `pipeline/globe.py` thì được).
- Chạy lại riêng một phần (ví dụ sau khi đổi `_geom_info` hay `VI_ETHNIC`): gọi từ Python `from pipeline import globe as G; G.build_admin(True); G.build_ethnic(True); G.build_names_meta(True)` (bằng `.venv`); `country.u16`, `admin1.u16`, `ethnic.u16` ra y hệt, chỉ `names.json` và `meta.json` đổi.
- `data/.state/globe/names_*.json` là bản tạm trung gian (không đưa lên git); xoá `data/.state/globe__*.done` hoặc dùng `--force` để dựng lại từ đầu.
- Rasterio lấy mẫu tại tâm điểm ảnh nên đa giác mảnh hơn 0,1° có thể biến mất ở bước tô; đó là lý do cần bước đặt nước/tỉnh nhỏ vào ô chứa điểm đại diện.
- Thời gian dựng đầy đủ (kể cả tải Natural Earth) khoảng 3,5 phút trên máy phát triển; đa số là đọc 26 file HYDE .asc (61 MB văn bản mỗi file) và 20 lát CHIRPS.
