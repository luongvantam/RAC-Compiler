@section.main at 0xd730 backup 0xe9e0

cat_w = 34
cat_h = 21
frame_end = adr(end) - 0x69

lbl main
    pop xr0
    (192 - cat_w)//2
    (63 - cat_h)//2
    cat_w; cat_h
    render_bitmap
    pop xr0
    lbl frame_ptr
        adr(frame1, 0, 0xe9e0)
    frame_end + dist.main - 2
    setlr_pc

    er0-er2_gt,r0=0|r0=1,rt
    r1 = 0, rt
    er2 = adr(tbl_bl)
    load_table
    er2 = er0, er0 = er2, pop er8, rt
    adr(frame_ptr, 0, 0xe9e0)
    [er8]+=er2,pop xr8
    lbl tbl_bl
        adr(frame1) - frame_end
        adr(frame2) - adr(frame1)

    er0 = hex 01 05
    delay

lbl restore
    render.ddd4
    er14 = adr(loopp) - 12
    call 27738

lbl frame1
    hex 00 7F FF C0 00 00 80 00 20 00 01 00 00 10 00 01 00 90
    hex 10 00 01 10 00 10 00 01 00 19 16 00 01 00 24 19 00 79
    hex 01 22 11 00 4D 00 21 E1 00 67 08 20 01 00 33 00 C0 00
    hex 80 19 20 42 04 80 0F 00 46 2C 80 03 02 40 00 80 01 10
    hex 42 48 80 01 00 23 F9 00 03 80 10 02 00 04 7F FF FC 00
    hex 04 D2 09 48 00 07 9C 07 30 00 00 00 00 00 00

lbl frame2
    hex 00 00 00 00 00 00 7F FF C0 00 00 80 00 20 00 01 00 00
    hex 10 00 01 00 90 10 00 01 10 00 10 00 01 00 0D 13 00 01
    hex 00 12 14 80 01 01 11 18 80 01 00 10 F0 80 01 08 10 00
    hex 80 03 00 A0 00 40 1F 20 21 02 40 61 00 23 16 40 47 02
    hex 20 00 40 3D 10 21 24 40 01 00 11 FC 80 01 80 08 01 00
    hex 01 7F FF FE 00 01 29 02 52 00 01 C7 01 CE 00

lbl frame3
    hex 00 00 00 00 00 00 7F FF C0 00 00 80 00 20 00 01 00 00
    hex 10 00 01 00 90 10 00 01 10 00 10 00 01 00 19 16 00 01
    hex 00 24 19 00 01 01 22 11 00 79 00 21 E1 00 8F 08 20 01
    hex 00 C3 00 C0 00 80 3D 20 42 04 80 07 00 46 2C 80 01 02
    hex 40 00 80 01 10 42 48 80 03 00 23 F9 00 07 80 10 02 00
    hex 08 FF FF FC 00 09 48 12 90 00 0E 38 0E 70 00

lbl frame4
    hex 00 7F FF C0 00 00 80 00 20 00 01 00 00 10 00 01 00 90
    hex 10 00 01 10 00 10 00 01 00 0D 13 00 01 00 12 14 80 01
    hex 01 11 18 80 31 00 10 F0 80 49 08 10 00 80 4F 00 A0 00
    hex 40 21 20 21 02 40 19 00 23 16 40 07 02 20 00 40 01 10
    hex 21 24 40 01 00 11 FC 80 01 80 08 01 00 02 7F FF FE 00
    hex 02 52 04 A4 00 03 8E 03 9C 00 00 00 00 00 00

lbl frame5
    hex 00 00 00 00 00 00 7F FF C0 00 00 80 00 20 00 01 00 00
    hex 10 00 01 00 90 10 00 01 10 00 10 00 01 00 0D 13 00 01
    hex 00 12 14 80 01 01 11 18 80 01 00 10 F0 80 01 08 10 00
    hex 80 07 00 A0 00 40 19 20 21 02 40 21 00 23 16 40 4F 02
    hex 20 00 40 49 10 21 24 40 31 00 11 FC 80 01 80 08 01 00
    hex 02 7F FF FE 00 02 52 04 A4 00 03 8E 03 9C 00

lbl frame6
    hex 00 00 00 00 00 00 7F FF C0 00 00 80 00 20 00 01 00 00
    hex 10 00 01 00 90 10 00 01 10 18 16 00 01 00 25 19 00 01
    hex 00 22 11 00 31 01 21 E1 00 49 00 20 01 00 4F 08 40 00
    hex 80 21 00 C2 04 80 19 20 46 2C 80 07 00 40 00 80 01 02
    hex 42 48 80 01 10 23 F9 00 03 00 10 02 00 05 80 0F FC 00
    hex 08 FF FF D0 00 09 48 12 90 00 0E 70 1C 70 00

lbl end


@section.launcher at 0xd180
hex fd 24 30 30
setlr_pc
setsfr
buffer_clear
lbl loopp
qr0 = sizeof(main), 0xe9e0, 0xd730, 0xd72e
memcpy_indr
0x3030
sp = er6, pop er8