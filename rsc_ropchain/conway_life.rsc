# Conway's Game of Life (full-scr 192x63) ported from 991cnx_vf to fx-580VN X
# Features & optimizations:
#   - Uses native names from 580vnx/gadgets.txt & labels.txt wherever available
#   - Cursor blink disabled ([0xD0F5] = 0x01)
#   - Fixed 4-way arrow keys (x=low byte, y=high byte, zero carry bug)
#   - Fixed p1c2 high-byte reset (0x10FF -> 0x1100 wrap) & p2pos/p2table byte order
#   - ALPHA toggles continuous auto-play (v_auto @ 0xD2A2):
#       * v_auto == 0 (paused): blocking getscancode (0x1F24E)
#       * v_auto == 1 (running): non-blocking getkey (0x2F5EA) -> keys stay responsive
#         while automatically running consecutive generations!
#   - Safe backup-based restarts (0xE9E0) so getscancode never clobbers main
#
# Controls:
#   UP / DOWN / LEFT / RIGHT : move cursor (works during ALPHA auto-play!)
#   EXE                      : toggle pixel at cursor (XOR 1x1)
#   SHIFT                    : advance 1 generation (p1 -> p2)
#   ALPHA                    : toggle continuous auto-play ON/OFF
#   AC                       : clear screen & stop auto-play

# Custom gadgets not listed in 580vnx/gadgets.txt
def g_pop_all:     0x23f84              # pop qr8, pop qr0, pop pc
def g_memcpy_e0:   0x0e1fe              # [er10]->[er12], len=er0, sp=er14, pop x4q8
def g_clr_e3d4:    0x099f2              # clear screen_buffer_2 (0xE3D4)
def g_ea_e14_a:    0x17ca6              # ea = er14 + 0xA; copy 10B
def g_ea_to_regs:  0x1a7c2              # [ea+] -> er2, xr4, er8; write d000
def g_render_bm8:  0x09836              # render bitmap d138=03 XOR (r0..r3, [er8])
def g_er2_0:       0x198e8              # er2 = 0x0000
def g_r1_eq_r0:    0x2f202              # r1 = r0
def g_cmp_r0_r1:   0x09b98              # (r0 == r1) -> r0
def g_e2_eq_e0:    0x13b90              # er2 = er0, er0 += er4, rt
def g_st_r2_ea:    0x1cb0e              # [ea+] = r2, rt
def g_ea_to_q0e8:  0x19e58              # [ea+] -> qr0, er8
def g_xr4_e8_0:    0x180d4              # xr4 = 0, er8 = 0
def g_b_er0_csr2:  0x26b8a              # b er0 (csr=2)
def g_getkey_nb:   0x2f5ea              # non-blocking getkey -> [er0]

v_pen  = 0xd31c                         # cursor (x=low byte, y=high byte)
v_auto = 0xd2a2                         # 0 = paused (getscancode), 1 = auto-play (getkey)
row1   = 0xe410
row2   = 0xe510
row3   = 0xe610

@section.main at 0xd716 backup 0xe9e0
lbl start_s
lbl start
    setlr_pc
    pop xr8
    hex 00 01 f4 d0                     # [0xD0F5] = 0x01: disable cursor blink
    [er10] = er8,pop qr8,rt
    adr(end) - adr(start_s)             # er8 (length)
    0xe9e0                              # er10 (src = backup)
    adr(start)                          # er12 (dst = org)
    adr(main) - 0xc                     # er14 (jump target - 0xc)
    er0 = er8
    g_memcpy_e0

    adr(auto_tbl) - 0xa
    adr(auto_tbl) - 0xa
lbl main
    render.ddd4
    g_clr_e3d4
    setlr_pc

    # Clear key_val before polling (needed for non-blocking getkey)
    pop xr0
    adr(key_val)
    hex 00 00
    [er0] = er2,rt

    # Branch on v_auto: 1 -> non-blocking getkey, 0 -> blocking getscancode
    pop er2
    v_auto
    er0 = [er2],r2 = 9,rt
    pop ea
    adr(auto_tbl)
    cmp_ea
    g_ea_to_regs
    sp = er4,sp += 32H,pop xr4,pop qr8

lbl get_nb
    pop er0
    adr(key_val)
    g_getkey_nb
    setlr_pc
    di,rt
    setsfr
    pop er8
    adr(ptr_disp)
    sp = [er8],pop er8

lbl get_blk
    pop er0
    adr(key_val)
    getscancode
    setlr_pc
    di,rt
    setsfr

lbl dispatch
    # Set draw mode [0xD138] = 0x03 (XOR) for EXE pixel toggle
    pop xr0
    hex 38 d1 03 00
    [er0] = r2
    pop er0
lbl key_val
    hex 00 00                           # patched by getkey / getscancode
    pop ea
    adr(key_table)
    cmp_ea
    g_ea_to_regs
    sp = er4,sp += 32H,pop xr4,pop qr8

lbl clear
    # Stop auto-play on AC and clear screen
    pop xr0
    v_auto
    hex 00 00
    [er0] = er2,rt
    buffer_clear
    g_pop_all                           # skip draw

lbl draw
    pop xr0
    v_pen - 0x0f1e                      # 580vnx read1 offset is +0x0F1E
    hex 01 01                           # 1x1 pixel
    er0 = [er0 + 3870]
    g_render_bm8
    g_er2_0

lbl move_pen
    pop er8
    v_pen
    [er8] += er2,pop xr8
    adr(tostart)
lbl tostart
    0xe9e0 - 0x2                        # reload cleanly from backup 0xE9E0
    sp = [er8],pop er8

lbl ptr_disp
    adr(dispatch) - 0x2

lbl do_idle
    # Called when no key matched / no key pressed during non-blocking getkey:
    # if v_auto == 1 -> run next Conway generation (p1), else -> clear/restart
    pop er2
    v_auto
    er0 = [er2],r2 = 9,rt
    pop ea
    adr(idle_tbl)
    cmp_ea
    g_ea_to_regs
    sp = er4,sp += 32H,pop xr4,pop qr8

lbl do_alpha
    pop er2
    v_auto
    er0 = [er2],r2 = 9,rt
    pop ea
    adr(alpha_tbl)
    cmp_ea
    g_ea_to_regs
    sp = er4,sp += 32H,pop xr4,pop qr8

lbl alpha_on
    pop xr0
    v_auto
    hex 01 00
    [er0] = er2,rt
    pop er4
    adr(p1) - 0x3e
    sp = er4,sp += 32H,pop xr4,pop qr8

lbl alpha_off
    pop xr0
    v_auto
    hex 00 00
    [er0] = er2,rt
    pop er8
    adr(tostart)
    sp = [er8],pop er8

# ------------------------------------------------------------------
# p1: unpack 192 bits of row (n+1) from VRAM 0xF820.. into row3 (192B)
# ------------------------------------------------------------------
    row3 - 0xa
    row3 - 0xa
lbl p1
    g_ea_e14_a
lbl p1s2
    pop xr4
    hex 00
lbl p1v2
    hex 80
lbl p1v1
    hex 20 f8                           # VRAM row base
lbl p1s1
    er0 = er6,er2 = er12
    r0 = [er0]
    g_r1_eq_r0
    r5 >> r4, r0 |= r5, pop r4, rt
    hex 01 00
    g_cmp_r0_r1
    g_e2_eq_e0
    g_st_r2_ea
    er0 = er2 = 1, pop er8, rt
    adr(p1c1)
    [er8] += er2,pop xr8
    adr(p1v1)
    hex 00 00
    pop er14
    adr(p1s1) - 0x4
lbl p1c1
    hex 1a 98 00 00                     # 0x0981A..0x09821 (8x) -> 0x09822 exit
    hex 00 00
    adr(p1s2) - 0xc
    pop xr0
    adr(p1c1)
    hex 1a 00
    [er0] = r2
    er2 = 1,r0 = r2,rt
    [er8] += er2,pop xr8
    adr(p1c2)
    hex 00 00
    er2 = 1,r0 = r2,rt
    [er8] += er2,pop xr8
    hex 00 00 00 00
lbl p1c2
    hex f4 10                           # 0x210F4..0x2110B (24x) -> 0x2110C exit
    adr(pos)

# p2 lookup table (skipped during loop)
#   r0 = neighbor count, r1 = 0x28 (from E4*3 + E5*2 + E6*3 = 0x728)
lbl p2table
    hex 02 28 56 94                     # 0x2802 -> 0x09456 pop pc (unchanged)
    hex 03 28 ea 91                     # 0x2803 -> 0x091EA setpixel
    hex 00 00 e6 91                     # default -> 0x091E6 clearpixel

    pop xr0
    adr(p1c2)
    hex f4 10
    [er0] = er2,rt                      # reset BOTH bytes of p1c2 (crosses 0x10FF -> 0x1100!)
    pop er2
    hex 08 00
    pop er8
    adr(p1v1)
    [er8] += er2,pop xr8
lbl pos
    hex ff ff 00 00

# ------------------------------------------------------------------
# p2: evaluate B3S23 for row2 using 8 neighbor offsets in p2pos
# ------------------------------------------------------------------
lbl p2s2
    pop xr4,pop xr12
    hex 00 00
lbl p2v1
    row2
lbl p2s1
    adr(p2pos)
    adr(p2s1)
    er2=er12
    er0 = [er2],r2 = 9,rt
    er0+=er6,er10=er0,rt
    r0 = [er0]
    er2 = er0,er0 = er2,pop er8,rt
    adr(sum)
    [er8] += er2,pop xr8
    adr(p2c1)
    hex 00 00
    er2 = 1,r0 = r2,rt
    [er8] += er2,pop xr8
    adr(p2s1)
    hex 00 00
    pop er2
    hex 02 00
    [er8] += er2,pop xr8
    hex 00 00 00 00
lbl p2c1
    hex 1a 98 00 00                     # 8 neighbor iterations
    adr(p2table) - 0xa
    adr(p2table) - 0xa
    g_ea_e14_a
    er2 = 1,r0 = r2,rt
    [er8] += er2,pop xr8
    adr(p2v1)
    hex 00 00
    er2 = 1,r0 = r2,rt
    [er8] += er2,pop xr8
lbl sum
    hex 00 00
    adr(p2run)
    pop xr0
    adr(p2s1)
    adr(p2pos)
    [er0] = er2,rt
    pop xr0
    adr(p2c1)
    hex 1a 00
    [er0] = r2
    er0 = er8
    cmp_ea
    g_ea_to_q0e8
    g_xr4_e8_0
    [er10] = er0,er0 = 0,pop er10
    adr(sum)
    [er10] = er0,er0 = 0,pop er10
    hex 00 00
    pop er2
    adr(pos)
    er0 = [er2],r2 = 9,rt
lbl p2run
    hex ff ff 00 00
    pop qr0
    adr(pos)
    hex bf d9                           # 191 limit (high byte matches page of pos = 0xD9xx)
    0x11f75 - 0xd900                    # 0xD900 + 0x4675 = 0x11F75 -> 21F74 (loop) / 21F76 (exit)
    adr(p2s2) - 0x2
    r0 = [er0]
    er2 - er0_gt,r0 = 0|r0 = 1,rt
    er0 += er4,rt
    g_b_er0_csr2

    adr(pos)
    pop xr0
    row2
    hex 40 00
    [er8] += er2,pop xr8
    hex fe 3e
    adr(p2v1)
    [er10] = er0,er0 = 0,pop er10
    hex 00 00
    er0 = er8
    er2 - er0_gt,r0 = 0|r0 = 1,rt
    pop er4
    0x4067 - 0x3e00                     # 0x3e00 + 0x0267 = 0x4067 -> csr=2: 24066 (loop) / 24068 (exit)
    pop er14
    0xe9e0 - 0x8                        # jump to clean backup when simulation row loop exits
    er0 += er4,rt
    g_b_er0_csr2
    hex c0 01
    row2
    row1
    adr(p1) - 0xc
    er0 = er8
    g_memcpy_e0

lbl end

lbl p2pos
    hex 01 00 ff 00 00 01 01 01 ff fe 00 ff 01 ff ff ff

# Dispatch tables (entry = [2B key][2B er2][2B target - 0x3e])
lbl auto_tbl
    hex 01 00 01 01
    adr(get_nb) - 0x3e
    hex 00 00 01 01
    adr(get_blk) - 0x3e

lbl idle_tbl
    hex 01 00 01 01
    adr(p1) - 0x3e
    hex 00 00 01 01
    adr(tostart) - 0x3e

lbl alpha_tbl
    hex 01 00 01 01
    adr(alpha_off) - 0x3e
    hex 00 00 01 01
    adr(alpha_on) - 0x3e

lbl key_table
    key_exe
    hex 40 01
    adr(draw) - 0x3e
    key_shift
    hex 01 01
    adr(p1) - 0x3e
    key_alpha
    hex 01 01
    adr(do_alpha) - 0x3e
    key_ac
    hex 01 01
    adr(clear) - 0x3e
    key_up
    hex 00 ff                           # y - 1 (high byte - 1, no carry)
    adr(move_pen) - 0x3e
    key_down
    hex 00 01                           # y + 1 (high byte + 1)
    adr(move_pen) - 0x3e
    key_left
    hex ff ff                           # x - 1 (low byte - 1)
    adr(move_pen) - 0x3e
    key_right
    hex 01 00                           # x + 1 (low byte + 1)
    adr(move_pen) - 0x3e
    hex 00 00 01 01
    adr(do_idle) - 0x3e

@section.launcher at 0xd180
hex fd 24 30 30
setlr_pc
setsfr
di,rt
pop xr4,pop xr12
0xd716
sizeof(main)
0xe9e0
adr(start) - 0xc
memcpy_auto_jump
