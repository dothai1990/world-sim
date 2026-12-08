# Quả địa cầu 3D trên trang Bản đồ: tài liệu dựng lại (bản 2, 2026-12-08)

Phần này chỉ gồm giao diện: `ui/static/globe.js` (bộ máy), `ui/static/view_map.js` (trang Bản đồ), `ui/static/vendor/three/` (three.js) và phần kiểu `/* quả địa cầu */` ở cuối `ui/static/app.css`. Dữ liệu (`ui/static/globe/`) và API tìm kiếm do phần khác làm, theo hợp đồng ở [`GLOBE.md`](GLOBE.md). Đọc riêng tài liệu này là đủ để dựng lại phần giao diện. Từ bản 2 có thêm bản đồ phẳng (nút "Bản đồ phẳng" / "Quả cầu"), mô tả ở bước 11.

## Mục đích và lý do chọn cách làm

- Thay bản đồ Leaflet của trang Bản đồ bằng quả địa cầu tròn, đúng tỉ lệ, phủ cả thế giới. Tây Nguyên vẫn là nơi duy nhất chạy mô phỏng, nên bảng bên trái cho Tây Nguyên giữ nguyên hành vi cũ (hiện trạng, thanh năm 1990 đến 2010, nút "Nhập tác động", thẻ tỉnh được chọn).
- three.js chép vào máy, nạp bằng `import` từ đường dẫn cục bộ: chạy không cần mạng, không cần bước build.
- Không dùng thư viện điều khiển có sẵn (OrbitControls) vì cần: không kéo lệch tâm, tốc độ zoom tỉ lệ theo độ cao, quán tính, bay mượt tới khung bbox, và chỉ vẽ khi có chuyển động. Tự viết gọn (khoảng 150 dòng) dễ kiểm soát hơn.
- Không có đa giác đất liền trong dữ liệu. Bờ biển lấy từ mặt nạ đất 0,5° (nước hoặc tỉnh khác 0) rồi làm mượt ở texture gấp 4 lần. Đường biên quốc gia và tỉnh vẽ bằng véc-tơ nằm nổi trên mặt cầu.
- Chỉ vẽ khi cần (không vòng lặp chạy mãi) để máy yên khi không ai thao tác.
- Bản đồ phẳng (equirectangular) cùng một cảnh với quả cầu, không phải một trang riêng: mọi lớp (nền, lớp nhấn, ô chi tiết, đường biên, kinh vĩ) tính vị trí đỉnh trong vertex shader từ (kinh độ, vĩ độ) bằng một hàm chung `mp()`, trộn giữa vị trí trên cầu và vị trí trên mặt phẳng tiếp xúc bằng một hệ số `uT`. Nhờ vậy cả hai chế độ, và cả đoạn chuyển động 1 giây giữa chúng, đều dùng đúng một bộ dữ liệu hình học; biên, ô Tây Nguyên, lớp nhấn và texture lớp màu tự đi theo mà không phải dựng lại. Chọn "trải quả cầu lên mặt phẳng tiếp xúc tại điểm đang nhìn" (thay vì quay camera) vì điểm giữa màn hình đứng yên suốt lúc chuyển, camera vẫn nhìn thẳng góc, và phép đảo ngược y hệt.
- `view_map.js` là script thường (không phải module). Nó nạp `globe.js` bằng `await import('./globe.js')`, nên `index.html` không phải đổi. Leaflet và `maps.js` vẫn nằm trong `index.html` vì `view_results.js` còn dùng bản đồ chênh lệch.

## Đầu vào

**three.js**
- Bản r180 (`REVISION = '180'` trong `three.core.js`), giấy phép MIT, chép nguyên byte từ `D:\output\threejs-kit\vendor\three` (nguồn gốc ghi ở `SOURCE.txt` của thư mục đó: lấy từ `https://github.com/mrdoob/three.js`, thư mục `build/`).
- Địa chỉ công khai của đúng bản này (gói npm `three@0.180.0`, thư mục `build/`; đã tải thử và sha256 trùng với hai giá trị dưới): `https://unpkg.com/three@0.180.0/build/three.module.js`, `https://unpkg.com/three@0.180.0/build/three.core.js` (cũng có ở `https://cdn.jsdelivr.net/npm/three@0.180.0/build/`); `LICENSE` ở gốc gói (`https://unpkg.com/three@0.180.0/LICENSE`).
- Đã chép vào `ui/static/vendor/three/`: `three.module.js` (603113 byte, sha256 `c8211c69345d2e9949dc7a8ac969380497aa0600a5a8ac6a459c8cd02dd9cb8a`), `three.core.js` (1403455 byte, sha256 `eb077d2417f61d3e6d9264c317cabc4ea35769ed6b0ab533067292a550784c20`), `LICENSE` (1081 byte, văn bản MIT, dòng đầu "The MIT License", "Copyright © 2010-2025 three.js authors").
- `three.module.js` import `./three.core.js` nên hai file nằm cạnh nhau. Không dùng addons.

**Dữ liệu** (đường dẫn tương đối `globe/`, đổi được bằng tham số URL `?globebase=<url>/` để thử bộ giả): `meta.json`, `names.json`, `country.u16`, `admin1.u16`, `ethnic.u16`, `borders0.json`, `borders1.json`, `layers/<var>_<năm>.u8`. Định dạng và công thức giải mã ở `GLOBE.md` mục 3. Hai điểm hợp đồng bổ sung mà mã dựa vào:
- `meta.layers[var].file` (mẫu `layers/pop_density_{year}.u8`) nếu có thì dùng, nếu không thì dùng `layers/<var>_<năm>.u8`.
- `names.admin1[k].country` là chỉ số 0-based vào `names.countries` (đã kiểm: "Gia Lai" có `country: 55`, `countries[55]` là Việt Nam). Raster thì lưu chỉ số cộng 1.
- Chế độ hiển thị nhớ ở `localStorage['worldsim.mapmode']` (`flat` hoặc `globe`, mặc định `globe`) và ở biến `MV.mode` trong lúc trang còn mở.
- Thiếu file nào thì bỏ riêng phần đó (mỗi file tải riêng, lỗi thì bỏ qua). Không có gì cả thì vẫn ra quả cầu trơn và Tây Nguyên chạy.

**API đang dùng**
- `GET /api/snapshots`, `/api/cells?snapshot=<vùng>@<năm>`, `/api/status?snapshot=...&runs=...` (giữ nguyên như trang cũ). `/api/cells` trả `{cells:{id[],lat[],lon[],prov[]}, provinces:[{id,name}], layers:[{var,label,unit,kind,values[],conf[]}], ethnic:[{id,name,shares[]}], grid:0.1}`; `lat`, `lon` là góc tây nam của ô.
- `GET /api/search?q=&limit=20`: mục mới `{id,name,kind,kind_label,context,lat,lon,bbox,cells_url,region,others}` (`GLOBE.md` mục 4). Mã cũng nhận mục dạng cũ (`kind` viết hoa, có `map:{region,years}`, không có toạ độ): `kind` được hạ chữ thường, `region = it.region || it.map.region`. Mục không có `region`, `bbox`, toạ độ thì báo "Chưa có vị trí.".
- `GET <cells_url>` (dân tộc) trả `{cells:[i,...]}`, `i` là chỉ số ô 0,5° theo `GLOBE.md` mục 2.

## Môi trường

- Trình duyệt có WebGL2 (Chrome, Edge, Firefox mới). Không có WebGL thì trang hiện một câu lỗi "Không mở được quả địa cầu. Hãy bật tăng tốc đồ hoạ của trình duyệt." và bảng bên trái vẫn dùng được.
- Máy chủ: `python ui/server.py --port 8767` (đã dùng 8767 khi làm bản 1 và 8770 khi làm bản phẳng; 8765, 8766 và 8768 có tiến trình khác giữ, không đụng). Máy chủ phục vụ `.js` với kiểu `application/javascript`, đủ cho module.
- Thử có giao diện: Edge `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`, chạy ẩn bằng `--use-angle=swiftshader --enable-unsafe-swiftshader` (không cần GPU). Python có `playwright` để điều khiển Edge (`channel='msedge'`).

## Các bước

### 1. Cấu trúc mã

`globe.js` (ES module, xuất `Globe`, `ll2v`, `rampColors`, `ALT_MIN`, `ALT_MAX`, `W`, `H`, `CELL`; khoảng 950 dòng):
- Hằng số: `W=720`, `H=360`, `CELL=0.5`, `UP=4` (texture gấp 4 lần lưới: 2880×1440; mọi chỗ đổi giữa điểm ảnh texture và ô, kể cả `_paintBase`, tính theo `UP`, không dùng `>>2`/`&3` cứng), `FOV=40` (độ, dọc), `ALT_MIN=30/6371` (khoảng 30 km), `ALT_MAX=4.2`, `FINE_ON=1.0`, `FINE_FULL=0.5`, `FINE_LABEL=0.45`, `PROV_ON=0.9`, và cho bản đồ phẳng `MORPH_MS=1000`, `FLAT_LAT=85`, `WORLD_ALT=3`, `K_LO=0.15`, `K_ALT=0.3` (nghĩa ở bước 11).
- Hệ toạ độ: `ll2v(lat,lon,r)` trả `(r·cos(lat)·cos(lon), r·sin(lat), −r·cos(lat)·sin(lon))`. Từ camera ở +x nhìn về gốc với y hướng lên, đông nằm bên phải. Khớp với `SphereGeometry` khi `u = (lon+180)/360`. Ngược lại `lat = asin(y)`, `lon = atan2(−z, x)`.
- Lớp `Globe(el, {base})`: dựng renderer, cảnh, camera, quả cầu, lớp nhấn, quầng sáng, đường kinh vĩ, ô đang trỏ; `load()`, `setLayer(var, năm)`, `layerInfo`, `decode`, `layerValueAt(i)`, `cellAt(lat,lon)`, `cellBox(i)`, `lookup`, `lookupCell(i)`, `nearestLand(lat,lon,rings=4)`, `ethnicAggregate('country'|'admin1', giá_trị_raster)`, `findCountry(tên)`, `findAdmin1(tên,lat,lon)`, `setHighlight(ô[])`, `bboxOfCells`, `setRegion(dữ liệu /api/cells)`, `paintRegion(fn)`, `setRegionGrid(bool)`, `regionCellAt`, `regionBBox(ô[])`, `flyTo({lat,lon,alt|bbox,instant,duration})` (`alt` nhận cả chữ `'world'`), `zoomBy(hệ số)`, `setMode('flat'|'globe',{instant})`, thuộc tính `flat`, `flatFit()`, `worldAlt()`, `freezeMorph(u)` và `resumeMorph()` (hai hàm sau chỉ để chụp ảnh giữa chừng), `on('hover'|'click'|'view', fn)`, `dispose()`.

`view_map.js` (script thường): giữ nguyên các hàm cũ `confTag`, `CONF_WORDS`, `renderStatus`; thay `viewMap(main)`. Trạng thái giữ qua các lần đổi trang là `MV = {cells, layer, hl, hlId, grid, sel, gvar, gyear, mode}`. `MV.sel` ghi nơi đang chọn (`{type:'region'}` hoặc `{type:'place', p}`), quay lại trang Bản đồ thì mở lại đúng bảng đó.

### 2. Cảnh và camera

- Renderer: `WebGLRenderer({antialias:true, powerPreference:'high-performance'})`, nền `0x0b1626`, `setPixelRatio(min(devicePixelRatio, 2))`, kích thước theo `ResizeObserver` của khung. `touch-action:none` trên canvas.
- Camera `PerspectiveCamera(40)`. Trạng thái `cam = {lat, lon, alt}` (độ cao trên mặt cầu, đơn vị bán kính), khoảng cách tới tâm `1+alt`. Vị trí = `ll2v(lat,lon,1+alt)`, `up=(0,1,0)`, nhìn gốc. `near = max(8e-5, alt·0.05)`, `far = 1+alt+1.2`. `lat` bị kẹp trong ±85.
- Mặc định `lat 14, lon 108, alt 3` (`HOME_VIEW`, `VIEW_ALT=3` ở `view_map.js`). Nút "Toàn cầu" bay về `alt 3` giữ nguyên tâm.
- Quả cầu: lưới kinh vĩ tự dựng `_gridGeo(-180, 180, 90, -90, 256, 128)` (đỉnh lưu `position = (kinh độ tương đối, vĩ độ, 0)`, `uv`, thứ tự chỉ mục y hệt `SphereGeometry` nên mặt trước quay ra ngoài; giữ cả tam giác ở hai hàng cực vì ở bản đồ phẳng chúng không suy biến). `ShaderMaterial` (vertex shader tính vị trí bằng `mp()`, xem bước 11) lấy mẫu texture rồi nhân `0.58 + 0.42·pow(max(dot(N,V),0), 0.4)` (tối dần ra mép, N và V trong hệ nhìn), hệ số này trộn dần về 1 khi `uT` tiến tới 1 (bản đồ phẳng không tối mép), kết thúc bằng `#include <colorspace_fragment>` (dòng này phải đứng riêng một dòng trong chuỗi shader, có `\n` trước và sau). `polygonOffset` factor 1, units 1 để đẩy quả cầu lùi nhẹ.
- Quầng sáng: cầu bán kính 1,045, `BackSide`, cộng màu, `intensity = pow(max(0.72 − dot(N,(0,0,1)),0), 3)`, màu `(0.36,0.62,1)`, nhân hệ số `fade = clamp((alt−0.04)/0.36, 0, 1)·(1−uT)²`; ẩn hẳn khi `alt ≤ 0.05` (khi đó camera nằm trong vỏ) hoặc `uT ≥ 0.7`.
- Đường kinh vĩ: mỗi 30° (vĩ tuyến −60 đến 60, kinh tuyến cả vòng, đoạn 2°), bán kính danh nghĩa 1,0004, trắng, độ mờ `0.22·clamp((alt−0.3)/0.9, 0, 1)`. Vẽ bằng `_lineMat` (xem bước 5).

### 3. Điều khiển

- Kéo: `k = alt / f`, `f = (cao_khung/2)/tan(FOV/2)` (điểm dưới con trỏ bám theo ngón tay). `Δlon = −dx·k/max(0.2, cos(lat))`, `Δlat = +dy·k` (đổi radian sang độ). Không có pan lệch tâm.
- Quán tính: vận tốc (độ/ms) làm mượt `lerp(v, Δ/dt, 0.4)`. Nhả chuột trong vòng 80 ms sau lần di chuyển cuối và vận tốc > 0,002 thì còn quán tính; mỗi khung nhân `exp(−dt/320)`; dừng khi tốc độ trên màn hình < 0,01 px/ms.
- Cuộn: `targetAlt *= exp(deltaY·0.0014)` (giữ Ctrl: `0.01`; `deltaMode=1` nhân 33), kẹp `[ALT_MIN, ALT_MAX]`. Mỗi khung `alt *= exp(ln(target/alt)·(1 − exp(−dt/70)))`, dừng khi `|ln| < 0.0008`. Tốc độ zoom vì thế tỉ lệ với độ cao.
- Chụm hai ngón: `alt = alt_lúc_bắt_đầu · khoảng_cách_đầu / khoảng_cách_hiện_tại`.
- Bấm (chuyển động < 5 px và < 600 ms) gọi `on('click')` với `{lat, lon, i, fine}`.
- Bay tới (`flyTo`): 1100 ms (700 ms nếu quãng đường < 0,02 rad), nội suy `ease` = cubic vào ra; `lon` đi đường ngắn; `alt` nội suy trong log, cộng thêm `ln(1+min(2.2, quãng·1.4))·sin(πt)` để bay vòng cao khi đi xa. Có `bbox` thì `alt = clamp(1.25·max(spanLat/2/halfV, spanLon·cos(vĩ_giữa)/2/halfH)·(1+0.5·max(spanLat,spanLon)), 2·ALT_MIN, 3)` với `halfV = tan(FOV/2)`, `halfH = halfV·rộng/cao`, span tính bằng radian, bbox cắt kinh tuyến 180 (`tây > đông`) được xử lý bằng `e < w ⇒ e += 360`; tâm kinh độ là `normLon((w+e)/2)`. `bboxOfCells` cũng cho kết quả như vậy: nếu hộp bao các ô rộng hơn 180° thì tính lại trên kinh độ 0..360 (ô phía tây +360) và dùng nếu hẹp hơn, đổi về −180..180 nên có thể ra `tây > đông`.
- Vòng vẽ: `request()` đặt đúng một `requestAnimationFrame` nếu chưa có. `_frame` chỉ xin khung tiếp theo khi còn bay, quán tính hoặc zoom chưa xong. Đứng yên: 0 lệnh rAF (đã đo: 0 lệnh trong 1,5 s).

### 4. Texture và lớp màu

- Canvas nền 2880×1440 (`CanvasTexture`, sRGB, anisotropy tối đa 8, mipmap mặc định, lọc tuyến tính). Tô qua `ImageData` bằng `Uint32Array`.
- Mặt nạ đất ô: `country[i] || admin1[i]` khác 0. Làm mượt: nội suy song tuyến 4 ô lân cận tại mỗi điểm ảnh của texture rồi lấy ngưỡng > 0,5, kết quả cất một lần ở `smask` (Uint8Array 4 triệu phần tử, tính khi `load()` xong).
- Màu: biển `#9fc1de`; đất `#e4e0d2` (khi có lớp màu thì đất không số liệu là `#ece8dc`). Điểm ảnh đất: có giá trị thì màu thang, không thì màu đất; nếu ô gần nhất không có số liệu (góc bờ biển) thì lấy ô kề theo góc phần tư của điểm ảnh. Điểm ảnh biển: nếu ô là ô đất thì biển (bờ không bị tràn ô), nếu ô không phải đất mà có số liệu (đảo nhỏ) thì vẫn tô.
- Giải mã `.u8`: `v = min + (b−1)/254·(max−min)`, `scale="log"` thì `10^v`; byte 0 là không số liệu. Mỗi lớp tải khi chọn, cất vào `Map` theo `<var>_<năm>`.
- Thang màu (6 mốc nội suy tuyến tính theo `(b−1)/254`): dân số `#fff1c1 #fdd27a #f59e47 #dd5a2b #a8231f #5a0f1c`; đất canh tác `#f1f6d6 #cfe58a #8fc95a #4ea64a #217a3b #0b4a2a`; mưa `#f6efd9 #c9e4d0 #86c9d1 #4a9fd0 #2a6cb8 #1b3f8c`; lớp khác `#e8f0fb #9dc8f7 #338ced #1757ac #0e3d7e`.
- Hộp "Tô màu theo": các lớp lấy từ `meta.layers`, thứ tự `pop_density`, `cropland_frac`, `precip_mm`, rồi lớp còn lại. Nhãn "Dân số", "Đất canh tác", "Mưa" (bảng `GL_LABEL`, thay nhãn trong meta). Thanh năm của lớp là thanh trượt theo chỉ số trong `meta.layers[var].years`, năm mặc định là năm gần `S.year` nhất. Chú giải: tên lớp (kèm đơn vị nếu không phải tỉ lệ 0 đến 1), thanh màu `linear-gradient`, hai đầu min và max (log thì `10^min`, `10^max`, làm tròn 2 chữ số có nghĩa), dòng nhỏ "Nguồn: …" từ `meta.layers[var].source` (chỉ tên ngắn: "Nguồn: HYDE 3.2.1", "Nguồn: CHIRPS"; cách tính nằm ở `method`, không hiện).
- Lớp nhấn (ô dân tộc tìm được): canvas 2880×1440 trong suốt, phủ `rgba(8,16,30,0.5)` toàn bộ, xoá các ô được chọn rồi tô `rgba(255,122,0,0.78)`. Lưới tam giác dùng chung với quả cầu (`hlMesh.geometry = globe.geometry`), bán kính danh nghĩa 1,0006 (uniform `uR` của shader, không dùng `scale` vì phóng quanh gốc sẽ làm lệch các ô ở bản đồ phẳng), `NearestFilter`, `wrapS = RepeatWrapping`, để không bị chìm vào mặt cầu. (Bài học: lưới riêng thô hơn sẽ có đoạn nằm dưới mặt cầu và hiện các hình thoi xám.)

### 5. Đường biên

- `borders0.json`, `borders1.json`: `{"lines":[[lon,lat,lon,lat,...],...]}`. Mỗi cặp điểm liền nhau thành một đoạn; đoạn dài hơn 1,2° chia nhỏ (nội suy tuyến tính theo kinh vĩ, kinh độ đi đường ngắn `w180`) để không chìm dưới mặt cầu. Gom vào một `LineSegments` mỗi tệp, `depthWrite:false`. Mỗi đoạn lưu `position = (kinh độ, vĩ độ, 0)` cho từng đầu cộng thuộc tính `aO = (kinh độ điểm đầu, vai)` (vai 0 = điểm đầu, 1 = điểm cuối): shader tính `d` của điểm đầu rồi cộng `w180(chênh kinh độ)` cho điểm cuối, nên một đoạn vắt qua mép bản đồ không bị kéo ngang cả bản đồ.
- Quốc gia: bán kính danh nghĩa 1,0008, màu `0x23303d`, độ mờ 0,7 (0,85 khi `alt < 0.5`). Tỉnh/bang: bán kính 1,0006, màu `0x3b4856`, chỉ hiện khi `alt < 0.9`, độ mờ `0.55·(1 − clamp((alt−0.6)/0.3, 0, 1))`.

### 6. Trỏ chuột, tia, tính ô

- Tia: toạ độ chuột chuẩn hoá, `unproject` ra điểm trên mặt phẳng gần, hướng `d` từ camera, giải `|o + t·d| = 1` lấy nghiệm nhỏ (`disc < 0` hoặc `t ≤ 0` là trượt, trên nền trời). Không dùng `Raycaster`. Ở bản đồ phẳng giao với mặt phẳng, xem bước 11. Đang chuyển chế độ thì không có tia (không hiện tooltip).
- Ô: `row = floor((90 − lat)/0,5)`, `col = ((floor((lon+180)/0,5) mod 720) + 720) mod 720`, `i = row·720 + col`. Tâm ô: `lat = 89,75 − 0,5·row`, `lon = −179,75 + 0,5·col`.
- `lookupCell(i)`: `c = country[i]`, `a = admin1[i]`; cả hai bằng 0 (biển) thì `null`, tức không hiện gì. Tên tỉnh `names.admin1[a−1].name`; tên nước `names.countries[c−1].name`, nếu raster nước bằng 0 mà tỉnh có thì lấy `names.countries[admin1.country]`; dân tộc là tối đa 3 tên `names.ethnic[e−1].name` từ `ethnic[3i..3i+2]` (0 bỏ qua).
- Tooltip (`view_map.js`): dòng đậm đầu là tên tỉnh (không có thì tên nước), dòng nước, dòng "Dân tộc: a, b, c", và khi đang tô lớp toàn cầu thì thêm "<nhãn>: <giá trị>". Dòng nào thiếu thì bỏ. Con trỏ nằm trong ô chi tiết đang hiện thì dòng đầu là tên tỉnh và chỉ số của ô chi tiết như bản đồ cũ (`fineTip`). Khi quả cầu đang chuyển động mà chuột đứng yên, tooltip được tính lại mỗi khung.
- Ô đang trỏ: `LineLoop` đen 4 đỉnh ở bán kính danh nghĩa 1,0011, chỉ hiện khi `alt < 0.6` và khi không đang chuyển chế độ. Đỉnh tính bằng JS qua `_w(lat, lon, r)` (cùng công thức với `mp()`), tính lại khi độ cao đổi.
- Dân tộc theo nước hoặc tỉnh (khi tìm kiếm): `ethnicAggregate` đếm điểm (hạng 1: 3, hạng 2: 2, hạng 3: 1) qua mọi ô thuộc nước/tỉnh, lấy 3 nhóm cao nhất. Tên → chỉ số raster nhờ `findCountry` (so tên bỏ dấu, khớp `name` hoặc `name_en`) và `findAdmin1` (cùng tên thì chọn cái có tâm gần toạ độ nhất). Mục thành phố hoặc bấm chuột lấy dân tộc của chính ô đó.

### 7. Ô chi tiết của Tây Nguyên

- `setRegion(data)`: bbox của các ô (`lat`, `lon` là góc tây nam, ô vuông `grid`=0,1°); canvas `nx·6 × ny·6` (6 px mỗi ô), `NearestFilter`; lưới chỉ mục `idx[(y)·nx + x] → chỉ số ô`; một mảnh lưới `_gridGeo(0, e−w, n, s, ceil((e−w)/0.25), ceil((n−s)/0.25))` (kinh độ tương đối so với `w`; uniform `uAnc = w` cho shader biết neo), bán kính danh nghĩa 1,0002, `polygonOffset −2`. Dòng canvas 0 là phía bắc.
- Đường viền ô: đoạn nào cạnh ô mà ô láng giềng thuộc tỉnh khác hoặc không có thì vẽ, bán kính danh nghĩa 1,0007, `0x191919`, độ mờ 0,6.
- Hiện khi `alt < 1.0`; độ mờ tăng dần từ 0 (alt 1,0) tới 1 (alt 0,5 trở xuống); nhãn tỉnh (phần tử HTML `span` đặt bằng `project`, ẩn khi nằm phía sau quả cầu `v·camera < 1`) chỉ hiện khi `alt < 0.45`.
- `paintRegion(fn)` với `fn(i) → {fill, opacity}` y như `CellMap.paint` cũ. Các lựa chọn "Ô chi tiết" y như "Tô màu theo" của bản đồ cũ: Tỉnh, từng chỉ số (thang `seqColor`, `sqrt` với kiểu đếm), từng dân tộc. Hộp có thêm ô "Đường lưới" (viền trắng quanh mỗi ô). Chọn tỉnh từ tìm kiếm thì các ô tỉnh khác mờ còn 0,12.
- Bấm vào một ô chi tiết (kể cả khi quả cầu còn xa: dùng `regionCellAt`, không phụ thuộc độ cao) mở bảng đầy đủ và bay tới.

### 8. Bảng bên trái

Ba kiểu nội dung dưới ô tìm kiếm (`side-body`):
1. Chưa chọn: một nút tên vùng cho mỗi vùng trong `S.snaps.regions` ("Tây Nguyên").
2. Vùng (Tây Nguyên): tên và nút "Đóng", thẻ tỉnh được chọn kèm "Bỏ chọn", thanh năm (`S.snaps.regions[].years`), nút "Nhập tác động", hiện trạng (`renderStatus`, nguyên văn bản cũ). Đổi năm tải lại ô chi tiết và hiện trạng.
3. Nơi bất kỳ: tên, dòng nước (hoặc ngữ cảnh), dòng "Dân tộc: …"; thiếu thì không có dòng đó. Dân tộc tìm bằng tìm kiếm có thêm nút "Bỏ chọn".

### 9. Tìm kiếm và bay tới

- Gõ: chờ 150 ms rồi gọi `/api/search?q=…&limit=20`. Danh sách xổ xuống mỗi dòng là tên (trái) và `context` (phải; không có thì `kind_label`), nên các nơi trùng tên phân biệt được. Phím lên xuống, Enter, Esc; bấm một dòng thì chọn.
- Enter khi chưa chọn dòng nào: tìm lại, đếm các mục có tên (hoặc tên khác trong `others`) khớp đúng sau khi bỏ dấu. Hơn một mục khớp đúng thì giữ danh sách mở để người dùng chọn một; còn lại thì chọn mục đầu (xếp hạng của máy chủ).
- Chọn mục (`pick`): xoá lớp nhấn cũ; nếu có `cells_url` thì tải `{cells}` trước; rồi theo thứ tự:
  - Có `region` (kể cả dân tộc có `cells_url`): mở bảng đầy đủ như trang Bản đồ cũ. Loại `province` (hoặc `admin1`) đặt thẻ tỉnh theo `id` (khớp `provinces[].id` của ô chi tiết); loại `region` bay tới khung cả vùng; loại `ethnic` chọn lớp "Ô chi tiết" theo dân tộc đó (`eth:` + id danh mục) và bay tới vùng, đồng thời tô các ô 0,5° của nhóm bằng lớp nhấn (đặt trước khi mở bảng, vì hiện trạng tải mất vài giây; nút "Đóng" của bảng vùng xoá lớp nhấn). Loại `admin1`/`place` khác thì mở bảng rồi bay theo `bbox` hoặc `(lat, lon)`.
  - Không có `region` nhưng có `cells_url`: tô các ô, bay tới khung bbox các ô đó, bảng bên trái hiện tên dân tộc và "Bỏ chọn".
  - Còn lại: bay tới `bbox` nếu có, không thì `(lat, lon)` với `alt 0,02` cho thành phố và `0,1` cho nơi khác; bảng hiện thông tin cơ bản.
- Mọi lần chọn đều xoá lớp nhấn cũ.

### 10. Hiệu năng

- Không vòng lặp chạy mãi; `devicePixelRatio` tối đa 2; một lần `render` mỗi khung khi có chuyển động; hover chỉ làm việc khi ô đổi.
- Texture 2880×1440 ×2 (nền và lớp nhấn) khoảng 33 MB bộ nhớ ảnh; việc tô lại nền khoảng 40 đến 60 ms mỗi lần đổi lớp hoặc năm.
- Các bộ đường biên có `frustumCulled=false` và bị cắt bởi độ sâu; tỉnh/bang ẩn khi `alt ≥ 0.9`.
- Bản đồ phẳng vẽ mỗi vật 3 lần (bản chính và hai bản sao ±360°, dùng chung geometry và material), nền 33 nghìn đỉnh; vẫn một lần `render` mỗi khung khi có chuyển động. Đứng yên ở chế độ phẳng: 0 lệnh rAF (đã đo trong 1,5 s).

### 11. Bản đồ phẳng và chuyển đổi

Trạng thái trong `Globe`: `flat` (chế độ đích), `t` (0 = quả cầu, 1 = phẳng, giữa chừng là đang trải), `morph = {t0, dur, from, to, alt0, alt1, hold?}`, `frame = {lat, lon}`, `zA` (điểm neo zoom), `U` (uniform dùng chung của mọi vật liệu: `uT, uLon0, uDq, uPq, uK, uQ, uE, uN`). Mọi vật liệu lấy `...this.U` nên đổi một chỗ là cả cảnh đổi.

**Hàm vị trí `mp(d, lat, r)` (GLSL, `GLSL_PRE`)**, `D = π/180`:
- `d` = kinh độ trừ `uLon0` (độ). Có thể vượt ±180 một chút để một đoạn đường vắt qua mép bản đồ vẫn liền mạch. `rr = 1 + (r − 1)·uK`.
- Cầu: `S = rr·(cos la·cos lo, sin la, −cos la·sin lo)` với `lo = (uLon0 + d)·D`, `la = lat·D` (khớp `ll2v`).
- Phẳng: `F = uQ·rr + uE·((d − uDq)·D) + uN·((lat − uPq)·D)`. Tức bản đồ equirectangular rộng 2π, cao π (đơn vị bán kính), nằm trên mặt phẳng tiếp xúc quả cầu tại `Q`, đẩy lên theo pháp tuyến đúng bằng độ nổi `r − 1`.
- Kết quả: `mix(S, F, uT)`. Pháp tuyến cho bóng nền: `normalize(mix(S/|S|, uQ, uT))`; hệ số tối mép trộn về 1 theo `uT`.
- Khung `(Q, E, N)` tại `(φq, λq)`: `Q = ll2v(φq, λq)`, `E = (−sin λq, 0, −cos λq)` (đông), `N = (−sin φq·cos λq, cos φq, sin φq·sin λq)` (bắc); `uPq = φq`, `uDq = w180(λq − uLon0)`. `_setFrame` đặt khung tại điểm đang nhìn mỗi lần bắt đầu đổi chế độ. `uLon0` (kinh tuyến giữa bản đồ, đường cắt nằm ở `uLon0 ± 180`) chỉ đặt khi vào chế độ phẳng từ quả cầu: `uLon0 = cam.lon`. Nhờ đó nơi đang nhìn nằm giữa màn hình và đứng yên suốt lúc trải; đảo ngược cũng giữ đúng điểm giữa.
- Mỗi loại vật có cách đưa `d` vào: nền và lớp nhấn dùng lưới cố định `d ∈ [−180, 180]` (texture `u = (uLon0 + d + 180)/360`, `RepeatWrapping`, nên đường cắt không có khe); ô chi tiết dùng `d = w180(uAnc − uLon0) + kinh độ tương đối`; đường dùng `aO` như bước 5.
- Độ nổi co theo độ cao: `uK = clamp(alt/0.3, 0.15, 1)` (`K_ALT`, `K_LO`). Lý do: ở độ cao 30 km, bán kính 1,0011 so với khoảng cách camera 0,0047 là lệch 23% nên đường và ô trỏ trượt khỏi nền khi xa tâm; co độ nổi thì khớp. Sàn 0,15 giữ độ nổi lớn hơn độ võng của cạnh lưới (khoảng 7e-5).

**Camera ở chế độ phẳng** (`_update` khi `t > 0`): điểm dưới camera `p = Q + E·xr + N·yr` với `xr = (w180(cam.lon − uLon0) − uDq)·D`, `yr = (cam.lat − uPq)·D` (khi `t < 1` thì `xr = yr = 0`, camera đứng đúng chỗ camera quả cầu `ll2v(lat, lon, 1 + alt)`); camera ở `p + Q·alt`, `up = N`, nhìn vào `p`. Vậy ở cả hai chế độ, tỉ lệ ở tâm màn hình đều là `f/alt` điểm ảnh mỗi radian (`f = (cao/2)/tan(20°)`), nên giới hạn zoom dưới `ALT_MIN` (30 km), các ngưỡng `FINE_*`, `PROV_ON` và hệ số kéo `alt/f` dùng chung. Giới hạn trên: `flatFit() = 1.03·max(π/(tan 20°·rộng/cao), π/(2·tan 20°))`, độ cao thấy trọn 360° × 180° (khoảng 8,1 ở khung 936 × 852; 4,3 nếu khung rất rộng), đổi theo kích thước khung; trong lúc chuyển giới hạn nội suy log theo `t`.

**Chuyển đổi** (`setMode`): `MORPH_MS = 1000`, `ease` cubic vào ra, `t = lerp(from, to, ease(u))`, `alt` nội suy log từ `alt0` tới `alt1`. Độ cao đích: `_toFlat(a)` giữ nguyên khi `a ≤ 1.2`, từ 1,2 tới `WORLD_ALT = 3` nới dần (log) tới `flatFit()`, từ 3 trở lên là `flatFit()` (cả quả cầu hiện ra thành cả thế giới); `_toGlobe` là phép ngược (`flatFit()` về 3). Đổi ý giữa chừng: đi ngược từ `t` hiện tại về `alt` xuất phát, giữ khung. Trong lúc chuyển, kéo, cuộn, trỏ và bấm bị bỏ qua (`_ray` trả `null`, tooltip tắt); `flyTo` kết thúc đợt chuyển ngay rồi mới bay; `zoomBy` bị bỏ qua. Khi sang quả cầu, `setMode` đặt `uLon0 = cam.lon` (kinh độ đang nhìn) trước `_setFrame`, như khi sang phẳng; nếu không thì kinh tuyến gốc còn nằm ở nơi vào bản đồ phẳng và sau khi kéo đi xa, giữa lúc chuyển hiện một dải trống (đã chụp: `globe_flat_to_globe_mid.png`). `setMode(..., {instant:true})` bỏ hoạt cảnh (dùng khi mở trang mà chế độ đã lưu là phẳng). `view_map.js` gọi `engine.setMode` ngay khi bấm nút và đổi nhãn tại chỗ, nhớ vào `MV.mode` và `localStorage['worldsim.mapmode']`.

**Quấn ngang**: bản đồ phẳng chọn quấn vòng quanh theo kinh độ (kéo mãi một hướng thì thế giới lặp lại, không có tường), kẹp theo vĩ độ. Mỗi vật có hai bản sao `clone()` (`_track`), lệch `±2π` dọc `E`, chỉ hiện khi `t = 1` và hết chuyển; `cam.lon` luôn được đưa về [−180, 180) quanh `uLon0`, khung nhìn tối đa ±π ± nửa rộng khung nên ba bản là đủ. Nhờ quấn ngang, bbox cắt kinh tuyến 180 (`tây > đông`) bay tới thẳng, không phải xử lý riêng ở chế độ phẳng.

**Kéo**: `k = alt/f`; `Δlon = −dx·k/D` (không chia `cos(vĩ độ)` như quả cầu), `Δlat = +dy·k/D`; kinh độ quấn bằng `normLon`; vĩ độ kẹp trong `±lim`, `lim = max(0, min(85, 90 − alt·tan(20°)/D))` (mép khung không vượt quá cực; khung cao hơn bản đồ thì tâm về xích đạo). Quán tính như quả cầu, cũng kẹp theo `lim`.

**Zoom neo con trỏ**: cuộn hoặc chụm tạo `zA = {nx, ny, lon, lat}` (`nx, ny` ∈ [−1, 1] là toạ độ chuẩn hoá của con trỏ hoặc trung điểm hai ngón; `lon = cam.lon + nx·hh·alt/D`, `lat = cam.lat + ny·hv·alt/D`, `hv = tan 20°`, `hh = hv·rộng/cao`), rồi mỗi lần `alt` đổi: `cam.lon = zA.lon − nx·hh·alt/D`, `cam.lat = clamp(zA.lat − ny·hv·alt/D)`. Điểm dưới con trỏ vì thế đứng yên trên màn hình (đã đo: trước và sau 6 nấc cuộn trùng đến 3 số lẻ). Nút "+" và "−" zoom quanh tâm, không neo.

**Tia**: giao mặt phẳng `P·Q = 1`, `t = (1 − o·Q)/(d·Q)` (`d·Q ≥ 0` hoặc `t ≤ 0` là trượt), `lat = uPq + (P − Q)·N/D`, `lon = normLon(uLon0 + uDq + (P − Q)·E/D)`; `|lat| > 90` là ngoài bản đồ nên không có ô. Từ đó mọi thứ phía trên (`cellAt`, `lookupCell`, `regionCellAt`, tooltip, bấm, thẻ tỉnh) chạy y hệt quả cầu.

**Vị trí trên cảnh bằng JS** (`_w(lat, lon, r)`, cùng công thức `mp()`, ở chế độ phẳng lấy bản sao gần camera nhất): dùng cho khung ô trỏ và nhãn tỉnh. Nhãn ở nửa đầu lúc trải (`t < 0.5`) vẫn ẩn khi nằm sau quả cầu.

**Bay tới**: `flyTo` giữ nguyên công thức quãng đường và độ cao vọt. `alt: 'world'` = `worldAlt()` (3 ở quả cầu, `flatFit()` ở phẳng); nút "Toàn cầu" dùng giá trị này. `bbox` ở chế độ phẳng: `alt = 1.25·max(spanLat/2/halfV, spanLon/2/halfH)·1.04` (radian, không nhân cos, không hệ số độ cong), kẹp `[2·ALT_MIN, flatFit()]`.

**Nút** (`view_map.js`): nút đầu của `.globe-zoom`, bên trái "+" "−" "Toàn cầu"; nhãn là chế độ sẽ chuyển sang: "Bản đồ phẳng" khi đang là quả cầu, "Quả cầu" khi đang phẳng; `aria-pressed` là `true` khi đang ở bản đồ phẳng (hàm `syncModeBtn` trong `view_map.js` đổi cả hai cùng lúc với `MV.mode`). Mở trang: `MV.mode` (nếu chưa có thì đọc `localStorage`), sau `flyTo(HOME_VIEW)` gọi `setMode('flat', {instant:true})` nếu cần.

## Kết quả

| File | Vai trò |
|---|---|
| `ui/static/globe.js` | bộ máy quả cầu và bản đồ phẳng (khoảng 950 dòng, 50 KB) |
| `ui/static/view_map.js` | trang Bản đồ (khoảng 465 dòng, 25 KB), `renderStatus` giữ nguyên |
| `ui/static/vendor/three/` | `three.module.js`, `three.core.js`, `LICENSE` (2,0 MB) |
| `ui/static/app.css` | thêm khối `/* ---------- quả địa cầu ---------- */` ở cuối: `.globe-stage`, `.globe-canvas`, `.globe-labels`, `.globe-tip`, `.globe-zoom`, `.legends`, `.maptools .grp`, `.lg-src`, `.side-body`, `.globe-zoom .btn:first-child` (nút chế độ có chiều rộng tối thiểu để nhãn đổi không làm nhảy) |
| `ui/screenshots/globe_*.png` | ảnh kiểm: `globe_whole`, `globe_vietnam`, `globe_hover`, `globe_tay_nguyen`, `globe_search_duplicates` (gõ "springfield": 5 dòng, `context` khác nhau), `globe_search_ede`, `globe_search_paris`, `globe_paris`, `globe_chukotka`, `globe_ethnic` (tìm "Ê Đê" rồi Enter: bảng Tây Nguyên, lớp "Ê Đê", các ô cam của nhóm trên quả cầu), `globe_layer_pop`, `globe_precip`, `globe_drag`, `globe_zoom_min`, `globe_nodata_tay_nguyen`; bản đồ phẳng: `globe_flat_whole` (cả thế giới, tâm kinh độ 108), `globe_flat_mid` (đang trải, giữ ở 50%), `globe_flat_vietnam` (zoom, lớp dân số, tooltip), `globe_flat_tay_nguyen` (bảng trái, ba tỉnh, tooltip), `globe_flat_chukotka` (bbox cắt kinh tuyến 180), `globe_flat_ethnic` (Ê Đê), `globe_flat_back` (đã quay lại quả cầu) |

`index.html`, `maps.js`, `util.js`, `app.js` không đổi. `view_tree.js` (trang Nhánh) có đổi riêng, mô tả ở [`TIMELINE-UI.md`](TIMELINE-UI.md).

## Kiểm tra

1. Kiểm thử: `python -m pytest ui/tests -q` (bản 1: `python -m pytest ui/tests pipeline/tests/test_globe.py -q` cho 65 passed, 1 skipped; riêng `ui/tests` 52 passed. Bản phẳng không đổi phần Python; lần chạy sau khi thêm bản phẳng: `ui/tests` 68 passed).
2. Ảnh một lần, không tương tác (Edge ẩn, máy chủ đang chạy ở 8767):
   ```
   "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --headless=new --use-angle=swiftshader --enable-unsafe-swiftshader --ignore-gpu-blocklist --hide-scrollbars --virtual-time-budget=8000 --window-size=1366,900 --screenshot="D:\output\world-sim\ui\screenshots\globe_whole.png" "http://127.0.0.1:8767/#/ban-do"
   ```
   Mong đợi: quả cầu tròn nền navy, viền sáng xanh nhạt, đất màu be, biển xanh nhạt, đường biên quốc gia sẫm, vài đường kinh vĩ mờ, hộp "Tô màu theo" và "Ô chi tiết" bên phải trên, nút "+", "−", "Toàn cầu" bên phải dưới, nút "Tây Nguyên" dưới ô tìm kiếm.
3. Ảnh có tương tác (zoom, tìm kiếm, tooltip): Python `playwright` (đã cài), cùng cờ GPU phần mềm:
   ```python
   from playwright.sync_api import sync_playwright
   with sync_playwright() as p:
       b = p.chromium.launch(channel='msedge', headless=True, args=['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'])
       pg = b.new_page(viewport={'width':1366,'height':900})
       pg.goto('http://127.0.0.1:8767/#/ban-do'); pg.wait_for_timeout(2500)
       pg.screenshot(path='ui/screenshots/globe_whole.png')
       pg.select_option('.maptools select[aria-label="Tô màu theo"]', 'pop_density'); pg.wait_for_timeout(1500)
       inp = pg.locator('.search input'); inp.click(); inp.fill('Tây Nguyên'); pg.wait_for_timeout(700)
       inp.press('Enter'); pg.wait_for_timeout(4000)          # bay tới, mở bảng đầy đủ
       pg.mouse.move(900, 430); pg.wait_for_timeout(500)       # tooltip
       pg.screenshot(path='ui/screenshots/globe_tay_nguyen.png')
       b.close()
   ```
   Đo vòng vẽ: chèn `add_init_script` bọc `requestAnimationFrame` đếm lệnh gọi; đứng yên 1,5 s phải ra 0. Kéo chuột 7 bước 30 px rồi nhả, sau 1,5 s quả cầu phải đã xoay thêm (quán tính). Cuộn 14 lần `mouse.wheel(0,-500)` phải tới khoảng 30 km (ô 0,5° lấp đầy khung).
   Cả đoạn trên, và toàn bộ phần bản đồ phẳng (mục 6), nằm trong `ui/screenshots/globe_shots.py`: `PYTHONIOENCODING=utf-8 WSIM_PORT=8770 python ui/screenshots/globe_shots.py` (máy chủ đã chạy ở cổng đó, mất khoảng 3 phút vì Edge dùng GPU phần mềm). Hàm `el.__globe` (đặt trong constructor) là chỗ bám để script gọi `setMode`, `freezeMorph`, `_pick`, `_w`.
4. Thử nhiều nơi trùng tên khi máy chủ chưa trả mục mới: tạo một proxy nhỏ ở cổng khác (ví dụ 8779) chuyển mọi yêu cầu tới 8767 nhưng chèn thêm các mục tìm kiếm giả (cùng tên "Hà Nam" với `context` khác nhau, một nước có `bbox`, một dân tộc có `cells_url` trỏ tới danh sách ô tính từ `ethnic.u16`). Cổng này chỉ dùng để thử, không nằm trong mã.
5. Mong đợi theo từng ảnh:
   - Toàn cầu: tròn, không bị cắt, bờ biển mượt, đường biên rõ.
   - Zoom Việt Nam: các khối 0,5° của lớp màu, đường tỉnh hiện (alt < 0,9), ô chi tiết Tây Nguyên nhìn thấy mờ ở góc dưới phải, ô đang trỏ có viền đen.
   - Tây Nguyên: bảng trái như bản đồ cũ (hiện trạng, thanh năm 1990 đến 2010, "Nhập tác động"), ba tỉnh Đắk Lắk, Gia Lai - Kon Tum, Lâm Đồng tô màu kèm nhãn, tooltip tên tỉnh và dòng dân tộc.
   - Tìm "Ê Đê" rồi Enter (máy chủ thật): bảng Tây Nguyên mở (tên, "Đóng", thanh năm, "Nhập tác động", hiện trạng), hộp "Ô chi tiết" đã chọn "Ê Đê", chú giải "Tỷ lệ Ê Đê", các ô 0,5° của nhóm tô cam trên nền tối. Tìm "chukotka" rồi Enter: bay tới quanh kinh tuyến 180° (Eo Bering) chứ không về giữa Nga. Tìm "springfield": 5 dòng khác `context`, Enter không tự chọn. Tìm "paris": đúng một dòng "Paris · Thành phố · Pháp", Enter bay tới. Chú giải lớp dân số ghi "Nguồn: HYDE 3.2.1", lớp mưa ghi "Nguồn: CHIRPS".
   - Tìm "Hà Nam" bằng bộ giả: danh sách ba dòng, trái là tên "Hà Nam", phải là `context` khác nhau; Enter không tự chọn.
   - Chưa có thư mục `globe/` (bỏ dữ liệu): quả cầu trơn, Tây Nguyên và bảng vẫn chạy (`globe_nodata_tay_nguyen.png` chụp lúc chưa có dữ liệu thật; không còn tái hiện được khi dữ liệu đã có, cách thử là đổi `?globebase=` sang một đường dẫn không tồn tại).

6. Bản đồ phẳng (`globe_shots.py`, phần sau cùng). Mong đợi:
   - Khởi đầu (xoá `worldsim.mapmode`): `phẳng = False`, nút "Bản đồ phẳng", `aria-pressed = false`. Bấm nút rồi `freezeMorph(0.5)`: ảnh `globe_flat_mid` là tấm cong, hai mép trên dưới đã phẳng dần. Chạy tiếp 2,5 s: `phẳng = True`, nút "Quả cầu", `localStorage` là `flat`, `cam = {lat: 0, lon: 108, alt: flatFit}`; đứng yên 1,5 s đếm 0 lệnh rAF. Tải lại trang: vẫn phẳng, nút "Quả cầu".
   - Đổi ý giữa chừng (`setMode('globe'); setMode('flat')` liền nhau): kết thúc đúng ở phẳng, `t = 1`.
   - Chiếu ngược điểm ảnh về (vĩ độ, kinh độ) cho các điểm (14, 108), (60, −10), (−30, 150), (45, −179) trả đúng chính chúng.
   - Zoom Việt Nam, lớp dân số: tooltip "Quảng Nam | Việt Nam | Dân tộc: Kinh | Dân số: 380 người/km²", ô trỏ có viền đen, tỉnh hiện, ô Tây Nguyên mờ.
   - Cuộn 6 nấc con trỏ đứng yên: điểm dưới con trỏ trước và sau trùng nhau; cuộn thêm tới `alt = 0.0047` (30 km), cuộn ra tới `alt = flatFit()`.
   - Kéo sang trái 480 px: kinh độ đi từ 170 qua 180 tới −147 (quấn), vĩ độ giảm theo hướng kéo lên; kéo xuống rất mạnh dừng ở `lat = _latLim()`.
   - Gõ "springfield": 5 dòng khác `context`, Enter không tự chọn. "chukotka" + Enter: bay tới quanh 174°E, đường bờ liền qua kinh tuyến 180. "Tây Nguyên" + Enter: bảng trái (tên, "Đóng", thanh năm, "Nhập tác động"), ba tỉnh tô màu với nhãn, tooltip "Đắk Lắk | Dân tộc: Ê Đê, M'Nông và Brao". "Ê Đê" + Enter: ô cam của nhóm và lớp "Ê Đê".
   - Bấm nút "Quả cầu": sau 3 s `phẳng = False`, nút "Bản đồ phẳng", `localStorage` là `globe`, quả cầu tâm đúng nơi đang nhìn ở bản đồ phẳng (đã zoom giữ nguyên `alt`), lớp nhấn và ô Tây Nguyên còn đó (`globe_flat_back`).
   - Phẳng -> quả cầu sau khi kéo đi xa (`setMode('flat',{instant:true})`, `flyTo` tới kinh độ −100, kéo ngang 560 px, rồi `setMode('globe'); freezeMorph(0.5)`): `uLon0` bằng `cam.lon` (cùng −63,82 trong lần chụp), ảnh `globe_flat_to_globe_mid.png` phủ kín bản đồ, không có dải trống bên trái (trước khi sửa, `uLon0` vẫn là 108 và nửa trái trống).

## Lưu ý

- Chữ trên giao diện theo skill `tu-ngu-giao-dien`: nhãn là danh từ, nút là động từ, không biểu ngữ giải thích, không in mã nội bộ. Câu lỗi duy nhất của phần này: "Không mở được quả địa cầu. Hãy bật tăng tốc đồ hoạ của trình duyệt.", "Không tải được số liệu. Hãy thử lại.", "Chưa có vị trí.".
- Ghi chú khi viết mã bằng công cụ: khi chèn chuỗi chứa `\n` vào file qua một trình soạn, kiểm tra lại số dấu gạch ngược; trong `globe.js` shader nằm trong chuỗi JS một dòng và dùng `\n` (một gạch ngược) giữa các lệnh `#include`.
- Bản đồ phẳng: kinh tuyến cắt dữ liệu (±180°) vẫn thấy một đường biên thẳng đứng ở Nga (và một nhát ở Nam Cực) vì dữ liệu `borders*.json` cắt đa giác tại đó; đó là hình của dữ liệu, không phải do bộ vẽ. Phép chiếu equirectangular làm Greenland, Nga và Nam Cực to ra về phía hai cực.
- Chưa có: bản đồ phẳng chưa thử chụm hai ngón trên thiết bị thật; lúc trải thì các bản sao ±360° chỉ hiện ở khung cuối (có thể thấy lề bên mở ra ở khung đó khi nhìn cả thế giới); giữ trạng thái camera giữa các lần đổi trang (chỉ giữ nơi đang chọn, lớp và năm); tooltip khi chạm trên điện thoại (chạm chỉ mở bảng bên trái); điều khiển bằng bàn phím; chụm hai ngón chưa thử trên thiết bị thật (cài bằng pointer events, đúng công thức nhưng chưa kiểm).
- Bờ biển phụ thuộc mặt nạ 0,5°: đảo nhỏ hơn một ô hiện thành chấm vuông hoặc không có; Nam Cực và vùng không có nước trong `country.u16` cũng không có đất. Đây là giới hạn dữ liệu, không phải của bộ vẽ.
- `/api/search` kiểu mới do phần máy chủ cung cấp; chừng nào còn kiểu cũ, các mục nước/dân tộc không có toạ độ nên chọn chúng chỉ báo "Chưa có vị trí." (mục có `region` vẫn mở bảng được).
- Cảnh báo `GL_INVALID_OPERATION: glBlitFramebuffer: Blit feedback loop` có thể xuất hiện một lần trong Edge chạy GPU phần mềm khi huỷ trang; không ảnh hưởng hình.
- Các lệnh tạo ảnh ở trên chỉ chạy được khi cổng 8767 đã có máy chủ `python ui/server.py --port 8767`.
