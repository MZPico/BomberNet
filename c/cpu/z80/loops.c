/* Core loops in Z80 assembly, for the Z80 machines that ask for them in
 * plat_config.h (PLAT_ASM_COMPOSITE, PLAT_ASM_HASH, PLAT_ASM_TEXT,
 * PLAT_ASM_HOLD). The C in
 * core/ is the reference; see docs/portability.md. No hardware access; IY is
 * not touched (the Spectrum ROM interrupt needs it). */
#include <stdint.h>
#include "game.h"

/* composite_map: non-space map cells over the draw buffer, unrolled 8x */
void composite_map(void) __naked {
  __asm
    ld   hl,_map_layer
    ld   de,_draw_buf
    ld   c,125
cm_loop:
    ld   a,(hl)
    cp   0x20
    jr   z,cm_0
    ld   (de),a
cm_0:
    inc  hl
    inc  de
    ld   a,(hl)
    cp   0x20
    jr   z,cm_1
    ld   (de),a
cm_1:
    inc  hl
    inc  de
    ld   a,(hl)
    cp   0x20
    jr   z,cm_2
    ld   (de),a
cm_2:
    inc  hl
    inc  de
    ld   a,(hl)
    cp   0x20
    jr   z,cm_3
    ld   (de),a
cm_3:
    inc  hl
    inc  de
    ld   a,(hl)
    cp   0x20
    jr   z,cm_4
    ld   (de),a
cm_4:
    inc  hl
    inc  de
    ld   a,(hl)
    cp   0x20
    jr   z,cm_5
    ld   (de),a
cm_5:
    inc  hl
    inc  de
    ld   a,(hl)
    cp   0x20
    jr   z,cm_6
    ld   (de),a
cm_6:
    inc  hl
    inc  de
    ld   a,(hl)
    cp   0x20
    jr   z,cm_7
    ld   (de),a
cm_7:
    inc  hl
    inc  de
    dec  c
    jr   nz,cm_loop
    ret
  __endasm;
}

/* composite_frame: composite_map at the start of a frame (core/video.c has
 * the C): draw_buf's playfield is the previous picture, so only the groups
 * of four cells marked in dirty[].map are copied from the map (their bits
 * move to .scr); the status row is merged (the idea: Milan Stava's ESP-01
 * port). A row without marks costs about 60 T-states. */
/* composite_frame's variables: in the variables, not in its code (a build that runs from ROM loses writes into its code) */
static uint16_t cf_delta;
static uint8_t cf_hi;
void composite_frame(void) __naked {
  __asm
    ld   hl,_draw_buf       ; the distance from a map cell to its picture cell
    ld   de,_map_layer
    or   a
    sbc  hl,de
    ld   (_cf_delta),hl
    ld   hl,_dirty
    ld   de,_map_layer      ; the first cell of the row in the map
    ld   b,24
cf_row:
    ld   a,(hl)
    inc  hl
    or   (hl)
    call nz,cf_grp          ; (HL = the high byte of the word)
    inc  hl
    inc  hl
    inc  hl                 ; the next row (dirty_t: map, scr)
    ld   a,e
    add  a,40
    ld   e,a
    jr   nc,cf_nc
    inc  d
cf_nc:
    djnz cf_row
    ld   hl,_map_layer+960
    ld   de,_draw_buf+960
    ld   b,40
cf_hud:
    ld   a,(hl)
    cp   0x20
    jr   z,cf_0
    ld   (de),a
cf_0:
    inc  hl
    inc  de
    djnz cf_hud
    ret

cf_grp:                     ; HL = &dirty[row].map + 1, DE = the row in the map
    push bc
    push de
    push hl
    ld   b,(hl)
    xor  a
    ld   (hl),a
    dec  hl
    ld   c,(hl)
    ld   (hl),a             ; BC = the bits, .map = 0
    inc  hl
    inc  hl                 ; .scr |= the bits
    ld   a,(hl)
    or   c
    ld   (hl),a
    inc  hl
    ld   a,(hl)
    or   b
    ld   (hl),a
    ld   a,b
    ld   (_cf_hi),a
    ld   a,c
    ex   de,hl              ; HL = the row in the map
    push hl
    call cf_byte            ; groups 0-7
    pop  hl
    ld   bc,32
    add  hl,bc
    ld   a,(_cf_hi)
    call cf_byte            ; groups 8-9
    pop  hl
    pop  de
    pop  bc
    ret
cf_byte:                    ; A = bits, HL = the map cells of the first group
    or   a
    ret  z
    ld   bc,4
cf_bit:
    srl  a                  ; carry: this group; zero: none after it
    jr   c,cf_copy
    add  hl,bc              ; (keeps the zero flag)
    jr   nz,cf_bit
    ret
cf_copy:
    push af
    push hl
    ld   de,(_cf_delta)
    add  hl,de
    ex   de,hl
    pop  hl
    ldi
    ldi
    ldi
    ldi                     ; HL on to the next group, BC = 0
    ld   c,4
    pop  af
    jr   nz,cf_bit
    ret
  __endasm;
}

#ifdef PLAT_ASM_MARK
/* mark_tile, mark_blast, mark_rows (core/video.c has them in C): the bits
 * of the groups into the .map word of each row. Arguments as sccz80 pushes
 * them (ASM_ARGS): the last one next to the return address. */
void mark_tile(uint8_t x, uint8_t y) ASM_ARGS __naked {
  (void)x; (void)y;
  __asm
    ld   hl,2
    add  hl,sp
    ld   b,(hl)             ; y
    inc  hl
    inc  hl
    ld   a,(hl)             ; x
    call mk_tbits           ; DE = the groups of x, x+1
    ld   a,b
    ld   c,2
    jr   mk_rows
mk_tbits:                   ; A = x -> DE = grp_bit[x >> 2] | grp_bit[(x + 1) >> 2]
    ld   c,a
    rrca
    and  0x7e
    ld   e,a
    ld   d,0
    ld   hl,_grp_bit
    add  hl,de
    ld   e,(hl)
    inc  hl
    ld   d,(hl)
    ld   a,c
    and  3
    cp   3
    ret  nz                 ; x + 1 in the same group
    ex   de,hl
    ld   d,h
    ld   e,l
    add  hl,hl              ; and the next one
    ld   a,l
    or   e
    ld   e,a
    ld   a,h
    or   d
    ld   d,a
    ret
mk_rows:                    ; A = row, C = rows, DE = bits
    add  a,a
    add  a,a
    ld   l,a
    ld   h,0
    push de
    ld   de,_dirty
    add  hl,de
    pop  de
    ld   b,c
mk_row:
    ld   a,(hl)
    or   e
    ld   (hl),a
    inc  hl
    ld   a,(hl)
    or   d
    ld   (hl),a
    inc  hl
    inc  hl
    inc  hl
    djnz mk_row
    ret
  __endasm;
}

void mark_blast(uint8_t x, uint8_t y) ASM_ARGS __naked {
  (void)x; (void)y;
  __asm
    ld   hl,2
    add  hl,sp
    ld   b,(hl)             ; y
    inc  hl
    inc  hl
    ld   a,(hl)             ; x
    push af
    sub  4
    jr   nc,mb_x0
    xor  a
mb_x0:
    rrca
    and  0x7e
    ld   e,a
    ld   d,0
    ld   hl,_grp_span
    add  hl,de
    ld   e,(hl)
    inc  hl
    ld   d,(hl)             ; DE = the groups of x-4 .. x+5
    ld   a,b
    ld   c,2
    push bc
    call mk_rows            ; rows y, y+1
    pop  bc
    pop  af
    call mk_tbits           ; DE = the groups of x, x+1
    ld   a,b
    sub  4
    jr   nc,mb_y0
    xor  a
mb_y0:
    ld   l,a                ; the first row
    ld   a,b
    add  a,5
    cp   24
    jr   c,mb_y1
    ld   a,23
mb_y1:
    sub  l
    inc  a
    ld   c,a                ; the rows
    ld   a,l
    jr   mk_rows
  __endasm;
}

void mark_rows(uint8_t y, uint8_t n, uint16_t bits) ASM_ARGS __naked {
  (void)y; (void)n; (void)bits;
  __asm
    ld   hl,2
    add  hl,sp
    ld   e,(hl)
    inc  hl
    ld   d,(hl)             ; bits
    inc  hl
    ld   c,(hl)             ; n
    inc  hl
    inc  hl
    ld   a,(hl)             ; y
    jr   mk_rows
  __endasm;
}
#endif

/* dirty_row, for the flushes of the platforms, from their assembly (cpu.h):
 * HL = &dirty[row] -> DE = .map | .scr, .scr = 0, HL = the dirty_t of the
 * next row. The groups a flush has to compare (core/game.h). */
void dirty_row(void) __naked {
  __asm
    ld   e,(hl)
    inc  hl
    ld   d,(hl)
    inc  hl
    ld   a,(hl)
    or   e
    ld   e,a
    xor  a
    ld   (hl),a
    inc  hl
    ld   a,(hl)
    or   d
    ld   d,a
    xor  a
    ld   (hl),a
    inc  hl
    ret
  __endasm;
}

/* State hash byte loop (game.c): hh = rotl16(hh) ^ *p++ + 9E37h, hash_n
 * times. About 50 T per byte. */
void hash_run(void) __naked {
  __asm
    ld   hl,(_hash_ptr)
    ld   bc,(_hash_n)
    ld   de,(_hh)
hr_loop:
    ld   a,b
    or   c
    jr   z,hr_done
    dec  bc
    sla  e                  ; rotate left 16
    rl   d
    jr   nc,hr_nc
    inc  e                  ; bit 0 <- old bit 15 (bit 0 is clear after sla)
hr_nc:
    ld   a,(hl)
    inc  hl
    xor  e
    add  a,0x37             ; + 9E37h
    ld   e,a
    ld   a,d
    adc  a,0x9e
    ld   d,a
    jr   hr_loop
hr_done:
    ld   (_hh),de
    ret
  __endasm;
}

#if defined(OWN_PREDICT) && defined(PLAT_ASM_PREDICT) && defined(PLAT_ASM_MARK)
/* predict_players (core/player.c has it in C, the reference): each local
 * player stepped on a copy over the keys sent (pred_ring from pred_from,
 * pred_n of them) as move_player steps (a run-ahead build calls it, on pp_v
 * as a player record); a step more than pred_owed has sounded sounded (as
 * the C one); a figure that ends elsewhere is moved there in
 * the picture: the agreed cells get back what was under them where the
 * figure still is, the figure drawn at the guess, its groups marked, its drop
 * pose colour dropped (OWN_FIRST: the pose of the newest key that drops a bomb, once); a bonus picked up in the frame not put back (not on
 * the run-ahead build: no room); a bomb of ours at a fire key sent (own_drop). pp_v: 0-1 the player's pred_owed, 2 keys, 3 x, 4 y,
 * 5 the beat (2: the animation bit turns after this frame), 6 anim (a player record's
 * places), 7 the ring column, 8 the steps taken, 9-10 the under pointer, 11 the bit,
 * 12 the newest step's animation (its pitch). */
extern uint8_t under[MAX_PLAYERS * 4], player_flash;   /* (core/player.c) */
static uint8_t pp_v[17];                       /* (13-14: its own_rec; 15: fire, the newest key drops a bomb; 16: the key
                                                  before had fire) */
extern uint8_t pred_owed[MAX_PLAYERS];        /* (core/player.c: the steps sounded ahead) */
#ifdef PLAT_TONE_BUSY_AT
extern uint8_t PLAT_TONE_BUSY_VAR;            /* (the platform's: a tone now would not be heard, or cut one) */
#endif
#ifdef PLAT_RUNAHEAD
uint8_t move_player(player_t *p) ASM_ARGS;
#endif
#ifdef PLAT_RUNAHEAD
extern uint16_t shown, sent_to, heard_to;      /* (core/netplay.c) */
extern uint8_t ra_dropped;
#else
extern uint16_t net_frame;
extern uint8_t ahead;
#endif
/* the step sound (core/player.c step_tone, the reference): its pitch from the animation */
void step_tone(uint8_t anim) __z88dk_fastcall __naked {
  (void)anim;
  __asm
    ld   a,l
    srl  a
    add  a,2
    ld   h,a
    ld   l,0x0a
    push hl                                    ; ((anim >> 1) + 2) << 8 | 0Ah
    ld   l,14
    push hl
    call _plat_tone
    pop  hl
    pop  hl
    ret
  __endasm;
}

void predict_players(void) __naked {
  __asm
#ifdef PLAT_RUNAHEAD
    ld   hl,_ra_dropped
    ld   a,(hl)
    ld   (hl),0
    ld   hl,_net_abort
    or   (hl)
    ret  nz
    ld   a,(_shown)
    ld   b,a
    inc  a
    ld   (_pred_from),a
    ld   a,(_sent_to)
    sub  b
    jp   p,pp_span
    xor  a                                     ; the picture past what was sent (the difference negative, as a byte): nothing ahead (pred_span)
pp_span:
#else
    ld   a,(_net_abort)
    or   a
    ret  nz
    ld   a,(_net_frame)
    ld   (_pred_from),a
    ld   a,(_ahead)
    inc  a
#endif
    ld   (_pred_n),a
#ifdef OWN_FIRST
    ld   a,1
    ld   (_own_ok),a
#endif
    push ix
    ld   ix,_players
    ld   hl,_under
    ld   (_pp_v+9),hl
    ld   hl,_net_table
    ld   a,1
pp_loop:
    ld   (_pp_v+11),a
    ld   a,(ix+0)
    or   a
    jr   z,pp_skip
    ld   a,(ix+8)
    or   a
    jr   nz,pp_skip
    push hl
    call pp_one
    ld   hl,(_pp_v+9)
    ld   de,4
    add  hl,de
    ld   (_pp_v+9),hl
    pop  hl
pp_skip:
    inc  hl
    ld   de,16
    add  ix,de
    ld   a,(_pp_v+11)
    add  a,a
    cp   16
    jr   c,pp_loop
    pop  ix
    ret
pp_one:
    ld   a,(hl)
    ld   de,_pred_owed-_net_table
    add  hl,de
    ld   (_pp_v+0),hl                          ; this player: its pred_owed
    ld   e,a
    rrca
    rrca
    and  0x3f
    ld   hl,_net_slot
    cp   (hl)
    ret  nz
    ld   a,(ix+5)
    cp   6
    ret  nc
    ld   a,e
    and  3
    ld   (_pp_v+7),a
#ifdef OWN_FIRST
    ld   hl,(_pp_v+0)
    ld   de,_pred_owed
    or   a
    sbc  hl,de                                 ; the player
    add  hl,hl
    add  hl,hl
    add  hl,hl
    ld   de,_own_rec
    add  hl,de
    ld   (_pp_v+13),hl
    ld   a,(_own_again)
    or   a
    jr   nz,pp_from
    ld   a,(ix+3)                              ; where the agreed frame has it (own_again: where the last call left it)
    ld   (hl),a
    inc  hl
    ld   a,(ix+4)
    ld   (hl),a
    inc  hl
    ld   a,(_pp_v+11)
    ld   c,a
    ld   a,(_player_flash)
    and  c
    ld   a,(ix+12)
    jr   nz,pp_code
    ld   a,(ix+13)
pp_code:
    ld   (hl),a
    inc  hl
    ex   de,hl
    ld   hl,(_pp_v+9)
    ld   bc,4
    ldir
    ld   hl,(_pp_v+13)
pp_from:
    ld   e,(hl)
    inc  hl
    ld   d,(hl)
    inc  hl
    ld   b,(hl)                                ; its code
    inc  hl
    push hl                                    ; the cells under it
    call pp_cell
    pop  de
    call pp_four                               ; the figure out
    ld   a,(_own_again)
    or   a
    call z,_own_dropped
    ld   a,(_pp_v+11)
    ld   hl,_player_flash
    and  (hl)
    ld   (_pp_v+15),a
#endif
    ld   e,(ix+3)
    ld   d,(ix+4)
    ld   (_pp_v+3),de
    ld   a,(ix+6)
    ld   (_pp_v+6),a
    ld   a,(_pred_n)
    or   a
#ifdef OWN_FIRST
    jp   z,pp_heard                            ; (its record all the same)
#else
    ret  z
#endif
    ld   b,a
    ld   a,(_pred_from)
    ld   c,a
    xor  a
    ld   (_pp_v+8),a                           ; the steps taken
#ifdef OWN_FIRST
    ld   (_pp_v+16),a
#endif
    ld   a,(_tmr_player_anim)                  ; 1: the next frame beats (players_anim_step)
    add  a,a
    ld   (_pp_v+5),a
#ifdef PLAT_RUNAHEAD
pp_step:
#ifdef OWN_FIRST
    call pp_fire
#endif
    push bc
    call pp_key
    ld   (_pp_v+2),a
    ld   hl,_pp_v
    push hl
    call _move_player                          ; -> L: 1 when it stepped
    pop  af
    dec  l
    jr   nz,pp_beat
    pop  bc
    push bc
    ld   a,c                                   ; the frame (its low byte), past heard_to (netplay.c: one
    ld   hl,_heard_to                          ; played aloud already, shown again after a dropped guess,
    sub  (hl)                                  ; is not counted)
    jr   z,pp_beat
    jp   m,pp_beat
    ld   hl,_pp_v+8
    inc  (hl)
    ld   a,(_pp_v+6)
    ld   (_pp_v+12),a
pp_beat:
    ld   hl,_pp_v+5                            ; the animation bit turns on the beat
    ld   a,(hl)
    xor  2
    ld   (hl),a
    xor  2
    inc  hl
    xor  (hl)
    ld   (hl),a
    pop  bc
    inc  c
    djnz pp_step
#else
pp_step:
#ifdef OWN_FIRST
    call pp_fire
#endif
    ld   hl,_pp_v+6
    bit  0,(hl)
    res  0,(hl)
    jr   nz,pp_cont
    push de
    call pp_key
    pop  de
    push de
    bit  1,a
    jr   nz,pp_dn
    bit  3,a
    jr   nz,pp_lf
    bit  2,a
    jr   nz,pp_rt
    rra
    jr   nc,pp_stay
    dec  d
    jr   pp_go
pp_dn:
    inc  d
    jr   pp_go
pp_lf:
    dec  e
    jr   pp_go
pp_rt:
    inc  e
pp_go:
    call pp_cell
    call pp_blk
    jr   z,pp_stay
    inc  hl
    call pp_blk
    jr   z,pp_stay
    call pp_row
    call pp_blk
    jr   z,pp_stay
    inc  hl
    call pp_blk
    jr   z,pp_stay
    pop  af
    ld   hl,_pp_v+6
    set  0,(hl)
    ld   a,(hl)
    ld   (_pp_v+12),a                          ; its pitch
    inc  hl
    inc  hl
    inc  (hl)                                  ; pp_v+8: a step
    jr   pp_cont
pp_stay:
    pop  de
pp_cont:
    ld   hl,_pp_v+5                            ; the animation bit turns on the beat
    ld   a,(hl)
    xor  2
    ld   (hl),a
    xor  2
    inc  hl
    xor  (hl)
    ld   (hl),a
    inc  c
    djnz pp_step
    ld   (_pp_v+3),de
#endif
    ld   hl,(_pp_v+0)                          ; the step sound (player.c pred_owed): more steps than
    ld   a,(_pp_v+8)                           ; sounded, the newest sounded; fewer, those past forgotten
    cp   (hl)
    jr   z,pp_heard
    jr   c,pp_fewer
#ifdef PLAT_TONE_BUSY_AT
    ld   a,(PLAT_TONE_BUSY_AT)                 ; the sound not free: the step waits (player.c)
    or   a
    jr   nz,pp_heard
#endif
    inc  (hl)
    ld   a,(_pp_v+12)
    ld   l,a
    call _step_tone
    jr   pp_heard
pp_fewer:
    ld   (hl),a
pp_heard:
#ifdef OWN_FIRST
    ld   hl,(_pp_v+13)
    ld   de,7
    add  hl,de                                 ; blinked: the key whose pose was shown
    ld   a,(_pp_v+15)
    ld   c,a                                   ; fire
    ld   a,(_pred_from)
    ld   b,a
    ld   a,(_pred_n)
    add  a,b                                   ; names the newest key
    cp   (hl)
    jr   nz,pp_first
    ld   c,0                                   ; shown before the wait and after it: not again
    jr   pp_seen
pp_first:
    ld   b,a
    ld   a,(_own_again)
    or   a
    jr   nz,pp_seen
    or   c
    ld   a,b
    jr   nz,pp_mark
    dec  a                                     ; (none)
pp_mark:
    ld   (hl),a
pp_seen:
    ld   de,-5
    add  hl,de                                 ; its code
    ld   a,(_own_again)
    or   a
    jr   nz,pp_pose                            ; (stays)
    ld   a,(ix+13)
    ld   (hl),a
    ld   a,(_pp_v+11)
    cpl
    ld   de,_player_flash
    ex   de,hl
    and  (hl)
    ld   (hl),a
    ex   de,hl
pp_pose:
    ld   a,c
    or   a
    jr   z,pp_place
    ld   a,(ix+12)
    ld   (hl),a
    ld   a,(_pp_v+11)
    ld   de,_player_flash
    ex   de,hl
    or   (hl)
    ld   (hl),a
    jr   pp_moved
pp_place:
    dec  hl
    ld   d,(hl)
    dec  hl
    ld   e,(hl)
    ld   hl,(_pp_v+3)
    sbc  hl,de                                 ; (no carry: or a above)
    jr   z,pp_draw
pp_moved:
    ld   hl,(_pp_v+0)                          ; its cells for the colours (player.c pred_at, pred_moved)
    ld   de,_pred_at-_pred_owed
    add  hl,de
    ld   de,(_pp_v+3)
    ld   (hl),e
    inc  hl
    inc  hl
    inc  hl
    inc  hl
    ld   (hl),d
    ld   a,(_pp_v+11)
    ld   hl,_pred_moved
    or   (hl)
    ld   (hl),a
pp_draw:
    ld   hl,(_pp_v+13)
    ld   de,(_pp_v+3)
    ld   (hl),e
    inc  hl
    ld   (hl),d
    inc  hl
    ld   b,(hl)
    inc  hl
    push hl                                    ; the cells under it
    call pp_cell
    pop  de
    push bc
    push hl
    ldi
    ldi
    dec  hl
    call pp_row
    ldi
    ldi
    pop  hl
    pop  bc
    ld   de,0
    call pp_four
#else
    ld   de,(_pp_v+3)
    ld   l,(ix+3)
    ld   h,(ix+4)
    or   a
    sbc  hl,de
    ret  z
#ifdef OWN_SHOWN
    ld   hl,(_pp_v+0)                          ; the figure elsewhere: its cells for the blink (player.c pred_at,
    ld   bc,_pred_at-_pred_owed                ; pred_moved)
    add  hl,bc
    ld   (hl),e
    ld   bc,MAX_PLAYERS
    add  hl,bc
    ld   (hl),d
    ld   a,(_pp_v+11)
    ld   hl,_pred_moved
    or   (hl)
    ld   (hl),a
#endif
    ld   a,(_pp_v+11)
    ld   c,a
    ld   hl,_player_flash
    ld   a,(hl)
    and  c
    ld   b,(ix+12)
    jr   nz,pp_code
    ld   b,(ix+13)
pp_code:
    ld   a,c
    cpl
    and  (hl)
    ld   (hl),a
    ld   e,(ix+3)
    ld   d,(ix+4)
    call pp_cell
    ld   de,(_pp_v+9)
    call pp_four
    ld   de,(_pp_v+3)
    call pp_cell
    ld   de,0
    call pp_four
#endif
    ld   a,(_pp_v+3)
    call mk_tbits
    ld   a,(_pp_v+4)
    ld   c,2
    jp   mk_rows
pp_four:
    ld   c,b
    call pp_c1
    inc  hl
    inc  c
    call pp_c1
    ld   a,c
    add  a,15
    ld   c,a
    call pp_row
    call pp_c1
    inc  hl
    inc  c
pp_c1:
    ld   a,d
    or   e
    jr   z,pp_c2
    ld   a,(hl)
    cp   c
    ld   a,(de)
    inc  de
    ret  nz
#ifndef PLAT_RUNAHEAD
    push af
    and  0xee
    cp   C_BONUS_TILE
    jr   nz,pp_c3
    ld   a,(_bonus_present)
    or   a
    jr   nz,pp_c3
    pop  af
    ld   a,C_SPACE
    push af
pp_c3:
    pop  af
#endif
    ld   (hl),a
    ret
pp_c2:
    ld   (hl),c
    ret
pp_row:
    ld   a,l
    add  a,39
    ld   l,a
    ret  nc
    inc  h
    ret
#ifdef OWN_FIRST
pp_fire:                                       ; the fire key of frame C: the bomb shown (own_drop), before the step
    push bc
    push de
    call pp_key
    and  KEY_SPACE
    pop  de
    ld   hl,_pp_v+16
    ld   b,(hl)
    ld   (hl),a
    jr   z,pp_nofire
    inc  b
    dec  b
    jr   nz,pp_dup                             ; the key before too: one read sent twice, one bomb (player.c)
#ifdef PLAT_RUNAHEAD
    ld   de,(_pp_v+3)
#endif
    ld   (_drop_at),de
    push de
    call _own_drop
    pop  de
    ld   a,l
pp_nofire:
    ld   (_pp_v+15),a
pp_dup:
    pop  bc
    ret
#endif
pp_key:
    ld   a,c
    and  PRED_WIN-1
    add  a,a
    add  a,a
    ld   hl,_pp_v+7
    add  a,(hl)
    ld   l,a
    ld   h,0
#ifdef PLAT_RUNAHEAD
    ld   de,_own_keys
#else
    ld   de,_pred_ring
#endif
    add  hl,de
    ld   a,(hl)
    ret
pp_cell:
    push de
    ld   l,d
    ld   h,0
    add  hl,hl
    ld   de,_row_off
    add  hl,de
    ld   a,(hl)
    inc  hl
    ld   h,(hl)
    ld   l,a
    ld   de,_draw_buf
    add  hl,de
    pop  de
    ld   a,e
    add  a,l
    ld   l,a
    ret  nc
    inc  h
    ret
#ifndef PLAT_RUNAHEAD
pp_blk:
    ld   a,(hl)
    cp   0x88
    ret  z
    cp   0x89
    ret  z
    cp   0x80
    ret
#endif
  __endasm;
}
#endif

#ifdef PLAT_ASM_HOLD
/* input_hold (core/input.c): input_last[s] &= input_now(s), input_held[s] |= input_now(s) & ~input_last[s]
 * for the sources 4..1. */
void input_hold(void) __naked {
  __asm
    ld   bc,4               ; C = the source
ih_loop:
    push bc                 ; kept
    push bc                 ; the argument of input_now
    call _input_now         ; -> L
    pop  bc
    pop  bc
    ld   e,l                ; down now
    ld   hl,_input_last
    add  hl,bc
    ld   a,(hl)
    and  e                  ; let go meanwhile: up at the last read from now on
    ld   (hl),a
    cpl
    and  e                  ; and up at the last read
    ld   hl,_input_held
    add  hl,bc
    or   (hl)
    ld   (hl),a
    dec  c
    jr   nz,ih_loop
#ifdef PLAT_HOLD_BREAK
    ld   a,(_title_mode)    ; (the title and the lobby only: in a game fire may be M)
    or   a
    ret  z
    call _plat_break        ; the Spectrum's BREAK, CAPS SHIFT + SPACE: its SPACE is no press,
    ld   a,l                ; held or later in the same wait (CAPS SHIFT let go first): as if
    or   a                  ; SPACE was down at key set A's last read
    ret  z
    ld   hl,_input_held+1
    res  4,(hl)             ; KEY_SPACE
    ld   hl,_input_last+1
    set  4,(hl)
#endif
    ret
  __endasm;
}
#endif

#ifdef PLAT_ASM_TEXT
/* Text into the draw buffer, character by character through a mapping; they
 * run every title and lobby frame. Arguments (p, s): pushed p first (ASM_ARGS),
 * so at entry the stack holds the return address, s, p. */
extern const uint8_t hud_letters[26];

/* print_num5 / print_num4 / print_num2 (core/video.c has them in C): the
 * digits as logical codes 0..9 by subtracting powers of ten. In C, sccz80
 * made 176 + 152 + 64 bytes of them and 0.7 ms a number on the Spectrum. */
void print_num5(uint8_t *p, uint16_t v) ASM_ARGS __naked {   /* 5 digits + the fixed trailing 0 */
  (void)p; (void)v;
  __asm
    call pn_args
    ld   bc,-10000
    call pn_digit
pn_four:
    ld   bc,-1000
    call pn_digit
    ld   bc,-100
    call pn_digit
    ld   bc,-10
    call pn_digit
    ld   a,l                ; the units
    ld   (de),a
    inc  de
    xor  a                  ; the original always shows a trailing 0
    ld   (de),a
    ret
pn_args:                    ; (return, ret to the caller, v, p) -> HL = v, DE = p
    ld   hl,4
    add  hl,sp
    ld   e,(hl)
    inc  hl
    ld   d,(hl)
    inc  hl
    ld   a,(hl)
    inc  hl
    ld   h,(hl)
    ld   l,a
    ex   de,hl
    ret
pn_digit:                   ; HL = the value, BC = -power -> (DE++) = digit, HL = the rest
    ld   a,-1
pn_sub:
    inc  a
    add  hl,bc
    jr   c,pn_sub
    sbc  hl,bc              ; one too many (carry is clear)
    ld   (de),a
    inc  de
    ret
  __endasm;
}

void print_num4(uint8_t *p, uint16_t v) ASM_ARGS __naked {   /* 4 digits (9999 at most) + the trailing 0 */
  (void)p; (void)v;
  __asm
    call pn_args
    push hl
    ld   bc,-10000
    add  hl,bc
    pop  hl
    jr   nc,pn_four
    ld   hl,9999
    jr   pn_four
  __endasm;
}

void print_num2(uint8_t *p, uint8_t v) ASM_ARGS __naked {
  (void)p; (void)v;
  __asm
    call pn_args            ; L = v, DE = p
    ld   a,l
    ld   b,-1
pn_tens:
    inc  b
    sub  10
    jr   nc,pn_tens
    add  a,10
    ex   de,hl
    ld   (hl),b
    inc  hl
    ld   (hl),a
    ret
  __endasm;
}

void print_string(uint8_t *p, const char *s) ASM_ARGS __naked {
  __asm
    pop  bc
    pop  hl
    pop  de
    push de
    push hl
    push bc
ps_l:
    ld   a,(hl)
    or   a
    ret  z
    ld   (de),a
    inc  hl
    inc  de
    jr   ps_l
  __endasm;
}

/* title mode: digits -> 0..9, '-' -> 40h, A-Z and space as they are, else space */
void title_text(uint8_t *p, const char *s) ASM_ARGS __naked {
  __asm
    pop  bc
    pop  hl
    pop  de
    push de
    push hl
    push bc
tt_l:
    ld   a,(hl)
    or   a
    ret  z
    inc  hl
    cp   '0'
    jr   c,tt_n
    cp   '9' + 1
    jr   nc,tt_n
    sub  '0'
    jr   tt_put
tt_n:
    cp   '-'
    jr   nz,tt_a
    ld   a,0x40
    jr   tt_put
tt_a:
    cp   ' '
    jr   z,tt_put
    cp   'A'
    jr   c,tt_sp
    cp   'Z' + 1
    jr   c,tt_put
tt_sp:
    ld   a,0x20
tt_put:
    ld   (de),a
    inc  de
    jr   tt_l
  __endasm;
}

/* title mode, yellow: A-Z -> 60h.., 0-5 -> 7Ah.., 6-9 -> 25h.., '-' -> 29h */
void title_text_hl(uint8_t *p, const char *s) ASM_ARGS __naked {
  __asm
    pop  bc
    pop  hl
    pop  de
    push de
    push hl
    push bc
th_l:
    ld   a,(hl)
    or   a
    ret  z
    inc  hl
    cp   'A'
    jr   c,th_d
    cp   'Z' + 1
    jr   nc,th_sp
    add  a,0x60 - 'A'
    jr   th_put
th_d:
    cp   '-'
    jr   nz,th_d1
    ld   a,0x29
    jr   th_put
th_d1:
    cp   '0'
    jr   c,th_sp
    cp   '5' + 1
    jr   nc,th_d2
    add  a,0x7a - '0'
    jr   th_put
th_d2:
    cp   '9' + 1
    jr   nc,th_sp
    add  a,0x25 - '6'
    jr   th_put
th_sp:
    ld   a,0x20
th_put:
    ld   (de),a
    inc  de
    jr   th_l
  __endasm;
}

/* inverse video: A-L -> 80h.., M-Z -> 8Eh.., 0-9 -> 9Eh.., '-' -> A8h, else A9h */
void title_text_inv(uint8_t *p, const char *s) ASM_ARGS __naked {
  __asm
    pop  bc
    pop  hl
    pop  de
    push de
    push hl
    push bc
ti_l:
    ld   a,(hl)
    or   a
    ret  z
    inc  hl
    ld   c,0xa8
    cp   '-'
    jr   z,ti_c
    ld   c,0xa9
    cp   '0'
    jr   c,ti_c
    cp   '9' + 1
    jr   c,ti_d
    cp   'A'
    jr   c,ti_c
    cp   'Z' + 1
    jr   nc,ti_c
    cp   'M'
    jr   c,ti_a
    add  a,2
ti_a:
    add  a,0x80 - 'A'
    jr   ti_put
ti_d:
    add  a,0x9e - '0'
    jr   ti_put
ti_c:
    ld   a,c
ti_put:
    ld   (de),a
    inc  de
    jr   ti_l
  __endasm;
}

/* greyed out: A-Z -> E0h.., else space */
void title_text_dim(uint8_t *p, const char *s) ASM_ARGS __naked {
  __asm
    pop  bc
    pop  hl
    pop  de
    push de
    push hl
    push bc
td_l:
    ld   a,(hl)
    or   a
    ret  z
    inc  hl
    cp   'A'
    jr   c,td_sp
    cp   'Z' + 1
    jr   nc,td_sp
    add  a,0xe0 - 'A'
    jr   td_put
td_sp:
    ld   a,0x20
td_put:
    ld   (de),a
    inc  de
    jr   td_l
  __endasm;
}

/* game mode: A-Z through hud_letters, digits -> 0..9, else space */
void hud_text(uint8_t *p, const char *s) ASM_ARGS __naked {
  __asm
    pop  bc
    pop  hl
    pop  de
    push de
    push hl
    push bc
hx_l:
    ld   a,(hl)
    or   a
    ret  z
    inc  hl
    cp   '0'
    jr   c,hx_sp
    cp   '9' + 1
    jr   nc,hx_a
    sub  '0'
    jr   hx_put
hx_a:
    cp   'A'
    jr   c,hx_sp
    cp   'Z' + 1
    jr   nc,hx_sp
    push hl
    sub  'A'
    ld   c,a
    ld   b,0
    ld   hl,_hud_letters
    add  hl,bc
    ld   a,(hl)
    pop  hl
    jr   hx_put
hx_sp:
    ld   a,0x20
hx_put:
    ld   (de),a
    inc  de
    jr   hx_l
  __endasm;
}
#endif
