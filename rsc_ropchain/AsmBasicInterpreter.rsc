/*
# Thông tin
- Chương trình này chỉ mang tính thử nghiệm sẽ không có hướng dẫn chính thức nào chương trình này...
- Đây là bản đóng gói cơ bản của asm vì vậy có thể viết lại cú pháp đơn giản, dễ hiểu để hỗ trợ cho newbie nếu muốn tìm hiểu cơ bản.
- Chương trình này được tạo ra bởi luongvantam.

# Thanh ghi:
- Có tất cả 16 thanh ghi khác nhau được đánh số từ 00 đến 0F tương đương A đến P
- Các thanh ghi đều bị giới hạn bằng 16 bit (tương đương 2 bytes)

# Lưu ý:
- `_` là 0x00 và bắt buộc phải có vì cần đảm bảo 1 lệnh chiếm 4 bytes

# Syntax:

## MO - MOV
```
MO A B
```
- A = B

## AD, SU, MU, DI - ADD, SUB, MUL, DIV
```
<AD/SU/MU/DI> A B
```
- A <+=|-=|*=|/=> B

## ST, LD - ST, L
```
<ST/L> A B
```
- [A] = B hoặc A = [B]

## JP - Jump
```
JP <addr>
```
- nhảy đến label khác (không nhảy SP)

## SP - Jump SP
```
SP <addr>
```
- nhảy SP

## BK - BRK
```
BK _ _
```
- dừng code (`BK` có thể không cần thêm `_ _`)

## CL - buffer_clear
```
CL _ _
```
- Clear màn hình (Bắt buộc phải thêm `_ _`)

## PR - print
```
PR A _
```
- Print string tại địa chỉ trong thanh ghi được chỉ định. hiểu cơ bản là:
```
xr0 = hex 01 01, adr(text)
line_print
render
```
Nhưng chỉ có 1 tham số thanh ghi tương đương er2

## VA - Variable define
```
VA A _ <value>
```
- Cho thanh ghi A = <value>

## EQ, NE, LT, LE, GT, GE - cmp_<eq/ne/lt/le/gt/ge>
```
<EQ/NE/LT/LE/GT/GE> A B
```
- So sánh A và B sau đó sẽ jump hoặc không jump. Ví dụ:
```
EQ A B
JP adr(false)
JP adr(true)
```
So sánh A và B nếu A == B thì jump đến true ngược lại là false

## Cơ chế đặc biệt
- Khi đọc lệnh không tồn tại interperter sẽ tự skip lệnh đó

# Chương trình ví dụ
```
VA B 0200
VA C 0300
NE B C
JP lbl1
JP lbl2
BK

lbl lbl1
    VA A 0000
    BK

lbl lbl2
    VA A 0100
    BK
```
Nó dịch ra là
```
"VA"
hex 01 00      # thanh ghi B
hex 02 00      # B = 2
"VA"
hex 02 00      # thanh ghi C
hex 03 00      # C = 3
"NE"
hex 01 02      # so sánh B với C
"JP"
adr(lbl1)      # nếu B != C là sai
"JP"
adr(lbl2)      # nếu B != C là đúng
"BK"
hex 00 00

lbl lbl1
"VA"
hex 00 00      # thanh ghi A
hex 00 00      # A = 0
"BK"

lbl lbl2
"VA"
hex 00 00      # thanh ghi A
hex 01 00      # A = 1
"BK"
```
*/

@section.code at 0xd400

"VA"; hex 01 00; hex 02 00      # B = 2
"VA"; hex 02 00; hex 03 00      # C = 3
"NE"; hex 01 02      # so sánh B với C
"JP"; adr(lbl1)      # nếu B != C là sai
"JP"; adr(lbl2)      # nếu B != C là đúng
"BK"

lbl lbl1
"VA"; hex 00 00; hex 00 00      # A = 0
"BK"

lbl lbl2
"VA"; hex 00 00; hex 01 00      # A = 1
"BK"

@section.main at 0xd730 backup 0xe9d4

lbl main
    pop ea
    lbl pointer
        0xd400
    qr0 = [ea]
    er10 = er2,rt
    ea = adr(table_syntax)
    ea_switchcase
    qr0 = [ea]
    sp = er6, pop er8

lbl process_assgin_var
    er0 = er10,pop xr8
    0x0000; eval(adr(pointer) + dist.main)
    er0 *= r2,er2 = er0,er0 += er4,rt
    er2 = er0,er0 += er4,rt
    pop er0, pop er4
    eval(adr(pointer) + dist.main - 3870)
    hex 04 00
    er0 = [er0 + 3870]
    er0+=er4,rt
    er0 = [er0],pop xr8,rt
    eval(adr(pointer) + dist.main); hex 00 00
    [er2] = er0,r2 = 0,pop er4,rt
    hex 00 00
    er2 = hex 06 00
    [er8] += er2,pop xr8
    adr(jump_to_restore); hex 00 00
    sp = [er8], pop er8

lbl process_compare
    ea = adr(gadget_compare)
    [ea+]=er2, [ea+]=er0,rt
    er0 = er10,pop xr8
    hex 00 00 00 00
    r2 = 2
    er10 = er0,rt
    r0 = r1,rt
    r1 = 0,rt
    er0 *= r2,er2 = er0,er0 += er4,rt
    er2 = er0,er0 += er4,rt
    er0 = adr(param1)
    BL memcpy, pop er0
    hex 02 00
    pop lr
    xr0 = 0xd3c0, 0x0000
    call 24672
    lbl param1
        hex 00 00
    hex 00 00
    r2 = 2
    er0 = er10,pop xr8
    hex 00 00 00 00
    setlr_pc
    r1 = 0,rt
    er0 *= r2,er2 = er0,er0 += er4,rt
    er2 = er0,er0 += er4,rt
    er0 = adr(param2)
    BL memcpy, pop er0
    hex 02 00
    pop lr
    xr0 = 0xd3d0, 0x0000
    call 24672
    lbl param2
        hex 00 00
    hex 00 00
    qr0 = 0xd3d0, 0xd3c0, 0x0004, adr(counter, -2)
    lbl gadget_compare
        nop
    setlr_pc
    call 0D6F2          # r0 = 4
    er0 *= r2,er2 = er0,er0 += er4,rt
    er2 = adr(update_counter)
    [er2] = r0,r2 = 0
    sp = er6, pop er8

lbl process_jump
    er0 = er10,pop xr8
    0x0000; eval(adr(pointer) + dist.main)
    [er10] = er0,er0 = 0,pop er10
    lbl jump_to_restore
        adr(restore, -2)

lbl process_jump_sp
    call 2123A              # er14 = er10,r2 = r0,pop xr8
    hex 00 00 00 00
    sp = er14, pop er14

lbl process_print
    er0 = er10,pop xr8
    lbl jump_to_counter
        adr(counter, -2)
    hex 00 00
    er0+=er0,er2+=er0,er0=[er2]
    er2 = er0,er0 = er2,pop er8,rt
    adr(jump_to_counter)
    er0 = hex 01 01
    line_print
    sp = er6, pop er8

lbl process_syntax_2_param
    ea = adr(gadget_command)
    [ea+]=er2, [ea+]=er0,rt
    er0 = er10,pop xr8
    hex 00 00 00 00
    er2 = 0xd090
    er10 = er0,rt
    r0 = r1,rt
    r1 = 0,rt
    er0+=er0,er2+=er0,er0=[er2]
    er14 = er0,pop xr0
    hex 00 00 90 d0
    er0 = er10,pop xr8
    hex 00 00 00 00
    r1 = 0,rt
    er0+=er0,er2+=er0,er0=[er2]
    er10 = er2,rt
    er12 = er14
    call 140e6          # er2 = er12
    lbl gadget_command
        nop
    hex a6 50 32 97 30 30
    [er10] = er0,er0 = 0,pop er10
    hex 00 00

lbl counter
    pop er2
    lbl update_counter
        hex 04 00
    er8 = eval(adr(pointer) + dist.main)
    [er8] += er2,pop xr8
    lbl clear
        buffer_clear

lbl restore
    render.ddd4
    er14 = 0xd182
    call 27738

lbl table_syntax
    "MO"
    hex 30 30 30 bf; 0xd090; adr(process_syntax_2_param, -2)
    "AD"
    hex 32 30 0c fa; 0xd090; adr(process_syntax_2_param, -2)
    "SU"
    hex 30 30 8a 9e; 0xd090; adr(process_syntax_2_param, -2)
    "MU"
    hex 31 30 d4 4b; 0xd090; adr(process_syntax_2_param, -2)
    "DI"
    hex 32 30 54 8c; 0xd090; adr(process_syntax_2_param, -2)
    "ST"
    hex 31 30 9a 6b; 0xd090; adr(process_syntax_2_param, -2)
    "LD"
    hex 31 30 9e 3b; 0xd090; adr(process_syntax_2_param, -2)

    "JP"
    hex 30 30 30 30 30 30; adr(process_jump, -2)
    "SP"
    hex 30 30 30 30 30 30; adr(process_jump_sp, -2)

    "BK"
    hex 30 30 30 30 30 30; adr(restore, -2)

    "CL"
    hex 30 30 30 30 30 30; adr(clear, -2)

    "PR"
    hex 30 30; 0xd090; 0xd090; adr(process_print, -2)

    "VA"
    hex 30 30 02 30; 0xd090; adr(process_assgin_var, -2)

    "EQ"
    hex 31 30 38 95; 0xd090; adr(process_compare, -2)
    "NE"
    hex 31 30 C2 95; 0xd090; adr(process_compare, -2)
    "LT"
    hex 31 30 28 95; 0xd090; adr(process_compare, -2)
    "GT"
    hex 31 30 18 95; 0xd090; adr(process_compare, -2)
    "LE"
    hex 31 30 08 94; 0xd090; adr(process_compare, -2)
    "GE"
    hex 31 30 F8 95; 0xd090; adr(process_compare, -2)

    hex 00 00
    hex 30 30 30 30 30 30; adr(counter, -2)     # skip

@section.launcher at 0xd180
lbl launcher
hex fd 20
0xd730
hex fe 03
hex 30 30 30 30
0xe9d4
0xd724
setlr_pc
setsfr
memcpy_auto_jump

@section.reg at 0xd090
# Ghi ở đây để biết thôi
hex 00 00           # Thanh ghi A (00)
hex 00 00           # Thanh ghi B (01)
hex 00 00           # Thanh ghi C (02)
hex 00 00           # Thanh ghi D (03)
hex 00 00           # Thanh ghi E (04)
hex 00 00           # Thanh ghi F (05)
hex 00 00           # Thanh ghi G (06)
hex 00 00           # Thanh ghi H (07)
hex 00 00           # Thanh ghi I (08)
hex 00 00           # Thanh ghi J (09)
hex 00 00           # Thanh ghi K (0A)
hex 00 00           # Thanh ghi L (0B)
hex 00 00           # Thanh ghi N (0C)
hex 00 00           # Thanh ghi M (0D)
hex 00 00           # Thanh ghi O (0E)
hex 00 00           # Thanh ghi P (0F)