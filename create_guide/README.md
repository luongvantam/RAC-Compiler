# Hướng dẫn dùng `create_guide/` & `output.guide`

Thư mục này chứa template XML/HTML-style và các file guide Markdown được RAC Compiler tự động sinh khi biên dịch với `output.guide = true`.

## Cấu trúc

- `create_guide/guide_temp.xml`: template mặc định.
- `create_guide/<name>.md`: file guide output được sinh ra khi compile.

## Cấu hình trong `@build`

```rsc
@build {
    line.quickcpy = true
    output.guide = true
    # Tuỳ chọn:
    # output.guide_name = "ten_file"              # mặc định lấy tên file .rsc
    # output.guide_file = "create_guide/guide_temp.xml" # mặc định create_guide/guide_temp.xml
}
```

- `line.quickcpy = true`: tự đặt `line.bytes = 16`, cứ **6 dòng** chèn 1 dòng trống, block cuối tự pad `"00"` cho đủ 6 dòng × 16 byte.
- `output.guide = true`: đọc `create_guide/guide_temp.xml` và ghi ra `create_guide/<name>.md` (thay vì in cả guide ra terminal).

## Chạy biên dịch

```bash
python3 rac.py 580vnx rsc_ropchain/docd.rsc
```

> Lưu ý: không dùng cờ `-s` (safe mode) vì `-s` bỏ qua `@build`.

## Thẻ XML/HTML hỗ trợ

Hỗ trợ cả `<tag>` và dạng tự đóng `<tag/>`:

### 1. Biến chung

| Thẻ                         | Kết quả                                    |
| --------------------------- | ------------------------------------------ |
| `<model/>` / `<MODEL/>`     | Tên model (`580vnx` / `580VNX`)            |
| `<file/>`                   | Tên file output (`docd`)                   |
| `<sections/>`               | Tổng số section                            |
| `<total/>` / `<total_hex/>` | Tổng byte tất cả section (thập phân / hex) |
| `<labels/>`                 | Các dòng `Label ...` từ compiler           |
| `<output/>`                 | Toàn bộ output đã format                   |

### 2. Biến theo section (`s1`, `s2`... hoặc tên section như `main`, `launcher`)

| Thẻ                                                      | Kết quả                                                |
| -------------------------------------------------------- | ------------------------------------------------------ |
| `<s1/>` / `<main/>`                                      | Viết tắt của `<s1.raw/>` / `<main.raw/>`               |
| `<s1.index/>`                                            | Thứ tự section (`1`, `2`, ...)                         |
| `<s1.name/>`                                             | Tên section (`main`)                                   |
| `<s1.org/>` / `<s1.org_HEX/>` / `<s1.org_raw/>`          | `0xd730` / `0xD730` / `d730`                           |
| `<s1.org_end/>`                                          | Địa chỉ kết thúc `org` (`0xd8a4`)                      |
| `<s1.backup/>` / `<s1.backup_HEX/>` / `<s1.backup_raw/>` | `0xe9e0` / `0xE9E0` / `e9e0` (trống nếu không có)      |
| `<s1.backup_end/>`                                       | Địa chỉ kết thúc `backup` (`0xeb54`)                   |
| `<s1.size/>` / `<s1.size_hex/>`                          | Số byte thập phân / hex (`372` / `0x174`)              |
| `<s1.raw/>`                                              | Hex byte đã format theo `line.quickcpy` / `line.bytes` |
| `<s1.plain/>`                                            | Hex byte 1 dòng cách nhau bằng dấu cách                |

### 3. Điều kiện `<if> ... <else/> ... </if>`

Hỗ trợ kiểm tra tồn tại, phủ định (`not`, `!`), và so sánh (`==`, `!=`, `>`, `>=`, `<`, `<=`):

```xml
<if s.backup>Backup: `<s.backup_HEX/>`<else/>Không có backup</if>
<if not s.backup>Inject thẳng vào `<s.org_HEX/>`</if>
<if sections == 1>Chỉ có 1 vùng<else/>Có <sections/> vùng</if>
<if model == "580vnx">Dành cho fx-580VN X</if>
```

### 4. Vòng lặp `<for_sections> ... </for_sections>`

Thuộc tính tuỳ chọn:

- `only="main,data"` — chỉ lặp các section trong danh sách.
- `skip="launcher"` — bỏ qua các section trong danh sách.
- `backup="true"` / `backup="false"` — lọc theo có / không có backup.
- `sep="\n"` — ký tự phân cách giữa các section (mặc định `"\n\n"`).

Ví dụ:

```xml
<for_sections backup="true">
## Data <s.backup_HEX/> (<s.name/>):
```

<s.raw/>

```
</for_sections>

<for_sections only="launcher">
## Launcher (<s.org_HEX/>):
```

<s.plain/>

```
</for_sections>

<for_sections skip="launcher" sep="\n">- `<s.name/>`: <s.size/> bytes</for_sections>
```

_(Vẫn giữ tương thích ngược với cú pháp cũ `<org_section_1>`, `<backup_section_1>`, `<raw_section_1>`, ... Các tag không nhận diện được giữ nguyên.)_
