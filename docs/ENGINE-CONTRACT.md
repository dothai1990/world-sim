# Hợp đồng dữ liệu ↔ engine (v0, lát cắt Tây Nguyên)

Tài liệu này là ranh giới giữa **kho dữ liệu** (`data/`, `pipeline/`) và **engine** (`engine/`).
Hai bên làm song song; chỉ được đổi hợp đồng khi cả hai bên cùng sửa và ghi vào mục "Lịch sử".

## 1. Mã định danh

- Vùng lát cắt: `REG.TAY_NGUYEN`; mã tỉnh và dân tộc theo `input-compiler/gazetteer.yaml`.
- Ô lưới: 0,1°, `cell_id = "c{lat_idx}_{lon_idx}"` với `lat_idx = floor((lat + 90) * 10)`, `lon_idx = floor((lon + 180) * 10)`,
  (lat, lon) là **góc tây-nam** của ô. Ô thuộc vùng nếu tâm ô nằm trong ranh giới vùng (theo ranh giới năm ảnh chụp).
- Năm bắt đầu backtest mặc định: **1991** (SPEC D12). Ảnh chụp có cho mọi năm 1990–2005; @1990 chỉ để chạy khởi động, tin cậy thấp.
- **Ảnh chụp `@Y` = trạng thái ngày 01/01/Y**, trùng với bước 0 của đầu vào bắt đầu năm Y. Chỉ được dựng từ dữ liệu
  **tới hết năm Y−1**: không nội suy về phía mốc sau Y, không chuẩn hóa bằng khí hậu trung bình có năm ≥ Y
  (khí hậu nền kết thúc ở Y−1), giá thế giới là giá tháng 12/Y−1 hoặc trung bình năm Y−1. Thiếu số liệu thì giữ giá trị
  gần nhất trước đó hoặc ngoại suy từ quá khứ, gắn nhãn `yellow`/`grey`. Ranh giới tỉnh theo ngày 01/01/Y.
- Ràng buộc trong một ô: `land.forest_frac + land.crop_frac ≤ 1`; diện tích cà phê ≤ diện tích đất canh tác của ô.

## 2. Ảnh chụp (đầu vào của engine) — `data/snapshots/<REGION>@<YEAR>/`

| File | Một dòng là | Cột bắt buộc |
|---|---|---|
| `cells.parquet` | một ô | `cell_id, lat, lon, area_km2, province_id`, rồi mỗi biến cấp ô một cột, kèm cột `<var>__conf` |
| `groups.parquet` | (ô, dân tộc) | `cell_id, ethnic_id, pop_share` (tổng theo ô = 1 trong sai số 1e-6) |
| `provinces.parquet` | một tỉnh (theo ranh giới năm đó) | `province_id`, các biến cấp tỉnh + `<var>__conf` |
| `world.json` | — | biến cấp thế giới tại năm ảnh chụp, vd `{"price.coffee": 1.5}` |
| `meta.json` | — | `region, year, grid_deg, created, variables: {var: {unit, level, source, conf}}`, `hash` |

- Tên cột biến = mã biến có dấu chấm, vd `land.forest_frac`.
- `<var>__conf` ∈ {`green`, `yellow`, `grey`} (D6: 🟢 đo được · 🟡 gián tiếp/hồi suy · ⚪ suy luận).
- `hash` = sha256 của nội dung các file khác (thứ tự tên file), không gồm `meta.json`.
- Biến **ẩn** (`hidden.*`) không có trong ảnh chụp thật; engine tự khởi tạo bằng warm-up hoặc giá trị mặc định của mô-đun biến.

**Biến lát cắt v0** (tên chốt; nguồn xem `docs/research/data-sources-vn.md`):

| Mã | Cấp | Đơn vị | Ghi chú |
|---|---|---|---|
| `pop.total` | ô | người | |
| `pop.kinh_share` | ô | 0–1 | tỷ lệ người Kinh; chi tiết từng dân tộc ở `groups.parquet` |
| `land.forest_frac` | ô | 0–1 | |
| `land.crop_frac` | ô | 0–1 | đất canh tác (gồm cây lâu năm) |
| `land.coffee_ha` | ô | ha | diện tích **đang cho trái** (FAOSTAT "diện tích thu hoạch"), phân bổ từ số cấp tỉnh; trong engine, diện tích mới trồng nằm ở `land.coffee_young` và chuyển sang `land.coffee_ha` sau 36 tháng |
| `land.coffee_suit` | ô | 0–1 | độ thích hợp trồng cà phê (độ cao, đất, mưa); tĩnh |
| `clim.precip_anom` | ô | độ lệch chuẩn | mưa năm so với trung bình dài hạn |
| `price.coffee` | thế giới | USD/kg | `world.json` |
| `land.coffee_young_ha` | ô | ha | cà phê **chưa cho trái** (trồng trong 36 tháng trước 01/01/Y), `kind: static`, chỉ để điền vòng đệm `land.coffee_young` ở bước 0. Ước lượng từ diện tích thu hoạch FAOSTAT các năm ≤ Y−1 (`pipeline/snapshot.py:young_ratio`), nhãn grey |
| `pop.natural_growth_rate` | tỉnh (`provinces.parquet`) | 1/năm | tăng dân số tự nhiên hằng năm của dân cư tỉnh (mọi nhóm), `kind: state`. Giá trị đầu lấy từ `data/ref/natural_increase_tay_nguyen.csv`, mốc gần nhất có năm ≤ Y−1 (giữ nguyên, không nội suy tới mốc sau), nhãn grey; cơ chế `pop.natural_growth` kéo dần về mức cân bằng theo thu nhập |

## 3. Kho dữ liệu thật (chỉ để chấm điểm) — `data/truth/`

- `data/truth/<var>.parquet`: cột `level` (`cell`/`province`/`region`), `unit_id`, `year`, `value`, `source`, `conf`, `anchor_lo`, `anchor_hi`.
  `anchor_lo`/`anchor_hi` = năm của các mốc **đo được** mà giá trị dựa vào: dòng đo trực tiếp có cả hai bằng `year`; dòng nội suy (HYDE 1991–1999 giữa mốc 1990 và 2000)
  có hai mốc nguồn (1990, 2000), nên mang thông tin của mốc 2000. Mã hiệu chỉnh (`calibration/truthguard.py`) bỏ mọi dòng có `anchor_hi` ≥ năm bắt đầu cửa sổ kiểm tra; bộ chấm đánh dấu dòng nội suy xuyên cửa sổ chấm trong `score.json`.
- Quy tắc cho ảnh chụp: ảnh chụp @Y không được dùng giá trị nội suy có `anchor_hi` ≥ Y. Ảnh chụp ghi `anchor_lo`/`anchor_hi` của số dân và đất canh tác trong `meta.json` (ngoại suy từ hai mốc ≤ Y−1 thì `anchor_hi` ≤ Y−1, nhãn grey); có test.
- Sự kiện bất ổn mã hóa tay: `data/truth/events.csv` (`date, province_id, kind, severity, source_url`).
- `data/truth/events_meta.json`: `{"coverage_from", "coverage_to", "note"}`, khoảng năm mà `events.csv` đã mã hóa đầy đủ (`coverage_from: null` = chưa mã hóa); chỉ bộ chấm điểm đọc.
- **Engine không bao giờ đọc `data/truth/`.** Có test kiểm tra mã engine không nhắc tới đường dẫn này.

## 4. Mô-đun biến và cơ chế (D15) — `engine/vars/`, `engine/mechanisms/`

**Biến**: `engine/vars/<mã>.yaml`
```yaml
id: land.forest_frac
label: Độ che phủ rừng
unit: "0–1"
level: cell              # cell | province | region | world
kind: state              # state | hidden | lever | static
range: [0, 1]
default: null            # bắt buộc với hidden
written_by: [land.conversion]   # engine tự kiểm tra khớp với cơ chế
exogenous: false         # tuỳ chọn, mặc định false; true = nhiễu ngoại sinh (thời tiết...), bộ chấm điểm bỏ qua biến này (D2)
```
`exogenous: true` hiện chỉ đặt cho `clim.precip_anom`. Engine không dùng cờ này; chỉ `scoring/` đọc để biết biến nào không chấm.
Đòn bẩy đầu vào (`price.coffee`, `policy.*`, `shock.*`...) khai báo `kind: lever`, cùng mã với `input-compiler/catalog.yaml`.

**Cơ chế**: `engine/mechanisms/<tên>.py`
```python
MECH = {
    "id": "land.conversion",
    "reads": ["land.coffee_ha", "policy.forest_protection"],
    "writes": ["land.forest_frac", "land.crop_frac"],
    "params": {"k": {"value": 0.8, "low": 0.5, "high": 1.0, "source": "…", "calibrated": False}},
    "cite": "…",
}
def apply(state, p, rng, ctx): ...   # một bước; ctx có dt (năm), step, region info
```
- Engine tự tìm mọi file trong hai thư mục; thứ tự chạy theo quan hệ `writes → reads` (vòng lặp thì dùng giá trị bước trước).
- Thêm biến/cơ chế = thêm file; không sửa lõi engine.

## 5. Chạy engine

```
python -m engine.run inputs/<x>.compiled.json --snapshots data/snapshots --runs 50 --out runs/<hash>/
```
- Engine **tính lại `hash` của file đầu vào** khi nạp; không khớp thì từ chối chạy.
- **Dấu vân tay mô hình** = sha256 của mọi file trong `engine/vars/` và `engine/mechanisms/` (theo thứ tự tên) cùng phiên bản engine.
- Seed của lần chạy thứ i = hàm của (`hash` ảnh chụp, dấu vân tay mô hình, i), **không gồm `hash` đầu vào** (SPEC D16):
  hai nhánh cùng điểm bắt đầu dùng cùng chuỗi ngẫu nhiên, nên so được theo cặp; đổi dữ liệu hoặc cơ chế thì ra seed khác.
  Ba mã (đầu vào, ảnh chụp, mô hình) vẫn ghi vào `summary.json`. Thư mục kết quả đặt theo **mã gộp** của ba mã đó cùng số lần chạy R và
  các tuỳ chọn làm đổi kết quả (`options`: `sample_params`, `max_spread`, `branch_lo`, `branch_hi`, `min_pause_step`, và `no_pause` khi bật), nên hai đầu vào khác nhau,
  hay cùng đầu vào mà khác R hoặc khác `--fixed-params`, không bao giờ dùng chung một thư mục. Khi ghi vào một thư mục đã có, engine xoá `compare-*` và `score.*` cũ trong đó.
- `summary.json` ghi `options` và `params_hash` (sha256 các mảng tham số đã lấy mẫu); `params_hash` cũng nằm trong `members.npz`. Hai nhánh chỉ ghép cặp được khi mã này trùng.
- Chạy tiếp (`--resume`) giữ `options` đã lưu trong điểm dừng; `--max-spread` (mặc định: giữ giá trị đã lưu) hoặc tuỳ chọn khác khác giá trị đã lưu thì không dùng
  và có một dòng trong `notes` nói rõ. `params_sampled` ghi giá trị thật.
- **Luồng ngẫu nhiên riêng** (`engine/rng.py`): cơ chế `m` ở bước `t` của lần chạy i nhận `rng` suy ra từ (seed_i, mã cơ chế, t)
  bằng `np.random.SeedSequence(entropy=seed_i, spawn_key=...)`; việc lấy mẫu tham số dùng luồng suy ra từ (seed_i, "params", mã cơ chế, tên tham số).
  Luồng không giữ trạng thái chạy dở: số ngẫu nhiên của một cơ chế không phụ thuộc cơ chế khác đã lấy bao nhiêu số, nên hai nhánh chỉ lệch từ lúc đầu vào khác nhau
  (trước đó từng bit giống nhau), và chạy tiếp từ điểm dừng (D9b) đúng bằng chạy liền. Cơ chế phải lấy số **cùng kích thước ở mọi bước**
  (không lấy số tuỳ nhánh nhỏ của trạng thái), vì thay đổi kích thước làm lệch mọi số sau trong cùng luồng bước đó.
- Các thao tác cùng một bước áp dụng **theo thứ tự trong file đầu vào** (bộ biên dịch giữ nguyên thứ tự đó).
- Bước thời gian: tháng (theo `step` của đầu vào); cơ chế dùng `ctx.dt`. **Cơ chế không thấy năm lịch** (SPEC D14): `Context` chỉ có `step`, `dt`, kích thước và chỉ số; không có `year`/`start_year`
  (runner giữ năm bắt đầu trong biến cục bộ `start_year` chỉ để dựng nhãn; `Context` không còn trường nào mang năm). Có test (`engine/tests/test_no_calendar.py`) kiểm tra không file nào trong `engine/mechanisms` nhắc `year`, `start_year`, `REF_YEAR`, hằng số kiểu năm (số nguyên hay số thực 1900–2100), `getattr(` ghép chuỗi trên `ctx`, `vars(ctx)` hay `ctx.__dict__`.
  Ghi chú bất thường không dừng được (vd rừng đã hết nên đất canh tác < cà phê đã trồng) đi qua `ctx.note(khoá, chữ)` và vào `summary.json` mục `notes`.
- **Nhiễu cấu trúc bền** (`engine/noisekit.py`): mỗi tốc độ chính (tăng tự nhiên, nhập cư, mở đất canh tác, trồng cà phê) có một biến ẩn cấp tỉnh `hidden.shock_*` = log của hệ số nhân AR(1), tự tương quan hằng năm `shock_rho` ≈ 0,7, phần chung toàn vùng `shock_w_reg` ≈ 0,5, độ lệch chuẩn dừng `shock_sd`; hệ số nhân = exp(z − sd²/2). Mỗi bước mỗi cơ chế lấy **cố định** 1 số vùng + P số tỉnh mỗi lần chạy (kể cả sd = 0), nên hai nhánh vẫn dùng cùng chuỗi ngẫu nhiên.
- Đòn bẩy đầu vào nào engine v0 chưa dùng → liệt kê trong kết quả, không bỏ qua im lặng.
- `summary.json` ghi thêm `intervened_vars` (các biến mà đầu vào đã tác động tới); bộ chấm `scoring/` dùng để bỏ các biến đó. Chấm điểm: `docs/SCORING.md`.
- Tự dừng (D8): ensemble toả quá rộng · gặp điểm rẽ nhánh (xác suất một sự kiện trong 12 tháng tới nằm giữa 0,25–0,75) · hết `--until`.
  **`--no-pause`** (backtest): không dừng ở điểm rẽ nhánh; độ toả vẫn được kiểm tra mỗi cuối năm nhưng chỉ ghi cờ vào `summary.json` mục `spread_flags` (`[{step, var, spread, limit}]`), không dừng và không nâng ngưỡng; chạy tới `--until`. Là một phần của `options` (`no_pause: true`, chỉ có khi bật, nên mã lần chạy và điểm dừng cũ không đổi) nên đổi cả mã lần chạy.
- Kết quả `runs/<hash>/`: `summary.json` (lý do dừng, bước dừng, đòn bẩy chưa dùng, seed), `series.parquet`
  (biến × đơn vị × năm × p10/p50/p90; ghi ở bước 0 và mọi bước chia hết cho 12, tức trạng thái ngày 31/12 của mỗi năm), `events.parquet` (sự kiện sinh ra, xác suất), `checkpoint.npz` (dữ liệu số + metadata JSON, không dùng pickle, nén; để chạy tiếp nhánh, D9b; phiên bản 4: không còn lưu trạng thái bộ sinh số, thêm `options`; khoá tuỳ chọn `spread_flags` trong metadata, thiếu thì coi là rỗng),
  `members.npz` (xem dưới).

### `members.npz` (giá trị từng lần chạy, cho mô-đun `compare/`)
npz nén, không pickle; mảng float32 và một chuỗi JSON `meta`. Khoá mảng `"<mức>|<biến>"`, hình `(T, R, ...)` với T = số bước có ghi, R = số lần chạy.
- Mức `region`, `province`, `world`: **mọi bước** 0..bước dừng. Mức `cell`: chỉ các bước chia hết cho 12.
- Biến cấp ô có `aggregate` có thêm bản cấp tỉnh `(T,R,P)` và vùng `(T,R)`; biến cấp tỉnh chỉ có cấp tỉnh. Không ghi biến `static` và biến có trục phụ (`pop.group_share`).
- `pop.group` = `pop.total` x `pop.group_share`: số dân từng nhóm dân tộc, tỉnh `(T,R,P,G)`, vùng `(T,R,G)` (thứ tự nhóm = `meta.group_ids`).
- `meta`: `schema` (`wsim-members/0.1`), `run_id`, `input_hash`, `model_fingerprint`, `runs`, `start_step`, `stop_step`, `params_hash`, `snapshot {id, hash, year}`,
  `interventions` (bản đã biên dịch, để so hai đầu vào), `steps {mức: [bước]}`, `unit_ids {mức: [mã]}`, `group_ids`, `vars {biến: {label, unit, kind, level, aggregate, range, exogenous}}`.

## Lịch sử
- 2026-12-07: bản đầu.
- 2026-12-07 (sau review): ảnh chụp `@Y` = trạng thái 01/01/Y, chỉ dùng dữ liệu tới Y−1; ràng buộc đất trong ô;
  engine kiểm tra lại hash đầu vào; seed gồm hash ảnh chụp và dấu vân tay mô hình; giữ thứ tự thao tác cùng bước.
- 2026-12-07 (chấm điểm): thêm cờ biến `exogenous` (đặt cho `clim.precip_anom`; engine chỉ đọc vào `VarSpec`, không đổi tính toán) và
  mục `intervened_vars` trong `summary.json`. `series.parquet` không đổi: đã ghi sẵn bước chia hết cho 12 (truth năm Y = bước (Y − năm bắt đầu + 1) × 12).
  Đổi file biến nên dấu vân tay mô hình, và mã lần chạy, đổi theo: lần chạy cũ cần chạy lại nếu muốn chấm.
- 2026-12-07 (chấm điểm, sau review): thêm `data/truth/events_meta.json` (khoảng năm đã mã hóa sự kiện thật). Không đổi engine.
- 2026-12-07 (so nhánh, SPEC D16): **đổi seed**: seed_i = f(hash ảnh chụp, dấu vân tay mô hình, i), bỏ hash đầu vào; mã thư mục vẫn gộp cả ba.
  **Đổi bộ sinh số**: mỗi cơ chế ở mỗi bước có luồng riêng từ (seed_i, mã cơ chế, bước), tham số từ (seed_i, "params", cơ chế, tên), nên kết quả cũ không tái tạo được bằng engine mới
  (cần chạy lại). `checkpoint.npz` lên phiên bản 3 (không còn `rng_states`, thêm giá trị từng lần chạy để chạy tiếp vẫn ra đúng `members.npz`), checkpoint cũ bị từ chối.
  **Thêm `members.npz`** vào kết quả. `series.parquet`, `events.parquet`, `summary.json` không đổi dạng.
- 2026-12-07 (so nhánh, sau review): mã thư mục kết quả gộp thêm R và `options` (hàm `run_id(input, snapshot, mô hình, runs, options)`); `summary.json` thêm `options`, `params_hash`;
  `members.npz` meta thêm `params_hash`; `checkpoint.npz` lên phiên bản 4 (lưu `options`; chạy tiếp giữ tuỳ chọn đã lưu, `--max-spread` mặc định None = giữ giá trị đã lưu);
  engine xoá `compare-*` và `score.*` cũ khi ghi đè một thư mục; bỏ `EnsembleRNG.poisson` (chưa cơ chế nào dùng; nếu cần thì viết bằng số cố định mỗi bước).
  Bản ghi `members.npz` ở bước s là trạng thái sau bước engine s-1, nên thao tác nhập ở bước k hiện ra từ bản ghi k+1.
- 2026-12-07 (hiệu chỉnh, `docs/CALIBRATION.md`): thêm tuỳ chọn chạy `--no-pause` (xem mục 5; `summary.json` thêm `spread_flags`).
  `Context` thêm `start_year` và `year` (năm lịch của bước; cơ chế dùng cho xu hướng theo lịch, không phải thời gian từ lúc chạy).
  Đổi cơ chế (nên dấu vân tay mô hình đổi, cần chạy lại): `pop.natural_growth` giảm theo năm lịch từ 1990; `land.coffee_ha` là diện tích đang cho trái
  (vòng đệm 36 tháng chuyển vào, vòng đệm điền theo `pre_growth` ở bước 0); `land.conversion` thêm `loss_to_crop`; mọi tham số đã hiệu chỉnh có `calibrated: true`.
  `series.parquet`, `members.npz`, `checkpoint.npz` không đổi dạng.
- 2026-12-07 (hiệu chỉnh trung thực, `docs/CALIBRATION.md`): **Context bỏ `year` và `start_year`** (làm hỏng D14; thay bằng trạng thái): `pop.natural_growth` viết lại, tăng tự nhiên là biến trạng thái `pop.natural_growth_rate`
  (cấp tỉnh, ảnh chụp cho giá trị đầu) kéo về mức cân bằng theo thu nhập; không còn tham số `g_kinh`, `g_minor`, `transition`. **Biến mới trong ảnh chụp**: `pop.natural_growth_rate` (`provinces.parquet`) và `land.coffee_young_ha` (`cells.parquet`, `static`);
  `land.coffee_expansion` bỏ tham số hiệu chỉnh toàn cục `pre_growth` và điền vòng đệm 36 tháng từ `land.coffee_young_ha` theo profile mũ. **Biến ẩn mới** `hidden.shock_natural`, `hidden.shock_migration`, `hidden.shock_crop`, `hidden.shock_coffee` (nhiễu AR(1) cấp tỉnh, `engine/noisekit.py`)
  và tham số `shock_sd`/`shock_rho`/`shock_w_reg` của bốn cơ chế. **Cột `anchor_lo`, `anchor_hi` trong `data/truth/*.parquet`** và `anchor_lo`/`anchor_hi` cho số dân, đất canh tác trong `meta.json` của ảnh chụp. `checkpoint.npz` thêm khoá tuỳ chọn `spread_flags` (cờ toả giữ qua chạy tiếp);
  `summary.json` `notes` thêm ghi chú của `ctx.note`. `land.conversion` ghi chú khi rừng hết mà đất canh tác < cà phê. Mọi thay đổi này đổi dấu vân tay mô hình và hash ảnh chụp: kết quả cũ cần chạy lại. `scoring/score.json` thêm `n_interpolated`, `baseline_interpolated`, `interpolated_through_window`, `widening`.
- 2026-12-07 (review Opus, sau hiệu chỉnh): **`Context._label_year` bỏ** (runner dùng biến cục bộ `start_year`; không đổi dấu vân tay mô hình hay kết quả). `scoring/widen.py`: chân trời 0 thì không nới (dải bằng 0 ở t=0), artefact `widening.json` lên `wsim-widening/0.3` (dạng w(h) = a·h^b theo biến, không còn `default`).
