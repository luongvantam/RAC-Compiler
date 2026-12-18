@build {
    emu.inj = true
    emu.inj_file = "/Users/luongtoi/Documents/CasioEmuMsvc.app/Contents/MacOS/hc-inj.txt"
}

@section.main at 0xd630

# Casio fx-580VN X — Block Blast (Centered Spaced ASCII 0xCC / 0x20 Edition)
# Controls: 1/2/3 = select tray piece, UP/DOWN/LEFT/RIGHT = move, EXE = place, AC = new game
# Display (tiny font 0x08, y=1..57, 32 B/row in 0xD400..0xD4FF):
#   y=1:     "  S:XX             1-3 D:UN"
#   y=8..57: "  |X X X X X X X X| >N X X X\0"  (29 chars, 1 space between every block!)
#            row 0: >1 + tray[0] top | row 1: tray[0] bot
#            row 3: >2 + tray[1] top | row 4: tray[1] bot
#            row 6: >3 + tray[2] top | row 7: tray[2] bot
# State (0xD280..0xD2BF, 2B LE):
#   0xD280 = cx (0..7), 0xD282 = cy (0..7), 0xD284 = sel (0..2), 0xD286 = score
#   0xD288..0xD28D = tray[0..2] (1..12, 0=placed), 0xD28E = rng (0..15)
#   0xD290 = k/r, 0xD292 = c, 0xD294 = shape_ptr, 0xD296 = key_buf, 0xD298 = base_addr, 0xD29A = saved_cell
#   0xD2A0..0xD2AF = row_full[8], 0xD2B0..0xD2BF = col_full[8]
#   0xD4C0..0xD57F = ghost backup buffer (192B, only active during redraw)
#   0xD400..0xD4BF = 8 printable ASCII rows (24 B/row, stride 0x18)

def bl_br : 0x11974

# === Hot UI loop (0xD630..wait_key_end) backed up at 0xE9D4 ===
lbl redraw
    setlr_pc
    buffer_clear
    er14 = adr(ghost_draw) - 2
    sp = er14, pop er14
lbl redraw_print
    setlr_pc
    xr0 = hex 08 01, 0xD400
    smallprint
    xr0 = hex 08 09, 0xD418
    smallprint
    xr0 = hex 08 11, 0xD430
    smallprint
    xr0 = hex 08 19, 0xD448
    smallprint
    xr0 = hex 08 21, 0xD460
    smallprint
    xr0 = hex 08 29, 0xD478
    smallprint
    xr0 = hex 08 31, 0xD490
    smallprint
    xr0 = hex 08 39, 0xD4A8
    smallprint
    setlr_pc
    # Score "XX" (no prefix) centered vertically at y=0x19 in left margin
    er0 = 0xD286
    r0 = [er0]
    hex_byte
    er2 = adr(s_hud) + 2
    [er2]=er0,r2=0,pop er4,rt
    0x0000
    xr0 = hex 08 19, adr(s_hud)
    smallprint
    er14 = adr(ghost_restore) - 2
    sp = er14, pop er14
lbl redraw_render
    setlr_pc
    render.ddd4

lbl wait_key
    setlr_pc
    xr0 = 0xD150, 0x0000
    [er0] = er2,rt
    er0 = 0xD296
    getscancode
    setlr_pc
    # Advance RNG counter on every keypress
    er8 = 0xD28E
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD296
    er0 = [er2],r2=9,rt
    # hexd.rsc-style data-driven dispatch: qr0 = [ea] loads (er0, er2, er4, er6) in 1 gadget!
    ea = adr(sw_tbl)
    cmp_ea
    qr0 = [ea]
    sp = er6,pop er8
lbl wait_key_end

# === One-time init (runs once from launcher) ===
lbl start
    setlr_pc
    xr0 = 0xE9D4, 0xD630
    bl memcpy,pop er0
    adr(wait_key_end) - 0xD630
    setlr_pc
    xr0 = 0xD290, 0x0000
    [er0] = er2,rt
lbl init_fill
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er4 = 0xD400
    er0 += er4,rt
    er2 = 0x2020
    [er0] = er2,rt
    er8 = 0xD290
    er2 = 0x0002
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er2 = 0x00BE
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(init_fill) - 2
    bl_br
    adr(init_winit) - 2
lbl init_winit
    setlr_pc
    xr0 = 0xD290, 0x0000
    [er0] = er2,rt
lbl init_row
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er4 = 0xD406
    er2 = 0x0018
    er0*=r2,er2=er0,er0+=er4,rt
    er2 = 0x007C
    [er0] = r2,rt
    er8 = 0x0009
    er0+=er8,rt
    [er0] = r2,rt
    er8 = 0x0008
    er0+=er8,rt
    er2 = 0x0000
    [er0] = r2,rt
    er8 = 0xD290
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er2 = 0x0007
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(init_row) - 2
    bl_br
    adr(init_done) - 2

lbl init_done
    setlr_pc
    # Tray labels '1', '2', '3' at offset +21 of rows 0, 3, 6
    xr0 = 0xD412, 0x0031
    [er0] = r2,rt
    xr0 = 0xD45A, 0x0032
    [er0] = r2,rt
    xr0 = 0xD4A2, 0x0033
    [er0] = r2,rt
    pop xr4,pop xr12
    0xD280
    0x000E
    adr(init_vals)
    adr(clr_init) - 0xc
    memcpy_auto_jump

# === Data-driven handlers (er0/er2 loaded directly by qr0 = [ea] from sw_tbl!) ===
lbl dec_coord
    er8 = er0
    er2 = 0x0000
    er2 += er8, rt
    er0 = [er2],r2=9,rt
    er2 = 0x0001
    er2-er0_gt,r0=0|r0=1,rt
    er2 = 0xFFFF
    xr12 = adr(tbl_bl), adr(move_apply) - 2
    bl_br
    adr(restore_redraw) - 2
    sp = er14, pop er14

lbl inc_coord
    er8 = er0
    er2 = 0x0000
    er2 += er8, rt
    er0 = [er2],r2=9,rt
    er2 = 0x0006
    er0-er2_gt,r0=0|r0=1,rt
    er2 = 0x0001
    xr12 = adr(tbl_bl), adr(move_apply) - 2
    bl_br
    adr(restore_redraw) - 2
    sp = er14, pop er14

lbl move_apply
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er14 = adr(restore_redraw) - 2
    sp = er14, pop er14

lbl set_sel
    er2 = 0x0001
    er0 -= er2,rt
    er2 = er0,er0 = er2,pop er8,rt
    hex 00 00
    er0 = 0xD284
    [er0] = er2,rt
    er14 = adr(update_sel) - 2
    sp = er14, pop er14

lbl key_ac
    ea = 0xD2A0
    xr0 = 0x0001, 0x0001
    [ea+]=er2, [ea+]=er0,rt
    [ea+]=er2, [ea+]=er0,rt
    [ea+]=er2, [ea+]=er0,rt
    [ea+]=er2, [ea+]=er0,rt
    pop xr4,pop xr12
    0xD280
    0x000E
    adr(init_vals)
    adr(clr_init) - 0xc
    memcpy_auto_jump

lbl key_exe
    xr0 = 0xD29E, 0x00CC
    [er0] = er2,rt
lbl exe_go
    er2 = 0xD284
    er0 = [er2],r2=9,rt
    er4 = 0xD288
    er2 = 0x0002
    er0*=r2,er2=er0,er0+=er4,rt
    er0 = [er0],pop xr8,rt
    hex 00 00 00 00
    er8 = er0
    er2 = 0x0000
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(gd_fail) - 2
    bl_br
    adr(chk_bounds) - 2

lbl chk_bounds
    setlr_pc
    er0 = er8
    er2 = 0x0001
    er0 -= er2,rt
    er4 = adr(shapes)
    er2 = 0x000A
    er0*=r2,er2=er0,er0+=er4,rt
    er2 = er0,er0 = er2,pop er8,rt
    hex 00 00
    er0 = 0xD294
    [er0] = er2,rt
    er0 = er2,rt
    r0 = [er0]
    r1 = 0, rt
    er8 = er0
    er2 = 0xD280
    er0 = [er2],r2=9,rt
    er2 = 0x0000
    er2 += er8, rt
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(chk_bound_y) - 2
    bl_br
    adr(gd_fail) - 2
    sp = er14, pop er14

lbl chk_bound_y
    setlr_pc
    er2 = 0xD294
    er0 = [er2],r2=9,rt
    er0++,rt
    r0 = [er0]
    r1 = 0, rt
    er8 = er0
    er2 = 0xD282
    er0 = [er2],r2=9,rt
    er2 = 0x0000
    er2 += er8, rt
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(chk_cells_init) - 2
    bl_br
    adr(gd_fail) - 2
    sp = er14, pop er14

lbl chk_cells_init
    setlr_pc
    er2 = 0xD282
    er0 = [er2],r2=9,rt
    er4 = 0xD407
    er2 = 0x0018
    er0*=r2,er2=er0,er0+=er4,rt
    er8 = er0
    er2 = 0xD280
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    er2 = er0,er0 = er2,pop er8,rt
    hex 00 00
    er0 = 0xD298
    [er0] = er2,rt
    er2 = 0xD29E
    er0 = [er2],r2=9,rt
    er2 = 0x00CC
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(cci_real) - 2
    bl_br
    adr(place_start) - 2
    sp = er14, pop er14
lbl cci_real
    setlr_pc
    xr0 = 0xD290, 0x0000
    [er0] = er2,rt

lbl chk_cells_loop
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er4 = 0x0002
    er2 = 0x0002
    er0*=r2,er2=er0,er0+=er4,rt
    er8 = er0
    er2 = 0xD294
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    er0 = [er0],pop xr8,rt
    hex 00 00 00 00
    er8 = er0
    er2 = 0xD298
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    r0 = [er0]
    r1 = 0, rt
    er2 = 0x0020
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(chk_next) - 2
    bl_br
    adr(restore_redraw) - 2
    sp = er14, pop er14

lbl chk_next
    setlr_pc
    er8 = 0xD290
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er2 = 0x0003
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(chk_cells_loop) - 2
    bl_br
    adr(place_start) - 2
    sp = er14, pop er14

# === UNDO save: fast memcpy_auto_jump (16B state + 256B screen -> 0xD2C0..0xD3CF) ===
lbl restore_redraw
    pop xr4,pop xr12
    0xd630
    adr(wait_key_end) - 0xd630
    0xe9d4
    adr(redraw) - 0xc
    memcpy_auto_jump

align(2)
lbl init_vals
    0x0003
    0x0003
    0x0000
    0x0000
    0x0000
    0x0000
    0x0000
    0x0000

align(2)
lbl tbl_bl
    hex 42 07 40 07

# [key, er0(param), er2(delta), er4(pad=0x3030), er6(handler-2)] — no 0x0000 inside entries!
lbl sw_tbl
    0x0440
    0xD280
    0xFFFF
    0x3030
    adr(dec_coord) - 2
    0x0880
    0xD280
    0x0001
    0x3030
    adr(inc_coord) - 2
    0x0480
    0xD282
    0xFFFF
    0x3030
    adr(dec_coord) - 2
    0x0840
    0xD282
    0x0001
    0x3030
    adr(inc_coord) - 2
    0x0101
    0x0001
    0x3030
    0x3030
    adr(set_sel) - 2
    0x0201
    0x0002
    0x3030
    0x3030
    adr(set_sel) - 2
    0x0401
    0x0003
    0x3030
    0x3030
    adr(set_sel) - 2
    0x4001
    0x3030
    0x3030
    0x3030
    adr(key_exe) - 2
    0x1004
    0x3030
    0x3030
    0x3030
    adr(key_ac) - 2
    0x0000
    0x3030
    0x3030
    0x3030
    adr(restore_redraw) - 2


# 27-entry random shape pool (1..12; [16..26] wraps [0..10] for idx+0, +5, +11)
align(2)
lbl rnd_tbl
    hex 05 08 02 0b 06 04 09 01 0c 07 0a 03 08 05 0c 02
    hex 05 08 02 0b 06 04 09 01 0c 07 0a

# 3x2 exact preview for 12 shapes (0=empty, 1..12; 6 bytes each)
align(2)
lbl tray_art
    hex 20 20 20 20 20 20
    hex cc 20 20 20 20 20
    hex cc cc 20 20 20 20
    hex cc 20 20 cc 20 20
    hex cc cc cc 20 20 20
    hex cc cc 20 cc cc 20
    hex cc 20 20 cc cc 20
    hex 20 cc 20 cc cc 20
    hex cc cc cc 20 cc 20
    hex 20 cc cc cc cc 20
    hex cc cc 20 20 cc cc
    hex cc 20 20 cc cc cc
    hex 20 20 cc cc cc cc

# 12 Tetris/Block Blast shapes (offsets = dx*2 + dy*0x20):
# 1: 1x1, 2: 1x2 H, 3: 2x1 V, 4: 1x3 H, 5: 2x2, 6: L, 7: J, 8: T, 9: S, 10: Z, 11: L4, 12: J4
align(2)
lbl shapes
    hex 07 07
    0x0000
    0x0000
    0x0000
    0x0000
    hex 06 07
    0x0000
    0x0001
    0x0000
    0x0000
    hex 07 06
    0x0000
    0x0018
    0x0000
    0x0000
    hex 05 07
    0x0000
    0x0001
    0x0002
    0x0000
    hex 06 06
    0x0000
    0x0001
    0x0018
    0x0019
    hex 06 06
    0x0000
    0x0018
    0x0019
    0x0000
    hex 06 06
    0x0001
    0x0018
    0x0019
    0x0000
    hex 05 06
    0x0000
    0x0001
    0x0002
    0x0019
    hex 05 06
    0x0001
    0x0002
    0x0018
    0x0019
    hex 05 06
    0x0000
    0x0001
    0x0019
    0x001A
    hex 05 06
    0x0000
    0x0018
    0x0019
    0x001A
    hex 05 06
    0x0002
    0x0018
    0x0019
    0x001A

align(2)
lbl ut_off
    0x0000
    0x0001
    0x0002
    0x0018
    0x0019
    0x001A

align(2)
lbl s_hud
    "  00"
    hex 00

@section.ext at 0xe3d4
# === Place piece + Scan & clear full rows/cols ===
lbl place_start
    setlr_pc
    xr0 = 0xD290, 0x0000
    [er0] = er2,rt

lbl place_loop
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er4 = 0x0002
    er2 = 0x0002
    er0*=r2,er2=er0,er0+=er4,rt
    er8 = er0
    er2 = 0xD294
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    er0 = [er0],pop xr8,rt
    hex 00 00 00 00
    er8 = er0
    er2 = 0xD298
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    er8 = er0
    er2 = 0xD29E
    er0 = [er2],r2=9,rt
    r2 = r0,pop er0
    0x0000
    er0 += er8,rt
    [er0] = r2,rt
    er8 = 0xD290
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er2 = 0x0003
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(place_loop) - 2
    bl_br
    adr(place_done) - 2

lbl place_done
    setlr_pc
    er2 = 0xD29E
    er0 = [er2],r2=9,rt
    er2 = 0x00CC
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(pd_real) - 2
    bl_br
    adr(redraw_print) - 2
    sp = er14, pop er14
lbl pd_real
    setlr_pc
    er2 = 0xD284
    er0 = [er2],r2=9,rt
    er4 = 0xD288
    er2 = 0x0002
    er0*=r2,er2=er0,er0+=er4,rt
    er2 = 0x0000
    [er0] = er2,rt
    er8 = 0xD286
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    ea = 0xD2A0
    xr0 = 0x0000, 0x0000
    [ea+]=er2, [ea+]=er0,rt
    [ea+]=er2, [ea+]=er0,rt
    [ea+]=er2, [ea+]=er0,rt
    [ea+]=er2, [ea+]=er0,rt
    [ea+]=er2, [ea+]=er0,rt
    [ea+]=er2, [ea+]=er0,rt
    [ea+]=er2, [ea+]=er0,rt
    [ea+]=er2, [ea+]=er0,rt
    xr0 = 0xD290, 0x0000
    [er0] = er2,rt

lbl scan_row_loop
    xr0 = 0xD292, 0x0000
    [er0] = er2,rt

lbl scan_row_c
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er4 = 0xD407
    er2 = 0x0018
    er0*=r2,er2=er0,er0+=er4,rt
    er8 = er0
    er2 = 0xD292
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    r0 = [er0]
    r1 = 0, rt
    er2 = 0x0020
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(scan_row_next) - 2
    bl_br
    adr(scan_row_next_c) - 2

lbl scan_row_next_c
    setlr_pc
    er8 = 0xD292
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD292
    er0 = [er2],r2=9,rt
    er2 = 0x0007
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(scan_row_c) - 2
    bl_br
    adr(mark_row_full) - 2

lbl mark_row_full
    setlr_pc
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er4 = 0xD2A0
    er2 = 0x0002
    er0*=r2,er2=er0,er0+=er4,rt
    er2 = 0x0001
    [er0] = er2,rt
    er8 = 0xD286
    er2 = 0x000A
    [er8] += er2,pop xr8
    hex 00 00 00 00

lbl scan_row_next
    setlr_pc
    er8 = 0xD290
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er2 = 0x0007
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(scan_row_loop) - 2
    bl_br
    adr(scan_col_init) - 2

lbl scan_col_init
    setlr_pc
    xr0 = 0xD292, 0x0000
    [er0] = er2,rt

lbl scan_col_c
    xr0 = 0xD290, 0x0000
    [er0] = er2,rt

lbl scan_col_r
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er4 = 0xD407
    er2 = 0x0018
    er0*=r2,er2=er0,er0+=er4,rt
    er8 = er0
    er2 = 0xD292
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    r0 = [er0]
    r1 = 0, rt
    er2 = 0x0020
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(scan_col_next_c) - 2
    bl_br
    adr(scan_col_next_r) - 2

lbl scan_col_next_r
    setlr_pc
    er8 = 0xD290
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er2 = 0x0007
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(scan_col_r) - 2
    bl_br
    adr(mark_col_full) - 2

lbl mark_col_full
    setlr_pc
    er2 = 0xD292
    er0 = [er2],r2=9,rt
    er4 = 0xD2B0
    er2 = 0x0002
    er0*=r2,er2=er0,er0+=er4,rt
    er2 = 0x0001
    [er0] = er2,rt
    er8 = 0xD286
    er2 = 0x000A
    [er8] += er2,pop xr8
    hex 00 00 00 00

lbl scan_col_next_c
    setlr_pc
    er8 = 0xD292
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD292
    er0 = [er2],r2=9,rt
    er2 = 0x0007
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(scan_col_c) - 2
    bl_br
    adr(clr_init) - 2

lbl clr_init
    setlr_pc
    xr0 = 0xD290, 0x0000
    [er0] = er2,rt

lbl clr_row_loop
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er4 = 0xD2A0
    er2 = 0x0002
    er0*=r2,er2=er0,er0+=er4,rt
    er0 = [er0],pop xr8,rt
    hex 00 00 00 00
    er2 = 0x0000
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(clr_row_next) - 2
    bl_br
    adr(clr_row_do) - 2

lbl clr_row_do
    setlr_pc
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er4 = 0xD407
    er2 = 0x0018
    er0*=r2,er2=er0,er0+=er4,rt
    er8 = 0x0001
    er2 = 0x0020
    [er0] = r2,rt
    er0+=er8,rt
    [er0] = r2,rt
    er0+=er8,rt
    [er0] = r2,rt
    er0+=er8,rt
    [er0] = r2,rt
    er0+=er8,rt
    [er0] = r2,rt
    er0+=er8,rt
    [er0] = r2,rt
    er0+=er8,rt
    [er0] = r2,rt
    er0+=er8,rt
    [er0] = r2,rt

lbl clr_row_next
    setlr_pc
    er8 = 0xD290
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er2 = 0x0007
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(clr_row_loop) - 2
    bl_br
    adr(clr_col_init) - 2

lbl clr_col_init
    setlr_pc
    xr0 = 0xD292, 0x0000
    [er0] = er2,rt

lbl clr_col_loop
    er2 = 0xD292
    er0 = [er2],r2=9,rt
    er4 = 0xD2B0
    er2 = 0x0002
    er0*=r2,er2=er0,er0+=er4,rt
    er0 = [er0],pop xr8,rt
    hex 00 00 00 00
    er2 = 0x0000
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(clr_col_next) - 2
    bl_br
    adr(clr_col_do) - 2

lbl clr_col_do
    setlr_pc
    xr0 = 0xD290, 0x0000
    [er0] = er2,rt

lbl clr_col_r
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er4 = 0xD407
    er2 = 0x0018
    er0*=r2,er2=er0,er0+=er4,rt
    er8 = er0
    er2 = 0xD292
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    er2 = 0x0020
    [er0] = r2,rt
    er8 = 0xD290
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er2 = 0x0007
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(clr_col_r) - 2
    bl_br
    adr(clr_col_next) - 2

lbl clr_col_next
    setlr_pc
    er8 = 0xD292
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD292
    er0 = [er2],r2=9,rt
    er2 = 0x0007
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(clr_col_loop) - 2
    bl_br
    adr(chk_refill) - 2

lbl chk_refill
    setlr_pc
    er2 = 0xD288
    er0 = [er2],r2=9,rt
    er8 = er0
    er2 = 0xD28A
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    er8 = er0
    er2 = 0xD28C
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    er2 = 0x0000
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(do_refill) - 2
    bl_br
    adr(update_tray) - 2
    sp = er14, pop er14

lbl update_sel
    setlr_pc
    xr0 = 0xD411, 0x0020
    [er0] = r2,rt
    er0 = 0xD459
    [er0] = r2,rt
    er0 = 0xD4A1
    [er0] = r2,rt
    er2 = 0xD284
    er0 = [er2],r2=9,rt
    er4 = 0xD411
    er2 = 0x0048
    er0*=r2,er2=er0,er0+=er4,rt
    er2 = 0x003E
    [er0] = r2,rt
    er14 = adr(restore_redraw) - 2
    sp = er14, pop er14

@section.tail at 0xead8
# === Random 3-piece refill using hardware timer.counter (0xF022) + rng & 0x0F ===
lbl do_refill
    setlr_pc
    er2 = 0xF022
    er0 = [er2],r2=9,rt
    r1 = 0, rt
    er8 = er0
    er2 = 0xD28E
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    r0 &= 0FH
    r1 = 0, rt
    er4 = adr(rnd_tbl)
    er0 += er4,rt
    er2 = er0,er0 = er2,pop er8,rt
    hex 00 00
    er0 = 0xD294
    [er0] = er2,rt
    er0 = er2,rt
    r0 = [er0]
    r2 = r0,pop er0
    0xD288
    [er0] = r2,rt
    er2 = 0xD294
    er0 = [er2],r2=9,rt
    er2 = 0x0005
    er0 += er2,rt
    r0 = [er0]
    r2 = r0,pop er0
    0xD28A
    [er0] = r2,rt
    er2 = 0xD294
    er0 = [er2],r2=9,rt
    er2 = 0x000B
    er0 += er2,rt
    r0 = [er0]
    r2 = r0,pop er0
    0xD28C
    [er0] = r2,rt


# === Exact spaced 3x2 ASCII 0xCC preview updater for slots 1, 2, 3 ===
lbl update_tray
    setlr_pc
    xr0 = 0xD290, 0x0000
    [er0] = er2,rt
lbl ut_loop
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er4 = 0xD288
    er2 = 0x0002
    er0*=r2,er2=er0,er0+=er4,rt
    er0 = [er0],pop xr8,rt
    hex 00 00 00 00
    er4 = adr(tray_art)
    er2 = 0x0006
    er0*=r2,er2=er0,er0+=er4,rt
    er2 = er0,er0 = er2,pop er8,rt
    hex 00 00
    er0 = 0xD294
    [er0] = er2,rt
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er4 = 0xD414
    er2 = 0x0048
    er0*=r2,er2=er0,er0+=er4,rt
    er2 = er0,er0 = er2,pop er8,rt
    hex 00 00
    er0 = 0xD298
    [er0] = er2,rt
    xr0 = 0xD292, 0x0000
    [er0] = er2,rt
lbl ut_k
    er2 = 0xD292
    er0 = [er2],r2=9,rt
    er8 = er0
    er2 = 0xD294
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    r0 = [er0]
    r2 = r0,pop er0
    0xD29A
    [er0] = r2,rt
    er2 = 0xD292
    er0 = [er2],r2=9,rt
    er4 = adr(ut_off)
    er2 = 0x0002
    er0*=r2,er2=er0,er0+=er4,rt
    er0 = [er0],pop xr8,rt
    hex 00 00 00 00
    er8 = er0
    er2 = 0xD298
    er0 = [er2],r2=9,rt
    er0 += er8,rt
    er8 = er0
    er2 = 0xD29A
    er0 = [er2],r2=9,rt
    r2 = r0,pop er0
    0x0000
    er0 += er8,rt
    [er0] = r2,rt
    er8 = 0xD292
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD292
    er0 = [er2],r2=9,rt
    er2 = 0x0005
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(ut_k) - 2
    bl_br
    adr(ut_next) - 2
lbl ut_next
    setlr_pc
    er8 = 0xD290
    er2 = 0x0001
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD290
    er0 = [er2],r2=9,rt
    er2 = 0x0002
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(ut_loop) - 2
    bl_br
    adr(update_sel) - 2
    sp = er14, pop er14

# === Ghost preview (0xCD hollow box): backup 0xD400->0xD4C0, draw shape, restore ===
lbl ghost_restore
    pop xr4,pop xr12
    0xD400
    0x00C0
    0xD4C0
    adr(redraw_render) - 0xc
    memcpy_auto_jump

lbl ghost_draw
    pop xr4,pop xr12
    0xD4C0
    0x00C0
    0xD400
    adr(gd_entry) - 0xc
    memcpy_auto_jump

lbl gd_entry
    setlr_pc
    xr0 = 0xD29E, 0x00CD
    [er0] = er2,rt
    er14 = adr(exe_go) - 2
    sp = er14, pop er14

lbl gd_fail
    setlr_pc
    er2 = 0xD29E
    er0 = [er2],r2=9,rt
    er2 = 0x00CC
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(restore_redraw) - 2
    bl_br
    adr(redraw_print) - 2
    sp = er14, pop er14

@section.launcher at 0xd180
hex fd 24 30 30
setlr_pc
setsfr
di, rt
er14 = adr(start) - 2
sp = er14, pop er14
