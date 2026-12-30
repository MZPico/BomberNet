/*
 * MSX platform layer (z88dk, +msx -subtype=msxdos): an MSX-DOS program for
 * an MSX1 with 64 KB (docs/port-msx.md).
 *
 * Screen: SCREEN 2 (the TMS9918's Graphics II), 256 x 192. A logical cell
 * is 6 x 8 pixels as on the Spectrum, so the 40 x 24 field is 240 pixels,
 * centred by 8 on each side; four cells make three 8-pixel columns, a
 * group, redrawn as a whole when one of its cells changed. Every 8-pixel
 * line segment has its own two colours: per pixel line, a segment takes
 * the colour of the cell that has pixels in it there, and where both have,
 * a figure before scenery. The status line is written on the bottom wall,
 * a bar in the wall's colour (PLAT_ROWS 24). VRAM is reached through ports
 * 98h/99h only; the name table holds 0-255 in each third, so the 8 lines
 * of a column are 8 consecutive bytes (row * 256 + column * 8, the
 * colours 2000h above) and a group is 24 of them.
 *
 * The BIOS's interrupt routine stays in charge (MSX-DOS calls it from its
 * handler at 38h, with the BIOS in page 0, as every hook expects): it
 * counts JIFFY, the clock, and raises H.KEYI and H.TIMI, which the disk
 * ROM and a network ROM need (step 2). (An own routine at 38h saved 1-2
 * late frames of 498 on C-BIOS, but called the hooks with RAM in page 0:
 * dropped.) It reads the VDP's status and the PSG's
 * joystick registers and scans the keyboard, so every two-step port
 * access here (a VRAM address, a PSG register, a keyboard row) runs with
 * interrupts off. The wipe after clear_buffers streams its 12 KB with
 * interrupts on (only its address is set with them off: the status read
 * does not move the VRAM address), so that JIFFY keeps counting; an
 * interrupt hook that wrote to the VDP (none does on the MSX1) would
 * break it.
 */
#include <stdint.h>
#include <string.h>
#include "game.h"
#include "tables.h"

/* menu texts: two joystick ports on every MSX; the JOYSTICK row switches them on */
const char *const plat_joy_names[PLAT_JOY_TYPES] = {"NONE    ", "MSX     "};
const char *const plat_kbd_a_alt_name = "CURSOR AND GRAPH";

const char *plat_input_name(uint8_t input) {
  switch (input) {
  case INPUT_KBD_A: return "CURSOR AND SPACE";
  case INPUT_KBD_B: return "WASD AND Q      ";
  case INPUT_JOY1:  return "JOYSTICK 1      ";
  case INPUT_JOY2:  return "JOYSTICK 2      ";
  }
  return "";
}

uint8_t plat_input_allowed(uint8_t input) {
  if (input == INPUT_JOY1 || input == INPUT_JOY2) return joy_type != JOY_NONE;
  return input == INPUT_KBD_A || input == INPUT_KBD_B;
}

/* The game never prints through the C library; the start-up code would link
 * its console driver anyway, so it is redirected to nothing. */
void msx_no_console_stub(void) __naked {
  __asm
    PUBLIC msx_no_console
msx_no_console:
    ret
  __endasm;
}

#define JIFFY_LO (*(volatile uint8_t *)0xfc9e)    /* the BIOS's TV frame count (PLAT_CLOCK16's low byte) */
uint16_t msx_ticks_10s = 500;                    /* PLAT_CLOCK16_10S: 600 at 60 Hz */
static uint8_t hz60;                             /* the BIOS says 60 Hz (002Bh bit 7 clear) */

/* ---- keyboard: one row of the matrix (0 = pressed) ----
 * PPI port C (AAh) bits 3..0 select the row, port B (A9h) reads it. */
static uint8_t row(uint8_t r) __z88dk_fastcall __naked {
  (void)r;
  __asm
    di
    in   a,(0xaa)
    and  0xf0
    or   l
    out  (0xaa),a
    in   a,(0xa9)
    ei
    ld   l,a
    ret
  __endasm;
}

/* Matrix (international): row 2 bit 6 A; row 3 C D E F G H I J; row 4 K L M N
 * O P Q R; row 5 S T U V W X Y Z; row 6 bit 2 GRAPH; row 7 bit 2 ESC, bit 5
 * BS, bit 7 RETURN; row 8 SPACE HOME INS DEL LEFT UP DOWN RIGHT. */
uint8_t plat_keys_a(void) {               /* cursor keys and SPACE (or GRAPH) */
  uint8_t k = 0, r = row(8);
  if (!(r & 0x20)) k |= KEY_UP;
  if (!(r & 0x40)) k |= KEY_DOWN;
  if (!(r & 0x10)) k |= KEY_LEFT;
  if (!(r & 0x80)) k |= KEY_RIGHT;
  if (kbd_alt_fire ? !(row(6) & 0x04) : !(r & 0x01)) k |= KEY_SPACE;
  return k;
}

uint8_t plat_keys_b(void) {               /* W A S D and Q */
  uint8_t k = 0, r = row(5);
  if (!(r & 0x10)) k |= KEY_UP;
  if (!(r & 0x01)) k |= KEY_DOWN;
  if (!(row(2) & 0x40)) k |= KEY_LEFT;
  if (!(row(3) & 0x02)) k |= KEY_RIGHT;
  if (!(row(4) & 0x40)) k |= KEY_SPACE;
  return k;
}

/* a joystick port through the PSG: register 15 selects the port (bit 6) with
 * pins 6 and 7 high, register 14 reads it (0 = active): up, down, left,
 * right, trigger A, trigger B */
static uint8_t stick(uint8_t n) __z88dk_fastcall __naked {
  (void)n;
  __asm
    di
    ld   a,15
    out  (0xa0),a
    in   a,(0xa2)
    bit  0,l                ; (as the BIOS s GTSTCK: bit 6 the port, bits 4 and 5 pin 8 of
    jr   nz,st_2            ; ports 1 and 2, bits 0-1 and 2-3 their pins 6 and 7)
    and  0xaf               ; port 1: bit 6 and its pin 8 low, its pins 6 and 7 high
    or   0x03
    jr   st_w
st_2:
    and  0xdf               ; port 2: its pin 8 low; bit 6 and its pins 6 and 7 high
    or   0x4c
st_w:
    out  (0xa1),a
    ld   a,14
    out  (0xa0),a
    in   a,(0xa2)
    ei
    ld   l,a
    ret
  __endasm;
}

uint8_t plat_joy(uint8_t n) {             /* either trigger fires */
  uint8_t k = 0, r;
  if (joy_type == JOY_NONE) return 0;
  r = stick(n);
  if (!(r & 0x01)) k |= KEY_UP;
  if (!(r & 0x02)) k |= KEY_DOWN;
  if (!(r & 0x04)) k |= KEY_LEFT;
  if (!(r & 0x08)) k |= KEY_RIGHT;
  if ((r & 0x30) != 0x30) k |= KEY_SPACE;
  return k;
}

/* text entry: letters, BS = delete, RETURN = 13, ESC = cancel */
uint8_t plat_key_char(void) {
  uint8_t r, bit, c = 'A' - 6;                    /* row 2 bit 6 is A */
  r = row(7);
  if (!(r & 0x04)) return 0x1b;
  if (!(r & 0x20)) return 8;
  if (!(r & 0x80)) return 13;
  for (r = 2; r < 6; r++) {
    uint8_t m = row(r);
    for (bit = 0; bit < 8; bit++, c++)
      if (c >= 'A' && !(m & (1 << bit))) return c;
  }
  return 0;
}

uint8_t plat_break(void) {                 /* ESC */
  return !(row(7) & 0x04);
}

/* ---- the PSG ---- */
static uint8_t psg_reg, psg_val;

static void psg_write(void) __naked {
  __asm
    di
    ld   a,(_psg_reg)
    out  (0xa0),a
    ld   a,(_psg_val)
    out  (0xa1),a
    ei
    ret
  __endasm;
}

static void psg(uint8_t reg, uint8_t val) { psg_reg = reg; psg_val = val; psg_write(); }

/* ---- sound: the MZ's tones on the PSG, the game running on ----
 * MZ: frequency = 1108400 / ratio for len * 0.94 ms. PSG (1.7898 MHz):
 * period = 1789773 / (16 * frequency) = ratio * 0.1009. A channel per kind,
 * as on the 128K Spectrum and the CPC: len 14 (steps, menus) on A, 12
 * (bombs) on B, the rest on C. A tone ends at the first look at JIFFY after
 * its time (the frame sync's and plat_delay's waits, and the network's:
 * PLAT_TONES_DUE). The prediction's step sound needs no wait (no
 * PLAT_TONE_BUSY): on A it can only cut another player's step. */
static uint8_t tone_on, tone_end[3];             /* channels sounding (bits), the JIFFY each ends at */

void plat_tones_due(void) {
  static uint8_t ch;
  if (!tone_on) return;
  for (ch = 0; ch < 3; ch++)
    if ((tone_on & (1 << ch)) && (int8_t)(JIFFY_LO - tone_end[ch]) >= 0) {
      psg(8 + ch, 0);
      tone_on &= (uint8_t)~(1 << ch);
    }
}

void plat_tone(uint16_t ratio, uint8_t len) ASM_ARGS {
  static uint16_t period;
  static uint8_t ch, wait;
  period = (ratio >> 4) + (ratio >> 5) + (ratio >> 8) + (ratio >> 9);
  wait = (uint8_t)(((uint16_t)len * (hz60 ? 14 : 12)) >> 8);   /* len * 0.94 ms in TV frames: 20 or 16.7 ms */
  ch = len == 14 ? 0 : len == 12 ? 1 : 2;
  psg(ch * 2, (uint8_t)period);
  psg(ch * 2 + 1, (uint8_t)(period >> 8) & 0x0f);
  psg(7, 0xb8);                    /* the three tones, no noise; port B out, port A in (the joysticks) */
  psg(8 + ch, 12);
  tone_end[ch] = (uint8_t)(JIFFY_LO + wait + 1);
  tone_on |= (uint8_t)(1 << ch);
}

/* ---- time ----
 * A game frame is 60 ms: three TV frames at 50 Hz; at 60 Hz 3.6, the 256ths
 * of a TV frame carried (153 a game frame) and a TV frame more where they
 * carry: 4,3,4,3,4... as on the Next (c/platform/zx/plat_zx.c). */
static uint8_t last_tick, tv_need = 3, tv_acc;

void plat_frame_sync(void) {
  do { plat_tones_due(); input_hold(); }           /* (keys pressed meanwhile: core/input.c; also after a late */
  while ((uint8_t)(JIFFY_LO - last_tick) < tv_need);   /* frame, which does not wait: the lobby's after a match) */
  plat_tones_due();
  last_tick = JIFFY_LO;
  if (hz60) {
    uint8_t a = tv_acc;
    tv_acc += 153;
    tv_need = tv_acc < a ? 4 : 3;
  }
}

void plat_delay(void) {                    /* one TV frame */
  uint8_t t = JIFFY_LO;
  while (JIFFY_LO == t) plat_tones_due();
  plat_tones_due();
}

/* ---- VDP ---- */
static uint16_t vp_addr;
static uint8_t vp_val, vp_n;

/* vp_n bytes of vp_val from VRAM address vp_addr (n = 0: 256) */
static void vfill(void) __naked {
  __asm
    ld   hl,(_vp_addr)
    di
    ld   a,l
    out  (0x99),a
    ld   a,h
    or   0x40
    out  (0x99),a
    ld   a,(_vp_n)
    ld   b,a
    ld   a,(_vp_val)
vf_l:
    out  (0x98),a           ; 31 T-states a byte: the TMS9918 needs 29 in the active display
    nop
    djnz vf_l
    ei
    ret
  __endasm;
}

static uint8_t vr_reg, vr_val;

static void vdp_reg_write(void) __naked {
  __asm
    di
    ld   a,(_vr_val)
    out  (0x99),a
    ld   a,(_vr_reg)
    or   0x80
    out  (0x99),a
    ei
    ret
  __endasm;
}

static void vdp_reg(uint8_t reg, uint8_t val) { vr_reg = reg; vr_val = val; vdp_reg_write(); }

/* the name table: 0-255 in each third */
static void vdp_names(void) __naked {
  __asm
    di
    xor  a
    out  (0x99),a
    ld   a,0x58             ; 1800h, write
    out  (0x99),a
    ld   c,3
vn_third:
    xor  a
vn_l:
    out  (0x98),a
    nop
    inc  a
    jr   nz,vn_l
    dec  c
    jr   nz,vn_third
    ei
    ret
  __endasm;
}

static void vfill_big(uint16_t addr, uint8_t val, uint8_t pages) {   /* pages x 256 bytes */
  for (; pages; pages--, addr += 256) { vp_addr = addr; vp_val = val; vp_n = 0; vfill(); }
}

/* player colours: light green, light yellow, white, light blue; with
 * PLAYER_FLASH the bombs' light blue, white for the blue player */
static const uint8_t player_ink[MAX_PLAYERS] = {3, 11, 15, 5};
static const uint8_t flash_ink[8] = {3, 11, 15, 5, 5, 5, 5, 15};
uint8_t msx_wall, msx_bar;                 /* the wall's ink, and the bar: black on it */
uint8_t fm_blank;                          /* the colour byte of a blank cell */

static uint8_t rdslt_bios_2b(void) __naked {   /* the main BIOS's byte at 002Bh (page 0 is RAM under MSX-DOS) */
  __asm
    ld   a,(0xfcc1)         ; EXPTBL: the main BIOS s slot
    ld   hl,0x002b
    call 0x000c             ; RDSLT (MSX-DOS keeps the entry in page 0)
    ei
    ld   l,a
    ret
  __endasm;
}

/* MSX-DOS's TPA ends where the BDOS starts ((0006h): D606h on an MSX1 with one
 * drive, lower with more drives, MSX-DOS 2 or Nextor's partitions); the stack
 * grows down from there towards the variables: under 1 KB between them (the
 * game's stack is a few hundred bytes deep in a network match) and the game
 * says so and goes back to DOS rather than overwrite its variables.
 * What is free between the variables and that 1 KB is the flush's cache of
 * composed groups (fm_cache: 64 bytes an entry, 64 of them when 4 KB are
 * there, which is while the program ends 1400h or more under the BDOS:
 * by about C200h with the BDOS at D606h, sooner with a lower one; else
 * 32, 16 .. 1): the program's own bytes are not spent on it. */
static uint16_t fm_cache;                  /* the cache: after the variables */
static uint8_t fm_cmask;                    /* its entries - 1 (a power of two) */
static void tpa_check(void) __naked {
  __asm
    EXTERN __BSS_END_tail
    ld   hl,__BSS_END_tail
    ld   (_fm_cache),hl
#ifdef MSX_TPA_TEST
    ld   hl,MSX_TPA_TEST    ; (a test: as with the BDOS there, a small cache)
#else
    ld   hl,(0x0006)
#endif
    ld   de,__BSS_END_tail+1024+64
    or   a
    sbc  hl,de
    jr   c,tc_low
    ld   de,64              ; HL: the bytes past one entry
    add  hl,de
    ld   a,h                ; entries: the bytes / 64, 64 at most, down to a power of two
    cp   0x10
    ld   a,63
    jr   nc,tc_set          ; 4 KB or more
    add  hl,hl
    add  hl,hl              ; H = the bytes / 64 (1 .. 63)
    ld   a,h
    ld   b,0x20             ; the highest bit set in it
tc_bit:
    cp   b
    jr   nc,tc_pow
    srl  b
    jr   tc_bit
tc_pow:
    ld   a,b
    dec  a
tc_set:
    ld   (_fm_cmask),a
    ret
tc_low:
    ld   hl,tc_msg          ; a character at a time (BDOS 2): the string is in page 1, where MSX-DOS 1 has
tc_chr:                     ; its disk ROM while a BDOS call runs, and function 9 printed the ROM
    ld   a,(hl)
    cp   0x24
    jp   z,0
    push hl
    ld   e,a
    ld   c,2
    call 5
    pop  hl
    inc  hl
    jr   tc_chr
tc_msg:
    defm "BomberNet needs about 1 KB more memory below the BDOS (fewer drives or partitions)."
    defb 13,10,0x24
  __endasm;
}

void plat_init(void) {
  tpa_check();
  *(volatile uint8_t *)0xf3db = 0;         /* CLIKSW: no key click */
  hz60 = !(rdslt_bios_2b() & 0x80);
  if (hz60) msx_ticks_10s = 600;
  msx_wall = msx_game_tab[4 * C_WALL] >> 4;
  msx_bar = 0x10 | msx_wall;
  fm_blank = msx_game_tab[4 * C_SPACE];
  /* SCREEN 2: display off while VRAM is set up; patterns 0000h, names 1800h,
   * sprite attributes 1B00h (none shown), colours 2000h, sprite patterns
   * 3800h, black border */
  vdp_reg(1, 0x80);
  vdp_reg(0, 0x02);
  vdp_reg(2, 0x06);
  vdp_reg(3, 0xff);
  vdp_reg(4, 0x03);
  vdp_reg(5, 0x36);
  vdp_reg(6, 0x07);
  vdp_reg(7, 0x01);
  vfill_big(0x0000, 0, 24);
  vfill_big(0x2000, fm_blank, 24);
  vdp_names();
  vp_addr = 0x1b00; vp_val = 0xd0; vp_n = 128; vfill();   /* Y = D0h: no sprites from the first on */
  vdp_reg(1, 0xe0);                        /* 16 KB, display on, interrupts on, 8 x 8 sprites */
  psg(7, 0xb8);
  psg(8, 0); psg(9, 0); psg(10, 0);
}

/* VRAM colour address of the 8 lines of byte column c (0-31) in text row r */
#define COLOUR_AT(r, c) (0x2000 + ((uint16_t)(r) << 8) + ((uint16_t)(c) << 3))

/* after the flush: the cell in the player's colour, where its pixels are.
 * Its 6 pixels lie in one or two byte columns; in each, the lines where it
 * has pixels get the colour (read, changed, written back: the other lines
 * keep theirs). */
static uint8_t pc_m[16], pc_buf[8], *pc_mp, *pc_g, pc_s;   /* pc_m: the lines' pixels in the first column, then the second's */

static void pc_masks(void) __naked {          /* pc_m: the 8 lines of the glyph at pc_g shifted right by pc_s */
  __asm
    ld   hl,(_pc_g)
    ld   de,_pc_m
    ld   c,8
pm_l:
    ld   a,(hl)
    inc  hl
    push hl
    ld   h,a                ; H:L = glyph:0 shifted right pc_s times
    ld   l,0
    ld   a,(_pc_s)
    or   a
    jr   z,pm_d
    ld   b,a
pm_s:
    srl  h
    rr   l
    djnz pm_s
pm_d:
    ld   a,h
    ld   (de),a
    push de
    ld   a,e
    add  a,8                ; the second column s
    ld   e,a
    jr   nc,pm_n
    inc  d
pm_n:
    ld   a,l
    ld   (de),a
    pop  de
    inc  de
    pop  hl
    dec  c
    jr   nz,pm_l
    ret
  __endasm;
}

static void col_rmw(void) __naked {           /* the 8 colour bytes at vp_addr: vp_val where pc_mp[line] */
  __asm
    ld   hl,(_vp_addr)
    di
    ld   a,l
    out  (0x99),a
    ld   a,h
    and  0x3f               ; read
    out  (0x99),a
    ld   hl,_pc_buf
    ld   b,8
    nop
cr_r:
    in   a,(0x98)
    ld   (hl),a
    inc  hl
    djnz cr_r
    ld   hl,_pc_buf
    ld   de,(_pc_mp)
    ld   b,8
    ld   a,(_vp_val)
    ld   c,a
cr_m:
    ld   a,(de)
    or   a
    jr   z,cr_k
    ld   (hl),c
cr_k:
    inc  hl
    inc  de
    djnz cr_m
    ld   hl,(_vp_addr)
    ld   a,l
    out  (0x99),a
    ld   a,h
    or   0x40
    out  (0x99),a
    ld   hl,_pc_buf
    ld   bc,0x0898
cr_w:
    outi
    jp   nz,cr_w
    ei
    ret
  __endasm;
}

/* the colour plat_player_colour gave each cell, 0 none: the flush forgets a
 * group's when it draws it, the wipe all of them; a cell that shows it still
 * is left alone (a dead player stands in its colour every frame) */
uint8_t msx_pcol[960];

void plat_player_colour(uint8_t x, uint8_t y, uint8_t player) {
  static uint8_t s, *pc;
  if (y >= PLAT_ROWS) return;
  pc = msx_pcol + row_off[y] + x;
  if (*pc == flash_ink[player]) return;
  *pc = flash_ink[player];
  s = (uint8_t)(x * 6);
  vp_addr = COLOUR_AT(y, (s >> 3) + 1);           /* the field starts at byte column 1 */
  s &= 7;                                         /* 0, 2, 4 or 6 */
  pc_g = (uint8_t *)msx_glyphs + ((uint16_t)msx_game_tab[4 * shadow_vram[row_off[y] + x] + 2] << 3);
  pc_s = s;
  vp_val = (uint8_t)(flash_ink[player] << 4 | 1);
  pc_masks();
  pc_mp = pc_m; col_rmw();
  if (s > 2) { vp_addr += 8; pc_mp = pc_m + 8; col_rmw(); }   /* (at 0 and 2 the 6 pixels end in the first column) */
}

/* after the flush: status-line cells in the player's colour on the bar. A
 * byte column holds parts of two 6-pixel cells, so the cells are coloured
 * only when the columns they share hold nothing else (as on the Spectrum:
 * in the 3-4 player line the icon shares one with the score, which stays
 * black). */
void plat_hud_colour(uint8_t x, uint8_t n, uint8_t player, uint8_t blank) ASM_ARGS {
  uint8_t px = (uint8_t)(x * 6), pe = (uint8_t)((uint8_t)(x + n) * 6 - 1);
  if ((px & 7) && !(blank & 1)) return;
  if ((pe & 7) != 7 && !(blank & 2)) return;
  vp_addr = COLOUR_AT(PLAT_ROWS - 1, (px >> 3) + 1);
  vp_val = (uint8_t)(player_ink[player] << 4 | msx_wall);
  vp_n = (uint8_t)(((pe >> 3) - (px >> 3) + 1) << 3);
  vfill();
}

/* after the flush, a network match: this machine's player's entry on the
 * status line, black on a bar of the player's colour; the cells beside it
 * are blank (platform.h) */
void plat_hud_own(uint8_t x, uint8_t n, uint8_t player) ASM_ARGS {
  uint8_t px = (uint8_t)(x * 6), pe = (uint8_t)((uint8_t)(x + n) * 6 - 1);
  vp_addr = COLOUR_AT(PLAT_ROWS - 1, (px >> 3) + 1);
  vp_val = (uint8_t)(0x10 | player_ink[player]);
  vp_n = (uint8_t)(((pe >> 3) - (px >> 3) + 1) << 3);
  vfill();
}

/* ---- flush_screen: draw_buf -> screen, groups of four cells ----
 * A game frame compares only the groups marked in dirty[] (core/game.h)
 * and row 23 (the bar, when the status line has anything), and clears row
 * 24; a title frame compares all of them and clears draw_buf. After
 * clear_buffers the screen is wiped (12 KB through the port, about 110 ms)
 * and only what is not blank is drawn. */
static uint8_t fm_bar, fm_isbar, fm_fast;   /* fm_fast: the display off for a screen drawn anew */
static uint16_t fm_tab, fm_dptr, fm_off, fm_delta, fm_src, fm_shd, fm_vaddr;
static uint8_t fm_g[4];                    /* the four cells' glyphs */
static uint16_t fm_pm, fm_po, fm_im, fm_io;  /* the bar's column: the parts and the infos of its main and other cell */
static uint8_t fm_info[8];                 /* per cell: colour, flags (bit 7 figure, bit 0 paper not black) */
static uint8_t fm_buf[48];                 /* the group's 24 pattern bytes, then its 24 colour bytes, in VRAM order */
static uint8_t fm_cc[15];                  /* per column: what decides its colour line by line (fm_prep) */
static uint16_t fm_out, fm_lasttab;        /* where the group is composed (fm_buf or a cache entry); the tables of the cache */
/* Groups already composed, by their four cells: a playfield has about 20
 * distinct groups and repeats them (the Spectrum's cache, there of the
 * screen bytes; here of the composed 48 bytes, kept until the tables
 * change). Entries of 64 bytes: valid, the 4 cells, 3 spare, 48 bytes; 64
 * of them where the memory is (tpa_check: fm_cache, fm_cmask). Not for the
 * bar's row: its colours differ. */
uint8_t msx_groups;                        /* groups drawn (measurements) */

void flush_screen(void) __naked {
  __asm
    push ix
    push iy
    xor  a                  ; the status line (row 24), when it has anything, is drawn on row 23
    ld   (_fm_bar),a
    ld   hl,_draw_buf+960
    ld   b,40
    ld   a,0x20
fm_any:
    cp   (hl)
    jr   nz,fm_status
    inc  hl
    djnz fm_any
    jr   fm_scan
fm_status:
    ld   a,1
    ld   (_fm_bar),a
fm_scan:
    ld   hl,_msx_game_tab
    ld   a,(_title_mode)
    or   a
    jr   z,fm_t
    ld   hl,_msx_title_tab
fm_t:
    ld   (_fm_tab),hl
    ld   de,(_fm_lasttab)   ; other tables: the cache is empty
    or   a
    sbc  hl,de
    jr   z,fm_tsame
    ld   hl,(_fm_tab)
    ld   (_fm_lasttab),hl
    ld   hl,(_fm_cache)
    ld   de,64
    ld   a,(_fm_cmask)
    inc  a
    ld   b,a
fm_cclr:
    ld   (hl),0
    add  hl,de
    djnz fm_cclr
fm_tsame:
    ld   a,(_screen_cleared)
    or   a
    jr   z,fm_rows0
    xor  a
    ld   (_screen_cleared),a
    di                      ; the display off until the flush s end: the screen is drawn anew, and the VDP
    ld   a,0xa0             ; takes a byte every 2 us instead of 8 (fm_fast: the wipe, the groups)
    out  (0x99),a
    ld   a,0x81
    out  (0x99),a
    ei
    ld   b,40               ; (it takes effect within a scan line: until then the 8 us apply)
fm_blw:
    djnz fm_blw
    ld   a,1
    ld   (_fm_fast),a
    call fm_wipe
    ld   hl,_msx_pcol       ; no player colours
    ld   de,_msx_pcol+1
    ld   bc,959
    ld   (hl),0
    ldir
    ld   hl,_shadow_vram    ; the screen shows blanks: rows 0-22 (row 23 is always compared)
    ld   de,_shadow_vram+1
    ld   bc,919
    ld   (hl),0x20
    ldir
fm_rows0:
    ld   hl,_dirty
    ld   (_fm_dptr),hl
    ld   hl,_shadow_vram
    ld   (_fm_off),hl       ; (the shadow of the row)
    ld   hl,_draw_buf-_shadow_vram
    ld   (_fm_delta),hl     ; draw buffer = shadow + delta (row 23 under the bar: + 40)
    ld   c,24               ; rows left (row = 24 - C)
fm_row:
    ld   hl,(_fm_dptr)      ; DE = .map | .scr of the row, .scr = 0 (dirty_row, inline)
    ld   e,(hl)
    inc  hl
    ld   d,(hl)
    inc  hl
    ld   a,(hl)
    or   e
    ld   e,a
    ld   (hl),0
    inc  hl
    ld   a,(hl)
    or   d
    ld   d,a
    ld   (hl),0
    inc  hl
    ld   (_fm_dptr),hl
    ld   a,(_title_mode)
    or   a
    jr   z,fm_mask
    bit  0,c
    jr   nz,fm_tall
    push bc                 ; a title frame: every second row, the keys pressed meanwhile
    call _input_hold
    pop  bc
fm_tall:
    ld   de,0x3ff
fm_mask:
    ld   a,c
    dec  a
    jr   nz,fm_rsrc
    ld   de,0x3ff           ; row 23: all of it, from row 24 under the bar
    ld   a,(_fm_bar)
    or   a
    jr   z,fm_rsrc
    ld   (_fm_isbar),a
    ld   hl,_draw_buf+40-_shadow_vram
    ld   (_fm_delta),hl
fm_rsrc:
    ld   a,d
    or   e
    jr   z,fm_next          ; no group of the row to compare
    ld   hl,(_fm_off)
    ld   b,0                ; the group
fm_g:
    srl  d
    rr   e
    call c,fm_cmp
    ld   a,d
    or   e
    jr   z,fm_next
    inc  hl
    inc  hl
    inc  hl
    inc  hl
    inc  b
    jr   fm_g
fm_next:
    ld   hl,(_fm_off)
    ld   de,40
    add  hl,de
    ld   (_fm_off),hl
    dec  c
    jr   nz,fm_row
    xor  a
    ld   (_fm_isbar),a

    ld   a,(_title_mode)
    or   a
    ld   hl,_draw_buf+960   ; a game frame: only the status row is cleared,
    ld   de,_draw_buf+961   ; the playfield starts the next frame (platform.h)
    ld   bc,39
    jr   z,fm_clr
    ld   hl,_draw_buf       ; a title frame starts empty
    ld   de,_draw_buf+1
    ld   bc,999
fm_clr:
    ld   (hl),0x20
    ldir
    ld   a,(_fm_fast)
    or   a
    jr   z,fm_shown
    xor  a
    ld   (_fm_fast),a
    di                      ; the display on again
    ld   a,0xe0
    out  (0x99),a
    ld   a,0x81
    out  (0x99),a
    ei
fm_shown:
    PUBLIC _msx_flush_end       ; (tools/replay_msx.py times the flush to here)
_msx_flush_end:
    pop  iy
    pop  ix
    ret

; HL = the shadow of group B of row 24 - C: compared with the draw buffer, drawn
; when it differs. Keeps BC, DE, HL.
fm_cmp:
    push hl
    push de
    ld   de,(_fm_delta)
    ex   de,hl
    add  hl,de
    ex   de,hl              ; DE = draw buffer, HL = shadow
    ld   a,(de)
    cp   (hl)
    jr   nz,fc_chg
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    jr   nz,fc_chg
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    jr   nz,fc_chg
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    jr   nz,fc_chg
    pop  de
    pop  hl
    ret
fc_chg:
    pop  de
    pop  hl
    push hl
    push de
    push bc
    ld   (_fm_shd),hl
    ld   de,(_fm_delta)
    add  hl,de
    ld   (_fm_src),hl
    ld   a,b                ; its first byte column: 1 + 3 * group
    add  a,a
    add  a,b
    inc  a
    add  a,a
    add  a,a
    add  a,a
    ld   l,a
    ld   a,24
    sub  c                  ; row
    ld   h,a                ; VRAM: row * 256 + column * 8
    ld   (_fm_vaddr),hl
    call fm_group
    pop  bc
    pop  de
    pop  hl
    ret

; one group: the four cells at (fm_src) -> shadow and screen
    PUBLIC fm_group, fg_send, fm_out24, fm_scan, fm_rows0, fg_miss, fg_new, fm_cmp, fm_row, fm_prep, fg_col
fm_group:
    ld   hl,_msx_groups
    inc  (hl)
    ld   hl,(_fm_shd)       ; its cells lose a player colour
    ld   de,_msx_pcol-_shadow_vram
    add  hl,de
    xor  a
    ld   (hl),a
    inc  hl
    ld   (hl),a
    inc  hl
    ld   (hl),a
    inc  hl
    ld   (hl),a
    ld   hl,(_fm_src)
    ld   de,(_fm_shd)
    ld   bc,4
    ldir
    ld   hl,_fm_buf
    ld   (_fm_out),hl
    ld   a,(_fm_isbar)
    or   a
    jr   nz,fg_new
    ld   hl,(_fm_src)       ; hash: c0 ^ c1 ^ c2 rotated 3 right ^ c3 rotated 1 left, 6 bits (the Spectrum s, a bit more)
    ld   a,(hl)
    inc  hl
    xor  (hl)
    inc  hl
    ld   c,(hl)
    rrc  c
    rrc  c
    rrc  c
    xor  c
    inc  hl
    ld   c,(hl)
    rlc  c
    xor  c
    ld   hl,_fm_cmask
    and  (hl)               ; (63, or fewer entries: tpa_check)
    ld   h,0                ; entry: cache + 64 * hash
    rrca
    rrca
    ld   l,a
    and  0x3f
    ld   h,a
    ld   a,l
    and  0xc0
    ld   l,a
    ld   de,(_fm_cache)
    add  hl,de
    push hl
    ld   a,(hl)
    or   a
    jr   z,fg_miss
    inc  hl
    ld   de,(_fm_src)
    ld   b,4
fg_cmp:
    ld   a,(de)
    cp   (hl)
    jr   nz,fg_miss
    inc  hl
    inc  de
    djnz fg_cmp
    pop  hl                 ; a hit: its 48 bytes
    ld   de,8
    add  hl,de
    ld   (_fm_out),hl
    jp   fg_send
fg_miss:
    pop  hl                 ; composed into the entry, which now holds this group
    ld   (hl),1
    inc  hl
    ex   de,hl
    ld   hl,(_fm_src)
    ld   bc,4
    ldir
    ex   de,hl
    inc  hl
    inc  hl
    inc  hl
    ld   (_fm_out),hl
fg_new:
    ld   hl,(_fm_src)       ; the four cells: info (colour, flags) and glyph, from the tables
    ld   de,_fm_info
    ld   ix,_fm_g
    REPT 4
    ld   a,(hl)
    inc  hl
    push hl
    ld   l,a
    ld   h,0
    add  hl,hl
    add  hl,hl
    ld   bc,(_fm_tab)
    add  hl,bc
    ldi
    ldi
    ld   a,(hl)
    ld   (ix+0),a
    inc  ix
    pop  hl
    ENDR

    ld   a,(_fm_isbar)      ; the columns: what decides their colour
    or   a
    jr   nz,fg_nprep
    ld   iy,_fm_cc
    ld   de,_fm_info
    ld   hl,_fm_info+2
    call fm_prep
    ld   iy,_fm_cc+5
    ld   de,_fm_info+2
    ld   hl,_fm_info+4
    call fm_prep
    ld   iy,_fm_cc+10
    ld   de,_fm_info+6
    ld   hl,_fm_info+4
    call fm_prep
fg_nprep:
    ld   ix,(_fm_out)
    ld   iy,_fm_cc
    ld   hl,_fm_info+2
    ld   (_fm_io),hl
    ld   a,(_fm_g)          ; column 0: cell 0, cell 1
    ld   hl,_msx_glyphs
    call fg_part
    push hl
    ld   a,(_fm_g+1)
    ld   hl,_msx_gp1a
    call fg_part
    ex   de,hl
    pop  hl
    ld   bc,_fm_info
    call fg_col
    ld   iy,_fm_cc+5
    ld   hl,_fm_info+4
    ld   (_fm_io),hl
    ld   a,(_fm_g+1)        ; column 1: cell 1, cell 2
    ld   hl,_msx_gp1b
    call fg_part
    push hl
    ld   a,(_fm_g+2)
    ld   hl,_msx_gp2a
    call fg_part
    ex   de,hl
    pop  hl
    ld   bc,_fm_info+2
    call fg_col
    ld   iy,_fm_cc+10
    ld   hl,_fm_info+4
    ld   (_fm_io),hl
    ld   a,(_fm_g+3)        ; column 2: cell 3, cell 2
    ld   hl,_msx_gp3
    call fg_part
    push hl
    ld   a,(_fm_g+2)
    ld   hl,_msx_gp2b
    call fg_part
    ex   de,hl
    pop  hl
    ld   bc,_fm_info+6
    call fg_col
    jp   fg_send

; a column: DE = the main cell s info (colour, flags), HL = the other s, IY ->
; 5 bytes: the main s paper counts (FFh) or not (0), the other s, the main s
; colour, the other s, the colour where both have pixels (a figure before
; scenery, else the main). A column in one colour for all lines (the same
; colour, or one cell empty: no pixels, black paper): both papers FFh and that
; colour last.
fm_prep:
    ld   a,(de)
    cp   (hl)
    jr   z,pp_cm
    inc  hl
    ld   a,(hl)
    dec  hl
    and  3
    jr   z,pp_cm
    inc  de
    ld   a,(de)
    dec  de
    and  3
    jr   z,pp_co
    inc  de
    ld   a,(de)
    dec  de
    and  1
    jr   z,pp_1
    ld   a,0xff
pp_1:
    ld   (iy+0),a
    inc  hl
    ld   a,(hl)
    dec  hl
    and  1
    jr   z,pp_2
    ld   a,0xff
pp_2:
    ld   (iy+1),a
    ld   a,(de)
    ld   (iy+2),a
    ld   a,(hl)
    ld   (iy+3),a
    inc  hl
    ld   a,(hl)
    dec  hl
    rlca
    jr   nc,pp_bm           ; the other is no figure: the main
    inc  de
    ld   a,(de)
    dec  de
    rlca
    jr   c,pp_bm            ; both figures: the main
    ld   a,(hl)
    ld   (iy+4),a
    ret
pp_bm:
    ld   a,(de)
    ld   (iy+4),a
    ret
pp_co:
    ld   a,(hl)
    jr   pp_c
pp_cm:
    ld   a,(de)
pp_c:
    ld   (iy+4),a
    ld   a,0xff
    ld   (iy+0),a
    ld   (iy+1),a
    ret

; HL = a part table, A = the glyph -> HL = its 8 lines
fg_part:                    ; (DE lost)
    ex   de,hl
    ld   l,a
    ld   h,0
    add  hl,hl
    add  hl,hl
    add  hl,hl
    add  hl,de
    ret

; a column: HL = the main cell s part, DE = the other s, IX = its 8 pattern bytes
; (its colours 24 further), IY = its fm_cc, BC = the main cell s info (the bar)
; -> IX + 8
fg_col:
    push hl
    push de
    push bc
    push ix
    pop  bc
    REPT 8
    ld   a,(de)             ; the pattern: both parts
    or   (hl)
    ld   (bc),a
    inc  hl
    inc  de
    inc  bc
    ENDR
    ld   bc,8
    add  ix,bc
    pop  bc
    pop  de
    pop  hl
    ld   a,(_fm_isbar)
    or   a
    jp   nz,gc_bar
    ld   a,(iy+0)           ; one colour for all lines
    and  (iy+1)
    inc  a
    jp   nz,gc_lines
    ld   a,(iy+4)
    ld   (ix+16),a
    ld   (ix+17),a
    ld   (ix+18),a
    ld   (ix+19),a
    ld   (ix+20),a
    ld   (ix+21),a
    ld   (ix+22),a
    ld   (ix+23),a
    ret
gc_lines:                   ; line by line: the main has nothing there (no pixels, black paper): the other s;
    ld   a,(iy+0)           ; the other has nothing: the main s; both: (iy+4)
    or   (iy+1)
    jp   nz,gc_papers
    ld   b,(iy+2)           ; no paper counts (the game): unrolled, the colours in registers
    ld   c,(iy+3)
    ld   a,(hl)             ; line 0
    or   a
    jr   z,ASMPC+11         ; (the main: nothing) -> the other s
    ld   a,(de)
    or   a
    jr   z,ASMPC+10         ; (the other: nothing) -> the main s
    ld   a,(iy+4)           ; both
    jr   ASMPC+6
    ld   a,c
    jr   ASMPC+3
    ld   a,b
    ld   (ix+16),a
    inc  hl
    inc  de
    ld   a,(hl)             ; line 1
    or   a
    jr   z,ASMPC+11         ; (the main: nothing) -> the other s
    ld   a,(de)
    or   a
    jr   z,ASMPC+10         ; (the other: nothing) -> the main s
    ld   a,(iy+4)           ; both
    jr   ASMPC+6
    ld   a,c
    jr   ASMPC+3
    ld   a,b
    ld   (ix+17),a
    inc  hl
    inc  de
    ld   a,(hl)             ; line 2
    or   a
    jr   z,ASMPC+11         ; (the main: nothing) -> the other s
    ld   a,(de)
    or   a
    jr   z,ASMPC+10         ; (the other: nothing) -> the main s
    ld   a,(iy+4)           ; both
    jr   ASMPC+6
    ld   a,c
    jr   ASMPC+3
    ld   a,b
    ld   (ix+18),a
    inc  hl
    inc  de
    ld   a,(hl)             ; line 3
    or   a
    jr   z,ASMPC+11         ; (the main: nothing) -> the other s
    ld   a,(de)
    or   a
    jr   z,ASMPC+10         ; (the other: nothing) -> the main s
    ld   a,(iy+4)           ; both
    jr   ASMPC+6
    ld   a,c
    jr   ASMPC+3
    ld   a,b
    ld   (ix+19),a
    inc  hl
    inc  de
    ld   a,(hl)             ; line 4
    or   a
    jr   z,ASMPC+11         ; (the main: nothing) -> the other s
    ld   a,(de)
    or   a
    jr   z,ASMPC+10         ; (the other: nothing) -> the main s
    ld   a,(iy+4)           ; both
    jr   ASMPC+6
    ld   a,c
    jr   ASMPC+3
    ld   a,b
    ld   (ix+20),a
    inc  hl
    inc  de
    ld   a,(hl)             ; line 5
    or   a
    jr   z,ASMPC+11         ; (the main: nothing) -> the other s
    ld   a,(de)
    or   a
    jr   z,ASMPC+10         ; (the other: nothing) -> the main s
    ld   a,(iy+4)           ; both
    jr   ASMPC+6
    ld   a,c
    jr   ASMPC+3
    ld   a,b
    ld   (ix+21),a
    inc  hl
    inc  de
    ld   a,(hl)             ; line 6
    or   a
    jr   z,ASMPC+11         ; (the main: nothing) -> the other s
    ld   a,(de)
    or   a
    jr   z,ASMPC+10         ; (the other: nothing) -> the main s
    ld   a,(iy+4)           ; both
    jr   ASMPC+6
    ld   a,c
    jr   ASMPC+3
    ld   a,b
    ld   (ix+22),a
    inc  hl
    inc  de
    ld   a,(hl)             ; line 7
    or   a
    jr   z,ASMPC+11         ; (the main: nothing) -> the other s
    ld   a,(de)
    or   a
    jr   z,ASMPC+10         ; (the other: nothing) -> the main s
    ld   a,(iy+4)           ; both
    jr   ASMPC+6
    ld   a,c
    jr   ASMPC+3
    ld   a,b
    ld   (ix+23),a
    ret
gc_papers:
    ld   b,8
    push ix
gc_l:
    ld   a,(hl)
    or   (iy+0)
    jr   z,gc_o
    ld   a,(de)
    or   (iy+1)
    jr   z,gc_m
    ld   a,(iy+4)
    jr   gc_s
gc_o:
    ld   a,(iy+3)
    jr   gc_s
gc_m:
    ld   a,(iy+2)
gc_s:
    ld   (ix+16),a
    inc  hl
    inc  de
    inc  ix
    djnz gc_l
    pop  ix
    ret
gc_bar:                     ; the bar: fm_choose s rule, line by line
    ld   (_fm_pm),hl
    ld   (_fm_po),de
    ld   (_fm_im),bc
    push ix
    ld   b,8
gb_l:
    push bc
    ld   hl,(_fm_po)
    ld   c,(hl)
    inc  hl
    ld   (_fm_po),hl
    ld   hl,(_fm_pm)
    ld   a,(hl)
    inc  hl
    ld   (_fm_pm),hl
    ld   de,(_fm_im)
    ld   hl,(_fm_io)
    call fm_choose
    ld   (ix+16),a
    inc  ix
    pop  bc
    djnz gb_l
    pop  ix
    ret

fg_send:
    ld   hl,(_fm_vaddr)     ; the patterns, then the colours
    ld   de,(_fm_out)
    call fm_out24
    ld   hl,(_fm_vaddr)
    ld   a,h
    add  a,0x20
    ld   h,a
    call fm_out24
    ret

; HL = VRAM address, DE = 24 bytes -> DE after them
fm_out24:
    di
    ld   a,l
    out  (0x99),a
    ld   a,h
    or   0x40
    out  (0x99),a
    ex   de,hl
    ld   bc,0x1898          ; 24 bytes to port 98h
    ld   a,(_fm_fast)
    or   a
    jr   z,fo_l
    otir                    ; (the display off: 23 T-states a byte)
    ei
    ex   de,hl
    ret
fo_l:
    outi                    ; 29 T-states a byte with the jump (M1 wait states included)
    jp   nz,fo_l
    ei
    ex   de,hl
    ret

; A = the main cell s pixels in this line segment, C = the other s,
; DE = the main s info, HL = the other s -> A = the segment s colour byte
fm_choose:
    push af
    ld   a,(_fm_isbar)
    or   a
    jr   nz,fc_bar
    pop  af
    or   a                  ; the main has nothing here (no pixels, black paper): the other
    jr   nz,fc_m
    inc  de
    ld   a,(de)
    dec  de
    rrca
    jr   c,fc_m
    ld   a,(hl)
    ret
fc_m:
    ld   a,c                ; the other has nothing here: the main
    or   a
    jr   nz,fc_both
    inc  hl
    ld   a,(hl)
    dec  hl
    rrca
    jr   c,fc_both
    ld   a,(de)
    ret
fc_both:                    ; both: a figure before scenery, else the main
    inc  hl
    ld   a,(hl)
    dec  hl
    rlca
    jr   nc,fc_main
    inc  de
    ld   a,(de)
    dec  de
    rlca
    jr   c,fc_main
    ld   a,(hl)
    ret
fc_main:
    ld   a,(de)
    ret
fc_bar:                     ; the bar: black on the wall, a figure (a player digit) in its ink
    pop  af
    or   a
    jr   z,fc_bo
    inc  de
    ld   a,(de)
    dec  de
    rlca
    jr   nc,fc_bo
    ld   a,(de)
    jr   fc_ink
fc_bo:
    ld   a,c
    or   a
    jr   z,fc_plain
    inc  hl
    ld   a,(hl)
    dec  hl
    rlca
    jr   nc,fc_plain
    ld   a,(hl)
fc_ink:
    and  0xf0
    ld   c,a
    ld   a,(_msx_wall)
    or   c
    ret
fc_plain:
    ld   a,(_msx_bar)
    ret

; the screen wiped: patterns 0, colours a blank cell s
fm_wipe:
    ld   hl,0x0000
    ld   e,0
    call fw_fill
    ld   hl,0x2000
    ld   a,(_fm_blank)
    ld   e,a
fw_fill:                    ; 6 KB of E from HL
    di
    ld   a,l
    out  (0x99),a
    ld   a,h
    or   0x40
    out  (0x99),a
    ei
    ld   a,e                ; (the wipe comes with the display off, fm_fast: 12 T-states a byte)
    ld   d,0                ; 256 x 24
fw_f:
    REPT 24
    out  (0x98),a
    ENDR
    dec  d
    jr   nz,fw_f
    ret
  __endasm;
}
