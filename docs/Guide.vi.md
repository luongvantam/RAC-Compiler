# HƯỚNG DẪN CÚ PHÁP RAC COMPILER

🇬🇧 [English](Guide.md) | 🌍 [中文](Guide.zh.md)

---

## 1. Ghi chú (Comments)
* **Cú pháp:**
  - `# <ghi_chú>`
  - `/* <ghi_chú_khối> */`

```
# Ghi chú một dòng
/* 
   Ghi chú
   nhiều dòng 
*/
```

## 2. Biến số & Thanh ghi (Variables & Registers)
* **Cú pháp:**
  - `var <var> = <value>`
  - `reg <reg> = <value>`
  - `<reg> = <value>`
  - `<var> = <value>`
* **Gọi biến:**
  - `<name_var>` (ví dụ: `a`, `b`, `c`, `var`)

```
var count = 10         # Khai báo biến count
reg r1 = 0x5           # Khởi tạo thanh ghi r1
r2 = 0xFF              # Gán trực tiếp giá trị cho r2
count = 20             # Gán lại giá trị cho biến count
count                  # Gọi/đánh giá biến count
```

## 3. Kiểu dữ liệu & Chuỗi ký tự (Data Types & Strings)
* **Cú pháp:**
  - Số nguyên / Hex / Nhị phân:
    - `<int(hex)>` (ví dụ: `0x02`, `10`, `0b1010`) hoặc `hex <int(hex)>`
    - `bin <binary bits>` (byte theo thứ tự big-endian, ví dụ: `bin 1010_0101 0b00001111, 11110000`)
    - Chế độ cơ số cho chuỗi số trần (`@using`):
      - `@using hex` — các số trần trên một dòng được phân tích là byte hex (ví dụ: `00 d4 05 00`, `1e, 00`)
      - `@using dec` — (mặc định) chuỗi số trần là hệ thập phân (ví dụ: `10 20, 300`)
  - Chuỗi ký tự:
    - `"<chuỗi>"` (ký tự khoảng trắng thay bằng dấu ngã `~`, ví dụ: `"Xin~chào"`)
    - `"<chuỗi_f>"` (hỗ trợ biểu thức nội suy, ví dụ: `"hello {name + 1}"`)
    - `'<chuỗi_token>'` (giữ nguyên cấu trúc phục vụ phân tích toán học/macro)
    - `str "<chuỗi>"` (biên dịch chuỗi thô)
    - `str <biến> "<chuỗi>"` (khai báo biến chuỗi)
    - `str <biến>` (gọi lại chuỗi thô của biến)
  - Mảng / Danh sách (Arrays):
    - `[<pt1>; <pt2>; ...]` (inline — dùng dấu `;`, không dùng dấu `,`)
    - Khối nhiều dòng:
      ```
      [
          <pt1>
          <pt2>
      ]
      ```
  - Đo lường bộ nhớ (Metrics):
    - `pr_length` / `sizeof()` (kích thước byte của phân vùng hiện tại)
    - `sizeof(<phân_vùng>)` (kích thước byte của phân vùng cụ thể)
    - `dist.<phân_vùng>` (khoảng cách byte giữa org và backup)
    - `pr_org()` (địa chỉ gốc của phân vùng hiện tại)
    - `pr_org(<phân_vùng>)` (địa chỉ gốc của phân vùng được chỉ định)
    - `pr_backup()` (địa chỉ sao lưu của phân vùng hiện tại)
    - `pr_backup(<phân_vùng>)` (địa chỉ sao lưu của phân vùng được chỉ định)

```
var ten = "World"
"Xin~chào,~{ten}!"        # Nội suy và đổi dấu ~ thành khoảng trắng
'sin( 9 0 )'              # Chuỗi token
str greeting "Hi"         # Khai báo biến chuỗi
str greeting              # Dịch chuỗi "Hi"
[0x1; 0x2]                # Mảng một dòng
[                         # Mảng nhiều dòng
  0x3
  0x4
]
var size = sizeof(main)
var delta = dist.launcher
```

## 4. Bí danh (Aliases)
* **Cú pháp:**
  - `<var/reg/gadget/label/...> as <tên_mới>` (chỉ áp dụng khi dòng không chứa phép gán `=` ở mức ngoài cùng)
  - `@using <tên_mới> = <target>`
  - `@section.<tên_cũ> [at <gốc> backup <sao_lưu>] as <tên_mới>`
  - `@set.<tên_cũ> [at <gốc> backup <sao_lưu>] as <tên_mới>`

```
er0 as tmp
@using idx = r0
tmp = 0x1200                             # Dịch thành: er0 = 0x1200

@section.init at 0x1000 backup 0x2000 as start
```

## 5. Nhãn & Lệnh Nhảy (Labels & Jump)
* **Cú pháp:**
  - Khai báo nhãn:
    - `lbl <label>`
    - `lbl <label> at <address>`
    - `<label>:`
  - Lấy địa chỉ nhãn:
    - `adr(<label>)`
    - `adr(<label>, <offset>)`
    - `adr(<label>, <offset>, <base_addr>)`
    - `adr(<label>)[<index>]` (lấy 1 byte tại vị trí index: [0] = byte thấp, [1] = byte cao)
    - `$<label>` (viết tắt của `adr(<label>)`, ví dụ: `$main`, `$loop + dist.main`, `$tbl[0]`)
    - `adr($)` (địa chỉ hiện tại của dòng này)
    - `adr_of <label>`
    - `adr_of [<offset>] <label>`
    - `adr_of [<offset>][<base_addr>] <label>`
  - Nhảy không điều kiện:
    - `goto <label>` (dịch thành: `er14 = adr(<label>) - 0x02; sp = er14, pop er14`)
    - `goto_er14 <label>` / `goto_er6 <label>` (nhảy dùng thanh ghi `er14` hoặc `er6`)

```
lbl start
# hoặc:
start:
  goto end

lbl end
  var addr1 = adr(start)
  var addr2 = adr_of [-2][0x8000] end
```

## 6. Gọi chương trình & Gadget (Calls & Gadgets)
* **Cú pháp:**
  - `call <address/function_name>`
  - `def <gadget> : <address>` (thêm gadget vào command_dict)
  - `def {<tag>} <name_gadget>: <address>`

```
def my_gadget : 0x17b34
call my_gadget
call 0x1234
def {memcpy} memcpy_auto_jmp: 0x12345
```

## 7. Ghép câu lệnh (Compound Statements)
* **Cú pháp:** `<câu_lệnh_1> ; <câu_lệnh_2> ; ...`

```
call 0x1234 ; goto end
```

## 8. Macros động (Dynamic Macros)
* **Cú pháp:**
  - Dạng 1 dòng: `def <tên_macro>(<các_tham_số>) => <biểu_thức_1_dòng>`
  - Dạng khối lệnh: `def <tên_macro>(<các_tham_số>) => { <khối_lệnh> }`

```
def add_hex(<val1>, <val2>) => eval(<val1> + <val2>)

def my_macro(<addr>, <val>) => {
    er0 = <addr>
    er2 = <val>
}
```

## 9. Hàm (Functions)
* **Cú pháp:**
  - Hàm nhiều dòng:
    ```
    func <tên_hàm>(<các_tham_số>) {
        <code>
    }
    ```
  - Gọi hàm: `<tên_hàm>(<các_đối_số>)`
  - Hàm một dòng trả về (gán được cho biến/thanh ghi):
    `func <tên_hàm>(<các_tham_số>) { return <biểu_thức> }`

```
func greet(person) {
  "Hello,~{person}!"
}
greet("Alice")

func add(x, y) { return x + y }
r1 = add(5, 10)
```

## 10. Chỉ thị vị trí nạp (`org` & `backup`)
* **Cú pháp:**
  - `org <addr_org>` (địa chỉ gốc nạp chương trình; bỏ qua nếu dùng `@set` inline `at`)
  - `backup <addr_backup>` (địa chỉ sao lưu vùng nhớ)

```
org 0xe9e0
backup 0xd000
```

## 11. Phân vùng bộ nhớ (Sections)
* **Cú pháp:**
  - `@section.<tên> [at <địa_chỉ_gốc> backup <địa_chỉ_sao_lưu>]`
  - `@set.<tên> [at <địa_chỉ_gốc> backup <địa_chỉ_sao_lưu>]`

```
@set.main at 0xe9e0 backup 0xf000
0x1234

@section.launcher at 0xd180
r1 = 0x5
```

## 12. Cấu hình Build (`@build`)
* **Cú pháp:**
  - Khối nhiều dòng:
    ```
    @build {
        emu.inj = <true|false>
        emu.inj_file = "<file_name>"
        emu.inj_var = "<name_var>"
        emu.inj_adr[<phân_vùng>] = <địa_chỉ>
        line.bytes = <count>
        line.gadgets = <base_offset>
        output.file = <true|false>
        output.file_name = "<tên_file>"
    }
    ```
  - Dòng đơn inline: `@build <key> = <value>; ...;`

```
@build {
    emu.inj = true
    emu.inj_file = "payload.txt"
    emu.inj_var = "payload"
    line.gadgets = 0x30300000
    line.bytes = 16
    output.file = true
    output.file_name = "build_output.txt"
}
```

## 13. Phép toán thời gian biên dịch (Evaluation)
* **Cú pháp (biểu thức trực tiếp — không cần `eval()` hay `calc()`):**
  - `<biểu_thức>` (ví dụ: `a = 1 + 2`, `er14 = adr(ac) + 0x0e`, `$target + dist.main`)
  - `eval(<biểu_thức>)` (alias cũ, tương đương viết trực tiếp `<biểu_thức>`)
  - `calc(<biểu_thức>)` (alias cũ, tương đương viết trực tiếp `<biểu_thức>`)
  - `adr_arith <nhãn_1> <+/-> adr_arith <nhãn_2> ...`
  - `adr_arith [<offset_1>] <nhãn_1> <+/-> adr_arith [<offset_2>] <nhãn_2> ...`
  - **Quy tắc số byte cho `+` và `-`** (khi không gán vào thanh ghi):
    - Phép `+`: số byte tối thiểu = `max(bytes(a), bytes(b))` (vd: `0x01 + 0x0002` → `03 00`, `0x01 + 0x00000002` → `03 00 00 00`).
    - Phép `-`: số byte tối thiểu = `min(bytes(a), bytes(b))` (vd: `0x0005 - 0x01` → `04`, `0x00000005 - 0x01` → `04`).
    - Nếu giá trị kết quả thực tế không vừa mức tối thiểu, compiler tự mở rộng vừa đủ để không mất dữ liệu (vd: `0x0200 - 0x01` → `ff 01`, `adr(target) - 0x02` → `2e d7`).
  - **Chỉ mục & cắt lát (Indexing & Slicing):**
    - Hỗ trợ `[index]` và `[start:end]` / `[start:end:step]` (kể cả `[:end]`, `[start:]`, `[:]`, index âm, step âm).
    - Áp dụng cho: `adr(...)[...]`, `eval(...)[...]` / `calc(...)[...]`, `(...)[...]`, biến (`int`, `adr`, chuỗi `"..."`, list `[1; 2; 3]`), hàm có `return`, và hàm không có `return` (lấy/cắt trực tiếp trên các byte hàm đó phát ra, kể cả byte deferred).

```
var x = 0x1 + 0x2 * 0x3                   # Kết quả: 0x7
er14 = $target + dist.main
eval(0x1 + 0x2 * 0x3)                     # Alias cũ -> 0x7
eval(a) + (b)                             # Ghép biểu thức bình thường
calc(adr(label1) - adr(label2))
adr_arith start - adr_arith end
adr_arith [+4] start - adr_arith [-2] end

0x01 + 0x0002                             # -> 03 00 (2 byte)
0x0005 - 0x01                             # -> 04 (1 byte)
(0x123456)[0:2]                           # -> 56 34
eval(adr(zero, 0x1234))[0]                # -> 34
var s = "hello" ; s[0:3]                  # -> "hel"
var arr = [1; 2; 3] ; arr[1]              # -> 02
```

## 14. Vòng lặp & Đệm dữ liệu (Loops & Padding)
* **Vòng lặp:**
  - `loop <range> { <code> }`
  - `repeat <range> { <code> }`
* **Đệm dữ liệu (Padding):**
  - `fill(<count>, [<value>])`: Điền `<count>` byte với giá trị `<value>` (mặc định 0).
  - `align(<size>, [<value>])`: Điền byte đến khi địa chỉ chia hết cho `<size>`.
  - `pad(<offset>, [<value>])`: Điền byte đến khi kích thước phân vùng đạt `<offset>`.
  - `pad_abs(<address>, [<value>])`: Điền byte đến khi địa chỉ tuyệt đối đạt `<address>`.

```
loop 4 {
  0x67
}

fill(16, 0xFF)
align(4)
pad(0x100, 0x00)
```

## 15. Khối lệnh Python nhúng (Embedded Python)
* **Cú pháp:** `@python { <mã_python> }`
* Chạy mã Python trực tiếp khi biên dịch. Có thể cấu hình biến thông qua `loader.vars_dict`.

```
@python {
    # Tính toán phức tạp trong python
    loader.vars_dict["my_val"] = 0x1234 * 2
}
r1 = my_val
```

## 16. Ghép nối & Xuống dòng (Line Continuation)
* **Cú pháp:**
  - Dùng `\` ở cuối dòng để nối tiếp câu lệnh thô.
  - Các khối biểu thức `(...)`, `[...]` hoặc `{...}` tự động hỗ trợ viết trên nhiều dòng.

```
hex 30 \
31

eval(
    0x01 + 0x02
)
```

## 17. Plugin cú pháp tùy chỉnh & Giới hạn an toàn
* **API Plugin cú pháp tùy chỉnh:**
  - **Python** (`libcompiler/extensions.py`): `@syntax_rule("pattern {arg}")` hoặc `register_syntax(keyword, parser_fn, mode="parser")`
  - **JavaScript** (`libcompiler_js/main.js`): `registerSyntax("pattern {arg}", handler)` hoặc `mode: "parser"`
* **Giới hạn an toàn của trình thông dịch (Python & JS):**
  - `MAX_EXPAND_BYTES = 1000` cho `fill()`, `align()`, `pad()`, `pad_abs()`, và `repeat` / `loop`
  - `MAX_OUTPUT_BYTES = 65536` mỗi section
  - `MAX_STEPS = 50000` câu lệnh/vòng lặp mỗi section
  - `MAX_CALL_DEPTH = 64` cho hàm, macro, alias và đánh giá biến
  - `MAX_SHIFT = 64` (`<<`) và `MAX_EXPONENT = 64` (`**`)

---

**Tác giả tài liệu:** `luongvantam`