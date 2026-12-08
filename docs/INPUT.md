# Hướng dẫn nhập đầu vào cho engine (bản 0.1)

Engine **không đọc chữ**. Anh viết một file YAML gồm các thao tác trên biến số, chạy bộ biên dịch,
bộ biên dịch kiểm tra rồi đổi thành bản ghi chuẩn (`.compiled.json`). Engine chỉ nhận bản ghi đó.

```
file .yaml (anh viết)  ──►  compile.py (kiểm tra + chuẩn hóa)  ──►  .compiled.json  ──►  engine
```

Sau khi biên dịch, engine không còn thấy:
- **Dòng `note`**: bị bỏ hẳn.
- **Năm, tháng**: đổi thành **số bước** (tháng) tính từ điểm bắt đầu. Ví dụ bắt đầu 1990 thì 1991-01 thành bước 12.
- **Tên khối, tên vùng**: tách thành danh sách thành viên, theo ranh giới **tại năm bắt đầu**.
  Ví dụ bắt đầu 1990 thì "Khối SEV" vẫn còn Liên Xô và Đông Đức, "Tây Nguyên" là 3 tỉnh của năm 1990.
  Mọi thay đổi sau năm bắt đầu đều do anh tự nhập.

## 1. Khung file

```yaml
schema: wsim-input/0.1
mode: verify            # verify = kiểm chứng (mặc định) · explore = khám phá
start:
  region: Việt Nam      # nơi bắt đầu
  year: 1990            # năm bắt đầu (tính từ tháng 1)

interventions:          # danh sách thao tác, mỗi mục bắt đầu bằng dấu -
  - t: 1991-01
    ...
```

**Hai chế độ (SPEC D10):**
- `verify` (kiểm chứng): thế giới bên ngoài **không dùng dữ liệu thật** sau năm bắt đầu. Giá thế giới,
  viện trợ, cấm vận... đều do anh nhập. Biến nào chưa nhập thì máy giữ nguyên mức năm trước năm bắt đầu (phẳng, không ngoại suy),
  và bộ biên dịch sẽ nhắc trong mục "Cần biết".
- `explore` (khám phá): thế giới bên ngoài chạy theo dữ liệu thật. Dễ dùng hơn, nhưng kết quả
  không còn là kiểm chứng sạch.

## 2. Mỗi thao tác gồm những dòng nào

| Dòng | Ý nghĩa | Ví dụ |
|---|---|---|
| `t` * | Thời điểm bắt đầu tác động | `1991` hoặc `1991-02` |
| `var` * | Biến bị tác động (xem bảng ở mục 3) | `flow.aid` |
| `target` | Nơi chịu tác động: nước, tỉnh, vùng, dân tộc, thế giới | `Tây Nguyên` |
| `edge` | Dòng chảy giữa 2 nơi, **dùng thay cho `target`** với các biến `flow.*` và `rel.*` | `{from: Khối SEV, to: Việt Nam}` |
| `op` * | Cách thay đổi | `scale`, `add`, `set`, `series` |
| `value` * | Con số | `0.2` |
| `duration` | Kéo dài bao nhiêu tháng; bỏ trống = vĩnh viễn | `6` hoặc `permanent` |
| `interp` | Chỉ dùng với `series`: `step` (giữ nguyên tới mốc sau) hoặc `linear` (nối thẳng) | `linear` |
| `note` | Ghi chú cho người đọc, **engine không đọc** | `Bỏ cấm vận` |

`*` = bắt buộc. Mỗi mục phải có `target` hoặc `edge`.

**Bốn cách thay đổi (`op`):**

| op | Nghĩa | Ví dụ | Kết quả |
|---|---|---|---|
| `scale` | Nhân với | `value: 0.2` | còn 20% (giảm 80%) |
| `add` | Cộng thêm (theo đơn vị của biến) | `value: -50` | bớt 50 triệu USD/năm |
| `set` | Gán bằng | `value: 0.7` | bằng 0,7 |
| `series` | Chuỗi theo năm | `value: {1990: 1.5, 1994: 3.0}` | đi theo chuỗi |

Tên nơi gõ có dấu hay không dấu đều được (`Tây Nguyên` = `tay nguyen`). Không chắc tên thì tra:

```
python compile.py --find "tay nguyen"
```

## 3. Danh sách biến (MVP)

Xem đầy đủ bằng `python compile.py --vars`. File gốc: `input-compiler/catalog.yaml`. Mỗi biến có thể thêm khoá `help` (một câu nói thường, tuỳ chọn) để màn Nhập dùng làm lời chú; bộ biên dịch bỏ qua khoá này.

| Nhóm | Biến | Tên | Tác động lên |
|---|---|---|---|
| Giá thế giới | `price.coffee` · `price.rice` · `price.oil` · `price.fertilizer` | Giá cà phê / gạo / dầu / phân bón | `Thế giới` |
| | `world.gdp_growth` | Tăng trưởng kinh tế thế giới | `Thế giới` |
| Dòng chảy | `flow.aid` | Viện trợ và vay ưu đãi | edge |
| | `flow.import_subsidized` | Hàng nhập giá ưu đãi | edge |
| | `flow.export_market` | Sức mua thị trường xuất khẩu | edge |
| | `flow.fdi` · `flow.remittance` | Vốn đầu tư nước ngoài · Kiều hối | edge |
| Quan hệ | `rel.trade_barrier` | Rào cản thương mại (1 = cấm vận) | edge |
| | `rel.diplomatic` | Quan hệ ngoại giao (-1 đến 1) | edge |
| Chính sách | `policy.land_rights` | Quyền dùng đất của hộ (0–1) | nước, tỉnh, vùng |
| | `policy.migration_freedom` | Tự do đi lại, định cư (0–1) | nước, tỉnh, vùng |
| | `policy.private_sector` | Mức mở cho kinh tế tư nhân (0–1) | nước |
| | `policy.forest_protection` | Mức bảo vệ rừng (0–1) | nước, tỉnh, vùng |
| | `policy.public_investment` | Đầu tư công | nước, tỉnh, vùng |
| | `policy.minority_support` | Hỗ trợ vùng dân tộc thiểu số | nước, tỉnh, vùng, dân tộc |
| Hành xử | `decision.unrest_response` | Cách xử lý bất ổn (0 đối thoại – 1 cứng rắn) | nước, tỉnh, vùng |
| Cú sốc | `shock.storm` · `shock.flood` · `shock.drought` | Bão / lũ / hạn (cấp 1–5) | tỉnh, vùng |
| | `shock.epidemic` | Dịch bệnh (0–1) | nước, tỉnh, vùng |

**Không có biến nào mang tên sự kiện.** Muốn mô phỏng "Liên Xô tan rã" thì anh phải tự nghĩ xem
sự kiện đó tác động lên Việt Nam qua những kênh nào, rồi nhập từng kênh.

## 4. Ví dụ: dịch một sự kiện thật thành tham số

**Sự kiện:** khối SEV tan rã, Việt Nam mất nguồn viện trợ và thị trường (1991).

**Bước 1. Tách thành các kênh tác động:**
1. Viện trợ, vay ưu đãi từ khối SEV giảm mạnh → `flow.aid`
2. Xăng dầu, phân bón nhập giá rẻ gần như mất → `flow.import_subsidized`
3. Thị trường xuất khẩu sang khối SEV co lại → `flow.export_market` (chiều Việt Nam → SEV)

**Bước 2. Ước lượng mức độ** (tra số liệu thật; số dưới đây là số minh họa):

```yaml
  - t: 1991-01
    edge: {from: Khối SEV, to: Việt Nam}
    var: flow.aid
    op: scale
    value: 0.2
    note: Viện trợ từ khối SEV giảm mạnh

  - t: 1991-01
    edge: {from: Khối SEV, to: Việt Nam}
    var: flow.import_subsidized
    op: scale
    value: 0.1

  - t: 1991-01
    edge: {from: Việt Nam, to: Khối SEV}
    var: flow.export_market
    op: scale
    value: 0.3
```

**Không nhập** hậu quả (GDP giảm, thiếu xăng dầu, lạm phát...). Đó là phần engine phải tự tính ra.
Nếu anh chọn sai kênh, ví dụ chỉ nhập `flow.fdi`, engine sẽ ra hậu quả rất nhỏ, và như vậy là đúng.

File ví dụ đầy đủ (cú sốc SEV, bỏ cấm vận, giá cà phê, luật đất, di cư lên Tây Nguyên):
`inputs/vi-du-1990-tay-nguyen.yaml`

## 5. Chạy bộ biên dịch

Mở terminal tại `D:\output\world-sim\input-compiler`:

```
python compile.py ..\inputs\vi-du-1990-tay-nguyen.yaml
```

Kết quả:

```
Đã biên dịch: ..\inputs\vi-du-1990-tay-nguyen.compiled.json
Chế độ: kiểm chứng (thế giới bên ngoài không dùng dữ liệu thật)
Bắt đầu: Việt Nam, 1990
Mã phiên bản: 60367fb47034

 Bước  Tháng    Biến                           Tác động lên               Thao tác
    0  1990-01  Tự do đi lại                   Tây Nguyên                 = 0.8 trên thang 0–1
   12  1991-01  Viện trợ và vay ưu đãi         Khối SEV → Việt Nam        × 0.2
   ...
Cần biết:
  - Giá gạo thế giới chưa nhập, máy giữ nguyên mức năm 1989.
```

- **Mã phiên bản** là dấu vân tay của bộ đầu vào. Cùng đầu vào thì ra cùng mã, dù thứ tự các mục
  hay ghi chú khác nhau. Mã này sẽ dùng làm mã nhánh trong cây dòng thời gian (SPEC D11).
- File `.compiled.json` là thứ engine nhận.

Khi có lỗi, bộ biên dịch liệt kê **tất cả** chỗ cần sửa cùng lúc:

```
Chưa biên dịch được, sửa các chỗ sau:
  - Mục 1: chưa có biến “fdi”. Xem danh sách: python compile.py --vars
  - Mục 2 (Mức mở cho kinh tế tư nhân): “Tây Nguyên” là vùng, chỗ này cần nước.
```

## 6. Giới hạn của bản 0.1

- Danh mục địa danh mới có Việt Nam, các nước đối tác chính, khối SEV, 6 tỉnh Tây Nguyên (theo các thời kỳ)
  và 9 dân tộc. Sẽ mở rộng khi dựng kho dữ liệu.
- Chưa có thao tác đổi chính thể (ví dụ một nước tách ra hay biến mất sau năm bắt đầu).
- Chưa có engine. Bộ biên dịch hiện mới kiểm tra và chuẩn hóa đầu vào. Biểu mẫu trên giao diện bản đồ
  sau này cũng sẽ sinh ra đúng file YAML dạng này.

- SPEC D10 nói "giữ xu hướng trước đó", nhưng engine hiện chỉ giữ phẳng mức năm trước năm bắt đầu (`base_values`); chiếu xu hướng chưa làm. Lời nhắc "Cần biết" nói theo engine. Khi engine có xu hướng thật thì sửa lại lời nhắc ở `compile.py` và bảng "Thông số nhánh gốc".

(Màn Nhập có nút "Theo lịch sử" điền sẵn mọi đòn bẩy đã có số thật và bảng "Thông số nhánh gốc": xem `docs/HISTORY-INPUTS.md`.)
