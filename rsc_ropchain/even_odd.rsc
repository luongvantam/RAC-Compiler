@section.main at 0xe9e0

lbl init
    setlr_pc
    setsfr
    di,rt
    buffer_clear

lbl get_input
    xr0 = adr(lay_du), var_b        # tạm thời cho biến B lưu output
    calc_func

lbl check_num
    xr0 = var_b, var_c      # lưu ý cần đảm bảo biến C = 0
    verify_eq
    /*
        Sau dòng này ta sẽ có output là:
        - Nếu đúng thì:
            er0 = hex 00 01
            er2 = hex 01 00
        - Ngược lại
            er0 = er2 = hex 00 00
    */
    er0 = er2,rt
    er2 = adr(table_check)
    er0+=er0,er2+=er0,er0=[er2]
    er14 = er0, pop xr0
    hex 00 00 00 00
    sp = er14, pop er14

lbl is_odd
    xr0 = hex 01 01, adr(text_odd)
    line_print
    render.ddd4
    brk

lbl is_even
    xr0 = hex 01 01, adr(text_even)
    line_print
    render.ddd4
    brk

lbl table_check
    adr(is_odd, -2)
    adr(is_even, -2)

lbl text_even
    "Even"
    hex 00 00

lbl text_odd
    "Odd"
    hex 00

lbl lay_du
    'A mod 2 _'

@section.launcher at 0xd180

hex fd 24 30 30
er14 = adr(init, -2)
sp = er14, pop er14
