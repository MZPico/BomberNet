/*
 * Sharp MZ-700 (and MZ-800 in MZ-700 mode) hardware layer, inline Z80 asm.
 * Same environment as the MZPico Manager (z88dk, +mz target).
 *
 *   plat_keys_a        direct 8255 keyboard matrix scan (several keys at once)
 *   plat_tone        monitor MSTA (0044h) / MSTP (0047h) with RATIO at 11A1h
 *   flush_screen   diff draw_buf against shadow_vram, translate changed cells
 *                  through game_table / title_table into VRAM D000h / D800h
 */
#include <stdint.h>
#include "game.h"
#include "tables.h"

/* MZ-only helpers of this file */
uint8_t mz_joy800(uint8_t n) ASM_ARGS;                 /* raw read of port F0h/F1h as a key mask */
void mz_joy1x03_measure(void);                /* at the VBLK edge: fill joy_state[] for both sticks */
void mz_wait_vblank(void);                    /* wait for the next VBLK falling edge (8255 PC7) */
void mz_frame_sync(uint16_t ticks) ASM_ARGS;           /* wait until ticks passed since the last sync */
void mz_set_attr(uint8_t x, uint8_t y, uint8_t attr);   /* direct write to the attribute plane */

uint8_t joy_state[2];                         /* MZ-1X03: key masks measured in the frame sync */

/* menu texts */
const char *const plat_joy_names[PLAT_JOY_TYPES] = {"NONE   ", "MZ-800 ", "MZ-1X03"};
static const char *const input_names[6] = {
  "", "CURSOR AND SPACE", "WASD AND E      ", "JOYSTICK 1      ", "JOYSTICK 2      ", "",
};
const char *plat_input_name(uint8_t input) { return input_names[input]; }

uint8_t plat_input_allowed(uint8_t input) {        /* the sticks need a joystick kind */
  return input == INPUT_KBD_A || input == INPUT_KBD_B ||
         (joy_type != JOY_NONE && (input == INPUT_JOY1 || input == INPUT_JOY2));
}
const char *const plat_kbd_a_alt_name = "CURSOR AND CR   ";

/* VRAM attribute of each player's colour: green, yellow, white, blue */
static const uint8_t player_attrs[MAX_PLAYERS] = {0x40, 0x60, 0x70, 0x10};

void plat_player_colour(uint8_t x, uint8_t y, uint8_t player) {
  if (player & PLAYER_FLASH) mz_set_attr(x, y, (player & 3) == 3 ? 0x70 : 0x10);   /* the bombs' blue; white for the blue player */
  else mz_set_attr(x, y, player_attrs[player]);
}

void plat_hud_colour(uint8_t x, uint8_t n, uint8_t player, uint8_t blank) ASM_ARGS {
  (void)blank;
  for (; n; n--, x++) mz_set_attr(x, HUD_ROW, player_attrs[player]);
}

/* a network match: this machine's player's entry, a bar of the player's colour (as paper) with black
 * letters, white on the blue (the status line's codes are all in the first character set: bit 7 0) */
static const uint8_t own_attrs[MAX_PLAYERS] = {0x04, 0x06, 0x07, 0x71};
void plat_hud_own(uint8_t x, uint8_t n, uint8_t player) ASM_ARGS {
  for (; n; n--, x++) mz_set_attr(x, HUD_ROW, own_attrs[player]);
}

/* Frame limiter: 8253 counter 1 runs at 15611 Hz; the original game frame
 * measured 58.6 ms (208k cycles) in play, i.e. 915 ticks. With an MZ-1X03
 * the frame is aligned to every 3rd vblank (60 ms) because the stick pulses
 * can only be timed from the VBLK edge.
 * In a network match every machine keeps the Spectrum's pace, three PAL TV
 * frames (59.9 ms, 935 ticks): in lockstep a faster machine catches up with
 * the slower one and then plays without any margin, so each late packet
 * would stall it. Same-length frames keep the margin on both sides. */
#define FRAME_TICKS 915
#define FRAME_TICKS_NET 935
#define FRAME_TICKS_VBLK 880                  /* then wait for the vblank edge */

void plat_frame_sync(void) {
  if (joy_type == JOY_1X03) {
    mz_frame_sync(FRAME_TICKS_VBLK);
    mz_wait_vblank();
    mz_joy1x03_measure();
  } else {
    mz_frame_sync(net_active ? FRAME_TICKS_NET : FRAME_TICKS);
  }
}

/* Keyboard matrix (from the 1Z-013 key table, bit 7 first per row):
 *   strobe F6h: \ ^ - SPACE 0 9 . ,          -> SPACE = bit 4
 *   strobe F7h: INST DEL UP DOWN RIGHT LEFT ? /  -> UP bit5 DOWN bit4 RIGHT bit3 LEFT bit2
 * Lines read 0 when pressed. */
uint8_t plat_keys_a(void) __naked {
  __asm
    ld   a,0xf7
    ld   (0xe000),a
    nop
    nop
    ld   a,(0xe001)
    ld   b,a
    nop
    ld   a,(0xe001)
    or   b
    cpl                     ; 1 = pressed
    and  0x3c
    rrca
    rrca                    ; UP->bit3 DOWN->bit2 RIGHT->bit1 LEFT->bit0
    ld   c,a
    xor  a
    bit  3,c
    jr   z,mk_1
    or   0x01               ; KEY_UP
mk_1:
    bit  2,c
    jr   z,mk_2
    or   0x02               ; KEY_DOWN
mk_2:
    bit  1,c
    jr   z,mk_3
    or   0x04               ; KEY_RIGHT
mk_3:
    bit  0,c
    jr   z,mk_4
    or   0x08               ; KEY_LEFT
mk_4:
    ld   c,a
    ld   a,(_kbd_alt_fire)
    or   a
    jr   nz,mk_cr
    ld   a,0xf6             ; strobe row 6: SPACE = bit 4
    ld   (0xe000),a
    nop
    nop
    ld   a,(0xe001)
    ld   b,a
    nop
    ld   a,(0xe001)
    or   b
    bit  4,a
    jr   mk_fire
mk_cr:
    ld   a,0xf0             ; strobe row 0: CR = bit 0
    ld   (0xe000),a
    nop
    nop
    ld   a,(0xe001)
    ld   b,a
    nop
    ld   a,(0xe001)
    or   b
    bit  0,a
mk_fire:
    ld   a,c
    jr   nz,mk_5
    or   0x10               ; KEY_SPACE (fire)
mk_5:
    ld   l,a
    ld   h,0
    ret
  __endasm;
}

/* One key for typing a room code or a name: 'A'..'Z', '0'..'9', 8 for DEL,
 * 13 for CR, 1Bh for BREAK, 0 when none. Rows: F4h A..H, F3h I..P, F2h Q..X
 * (bit 7..0), F1h Y (bit 7) Z (bit 6); F5h 1..8 (bit 7..0), F6h 0 (bit 3)
 * and 9 (bit 2); F0h CR = bit 0; F7h DEL = bit 6; F8h BREAK = bit 7. */
uint8_t plat_key_char(void) __naked {
  __asm
    ld   hl,mkl_tab
mkl_row:
    ld   a,(hl)             ; strobe value, 0 = end of table
    or   a
    jr   z,mkl_none
    ld   (0xe000),a
    inc  hl
    ld   b,12               ; ~40 us for the matrix lines to settle (a fresh row)
mkl_settle:
    djnz mkl_settle
    ld   a,(0xe001)
    ld   b,a
    nop
    ld   a,(0xe001)
    or   b
    cpl                     ; 1 = pressed
    and  (hl)               ; keys of interest in this row
    inc  hl
    jr   nz,mkl_hit
    inc  hl
    jr   mkl_row
mkl_hit:
    ld   c,(hl)             ; code of bit 7; bit 6 = +1 ...
mkl_bit:
    rlca
    jr   c,mkl_done
    inc  c
    jr   mkl_bit
mkl_done:
    ld   l,c
    ld   h,0
    ret
mkl_none:
    ld   hl,0
    ret
mkl_tab:
    defb 0xf8,0x80,0x1b     ; BREAK (first: a held key of another row must not hide it)
    defb 0xf4,0xff,65       ; A..H
    defb 0xf3,0xff,73       ; I..P
    defb 0xf2,0xff,81       ; Q..X
    defb 0xf1,0xc0,89       ; Y Z
    defb 0xf5,0xff,49       ; 1..8
    defb 0xf6,0x08,44       ; 0 (bit 3: 44 + 4)
    defb 0xf6,0x04,52       ; 9 (bit 2: 52 + 5)
    defb 0xf0,0x01,6        ; CR -> 13
    defb 0xf7,0x40,7        ; DEL -> 8
    defb 0
  __endasm;
}


/* BREAK: row F8h, bit 7 (as in plat_key_char) */
uint8_t plat_break(void) __naked {
  __asm
    ld   a,0xf8
    ld   (0xe000),a
    ld   b,12               ; let the matrix lines settle
pb_settle:
    djnz pb_settle
    ld   a,(0xe001)
    cpl
    and  0x80
    ld   l,a
    ld   h,0
    ret
  __endasm;
}

/* Keyboard set B: strobe F2h row: Q R S T U V W X (bit 7..0) -> W bit1 = up,
 * S bit5 = down; strobe F4h row: A B C D E F G H -> A bit7 = left, D bit4 =
 * right, E bit3 = fire. */
uint8_t plat_keys_b(void) __naked {
  __asm
    ld   a,0xf2
    ld   (0xe000),a
    nop
    nop
    ld   a,(0xe001)
    ld   b,a
    nop
    ld   a,(0xe001)
    or   b
    cpl
    ld   c,0
    bit  1,a
    jr   z,kb_1
    set  0,c                ; KEY_UP
kb_1:
    bit  5,a
    jr   z,kb_2
    set  1,c                ; KEY_DOWN
kb_2:
    ld   a,0xf4
    ld   (0xe000),a
    nop
    nop
    ld   a,(0xe001)
    ld   b,a
    nop
    ld   a,(0xe001)
    or   b
    cpl
    bit  4,a
    jr   z,kb_3
    set  2,c                ; KEY_RIGHT
kb_3:
    bit  7,a
    jr   z,kb_4
    set  3,c                ; KEY_LEFT
kb_4:
    bit  3,a
    jr   z,kb_5
    set  4,c                ; KEY_SPACE (fire)
kb_5:
    ld   l,c
    ld   h,0
    ret
  __endasm;
}

void mz_set_attr(uint8_t x, uint8_t y, uint8_t attr) {
  *((uint8_t *)0xd800 + row_off[y] + x) = attr;
}

/* ---- joysticks ----
 * MZ-800 / MZ-1500: ports F0h (joy 1) and F1h (joy 2), active low:
 * bit0 up, bit1 down, bit2 left, bit3 right, bit4 fire. The lines are only
 * driven while 8255 port A bit 4 (joy 1) / bit 5 (joy 2) is low (MZ-800
 * Service Manual, 8255 table and 4-7 Joystick; the ROM's @JOYIN writes CFh);
 * keyboard strobes leave them high, so lower the bit around the read. */
uint8_t mz_joy800(uint8_t n) ASM_ARGS __naked {
  __asm
    push iy
    ld   iy,4
    add  iy,sp
    ld   a,(iy+0)
    or   a
    jr   nz,j8_two
    ld   a,0xef             ; PA bit4 low: joy 1
    ld   (0xe000),a
    nop
    nop
    in   a,(0xf0)
    jr   j8_got
j8_two:
    ld   a,0xdf             ; PA bit5 low: joy 2
    ld   (0xe000),a
    nop
    nop
    in   a,(0xf1)
j8_got:
    ld   b,a
    ld   a,0xff
    ld   (0xe000),a         ; lines back to idle
    ld   a,b
    cpl                     ; 1 = active
    ld   c,a
    xor  a
    bit  0,c
    jr   z,j8_1
    or   0x01               ; KEY_UP
j8_1:
    bit  1,c
    jr   z,j8_2
    or   0x02               ; KEY_DOWN
j8_2:
    bit  3,c
    jr   z,j8_3
    or   0x04               ; KEY_RIGHT
j8_3:
    bit  2,c
    jr   z,j8_4
    or   0x08               ; KEY_LEFT
j8_4:
    bit  4,c
    jr   z,j8_5
    or   0x10               ; KEY_SPACE (fire 1)
j8_5:
    ld   l,a
    ld   h,0
    pop  iy
    ret
  __endasm;
}

uint8_t plat_joy(uint8_t n) {
  if (joy_type == JOY_800) return mz_joy800(n);
  if (joy_type == JOY_1X03) return joy_state[n & 1];
  return 0;
}

/* VBLK is 8255 port C bit 7 (E002h): high during display, low in vblank. */
void mz_wait_vblank(void) __naked {
  __asm
wv_disp:
    ld   a,(0xe002)
    bit  7,a
    jr   z,wv_disp          ; still in vblank: wait for display
    ld   a,(0xe008)
    cpl
    ld   (j13_sw),a         ; MZ-1X03 switches (1 = pressed) while VBLK is high
wv_vbl:
    ld   a,(0xe002)
    bit  7,a
    jr   nz,wv_vbl          ; display: wait for the falling edge
    ret
  __endasm;
}

/* MZ-1X03 on E008h bits 1..4 (active low). Call right after the VBLK
 * falling edge: switches were sampled during display, then each axis holds
 * its bit low for 68 + 28*pos T-states (pos 0..255, 128 = centre). The bit
 * is sampled 64 times, about 105 T-states apart (full scale ~7200 T), so the
 * count of low samples is ~pos/3.75: < 22 = left/up, > 46 = right/down.
 * bit1 = X stick 1, bit2 = Y stick 1, bit3 = X stick 2, bit4 = Y stick 2;
 * in display the same bits are SW1/SW2 of stick 1 and SW1/SW2 of stick 2. */
void mz_joy1x03_measure(void) __naked {
  __asm
    push ix
    ld   a,(j13_sw)         ; switches sampled by the display-phase probe below
    ld   ixl,a
    ld   b,64
    ld   c,0                ; low count X1
    ld   d,0                ; Y1
    ld   e,0                ; X2
    ld   h,0                ; Y2
j13_loop:
    ld   a,(0xe008)
    bit  1,a
    jr   nz,j13_a
    inc  c
j13_a:
    bit  2,a
    jr   nz,j13_b
    inc  d
j13_b:
    bit  3,a
    jr   nz,j13_c
    inc  e
j13_c:
    bit  4,a
    jr   nz,j13_d
    inc  h
j13_d:
    djnz j13_loop
    ; stick 1
    ld   a,ixl
    and  0x02               ; SW1 stick 1 -> fire
    ld   l,0
    jr   z,j13_s1f
    ld   l,0x10
j13_s1f:
    ld   a,c
    cp   22
    jr   nc,j13_s1r
    set  3,l                ; KEY_LEFT
    jr   j13_s1y
j13_s1r:
    cp   47
    jr   c,j13_s1y
    set  2,l                ; KEY_RIGHT
j13_s1y:
    ld   a,d
    cp   22
    jr   nc,j13_s1d
    set  0,l                ; KEY_UP
    jr   j13_s1done
j13_s1d:
    cp   47
    jr   c,j13_s1done
    set  1,l                ; KEY_DOWN
j13_s1done:
    ld   a,l
    ld   (_joy_state),a
    ; stick 2
    ld   a,ixl
    and  0x08               ; SW1 stick 2 -> fire
    ld   l,0
    jr   z,j13_s2f
    ld   l,0x10
j13_s2f:
    ld   a,e
    cp   22
    jr   nc,j13_s2r
    set  3,l
    jr   j13_s2y
j13_s2r:
    cp   47
    jr   c,j13_s2y
    set  2,l
j13_s2y:
    ld   a,h
    cp   22
    jr   nc,j13_s2d
    set  0,l
    jr   j13_s2done
j13_s2d:
    cp   47
    jr   c,j13_s2done
    set  1,l
j13_s2done:
    ld   a,l
    ld   (_joy_state+1),a
    pop  ix
    ret
j13_sw:
    defb 0
  __endasm;
}

/* plat_tone(ratio, len): RATIO = ratio and MSTA start the 8253's counter 0
 * on the speaker, as in the original; the original then waited len * 256
 * DJNZ (len * 0.94 ms) for MSTP and the game stood still meanwhile. Here
 * the game goes on: the start is taken from counter 1 (15611 Hz, the frame
 * limiter's), and mz_tones_due stops the tone once len * 14.75 ticks have
 * passed. It is called while the frame limiter waits, in plat_delay and in
 * the network's waits (PLAT_TONES_DUE), so a tone ends within the frame it
 * was due in, however long a late input keeps the frame waiting. A new tone replaces one still
 * sounding (one tone generator). */
uint8_t mz_tone_on;                       /* a tone sounding (plat_config.h PLAT_TONE_BUSY_AT) */
void plat_tone(uint16_t ratio, uint8_t len) ASM_ARGS __naked {
  __asm
    push iy
    ld   iy,4
    add  iy,sp
    ld   l,(iy+2)
    ld   h,(iy+3)
    ld   (0x11a1),hl        ; RATIO
    ld   c,(iy+0)
    push bc
    call 0x0044             ; MSTA
    pop  bc
    ld   l,c                ; length in counter 1 ticks: len * 15 - len / 4
    ld   h,0
    ld   d,h
    ld   e,l
    add  hl,hl
    add  hl,hl
    add  hl,hl
    add  hl,hl
    or   a
    sbc  hl,de
    srl  e
    srl  e
    sbc  hl,de
    ld   (tone_len),hl
    call tone_now
    ld   (tone_start),de
    ld   a,1
    ld   (_mz_tone_on),a
    pop  iy
    ret
; DE = counter 1 now (a down counter)
tone_now:
    ld   a,0x40             ; latch counter 1
    ld   (0xe007),a
    ld   a,(0xe005)
    ld   e,a
    ld   a,(0xe005)
    ld   d,a
    ret
; the tone sounding long enough: MSTP (also as plat_tones_due, in the network waits)
    PUBLIC _plat_tones_due
_plat_tones_due:
mz_tones_due:
    ld   a,(_mz_tone_on)
    or   a
    ret  z
    call tone_now
    ld   hl,(tone_start)
    or   a
    sbc  hl,de              ; ticks since the start
    ld   bc,(tone_len)
    or   a
    sbc  hl,bc
    ret  c
    xor  a
    ld   (_mz_tone_on),a
    jp   0x0047             ; MSTP
tone_start: defw 0
tone_len:   defw 0
  __endasm;
}

/* the original's pause, 5000h turns of 26 T-states (150 ms): now 2D40h turns
 * of 46, with a look at the tone every 256 */
void plat_delay(void) __naked {
  __asm
    ld   hl,0x2d40
md_loop:
    ld   a,l
    or   a
    jr   nz,md_turn
    push hl
    call mz_tones_due
    pop  hl
md_turn:
    dec  hl
    ld   a,h
    or   l
    jr   nz,md_loop
    ret
  __endasm;
}

/* ---- frame limiter on 8253 counter 1 (memory mapped at E005h/E007h) ----
 * Counter 1 is clocked at 15611 Hz. It is programmed as a free-running
 * 16-bit down counter (mode 2, reload 0 = 65536), so elapsed time is a plain
 * 16-bit difference and does not depend on the reload value or on the mode
 * the monitor left it in. (The monitor's clock, fed from this counter, is
 * disturbed; a game does not need it.) */
void plat_init(void) __naked {
  __asm
    ld   a,0x74             ; counter 1, LSB+MSB, mode 2, binary
    ld   (0xe007),a
    xor  a
    ld   (0xe005),a
    ld   (0xe005),a         ; reload 0 = 65536
    ld   hl,0
    ld   (fsync_prev),hl
    ret
  __endasm;
}

/* PLAT_CLOCK (plat_config.h): counter 1 latched and read whole, both bytes
 * (a byte left unread would leave the next reader's order swapped) */
uint8_t mz_clock(void) __naked {
  __asm
    call tone_now           ; DE = counter 1
    ld   a,d
    cpl
    ld   l,a
    ret
  __endasm;
}

/* mz_frame_sync(ticks): elapsed = (prev - now) & 0xffff (down counter); spin until >= ticks */
void mz_frame_sync(uint16_t ticks) ASM_ARGS __naked {
  __asm
    push iy
    ld   iy,4
    add  iy,sp
    ld   c,(iy+0)
    ld   b,(iy+1)
    ld   (fsync_ticks),bc
fsync_loop:
    call mz_tones_due       ; a tone due to end meanwhile
    ld   a,0x40             ; latch counter 1
    ld   (0xe007),a
    ld   a,(0xe005)
    ld   e,a
    ld   a,(0xe005)
    ld   d,a                ; DE = now
    ld   hl,(fsync_prev)
    or   a
    sbc  hl,de              ; HL = prev - now (mod 65536)
    ld   bc,(fsync_ticks)
    or   a
    sbc  hl,bc
    jr   nc,fsync_done
    ld   bc,10              ; HL = elapsed - ticks: more than 10 ticks to go?
    add  hl,bc
    call nc,_input_hold     ; the keys pressed meanwhile (core/input.c), not when the
    jr   fsync_loop         ; frame is about to end (a pass with it is 7.8 ticks)
fsync_done:
    ld   (fsync_prev),de
    pop  iy
    ret
fsync_prev:
    defw 0
fsync_ticks:
    defw 0
  __endasm;
}

/* flush_screen: a changed cell i goes to the screen,
 *   if (a != shadow[i]) { shadow[i] = a; VRAM[i] = table[a].code; VRAM[i+800h] = table[a].attr; }
 * A game frame compares only the groups of four cells marked in dirty[]
 * (core/game.h) and the status row, which it clears; a title frame compares
 * all 1000 cells and clears draw_buf:
 *   a = draw_buf[i]; draw_buf[i] = ' '; ...
 * VRAM address = shadow address + fs_delta (constant), so the hot loop
 * touches only DE (draw), HL (shadow), A and B. Unrolled 8x (1000 = 125 * 8).
 */
void flush_screen(void) __naked {
  __asm
    push ix
    ld   hl,0xd000
    ld   de,_shadow_vram
    or   a
    sbc  hl,de
    ld   (fs_delta),hl
    ld   a,(_title_mode)
    or   a
    jp   z,fs_game
    ld   de,_draw_buf
    ld   hl,_shadow_vram
    ld   b,0x20             ; draw buffer cells are reset to space
    ld   c,125
fs_loop:
    ld   a,(de)
    cp   (hl)
    call nz,fs_put
    ld   a,b
    ld   (de),a
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    call nz,fs_put
    ld   a,b
    ld   (de),a
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    call nz,fs_put
    ld   a,b
    ld   (de),a
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    call nz,fs_put
    ld   a,b
    ld   (de),a
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    call nz,fs_put
    ld   a,b
    ld   (de),a
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    call nz,fs_put
    ld   a,b
    ld   (de),a
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    call nz,fs_put
    ld   a,b
    ld   (de),a
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    call nz,fs_put
    ld   a,b
    ld   (de),a
    inc  hl
    inc  de
    dec  c
    jr   nz,fs_loop
    pop  ix
    ret

fs_game:                    ; rows 0-23: the marked groups
    ld   hl,_dirty
    ld   (fs_dptr),hl
    ld   hl,0
    ld   (fs_off),hl
    ld   c,24
fs_grow:
    ld   hl,(fs_dptr)       ; DE = .map | .scr of the row, .scr = 0
    call _dirty_row
    ld   (fs_dptr),hl
    ld   a,d
    ld   (fs_hi),a
    ld   hl,(fs_off)
    ld   a,e
    call fs_bits            ; groups 0-7
    ld   hl,(fs_off)
    ld   de,32
    add  hl,de
    ld   a,(fs_hi)
    call fs_bits            ; groups 8-9
    ld   hl,(fs_off)
    ld   de,40
    add  hl,de
    ld   (fs_off),hl
    dec  c
    jr   nz,fs_grow
    ld   de,_draw_buf+960   ; the status row, cleared
    ld   hl,_shadow_vram+960
    ld   b,40
fs_hud:
    ld   a,(de)
    cp   (hl)
    call nz,fs_put
    ld   a,0x20
    ld   (de),a
    inc  hl
    inc  de
    djnz fs_hud
    pop  ix
    ret

fs_bits:                    ; A = group bits, HL = the offset of the first group in the grid
    or   a
    ret  z
    srl  a
    jr   nc,fs_bnext
    push af
    push hl
    push bc
    ex   de,hl
    ld   hl,_draw_buf
    add  hl,de
    ex   de,hl              ; DE = draw buffer
    ld   bc,_shadow_vram
    add  hl,bc              ; HL = shadow
    ld   b,4
fs_b4:
    ld   a,(de)
    cp   (hl)
    call nz,fs_put
    inc  hl
    inc  de
    djnz fs_b4
    pop  bc
    pop  hl
    pop  af
fs_bnext:
    inc  hl
    inc  hl
    inc  hl
    inc  hl
    jr   fs_bits

fs_put:                     ; A = logical code, HL = shadow cell (still old)
    ld   (hl),a
    push bc
    push de
    push hl
    ld   e,a
    ld   d,0
    ld   hl,_game_table
    ld   a,(_title_mode)
    or   a
    jr   z,fs_lookup
    ld   hl,_title_table
fs_lookup:
    add  hl,de
    add  hl,de
    push hl
    pop  ix                 ; IX -> (code, attr)
    pop  hl
    push hl
    ld   de,(fs_delta)
    add  hl,de              ; HL = VRAM char address
    ld   a,(ix+0)
    ld   (hl),a
    ld   a,(ix+1)
    ld   de,0x0800
    add  hl,de
    ld   (hl),a             ; attribute plane
    pop  hl
    pop  de
    pop  bc
    ret
fs_delta:
    defw 0
fs_dptr:
    defw 0
fs_off:
    defw 0
fs_hi:
    defb 0
  __endasm;
}

