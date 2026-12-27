@section.main at 0xd730 backup 0xe9e0

toilet = 0xedc6 - adr(text, 0, 0xe9e0)

lbl get_key
    getkeycode
    setlr_pc
    er8 = er0
    r0 >> 4,rt
    ea = adr(table_key)
    ea_switchcase
    er0 = er8
    er6 = [ea+]
    sp = er6, pop er8

lbl key_dpad
    er8 = er0
    [er8]+=er2,pop xr8
    adr(jump_to_render)
    lbl jump_to_render
        adr(render, -2)
    sp = [er8], pop er8

    adr(pointer) + dist.main - 5
lbl process_type_key
    pop er2
    lbl pointer
        0xd090
    [er2]=r0,r2=0
    [er8+5]+=1,pop er8
    adr(pointer)
    r0 = [er8],r1 = 0,er2 = er0,er0 = er2,pop er8,rt
    hex 00 00

lbl get_key_v2
    ea = adr(table_key_v2)
    ea_switchcase
    qr0 = [ea]
    sp = er4,sp += 32H,pop xr4,pop qr8

lbl save_clear
    BL memcpy, pop er0
    toilet
    setlr_pc
    xr0 = adr(cursor, 0, 0xe9e0), 0xe3d4
    [er0] = er2,rt
    er8 = adr(scroll, 0, 0xe9e0)
    [er8] = er2,pop xr8
    adr(j_reset_pointer)
    lbl j_reset_pointer
        adr(reset_pointer, -2)
    hex 72 1f 02 00

lbl write_del
    ea = adr(gadget)
    [ea+]=er2, [ea+]=er0,rt
    call 130A2
    0xd090 - 3870
    lbl cursor
        0xe3d4
    adr(cursor, 0, 0xe9e0)
    0x0000
    er0 = [er0 + 3870]
    call 20840
    r0 = r1,rt
    lbl gadget
        nop
    [er2] = r0,r2 = 0

lbl reset_pointer
    xr0 = hex 90 d0, adr(pointer, 0, 0xe9e0)
    [er2] = r0,r2 = 0
    er2 = 0,er4 = 0,er6 = 0,er8 = 1,rt
    [er0] = er2,rt

lbl render
    buffer_clear
    setlr_pc
    pop er0, pop er4
    adr(cursor) + dist.main - 3870
    adr(saved_ch)
    er0 = [er0 + 3870]
    er8 = er0
    r0 = [er0]
    [er4] = er0, pop er0,rt
    hex 7c 00
    [er8] = r0
    pop xr0
    hex 08 01
    lbl scroll
        0xe3d4
    smallprint
    er0 = hex 08 09
    smallprint
    er0 = hex 08 11
    smallprint
    er0 = hex 08 19
    smallprint
    er0 = hex 08 21
    smallprint
    er0 = hex 08 29
    smallprint
    er0 = hex 08 31
    smallprint
    er0 = hex 08 39
    smallprint
    pop er0
    lbl saved_ch
        hex 00 00
    [er8] = r0

lbl restore
    render.ddd4
    er14 = adr(launcher)
    call 27738

lbl table_key_v2
    cvt_left
    adr(cursor, 0, 0xe9e0); hex ff ff; adr(key_dpad, -62)
    cvt_right
    adr(cursor, 0, 0xe9e0); hex 01 00; adr(key_dpad, -62)
    cvt_up
    adr(scroll, 0, 0xe9e0); hex e0 ff; adr(key_dpad, -62)
    cvt_down
    adr(scroll, 0, 0xe9e0); hex 20 00; adr(key_dpad, -62)
    cvt_ac
    0xe3d4; 0xe3d4 + toilet + 2; adr(save_clear, -62)
    cvt_optn
    adr(text, 0, 0xe9e0); 0xe3d4; adr(save_clear, -62)
    cvt_menu
    0xe3d4; adr(text, 0, 0xe9e0); adr(save_clear, -62)
    hex 91 00
    0x0001; 0x332a; adr(write_del, -62)
    cvt_del
    0x0001; 0x3336; adr(write_del, -62)
lbl table_key
    hex 03 00
    adr(process_type_key, -2)
    hex 00 00
    adr(get_key_v2, -2); 00 00; adr(render, -62)

lbl text
    hex 00 00

@section.launcher at 0xd180
hex fd 20
lbl launcher
0xd730
sizeof(main)
hex 30 30 30 30
0xe9e0
adr(get_key) - 0xc
setlr_pc
setsfr
di,rt
hex 34 7b 31 fe 02 30 11 d1
[er2] = r0,r2 = 0
hex 34 7b 31 fe 01 30 f5 d0
[er2] = r0,r2 = 0
memcpy_auto_jump