@section.main at 0xd730 backup 0xe9d4

# Casio fx-580VN X — Falling Monster Shooter (RSC ROP)
# Fixed 8x8 sprites, 8px grid movement, getscancode_nodelay edge-triggered input
# Monster drops continuously (+8 px every M_DELAY polls), slower than player
# Controls: LEFT / RIGHT = move hero (+8/-8 px), EXE = shoot, AC = exit
# State (0xD280..0xD299, 2B LE):
#   0xD280 = px (0..184, step 8, init 88)
#   0xD282 = mx (0..168, step 8, init 88)
#   0xD284 = bx (bullet x)
#   0xD286 = by (bullet y; 0 = idle, flies 44 -> .. -> my)
#   0xD288 = score (monsters killed)
#   0xD28A = my (monster y: 12..44 -> respawn at 12)
#   0xD28C = mtick (frame counter for slower continuous monster descent)
#   0xD28E..0xD295 = cmp_ea table: [prev_key(0xFFFF idle), tick_monster-2, 0, handle_key-2]
#   0xD296 = mx_idx (pseudo-random lane index for respawn_m)
#   0xD298 = key_buf (scancode from getscancode_nodelay)

def bl_br : 0x11974
def and0f_rt : 0x1dae8

lbl start
    pop xr4,pop xr12
    0xD280
    0x0018
    adr(init_ram)
    adr(redraw) - 0xc
    memcpy_auto_jump

lbl redraw
    setlr_pc
    buffer_clear

    # Draw S:XX at y=0 (even offset +2 of s_score)
    er0 = 0xD288
    r0 = [er0]
    hex_byte
    er2 = adr(s_score) + 2
    [er2]=er0,r2=0,pop er4,rt
    0x0000
    xr0 = hex 08 00, adr(s_score)
    smallprint
    setlr_pc

    # Monster (mx, my)
    er0 = 0xD28A
    r0 = [er0]
    r2 = r0,pop er0
    0xD282
    r0 = [er0]
    ea = adr(m_xy)
    [ea+]=r0,[ea+]=r2,rt
    pop xr0
lbl m_xy
    hex 58 0C
    hex 08 08
    render_bitmap
    er0 = adr(monster_bmp)
    setlr_pc

    # Hero (px, 52)
    er0 = 0xD280
    r0 = [er0]
    r2 = r0,pop er0
    adr(p_xy)
    [er0] = r2,rt
    pop xr0
lbl p_xy
    hex 58 34
    hex 08 08
    render_bitmap
    er0 = adr(hero_bmp)

    # Draw bullet and step it if by > 0, else render only
    setlr_pc
    er2 = 0xD286
    er0 = [er2],r2=9,rt
    er2 = 0x0000
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(render_only) - 2
    bl_br
    adr(draw_bullet) - 2
    sp = er14, pop er14

lbl draw_bullet
    setlr_pc
    er0 = 0xD286
    r0 = [er0]
    r2 = r0,pop er0
    0xD284
    r0 = [er0]
    ea = adr(b_xy)
    [ea+]=r0,[ea+]=r2,rt
    pop xr0
lbl b_xy
    hex 00 00
    hex 08 08
    render_bitmap
    er0 = adr(bullet_bmp)
    render.ddd4

lbl step_bullet
    setlr_pc
    er4 = 0x0000
    er2 = 0xD286
    er0 = [er2],r2=9,rt
    er8 = er0
    er2 = 0xD28A
    er0 = [er2],r2=9,rt
    er2 = er0,er0 += er4,rt
    er0 = er8
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(bullet_at_top) - 2
    bl_br
    adr(bullet_up) - 2
    sp = er14, pop er14

lbl bullet_at_top
    setlr_pc
    xr0 = 0xD286, 0x0000
    [er0] = er2,rt
    er2 = 0xD284
    er0 = [er2],r2=9,rt
    er8 = er0
    er2 = 0xD282
    er0 = [er2],r2=9,rt
    er2 = er0,er0 += er4,rt
    er0 = er8
    er0 -= er2,rt
    er2 = 0x0000
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(on_hit) - 2
    bl_br
    adr(wait_key) - 2
    sp = er14, pop er14

lbl on_hit
    setlr_pc
    er4 = 0xD288
    [er4]+=1,rt

lbl respawn_m
    xr0 = 0xD28A, 0x000C
    [er0] = er2,rt
    er4 = 0xD296
    [er4]+=1,rt
    er2 = 0xD296
    er0 = [er2],r2=9,rt
    and0f_rt
    er2 = 0x0008
    er0*=r2,er2=er0,er0+=er4,rt
    er0 = 0xD282
    [er0] = er2,rt
    er14 = adr(restore_redraw) - 2
    sp = er14, pop er14

lbl bullet_up
    er8 = 0xD286
    er2 = 0xFFF8
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er14 = adr(restore_redraw) - 2
    sp = er14, pop er14

lbl render_only
    render.ddd4

lbl wait_key
    er0 = 0xD298
    getscancode_nodelay
    setlr_pc
    xr12 = adr(tbl_bl), adr(clr_prev) - 2
    bl_br
    adr(check_prev) - 2
    sp = er14, pop er14

lbl check_prev
    er2 = 0xD298
    er0 = [er2],r2=9,rt
    ea = 0xD28E
    cmp_ea
    er6 = [ea]
    sp = er6,pop er8

lbl handle_key
    er4 = 0x0000
    er2 = er0,er0 += er4,rt
    er0 = 0xD28E
    [er0] = er2,rt
    er0 = er2,rt
    ea = adr(sw_tbl)
    cmp_ea
    er6 = [ea]
    sp = er6,pop er8

lbl clr_prev
    setlr_pc
    xr0 = 0xD28E, 0xFFFF
    [er0] = er2,rt

lbl tick_monster
    er4 = 0xD28C
    [er4]+=1,rt
    er2 = 0xD28C
    er0 = [er2],r2=9,rt
    er2 = 0x0008
    er0-er2_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(restore_poll) - 2
    bl_br
    adr(monster_down) - 2
    sp = er14, pop er14

lbl monster_down
    setlr_pc
    xr0 = 0xD28C, 0x0000
    [er0] = er2,rt
    er8 = 0xD28A
    er2 = 0x0008
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er2 = 0xD28A
    er0 = [er2],r2=9,rt
    er2 = 0x0034
    er2-er0_gt,r0=0|r0=1,rt
    xr12 = adr(tbl_bl), adr(respawn_m) - 2
    bl_br
    adr(restore_redraw) - 2
    sp = er14, pop er14

lbl key_left
    er2 = 0xD280
    er0 = [er2],r2=9,rt
    er2 = 0x0008
    er2-er0_gt,r0=0|r0=1,rt
    er2 = 0xFFF8
    xr12 = adr(tbl_bl), adr(move_px) - 2
    bl_br
    adr(restore_redraw) - 2
    sp = er14, pop er14

lbl key_right
    er2 = 0xD280
    er0 = [er2],r2=9,rt
    er2 = 0x00B0
    er0-er2_gt,r0=0|r0=1,rt
    er2 = 0x0008
    xr12 = adr(tbl_bl), adr(move_px) - 2
    bl_br
    adr(restore_redraw) - 2
    sp = er14, pop er14

lbl move_px
    er8 = 0xD280
    [er8] += er2,pop xr8
    hex 00 00 00 00
    er14 = adr(restore_redraw) - 2
    sp = er14, pop er14

lbl key_ac
    brk

lbl key_exe
    er2 = 0xD280
    er0 = [er2],r2=9,rt
    er2 = er0,er0 += er4,rt
    er0 = 0x002C
    ea = 0xD284
    [ea+]=er2, [ea+]=er0,rt

lbl restore_redraw
    pop xr4,pop xr12
    0xd730
    sizeof(main)
    0xe9d4
    adr(redraw) - 0xc
    memcpy_auto_jump

lbl restore_poll
    pop xr4,pop xr12
    0xd730
    sizeof(main)
    0xe9d4
    adr(wait_key) - 0xc
    memcpy_auto_jump

align(2)
lbl init_ram
    0x0058
    0x0058
    0x0000
    0x0000
    0x0000
    0x000C
    0x0000
    0xFFFF
    adr(tick_monster) - 2
    0x0000
    adr(handle_key) - 2
    0x000D

lbl tbl_bl
    hex 42 07 40 07

lbl sw_tbl
    0x0440
    adr(key_left) - 2
    0x0880
    adr(key_right) - 2
    0x4001
    adr(key_exe) - 2
    0x1004
    adr(key_ac) - 2
    0x0000
    adr(tick_monster) - 2

align(2)
lbl s_score
    "S:00"
    hex 00
lbl hero_bmp
    hex 18 18 3c 7e ff db 99 24
lbl monster_bmp
    hex 7e ff db ff ff 7e 24 42
lbl bullet_bmp
    hex 18 18 3c 3c 18 18 18 18

@section.launcher at 0xd180
hex fd 24 30 30
setlr_pc
setsfr
di, rt
pop xr4,pop xr12
0xd730
sizeof(main)
0xe9d4
adr(start) - 0xc
memcpy_auto_jump
