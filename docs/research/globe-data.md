# Nguồn dữ liệu cho quả địa cầu (ghi chú tra cứu, 2026-12-08)

Cách dựng đầy đủ: [../GLOBE-DATA.md](../GLOBE-DATA.md). Dòng nào còn nghi ngờ ghi `verify`.

## Natural Earth

- Trang: https://www.naturalearthdata.com/ ; điều khoản: https://www.naturalearthdata.com/about/terms-of-use/ . Giấy phép: public domain, dùng tự do kể cả sửa đổi và in; không bắt buộc ghi nguồn.
- Tải: `https://naturalearth.s3.amazonaws.com/10m_cultural/<tên>.zip` (trả 200, cùng dung lượng với `https://naciscdn.org/naturalearth/10m/cultural/<tên>.zip`). `curl` trên Windows (schannel) lỗi `CRYPT_E_NO_REVOCATION_CHECK`; dùng python `requests` thì tải được.
- Phiên bản đọc từ file `*.VERSION.txt` trong zip: admin-0 và admin-1 là 5.1.1, populated places 5.1.2.
- `ne_10m_admin_0_countries` 258 đối tượng, cột `NAME_VI` có đủ (dòng nào không có bản dịch thì trùng tên tiếng Anh), `ISO_A2`/`ISO_A3` bằng `-99` cho Pháp, Na Uy, Kosovo...: dùng `ISO_A2_EH` và `ADM0_A3`. Cột `FIPS_10` dùng để nối `FIPS_CNTRY` của GREG. `CONTINENT` tiếng Anh.
- `ne_10m_admin_1_states_provinces` 4596 đối tượng, cột chữ thường (`name_vi`, `adm0_a3`, `type_en`...). Việt Nam 63 đơn vị (Hà Nội đã gộp Hà Tây; một số mang tên kiểu vùng như "Đông Bắc"). Cột `name` đôi khi viết sai dấu hay không dấu ("Ha Noi", "Ðong Tháp"); `name_vi` sạch hơn.
- `ne_10m_populated_places` 7342 điểm; có cột POP1950...POP2050 (không dùng); dùng `POP_MAX` để xếp hạng.
- Hình học: 0,04% đa giác admin-0/admin-1 không hợp lệ; dùng `shapely.make_valid`. Ranh giới theo quan điểm riêng của Natural Earth ở vùng tranh chấp.

## GREG (Geo-referencing of Ethnic Groups)

- Trang: https://icr.ethz.ch/data/greg/ ; trích dẫn: Weidmann, Rød, Cederman 2010, J. Peace Research 47(4). Trang không nêu giấy phép (`verify`).
- `GREG.zip` 7,5 MB, shapefile EPSG:4326, 8969 đa giác; cột `G1ID/G1SHORTNAM/G1LONGNAM` (nhóm chính), `G2*`, `G3*` (nhóm phụ chồng lên), `FIPS_CNTRY`. 913 nhóm chính. Bản đồ gốc Liên Xô (Atlas Narodov Mira, 1964).
- Zip nén deflate thường; `geopandas.read_file("zip://...")` đọc được trực tiếp.

## HYDE 3.2.1 và CHIRPS v2

- HYDE: ASCII grid 4320×2160 ô 5 phút (`cellsize 0.0833333`, `xllcorner -180`, `yllcorner -90`, nodata -9999); `popc` là số người mỗi ô, `cropland` là km² mỗi ô. CC0 (theo bản ghi DANS). Chi tiết file: `data/raw/SOURCES.md`.
- CHIRPS annual NetCDF4: biến `precip(time=45, latitude=2000, longitude=7200)` float32, ô 0,05°, vĩ độ -49,975..49,975 tăng dần, fill -9999, `time` tính bằng "days since 1980-1-1" (chỉ số 0 = 1981). Chỉ đọc lát năm <= 2009 (niêm phong). Public domain (CC0) theo trang CHC.

## Điều đã gặp (gotchas)

- Python hệ thống không có geopandas/shapely/netCDF4/zipfile_deflate64; `.venv` của dự án có đủ. `pipeline/globe.py` tự chạy lại bằng `.venv`.
- Pillow không có trong `.venv`; vì thế tô đa giác dùng `rasterio.features.rasterize`.
- `data/raw/SOURCES.md`: `pipeline/download.py` giữ nguyên các mục `## <id>` không thuộc nó (như `natural_earth`), nên `pipeline.build` không làm mất mục này.
