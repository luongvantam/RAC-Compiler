@section.main at 0xd730 backup 0xe9e0

lbl get_key
    er0 = adr(key)
    getkey
    pop xr0
    adr(key)
    lbl table_keycode
        eval(adr(cvt_key_upper) + dist.main)
    setlr_pc
    cvt_keycode
    er8 = er0
    er2 = eval(adr(table_key) + dist.main)
    [er2] = er0,r2=0,pop er4,rt
    hex 00 00
    ea = adr(table_key)
    ea_switchcase
    qr0 = [ea]
    [er0] = er2, rt
    er0 = er8
    sp = er6, pop er8

lbl table_key
    hex 30 30
    hex 30 30 30 30 30 30; adr(restore, -2)
    hex ed fc
    eval(adr(table_keycode) + dist.main); eval(adr(cvt_key_upper) + dist.main); hex 30 30; adr(restore, -2)
    hex 01 fc
    eval(adr(table_keycode) + dist.main); eval(adr(cvt_key_lower) + dist.main); hex 30 30; adr(restore, -2)
    hex 00 fc
    eval(adr(table_keycode) + dist.main); eval(adr(cvt_key_int) + dist.main); hex 30 30; adr(restore, -2)
    hex 00 00
    hex 00 00 00 00 00 00; adr(render, -2)

lbl render
    pop er2
    lbl cursor
        0xd400
    [er2] = r0, r2 = 0
    xr0 = hex 01 01 00 d4
    line_print
    render.ddd4

lbl update_cursor
    er4 = eval(adr(cursor) + dist.main)
    [er4] += 1,rt

lbl restore
    er14 = adr(launcher, +2)
    call 27738

lbl key
    hex 00 00

lbl cvt_key_upper
    hex 55 00           # key_1
    hex 56 00           # key_2
    hex 57 00           # key_3
    hex 58 00           # key_add
    hex 59 00           # key_sub
    hex 00 00
    hex 00 00           # key_exe
    hex 00 00
    hex 50 00           # key_4
    hex 51 00           # key_5
    hex 52 00           # key_6
    hex 53 00           # key_mul
    hex 54 00           # key_div
    hex 00 00
    hex 00 00           # key_ans
    hex 00 00
    hex 4D 00           # key_7
    hex 4E 00           # key_8
    hex 4F 00           # key_9
    hex 00 00           # key_del
    hex 00 00           # key_ac
    hex 00 00
    hex 22 00           # key_exp
    hex 00 00
    hex 47 00           # key_sto
    hex 48 00           # key_eng
    hex 49 00           # key_lpar
    hex 4A 00           # key_rpar
    hex 4B 00           # key_std
    hex 4C 00           # key_addm
    hex 20 00           # key_dot
    hex 00 00
    hex 41 00           # key_neg
    hex 42 00           # key_deg
    hex 43 00           # key_inv
    hex 44 00           # key_sin
    hex 45 00           # key_cos
    hex 46 00           # key_tan
    hex 5A 00           # key_0
    hex 00 00
    hex 00 00           # key_frac
    hex 00 00           # key_sqrt
    hex 00 00           # key_sqr
    hex 00 00           # key_power
    hex 00 00           # key_logb
    hex 00 00           # key_inx
    hex 00 00
    hex 00 00
    hex 00 00           # key_optn
    hex 00 fc           # key_calc
    hex 00 00           # key_left
    hex 00 00           # key_down
    hex 00 00           # key_intg
    hex 40 00           # key_x
    hex 00 00
    hex 00 00
    hex ed fc           # key_shift
    hex 01 fc           # key_alpha
    hex 00 00           # key_up
    hex 00 00           # key_right
    hex 00 00           # key_menu
    hex 00 00
    hex 00 00
    hex 00 00

lbl cvt_key_lower
    hex 75 00           # key_1
    hex 76 00           # key_2
    hex 77 00           # key_3
    hex 78 00           # key_add
    hex 79 00           # key_sub
    hex 00 00
    hex 00 00           # key_exe
    hex 00 00
    hex 70 00           # key_4
    hex 71 00           # key_5
    hex 72 00           # key_6
    hex 73 00           # key_mul
    hex 74 00           # key_div
    hex 00 00
    hex 00 00           # key_ans
    hex 00 00
    hex 6D 00           # key_7
    hex 6E 00           # key_8
    hex 6F 00           # key_9
    hex 00 00           # key_del
    hex 00 00           # key_ac
    hex 00 00
    hex 22 00           # key_exp
    hex 00 00
    hex 67 00           # key_sto
    hex 68 00           # key_eng
    hex 69 00           # key_lpar
    hex 6A 00           # key_rpar
    hex 6B 00           # key_std
    hex 6C 00           # key_addm
    hex 20 00           # key_dot
    hex 00 00
    hex 61 00           # key_neg
    hex 62 00           # key_deg
    hex 63 00           # key_inv
    hex 64 00           # key_sin
    hex 65 00           # key_cos
    hex 66 00           # key_tan
    hex 7A 00           # key_0
    hex 00 00
    hex 00 00           # key_frac
    hex 00 00           # key_sqrt
    hex 00 00           # key_sqr
    hex 00 00           # key_power
    hex 00 00           # key_logb
    hex 00 00           # key_inx
    hex 00 00
    hex 00 00
    hex 00 00           # key_optn
    hex 00 fc           # key_calc
    hex 00 00           # key_left
    hex 00 00           # key_down
    hex 00 00           # key_intg
    hex 40 00           # key_x
    hex 00 00
    hex 00 00
    hex ed fc           # key_shift
    hex 01 fc           # key_alpha
    hex 00 00           # key_up
    hex 00 00           # key_right
    hex 00 00           # key_menu
    hex 00 00
    hex 00 00
    hex 00 00

lbl cvt_key_int
    hex 31 00           # key_1
    hex 32 00           # key_2
    hex 33 00           # key_3
    hex 2B 00           # key_add
    hex 2D 00           # key_sub
    hex 00 00
    hex 00 00           # key_exe
    hex 00 00
    hex 34 00           # key_4
    hex 35 00           # key_5
    hex 36 00           # key_6
    hex 24 00           # key_mul
    hex 26 00           # key_div
    hex 00 00
    hex 00 00           # key_ans
    hex 00 00
    hex 37 00           # key_7
    hex 38 00           # key_8
    hex 39 00           # key_9
    hex 00 00           # key_del
    hex 00 00           # key_ac
    hex 00 00
    hex 27 00           # key_exp
    hex 00 00
    hex 5b 00           # key_sto
    hex 5d 00           # key_eng
    hex 28 00           # key_lpar
    hex 29 00           # key_rpar
    hex 7b 00           # key_std
    hex 7d 00           # key_addm
    hex 2E 00           # key_dot
    hex 00 00
    hex 3a 00           # key_neg
    hex 3b 00           # key_deg
    hex 3c 00           # key_inv
    hex 3d 00           # key_sin
    hex 3e 00           # key_cos
    hex 3f 00           # key_tan
    hex 30 00           # key_0
    hex 00 00
    hex 7e 00           # key_frac
    hex 5e 00           # key_sqrt
    hex 5f 00           # key_sqr
    hex 2f 00           # key_power
    hex 25 00           # key_logb
    hex 23 00           # key_inx
    hex 00 00
    hex 00 00
    hex 00 00           # key_optn
    hex 00 fc           # key_calc
    hex 00 00           # key_left
    hex 00 00           # key_down
    hex 21 00           # key_intg
    hex 10 00           # key_x
    hex 00 00
    hex 00 00
    hex ed fc           # key_shift
    hex 01 fc           # key_alpha
    hex 00 00           # key_up
    hex 00 00           # key_right
    hex 00 00           # key_menu
    hex 00 00
    hex 00 00
    hex 00 00

@section.launcher at 0xd180
lbl launcher
hex fd 20
0xd730
hex fe 02
hex 30 30 30 30
0xe9e0
0xd724
setlr_pc
setsfr
xr0 = 0xd0f5, hex 30 30
[er0]=r2
memcpy_auto_jump