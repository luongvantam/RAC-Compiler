@build {
    emu.inj = true
    emu.inj_file = "/Users/luongtoi/Documents/CasioEmuMsvc.app/Contents/MacOS/hc-inj.txt"
    emu.inj_adr[main] = 0xe9e0
}

# Casio fx-580VN X — RAM Editor (8 rows x 8 bytes/page, tiny font 0x08)
# Only 2 sections: @section.main (injected via 0xE9E0) + @section.launcher @ 0xD180
# Instant zero-push wait_rel/wait_press loop via 0x0A172 + getkey (0x2F5E8):
#   - 1 tap = 1 exact action, ZERO missed taps, ZERO double-fire, ZERO halt lag
#   - Screen cursor (0x04 black box) is ALWAYS 100% synced with RAM [v_addr]
# Keys:
#   UP/DOWN = -/+8, LEFT/RIGHT = -/+1
#   × / ÷   = +0x40 / -0x40 (next/prev page)
#   + / -   = +0x100 / -0x100
#   0..9 / A..F (2 digits) = shift into [addr] and auto-advance addr += 1
#   AC (0x1004) = jump directly to [addr]

def st_r0_d137    : 208a0    # st r0, d137h ; pop pc (tiny font 0x08)
def r0_r2         : 0a88c    # mov r0, r2 ; rt (reads clean mul result from r2)
def st_d138_pop8  : 281e6    # st r0, d138h ; st r0, d012h ; pop er8 ; pop pc
def lp_clr_jmp    : 09816    # BL line_print ; [0xD138]=0 ; sp=er14 ; pop xr12 ; pop pc
def st_er0_ea_pop : 1c696    # st er0, [ea+] ; pop pc
def er2_1_pop_er8 : 2840c    # er0 = er2 = 1, pop er8, rt
def er0_1         : 0ed90    # mov er0, #01h ; rt (4B)
def er0_er2       : 0bf30    # mov er0, er2 ; rt
def r2_0_pop_pc   : 16d44    # mov r2, #00h ; pop pc
def pop_er0_pc    : 09454    # pop er0 ; pop pc
def r0_0_add_er8  : 09c9e    # r0 = 0, [er8] += er2, pop xr8
def st_r0_er2_c2  : 176d4    # st r0, [er2] ; mov r2, #00h ; pop pc
def st_r0_d118    : 0e1e2    # st r0, d118h ; rt (4B)
def r0_shr4       : 20830    # srl r0,4 ; rt
def r0_or_r1      : 122d4    # or r0,r1 ; pop pc (preserves d118h!)
def nib_shift_or  : 2083c    # r1 = (r0 << 4) | (d118h & 0fh) ; st r1, d118h ; rt
def r0_r1         : 0bf1e    # mov r0, r1 ; rt
def wr_er2_er0_ea : 19740    # [ea+]=er2, [ea+]=er0, rt
def is_any_key    : 0a172    # er0 = 0 (no key) or 1 (any key), zero push!
def bl_br         : 11974    # branch via tbl_bl / tbl_inv (zero push!)

@section.main at 0xd630 backup 0xd932

# === Init screen (tiny font 0x08) & patch backup loop immediates ===
lbl home
    setlr_pc
    di, rt
    buffer_clear
    er0 = 0x0008
    st_r0_d137
    xr0 = eval(adr(xy_pos) + 4 + dist.main), 0x0020
    [er0] = er2, rt
    er4 = 0xc030
    er2 = eval(adr(v_addr) + dist.main)
    er0 = [er2], r2 = 9, rt
    r0 &= r5, pop r4, rt
    0x0000
    er2 = er0, er0 += er4, rt
    er0 = eval(adr(cell_addr) + 4 + dist.main)
    [er0] = er2, rt
    er14 = eval(adr(loop_row) - 2 + dist.main)
    sp = er14, pop er14

# === Row header: print "XXXX:" at column 0 via line_print.col_0 (0x08F7C) ===
lbl print_addr
    ea = eval(adr(str_addr) + dist.main)
    er2 = eval(adr(cell_addr) + 4 + dist.main)
    er0 = [er2], r2 = 9, rt
    er8 = er0
    r0 = r1, rt
    hex_byte
    er2 = er0, er0 += er4, rt
    er0 = er8
    hex_byte
    wr_er2_er0_ea
    er2 = eval(adr(xy_pos) + 4 + dist.main)
    er0 = [er2], r2 = 9, rt
    er2 = eval(adr(str_addr) + dist.main)
    line_print.col_0
    setlr_pc

# === Byte draw: exact 16-bit highlight via cmp_ea on v_addr, print "XX" ===
lbl byte_draw
lbl cell_addr
    er0 = 0xd540
    er8 = er0
    r0 = [er0]
    hex_byte
    ea = eval(adr(str_byte) + dist.main)
    st_er0_ea_pop
    er0 = er8
    ea = eval(adr(v_addr) + dist.main)
    cmp_ea
    r2_0_pop_pc
    er0-er2_gt, r0=0|r0=1, rt
    er2 = 0x0004
    er0 *= r2, er2 = er0, er0 += er4, rt
    r0_r2
    st_d138_pop8
    0x0000
    er14 = eval(adr(cell_step) - 4)
lbl xy_pos
    xr0 = 0x0020, eval(adr(str_byte) + dist.main)
    lp_clr_jmp

# === Advance cell_addr += 1, xy_pos += 0x0012; wrap row on x > 0x9E ===
lbl cell_step
    setlr_pc
    er2_1_pop_er8
    eval(adr(cell_addr) + 4 + dist.main)
    [er8] += er2, pop xr8
    eval(adr(xy_pos) + 4 + dist.main)
    0x0000
    er2 = 0x0012
    [er8] += er2, pop xr8
    eval(adr(xy_pos) + 4 + dist.main)
    0x0000
    er0_er2
    r1 = 0, rt
    er2 = 0x009e
    er0-er2_gt, r0=0|r0=1, rt
    xr12 = eval(adr(tbl_bl) + dist.main), eval(adr(loop_cell) - 2 + dist.main)
    bl_br
    0x0000
    er2 = 0x0770
    [er8] += er2, pop xr8
    0x0000
    0x0000
    er0_er2
    er2 = 0x389e
    er0-er2_gt, r0=0|r0=1, rt
    xr12 = eval(adr(tbl_bl) + dist.main), eval(adr(loop_row) - 2 + dist.main)
    bl_br
    0x0000
lbl cell_end

# === Render LCD, then jump into zero-push wait_rel/wait_press loop in backup ===
lbl render_poll
    BL render.ddd4
    er14 = eval(adr(wait_rel) - 2 + dist.main)
    sp = er14, pop er14

# === Read the exact key that triggered wait_press via getkey (0x2F5E8) ===
lbl read_key
    setlr_pc
    er0 = adr(key_imm)
    getkey
    setlr_pc
    pop_er0_pc
lbl key_imm
    0x0000
    ea = eval(adr(key_table) + dist.main)
    cmp_ea
    er6 = [ea+]
    er0 = er8
    sp = er6, pop er8

# === Check hex key (0x0030..0x003F) via key_imm -> cvt_keycode ===
lbl check_hex
    xr0 = adr(key_imm), 0x83da
    cvt_keycode
    st_r0_d118
    r0_shr4
    r0_or_r1
    ea = eval(adr(func_table) + dist.main)
    cmp_ea
    er6 = [ea+]
    sp = er6, pop er8

# === Live 2-digit hex shift register directly in [v_addr] ===
lbl hex_nib
    er2 = eval(adr(v_addr) + dist.main)
    er0 = [er2], r2 = 9, rt
    r0 = [er0]
    nib_shift_or
    r0_r1
    r2 = r0, pop er0
    eval(adr(v_addr) + dist.main)
    er0 = [er0], pop xr8, rt
    0x0000
    0x0000
    [er0] = r2, rt
lbl nflag_val
    xr0 = 0x0000, 0x0000
    er0-er2_gt, r0=0|r0=1, rt
    xr12 = eval(adr(tbl_bl) + dist.main), eval(adr(hex_hi) - 2 + dist.main)
    bl_br
    0x0000
    er0_1
lbl move_addr
    er2 = er0, er0 += er4, rt
    er8 = eval(adr(v_addr) + dist.main)
    r0_0_add_er8
    0x0000
    0x0000
    er2 = eval(adr(nflag_val) + 4 + dist.main)
    st_r0_er2_c2
    er14 = eval(adr(restore) - 2 + dist.main)
    sp = er14, pop er14

lbl exec_addr
    er8 = eval(adr(v_addr) + dist.main)
    sp = [er8], pop er8

# === Zero-push key edge loops (execute in backup; zero halt, instant 1-tap!) ===
lbl wait_rel
    setlr_pc
    is_any_key
    xr12 = eval(adr(tbl_bl) + dist.main), eval(adr(wait_rel) - 2 + dist.main)
    bl_br
    0x0000
lbl wait_press
    setlr_pc
    is_any_key
    xr12 = eval(adr(tbl_inv) + dist.main), eval(adr(wait_press) - 2 + dist.main)
    bl_br
    0x0000
    er14 = eval(adr(read_key) - 2)
    sp = er14, pop er14

# === First hex digit: increment nflag 0->1 in backup, fall straight into restore (zero push!) ===
lbl hex_hi
    er2_1_pop_er8
    eval(adr(nflag_val) + 4 + dist.main)
    r0_0_add_er8
    0x0000
    0x0000

# === Restore main & redraw screen (executes in backup; zero push!) ===
lbl restore
    pop xr4, pop xr12
    adr(home)
    adr(wait_rel) - adr(home)
    pr_backup(main)
    eval(adr(home) - 12)
    memcpy_auto_jmp

lbl loop_row
    pop xr4, pop xr12
    adr(print_addr)
    adr(cell_end) - adr(print_addr)
    eval(adr(print_addr) + dist.main)
    eval(adr(print_addr) - 12)
    memcpy_auto_jmp

lbl loop_cell
    pop xr4, pop xr12
    adr(byte_draw)
    adr(cell_end) - adr(byte_draw)
    eval(adr(byte_draw) + dist.main)
    eval(adr(byte_draw) - 12)
    memcpy_auto_jmp

# === Persistent tables & state (in backup; never overwritten by restore) ===
lbl key_table
    0x0480; eval(adr(move_addr) - 2); 0xfff8   # UP    : -8
    0x0840; eval(adr(move_addr) - 2); 0x0008   # DOWN  : +8
    0x0880; eval(adr(move_addr) - 2); 0x0001   # RIGHT : +1
    0x0440; eval(adr(move_addr) - 2); 0xffff   # LEFT  : -1
    0x0801; eval(adr(move_addr) - 2); 0x0040   # ×     : +0x40 (next page)
    0x1001; eval(adr(move_addr) - 2); 0xffc0   # ÷     : -0x40 (prev page)
    0x0802; eval(adr(move_addr) - 2); 0x0100   # +     : +0x100
    0x1002; eval(adr(move_addr) - 2); 0xff00   # -     : -0x100
    0x1004; eval(adr(exec_addr) - 2)           # AC    : JUMP [addr]
    0x0000; eval(adr(check_hex) - 2)           # other / hex

lbl func_table
    0x0003; eval(adr(hex_nib) - 2)
    0x0000; eval(adr(restore) - 2 + dist.main)

align(2)
lbl tbl_bl
    hex 42 07 40 07
lbl tbl_inv
    hex 40 07 42 07

lbl str_addr
    hex 30 30 30 30 3a 00

align(2)
lbl v_addr
    0xd552
    0x0000

lbl str_byte
    hex 30 30 00

@section.launcher at 0xd180
    hex fd 24 30 30
    setlr_pc
    setsfr
    di, rt
    xr0 = pr_org(main), 0xe9e0
    bl memcpy, pop er0
        sizeof(main)
    xr0 = pr_backup(main), 0xe9e0
    bl memcpy, pop er0
        sizeof(main)
    setlr_pc
    er14 = adr(home) - 2
    sp = er14, pop er14
