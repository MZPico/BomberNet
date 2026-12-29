/*
 * ZX Spectrum 48K platform layer (z88dk, +zx target).
 *
 * Screen: a logical cell is 6 x 8 pixels, so the 40 x 24 field is 240 x 192
 * pixels, centred by 8 pixels (one attribute column) on each side. Four cells
 * make three bytes, so the screen is handled in groups of four cells: a group
 * is redrawn as a whole when one of its cells changed, which needs no masking.
 * The attribute squares (8 pixels) do not line up with the cells (6 pixels);
 * each of the three squares of a group takes the colour of one of the two
 * cells it covers: a figure before scenery, anything before a blank.
 *
 * The ROM interrupt routine stays in charge (IM 1): it counts the TV frames
 * the frame limiter needs. It uses IY, so nothing here touches IY.
 */
#include <stdint.h>
#include "game.h"
#include "tables.h"

/* menu texts */
/* Input sources. The two Sinclair sticks (Interface 2) are keys, so they
 * are always there: 6 7 8 9 0 is key set B, 1 2 3 4 5 is INPUT_JOY2. The
 * JOYSTICK row says what INPUT_JOY1 is: a Kempston or Fuller interface, or a
 * Cursor stick. A Cursor stick is keys 5 to 8 and 0, which both Sinclair
 * sets use as well, so it excludes them. */
const char *const plat_joy_names[PLAT_JOY_TYPES] = {"NONE    ", "KEMPSTON", "FULLER  ", "CURSOR  "};
const char *const plat_kbd_a_alt_name = "QAOP AND M      ";

const char *plat_input_name(uint8_t input) {
  switch (input) {
  case INPUT_KBD_A: return "QAOP AND SPACE  ";
  case INPUT_KBD_B: return "SINCLAIR 6 TO 0 ";
  case INPUT_JOY2:  return "SINCLAIR 1 TO 5 ";
  case INPUT_JOY1:
    return joy_type == JOY_KEMPSTON ? "KEMPSTON        " :
           joy_type == JOY_FULLER   ? "FULLER          " : "CURSOR 5 TO 8   ";
  }
  return "";
}

uint8_t plat_input_allowed(uint8_t input) {
  switch (input) {
  case INPUT_KBD_A: return 1;
  case INPUT_KBD_B:
  case INPUT_JOY2:  return joy_type != JOY_CURSOR;
  case INPUT_JOY1:  return joy_type != JOY_NONE;
  }
  return 0;
}

#define SCR_LEFT 1              /* first attribute column of the field (8 pixels in) */

/* attribute of each player's colour: green, yellow, white, blue (BRIGHT) */
static const uint8_t player_attrs[MAX_PLAYERS] = {0x44, 0x46, 0x47, 0x41};
static const uint8_t flash_attrs[8] = {0x44, 0x46, 0x47, 0x41, 0x41, 0x41, 0x41, 0x47};   /* and with PLAYER_FLASH */

/* The game never prints through the C library; the start-up code would link
 * its console driver anyway (1 KB), so it is redirected to nothing. */
void zx_no_console_stub(void) __naked {
  __asm
    PUBLIC zx_no_console
zx_no_console:
    ret
  __endasm;
}

/* ---- ports ---- */
uint8_t zx_bar_attr = 0x58;        /* status bar: black on the wall's colour, set in plat_init */
uint8_t zx_gcache[256];             /* rendered-group cache of flush_screen: 32 x (generation, 4 cells, address, spare) */
uint8_t zx_groups;                /* groups redrawn since it was last cleared (measurements) */

static uint8_t zx_in(uint16_t port) __z88dk_fastcall __naked {
  __asm
    ld   b,h
    ld   c,l
    in   a,(c)
    ld   l,a
    ld   h,0
    ret
  __endasm;
}

/* Keyboard half-rows, bit 0..4 (0 = pressed):
 *   FEFEh CAPS Z X C V      FDFEh A S D F G      FBFEh Q W E R T
 *   F7FEh 1 2 3 4 5         EFFEh 0 9 8 7 6      DFFEh P O I U Y
 *   BFFEh ENTER L K J H     7FFEh SPACE SYM M N B */
#ifdef ZX_TEST
/* Test build only (tools/netbench.py with ZX_TEST): in a network match the
 * two local key sets play a loop of 128 frames written to test_keys (two
 * bytes a frame) before the match, and the frame sync counts the game
 * frames that ran over their three TV frames. */
uint8_t test_keys[256];
#define TEST_KEYS test_keys
static uint8_t test_idx;
uint16_t test_frames, test_late, test_lost;   /* frames, late ones, TV frames they lost */
#endif

uint8_t plat_keys_a(void) {               /* Q up, A down, O left, P right, SPACE (or M) */
  uint8_t k = 0, r;
#ifdef ZX_TEST
  if (net_active) return TEST_KEYS[test_idx];
#endif
  if (!(zx_in(0xfbfe) & 0x01)) k |= KEY_UP;
  if (!(zx_in(0xfdfe) & 0x01)) k |= KEY_DOWN;
  r = zx_in(0xdffe);
  if (!(r & 0x02)) k |= KEY_LEFT;
  if (!(r & 0x01)) k |= KEY_RIGHT;
  r = zx_in(0x7ffe);
  if (!(r & (kbd_alt_fire ? 0x04 : 0x01))) k |= KEY_SPACE;
  return k;
}

static uint8_t sinclair(uint8_t r) {      /* bits: fire, up, down, right, left */
  uint8_t k = 0;
  if (!(r & 0x01)) k |= KEY_SPACE;
  if (!(r & 0x02)) k |= KEY_UP;
  if (!(r & 0x04)) k |= KEY_DOWN;
  if (!(r & 0x08)) k |= KEY_RIGHT;
  if (!(r & 0x10)) k |= KEY_LEFT;
  return k;
}

uint8_t plat_keys_b(void) {               /* 6 left, 7 right, 8 down, 9 up, 0 fire */
#ifdef ZX_TEST
  if (net_active) return TEST_KEYS[(uint8_t)(test_idx + 1)];
#endif
  return sinclair(zx_in(0xeffe));
}

/* Kempston (1Fh) and Fuller (7Fh): without an interface the port floats and
 * returns what the ULA fetches from the screen, which would be random fire and
 * directions. The ULA fetches in four of eight T-states and in the border not at
 * all; the rest of the time a floating port reads FFh. So nine readings, 39
 * T-states apart (odd: at 3.5 MHz every place in the eight, and longer than a
 * line), all alike: a stick, wherever the beam is, or FFh, which neither stick
 * reads as a key. When they differ, that port's last nine alike count: a stick that
 * moved meanwhile (FFh there would let fire go for a moment: a second bomb),
 * and FFh with an empty port.
 * (Up to 0.4.0 the ports were read in the border only, and the stick stood
 * still in every frame that ran late: in a network match with a slower
 * machine nearly all of them do.) */
static uint8_t joy_last[2];                /* the value, its port (0: none yet) */
static uint8_t joy_in(uint8_t port) __z88dk_fastcall __naked {
  __asm
    ld   c,l
    ld   b,0
    ld   e,8
    in   l,(c)
ji_next:
    in   a,(c)                     ; 12
    cp   l                         ; 4
    jr   nz,ji_none                ; 7
    dec  e                         ; 4
    jr   nz,ji_next                ; 12
    ld   h,c
    ld   (_joy_last),hl
    ret
ji_none:
    ld   hl,(_joy_last)
    ld   a,h
    cp   c
    ret  z
    ld   l,0xff                    ; (the JOYSTICK row changed: the value is of the other port)
    ret
  __endasm;
}

uint8_t plat_joy(uint8_t n) {
  uint8_t r, k = 0;
  if (n) {                                /* Sinclair stick 2: 1 left, 2 right, 3 down, 4 up, 5 fire */
    if (joy_type == JOY_CURSOR) return 0;
    r = zx_in(0xf7fe);
    if (!(r & 0x01)) k |= KEY_LEFT;
    if (!(r & 0x02)) k |= KEY_RIGHT;
    if (!(r & 0x04)) k |= KEY_DOWN;
    if (!(r & 0x08)) k |= KEY_UP;
    if (!(r & 0x10)) k |= KEY_SPACE;
    return k;
  }
  switch (joy_type) {
  case JOY_KEMPSTON:                      /* port 1Fh, 1 = active: right, left, down, up, fire */
    r = joy_in(0x1f);
    /* a real one keeps bits 5..7 low and cannot report left with right or up with down */
    if ((r & 0xe0) || (r & 0x03) == 0x03 || (r & 0x0c) == 0x0c) return 0;
    if (r & 0x01) k |= KEY_RIGHT;
    if (r & 0x02) k |= KEY_LEFT;
    if (r & 0x04) k |= KEY_DOWN;
    if (r & 0x08) k |= KEY_UP;
    if (r & 0x10) k |= KEY_SPACE;
    break;
  case JOY_FULLER:                        /* port 7Fh, 0 = active: up, down, left, right, bit 7 fire */
    r = joy_in(0x7f);
    if ((r & 0x03) == 0 || (r & 0x0c) == 0) return 0;      /* opposite directions: not a stick */
    if (!(r & 0x01)) k |= KEY_UP;
    if (!(r & 0x02)) k |= KEY_DOWN;
    if (!(r & 0x04)) k |= KEY_LEFT;
    if (!(r & 0x08)) k |= KEY_RIGHT;
    if (!(r & 0x80)) k |= KEY_SPACE;
    break;
  case JOY_CURSOR:                        /* 5 left, 6 down, 7 up, 8 right, 0 fire */
    if (!(zx_in(0xf7fe) & 0x10)) k |= KEY_LEFT;
    r = zx_in(0xeffe);
    if (!(r & 0x10)) k |= KEY_DOWN;
    if (!(r & 0x08)) k |= KEY_UP;
    if (!(r & 0x04)) k |= KEY_RIGHT;
    if (!(r & 0x01)) k |= KEY_SPACE;
    break;
  }
  return k;
}

/* text entry: letters, 0 = delete, ENTER = 13 (SPACE in the entry and the lobby), CAPS SHIFT + SPACE
 * (BREAK) = cancel; no digits (0 deletes, and the Sinclair and Cursor sticks are digit keys) */
uint8_t plat_key_char(void) {
  static const char rows[8][5] = {
    {0, 'Z', 'X', 'C', 'V'}, {'A', 'S', 'D', 'F', 'G'}, {'Q', 'W', 'E', 'R', 'T'}, {0, 0, 0, 0, 0},
    {8, 0, 0, 0, 0}, {'P', 'O', 'I', 'U', 'Y'}, {13, 'L', 'K', 'J', 'H'}, {0, 0, 'M', 'N', 'B'},
  };
  static const uint16_t ports[8] = {0xfefe, 0xfdfe, 0xfbfe, 0xf7fe, 0xeffe, 0xdffe, 0xbffe, 0x7ffe};
  uint8_t row, bit, r;
  if (!(zx_in(0xfefe) & 0x01) && !(zx_in(0x7ffe) & 0x01)) return 0x1b;
  for (row = 0; row < 8; row++) {
    r = zx_in(ports[row]);
    for (bit = 0; bit < 5; bit++)
      if (!(r & (1 << bit)) && rows[row][bit]) return (uint8_t)rows[row][bit];
  }
  return 0;
}

uint8_t plat_break(void) {                 /* CAPS SHIFT + SPACE */
  return !(zx_in(0xfefe) & 0x01) && !(zx_in(0x7ffe) & 0x01);
}

#ifdef ZX128
#define TONES_DUE() plat_tones_due()               /* (plat_config.h: the network's waits too) */
#define TONE_FRAME()
#else
#define TONES_DUE()
uint8_t tone_played;                              /* (plat_config.h PLAT_TONE_BUSY_AT) */
#define TONE_FRAME() (tone_played = 0)             /* a new game frame: one tone again (during play) */
#endif

/* ---- time ---- */
#define FRAMES_LO ((volatile uint8_t *)0x5c78)     /* ROM frame counter, +1 every TV frame (20 ms at 50 Hz) */
static uint8_t last_tick;
#ifdef PLAT_RUNAHEAD
uint8_t plat_frame_idle;                           /* the ms the frame had left at the sync (the run-ahead's lead), 0 late */
#endif

#ifdef ZX128
/* A game frame is 60 ms: three TV frames at 50 Hz. A Next may run faster:
 * at 60 Hz (nextreg 05h bit 2, F3 toggles it at any time), and with the
 * faster clocks of VGA 1 to 6 (nextreg 11h: 28 to 33 MHz; HDMI, 7, is
 * VGA 0's), which speed the whole machine up, its TV frames too: the 128K
 * frame (70908 or, at 60 Hz, 60192 T-states of the clock / 8) comes 49.4
 * to 58.2 or 58.2 to 68.5 times a second. The TV frames a game frame
 * waits then follow the rate: its 256ths of a TV frame added up, a TV
 * frame more where they carry (4,3,4,3,4 at a nominal 60 Hz). VGA 0 and 1
 * and HDMI at 50 Hz keep three (49.4 and 50.4 Hz, within 1.3 %). Read at
 * every game frame on a Next (bank 6 marks one: ZX128_TURBO_AT bit 1): a
 * change of the rate applies from the next frame. The eLeMeNt has no 60 Hz
 * mode (its Programmer's Reference 1.28), a 128K neither: three TV frames.
 * (docs/port-zx-next.md, "The video rate") */
uint16_t zx_ticks_10s = 500;                      /* PLAT_CLOCK16_10S */
static uint8_t tv_need = 3, tv_acc, tv_ms = 20;   /* this game frame's TV frames, the 256ths carried, a TV frame's ms */

/* the game frame to come: its TV frames, by the mode (on a Next: nextreg
 * 05h bit 2, 60 Hz, but not with nextreg 03h's Pentagon display timing,
 * which forces 50 Hz (its 71680 T-states: 48.8 Hz at VGA 0, three TV
 * frames of 61.4 ms); and 11h bits 2:0, the video timing; else 0) */
static void tv_next(void) __naked {
  __asm
    ld   a,(0x5dbf)         ; ZX128_TURBO_AT bit 1: a Next
    and  2
    jr   z,tn_mode          ; A = 0, VGA 0 at 50 Hz
    ld   bc,0x243b
    ld   a,0x03             ; the machine: bits 6:4 the display timing
    out  (c),a
    inc  b
    in   a,(c)
    and  0x40               ; 100 Pentagon, which forces 50 Hz
    ld   d,a
    dec  b
    ld   a,0x11
    out  (c),a
    inc  b
    in   a,(c)
    and  7
    ld   e,a
    dec  b
    ld   a,0x05
    out  (c),a
    inc  b
    in   a,(c)
    and  4
    inc  d
    dec  d
    jr   z,tn_hz
    xor  a                  ; Pentagon: 50 Hz, whatever bit 2 says
tn_hz:
    add  a,a
    or   e                  ; 60 Hz x 8 + the timing
tn_mode:
    add  a,a
    add  a,a
    ld   e,a
    ld   d,0
    ld   hl,tv_tab
    add  hl,de
    ld   a,(_tv_acc)        ; the 256ths: a TV frame more where they carry
    add  a,(hl)
    ld   (_tv_acc),a
    inc  hl
    ld   a,(hl)
    adc  a,0
    ld   (_tv_need),a
    inc  hl
    ld   a,(hl)
    ld   (_tv_ms),a
    inc  hl
    ld   l,(hl)
    ld   h,d
    ld   e,0xf4             ; + 500
    inc  d
    add  hl,de
    ld   (_zx_ticks_10s),hl
    ret
; per mode: the TV frames of 60 ms x 256 (2 bytes), the ms of a TV frame
; (rounded down: plat_frame_idle), the TV frames of 10 s - 500. 50 Hz:
; VGA 0 to 6, HDMI; then 60 Hz the same.
tv_tab:
    defb 0x00,3,20,0,   0x00,3,20,0,   0x1e,3,19,19,  0x2c,3,18,29
    defb 0x47,3,18,46,  0x62,3,17,64,  0x7e,3,17,82,  0x00,3,20,0
    defb 0x7d,3,17,81,  0x8f,3,16,93,  0xac,3,16,112, 0xbd,3,16,123
    defb 0xdd,3,15,144, 0xfd,3,15,165, 0x1d,4,14,185, 0x7d,3,17,81
  __endasm;
}
#define NEED tv_need
#else
#define NEED 3
#endif

void plat_frame_sync(void) {                       /* a game frame is three TV frames (NEED: on a Next, more) */
  static uint8_t late;                             /* (static: smaller code) */
#ifdef PLAT_RUNAHEAD
  late = (uint8_t)(*FRAMES_LO - last_tick);
  /* the ms left, coarse (the ROM's TV frame count): at least the TV frames
   * still to come but this one; 1 in the last one (not late, but no room
   * for more). 41, 21, 1 at 50 Hz. */
  plat_frame_idle = late >= NEED ? 0 : (uint8_t)((uint8_t)(NEED - 1 - late) * tv_ms + 1);
  late = late >= NEED;
#else
  late = (uint8_t)(*FRAMES_LO - last_tick) >= NEED;
#endif
#ifdef ZX_TEST
  if (net_active && !title_mode) {
    uint8_t d = (uint8_t)(*FRAMES_LO - last_tick);
    test_frames++; test_idx += 2;
    if (d > NEED) { test_late++; test_lost += d - NEED; }
  }
#endif
  do { TONES_DUE(); input_hold(); }               /* (keys pressed meanwhile: core/input.c; also after a late */
  while ((uint8_t)(*FRAMES_LO - last_tick) < NEED);   /* frame, which does not wait: the lobby's after a match) */
  TONES_DUE();                                     /* (a tone that ends at the tick ends now) */
  TONE_FRAME();
  last_tick = *FRAMES_LO;
#ifdef ZX128
  tv_next();
#endif
}

void plat_delay(void) {
  uint8_t t = *FRAMES_LO;
  while (*FRAMES_LO == t) TONES_DUE();
}

#ifdef ZX128
/* ---- sound on the 128K: the MZ's tones on the AY, the game running on ----
 * (Milan Stava's ESP-01 port played them so in network matches, where a
 * beeper tone that stops the game costs the lockstep its time; here always.)
 * The AY's clock is 1.7734 MHz: period = 1773400 / 16 / (1108400 / ratio)
 * = ratio / 10. The MZ holds a tone for len * 0.94 ms; here it ends at the
 * first look at the frame counter after that (the frame sync's wait,
 * plat_delay): within a TV frame. A channel per kind, as in his port, so
 * that sounds overlap: 14 (steps, menus) on A, 12 (bombs) on B, the rest on C.
 * The prediction's step sound (core/player.c) needs no wait here (no
 * PLAT_TONE_BUSY): on A it can only cut another player's step, which is
 * harmless (the same short tone). */
static uint8_t ay_on, ay_end[3];                     /* channels sounding (bits), when each ends */

/* channels whose time is up: volume 0 (also in the network's waits,
 * PLAT_TONES_DUE: core/platform.h) */
void plat_tones_due(void) __naked {
  __asm
    ld   a,(_ay_on)
    or   a
    ret  z
    ld   hl,_ay_end
    ld   bc,0x0001          ; B = channel, C = its bit
td_loop:
    ld   a,(_ay_on)
    and  c
    jr   z,td_next
    ld   a,(0x5c78)         ; FRAMES - end, not negative: due
    sub  (hl)
    jp   m,td_next
    ld   a,c
    cpl
    ld   e,a
    ld   a,(_ay_on)
    and  e
    ld   (_ay_on),a
    ld   a,b
    add  a,8                ; its volume register
    ld   e,0
    push bc
    call ay_write
    pop  bc
td_next:
    inc  hl
    inc  b
    sla  c
    bit  3,c
    jr   z,td_loop
    ret
ay_write:                   ; register A, value E
    ld   bc,0xfffd
    out  (c),a
    ld   b,0xbf
    out  (c),e
    ret
  __endasm;
}

void plat_tone(uint16_t ratio, uint8_t len) ASM_ARGS __naked {
  (void)ratio; (void)len;
  __asm
    ld   hl,2
    add  hl,sp
    ld   c,(hl)             ; len
    inc  hl
    inc  hl
    ld   a,(hl)
    inc  hl
    ld   h,(hl)
    ld   l,a                ; ratio
    ld   b,0                ; channel: 14 A, 12 B, the rest C
    ld   a,c
    cp   14
    jr   z,pt_channel
    inc  b
    cp   12
    jr   z,pt_channel
    inc  b
pt_channel:
    push bc
    ld   d,h                ; period = ratio/16 + ratio/32 + ratio/256 + ratio/512 = ratio / 10
    srl  h
    rr   l
    srl  h
    rr   l
    srl  h
    rr   l
    srl  h
    rr   l
    ld   b,h
    ld   c,l
    srl  b
    rr   c
    add  hl,bc
    ld   a,d
    srl  a
    add  a,d
    ld   e,a
    ld   a,0
    adc  a,0
    ld   d,a
    add  hl,de              ; HL = period
    pop  bc
    push bc
    ld   a,b
    add  a,a                ; fine period register of the channel
    ld   e,l
    push hl
    call ay_write
    pop  hl
    pop  bc
    push bc
    ld   a,b
    add  a,a
    inc  a                  ; coarse
    ld   e,h
    call ay_write
    ld   a,7
    ld   e,0x38             ; the three tones on, no noise
    call ay_write
    pop  bc
    push bc
    ld   a,b
    add  a,8
    ld   e,12               ; volume
    call ay_write
    pop  bc
    ld   l,c                ; the end: FRAMES + 1 + len * 3 / 64 (len * 0.94 ms in 20 ms frames)
    ld   h,0
    ld   d,h
    ld   e,l
    add  hl,hl
    add  hl,de
    add  hl,hl
    add  hl,hl              ; H = len * 12 / 256
    ld   a,(0x5c78)
    inc  a
    add  a,h
    ld   e,b
    ld   d,0
    ld   hl,_ay_end
    add  hl,de
    ld   (hl),a
    ld   a,1                ; its bit on
pt_bit:
    dec  b
    jp   m,pt_set
    add  a,a
    jr   pt_bit
pt_set:
    ld   hl,_ay_on
    or   (hl)
    ld   (hl),a
    ret
  __endasm;
}
#else
/* ---- sound: the MZ's tones on the beeper ----
 * The MZ starts its tone generator with a divider ("ratio") of the 8253 clock,
 * 1.1084 MHz on the MZ-800, waits in a loop of len * 256 DJNZ (len * 3340
 * T-states) and stops it. The game stands still meanwhile, there as here.
 *   frequency   = 1108400 / ratio
 *   half period = 3500000 / (2 * frequency) = ratio * 1.579 T-states
 *   toggles     = len * 3340 / half period  = len * 2115 / ratio
 * The wait loop below takes 26 T-states per count. */
static uint16_t tone_half, tone_count;

static void beep(void) __naked {
  __asm
    ld   hl,(_tone_count)
    ld   e,0                ; port value: border black, speaker bit 4
bp_loop:
    ld   a,e
    xor  0x10
    ld   e,a
    out  (0xfe),a
    ld   bc,(_tone_half)
bp_wait:
    dec  bc
    ld   a,b
    or   c
    jr   nz,bp_wait
    dec  hl
    ld   a,h
    or   l
    jr   nz,bp_loop
    xor  a
    out  (0xfe),a
    ret
  __endasm;
}

/* The beeper stops the game while it sounds. During play (title_mode 0,
 * local or network) only the first tone of a game frame plays, at a third
 * of its length; the menus keep them whole. A busy 4-player match (FuseX)
 * ran a quarter of its frames late, half of that the tones, about 16 ms a
 * tone on top of 45-50 ms of work; whole tones (a step 13 ms, a bomb 11, a
 * death 30, a bonus 45) caused about 70 % of the late frames of local play
 * and added 13 ms to each step's key lag (issue #63). */
void plat_tone(uint16_t ratio, uint8_t len) ASM_ARGS {
  uint16_t half;
  if (!title_mode) {
    if (tone_played) return;
    tone_played = 1;
  }
  if (ratio < 0x0100) ratio = 0x0100;
  half = (ratio >> 4) - (ratio >> 9);              /* ratio * 1.579 / 26 */
  tone_half = half > 3 ? half - 2 : 1;             /* less the T-states around the wait */
  tone_count = ((uint16_t)len * 529) / (ratio >> 2);
  if (!title_mode) tone_count /= 3;
  if (tone_count < 2) tone_count = 2;
  beep();
}
#endif

/* ---- screen ---- */
static void zx_clear(void) __naked {
  __asm
    xor  a
    out  (0xfe),a           ; black border
    ld   hl,0x4000
    ld   de,0x4001
    ld   bc,0x17ff
    ld   (hl),0
    ldir                    ; pixels off
    ld   hl,0x5800
    ld   de,0x5801
    ld   bc,0x02ff
    ld   (hl),0x47          ; bright white on black
    ldir
    ret
  __endasm;
}

void plat_init(void) {
  zx_clear();
#ifdef ZX128
  *(volatile uint8_t *)ZX128_TURBO_AT = 0;         /* the loader's area: bank 6 writes it (net_detect), if it is there */
#endif
  /* paper = the ink of the wall with its brightness, ink black */
  zx_bar_attr = (uint8_t)((zx_game_tab[2 * C_WALL + 1] & 0x40) | ((zx_game_tab[2 * C_WALL + 1] & 0x07) << 3));
}

/* after the flush: the attribute squares under a cell in the player's colour
 * (the death frames are green in the table) */
void plat_player_colour(uint8_t x, uint8_t y, uint8_t player) {
  uint8_t px = (uint8_t)(x * 6);   /* 8 bits (at most 239 with the 5): zsdcc shifted a 16-bit px wrongly
                                      (srl a / rra), which coloured squares a row or more away (0.4.0-rc1, rc2) */
  uint8_t a0 = px >> 3, a1 = (uint8_t)(px + 5) >> 3;
  uint8_t *p;
  if (y >= PLAT_ROWS) return;
  p = (uint8_t *)0x5800 + (uint16_t)y * 32 + SCR_LEFT + a0;
  player = flash_attrs[player];                      /* 4..7: the flash, bright blue (the bombs'), white for the blue player */
  p[0] = player;
  if (a1 != a0) p[1] = player;
}

/* after the flush: status-line cells in the player's colour, on the bar
 * (attribute row 23). An 8-pixel square holds parts of two 6-pixel cells, so
 * the cells are coloured only when the squares they share hold nothing else:
 * in the 2-player line; in the 3-4 player line the icon shares a square with
 * the score, which would take the colour too, so that line stays black. */
void plat_hud_colour(uint8_t x, uint8_t n, uint8_t player, uint8_t blank) ASM_ARGS __naked {
  (void)x; (void)n; (void)player; (void)blank;
  __asm
    ld   hl,2
    add  hl,sp
    ld   c,(hl)             ; blank
    inc  hl
    inc  hl
    ld   e,(hl)             ; player
    inc  hl
    inc  hl
    ld   b,(hl)             ; n
    inc  hl
    inc  hl
    ld   a,(hl)             ; x
    ld   l,a
    add  a,a
    add  a,l
    add  a,a                ; first pixel x * 6, at most 234
    ld   d,a
    and  7
    jr   z,hc_left          ; the first square starts with cell x
    bit  0,c
    ret  z                  ; it reaches into cell x-1, which is not blank
hc_left:
    ld   a,b
    add  a,a
    add  a,b
    add  a,a
    add  a,d
    dec  a                  ; last pixel
    ld   b,a
    and  7
    cp   7
    jr   z,hc_right         ; the last square ends with cell x+n-1
    bit  1,c
    ret  z
hc_right:
    ld   hl,_player_attrs
    ld   a,l
    add  a,e
    ld   l,a
    jr   nc,hc_attr
    inc  h
hc_attr:
    ld   a,(hl)
    and  0x07
    ld   e,a
    ld   a,(_zx_bar_attr)
    and  0xf8
    or   e
    ld   e,a                ; ink of the player, paper of the bar
    ld   a,d
    rrca
    rrca
    rrca
    and  0x1f
    ld   c,a                ; first square
    ld   a,b
    rrca
    rrca
    rrca
    and  0x1f
    sub  c
    inc  a
    ld   b,a                ; squares
    ld   a,c
    add  a,0xe1             ; 5AE1h = row 23, column SCR_LEFT; at most 5AFEh
    ld   l,a
    ld   h,0x5a
hc_put:
    ld   (hl),e
    inc  hl
    djnz hc_put
    ret
  __endasm;
}

/* after the flush, a network match: this machine's player's entry on the
 * status line, the bar's squares under it in the player's colour (BRIGHT
 * paper, black ink; white on the blue). Its edge squares share pixels with
 * the cells beside it, which are blank (platform.h). */
static const uint8_t own_attrs[MAX_PLAYERS] = {0x60, 0x70, 0x78, 0x4f};
void plat_hud_own(uint8_t x, uint8_t n, uint8_t player) ASM_ARGS {
  uint8_t px = (uint8_t)(x * 6), pe = (uint8_t)((uint8_t)(x + n) * 6 - 1);   /* 8 bits (plat_player_colour) */
  uint8_t a = px >> 3, e = pe >> 3, c = own_attrs[player];
  uint8_t *p = (uint8_t *)0x5ae1 + a;   /* row 23, column SCR_LEFT */
  for (; a <= e; a++) *p++ = c;
}

/* flush_screen: draw_buf -> screen, groups of four cells (three screen
 * bytes). A game frame compares only the groups marked in dirty[]
 * (core/game.h), and the status row; a title frame all of them, and clears
 * draw_buf. A group is compared with the shadow first; the screen address
 * is worked out only for a group that is redrawn. */
void flush_screen(void) __naked {
  __asm
    push ix
    ; the status line (row 24), when there is one, is written on the bottom
    ; wall (row 23): the row becomes a bar in the colour of the wall with the
    ; text on it. Row 23 of draw_buf stays the wall (the logic reads it).
    xor  a
    ld   (fz_bar),a
    ld   hl,_draw_buf+960
    ld   b,40
    ld   a,0x20
fz_any:
    cp   (hl)
    jr   nz,fz_status
    inc  hl
    djnz fz_any
    jr   fz_scan
fz_status:
    ld   a,1
    ld   (fz_bar),a

fz_scan:
    ld   hl,_zx_game_tab
    ld   a,(_title_mode)
    or   a
    jr   z,fz_t
    ld   hl,_zx_title_tab
fz_t:
    ld   (fz_tab),hl

    ; After clear_buffers every cell is to be drawn. Most are blank: wipe the
    ; display in one pass instead, in the colour of a blank cell, and draw
    ; only what is not blank (the status row is always drawn: its bar colour).
    ld   a,(_screen_cleared)
    or   a
    jr   z,fz_scan2
    xor  a
    ld   (_screen_cleared),a
    ld   de,0x40                ; 2 * space: the attribute of a blank cell
    add  hl,de
    inc  hl
    ld   a,(hl)
    and  0x7f
    ld   (fz_blank),a
    di
    ld   (fz_sp),sp
    ld   sp,0x5800              ; pixels off, pushed from the top down
    ld   hl,0
    ld   b,0                    ; 256 x 12 pushes = 6144 bytes
fz_wipe:
    push hl
    push hl
    push hl
    push hl
    push hl
    push hl
    push hl
    push hl
    push hl
    push hl
    push hl
    push hl
    djnz fz_wipe
    ld   sp,0x5b00              ; attributes: 768 bytes
    ld   a,(fz_blank)
    ld   h,a
    ld   l,a
    ld   b,64
fz_wipa:
    push hl
    push hl
    push hl
    push hl
    push hl
    push hl
    djnz fz_wipa
    ld   sp,(fz_sp)
    ei
    ld   hl,_shadow_vram        ; the display now shows blanks
    ld   de,_shadow_vram+1
    ld   bc,919
    ld   (hl),0x20
    ldir                        ; rows 0..22; row 23 stays unknown, it is redrawn
fz_scan2:
    ld   hl,fz_gen              ; a new generation: the cache is empty
    inc  (hl)
    jr   nz,fz_gok
    inc  (hl)                   ; generation 0 is never used: clear on wrap-around
    ld   hl,_zx_gcache
    ld   de,_zx_gcache+1
    ld   bc,255
    ld   (hl),0
    ldir
fz_gok:
    ; the rows: the groups of each to compare as bits (dirty[], .scr cleared
    ; as read; all of them in a title frame and in row 23, the bar)
    ld   hl,_dirty
    ld   (fz_dptr),hl
    ld   hl,0
    ld   (fz_off),hl
    ld   hl,_draw_buf
    ld   (fz_dsrc),hl
    ld   c,24               ; rows left (row = 24 - C)
fz_row:
    ld   hl,(fz_dptr)       ; DE = .map | .scr, .scr = 0
    call _dirty_row
    ld   (fz_dptr),hl
    ld   a,(_title_mode)
    or   a
    jr   z,fz_mask
    bit  0,c
    jr   nz,fz_tall
    push bc                 ; a title frame takes 60 to 230 ms: every second row, the
    call _input_hold        ; keys pressed meanwhile (core/input.c; the lobby's taps)
    pop  bc
fz_tall:
    ld   de,0x3ff           ; a title frame: all of it
fz_mask:
    ld   a,c
    cp   1
    jr   nz,fz_rsrc
    ld   de,0x3ff           ; row 23: all of it, from row 24 under the bar
    ld   a,(fz_bar)
    or   a
    jr   z,fz_rsrc
    ld   hl,_draw_buf+40
    ld   (fz_dsrc),hl
fz_rsrc:
    ld   a,e
    ld   (fz_hi),de         ; (fz_hi: D, the groups 8-9)
    ld   b,10
    call fz_bits            ; groups 0-7
    ld   b,2
    ld   a,(fz_hi+1)
    call fz_bits            ; groups 8-9
    ld   hl,(fz_off)
    ld   de,40
    add  hl,de
    ld   (fz_off),hl
    dec  c
    jr   nz,fz_row

    ld   a,(_title_mode)
    or   a
    jr   nz,fz_clall
    ld   hl,_draw_buf+960   ; a game frame: only the status row is cleared,
    ld   de,_draw_buf+961   ; the playfield starts the next frame (platform.h)
    ld   bc,39
    ld   (hl),0x20
    ldir
    pop  ix
    ret
fz_clall:
    di                      ; a title frame starts empty:
    ld   (fz_sp),sp         ; filled through the stack pointer, 2 ms
    ld   sp,_draw_buf+1000
    ld   hl,0x2020
    ld   b,125
fz_clr:
    push hl
    push hl
    push hl
    push hl
    djnz fz_clr
    ld   sp,(fz_sp)
    ei
    pop  ix
    ret

; A = the group bits of a row from group 10 - B on: each set one compared
fz_bits:
    or   a
    ret  z
fz_bit:
    srl  a
    jr   c,fz_set
    dec  b
    or   a
    jr   nz,fz_bit
    ret
fz_set:
    push af
    ld   a,10
    sub  b
    add  a,a
    add  a,a                ; 4 * group
    ld   hl,(fz_off)
    add  a,l
    ld   l,a
    jr   nc,fz_set1
    inc  h                  ; HL = the first cell of the group
fz_set1:
    push hl
    ld   de,(fz_dsrc)
    add  hl,de
    ex   de,hl              ; DE = draw buffer
    pop  hl
    push de
    ld   de,_shadow_vram
    add  hl,de              ; HL = shadow
    pop  de
    ld   a,(de)
    cp   (hl)
    jr   nz,fz_chg0
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    jr   nz,fz_chg1
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    jr   nz,fz_chg2
    inc  hl
    inc  de
    ld   a,(de)
    cp   (hl)
    jr   nz,fz_chg3
fz_same:
    pop  af
    dec  b
    or   a
    jr   nz,fz_bit
    ret

fz_chg3:
    dec  hl
    dec  de
fz_chg2:
    dec  hl
    dec  de
fz_chg1:
    dec  hl
    dec  de
fz_chg0:                    ; HL = shadow, DE = draw buffer, at the start of the group
    push bc
    ld   (fz_src),de
    ld   (fz_shd),hl
    ld   a,10
    sub  b
    ld   b,a
    add  a,a
    add  a,b
    ld   (fz_g3),a          ; 3 * group: byte and attribute column in the row (fz_g3, fz_crow, fz_group: tools/zx_keylag.py)
    ld   a,24
    sub  c                  ; row
    ld   (fz_crow),a
    ld   l,a
    sub  23
    ld   a,0
    jr   nz,fz_not23
    inc  a
fz_not23:
    ld   (fz_row23),a
    ld   h,0
    add  hl,hl
    push hl
    ld   de,fz_rowtab
    add  hl,de
    ld   e,(hl)
    inc  hl
    ld   d,(hl)
    ld   a,(fz_g3)
    add  a,e
    ld   e,a
    ld   (fz_scr),de
    pop  hl                 ; row * 2
    add  hl,hl
    add  hl,hl
    add  hl,hl
    add  hl,hl              ; row * 32
    ld   a,(fz_g3)
    inc  a                  ; the field starts at attribute column 1
    add  a,l
    ld   l,a
    ld   a,h
    adc  a,0x58
    ld   h,a
    ld   (fz_attr),hl
    call fz_group
    pop  bc
    jr   fz_same

; one group: four cells at (fz_src) -> shadow, 3 bytes x 8 lines, 3 attributes
fz_group:
    ld   hl,_zx_groups
    inc  (hl)
    ld   hl,(fz_src)
    ld   de,(fz_shd)
    ld   bc,4
    ldir
    ; A playfield has some 20 distinct groups of four cells and repeats them
    ; everywhere. Groups already drawn in this flush are cached by their four
    ; cells (32 entries: generation, 4 cells, screen address); a repeat is a
    ; copy of 24 bytes and 3 attributes. The status row is never cached: its
    ; colours differ from the same cells elsewhere.
    ld   a,(fz_crow)
    cp   23
    jp   z,fz_draw
    ld   hl,(fz_src)            ; hash: c0 ^ c1 ^ c2 rotated 5 ^ c3 rotated 1, 5 bits
    ld   a,(hl)                 ; (chosen on real playfields: fewest collisions)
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
    and  31
    ld   l,a
    ld   h,0
    add  hl,hl
    add  hl,hl
    add  hl,hl
    ld   de,_zx_gcache
    add  hl,de
    ld   (fz_ent),hl
    ld   a,(fz_gen)
    cp   (hl)
    jr   nz,fz_miss
    inc  hl
    ld   de,(fz_src)
    ld   b,4
fz_hcmp:
    ld   a,(de)
    cp   (hl)
    jr   nz,fz_miss
    inc  hl
    inc  de
    djnz fz_hcmp
    ld   e,(hl)                 ; hit: HL = entry + 5, the screen address of the first copy
    inc  hl
    ld   d,(hl)
    ex   de,hl                  ; HL = source, DE = destination
    ld   de,(fz_scr)
    push hl
    ld   a,8
fz_cpy:
    ldi
    ldi
    ldi
    dec  l
    dec  l
    dec  l
    inc  h
    dec  e
    dec  e
    dec  e
    inc  d
    dec  a
    jr   nz,fz_cpy
    pop  hl                     ; attributes: 58h + third, same low byte
    ld   a,h
    rrca
    rrca
    rrca
    and  3
    or   0x58
    ld   h,a
    ld   de,(fz_attr)
    ldi
    ldi
    ldi
    ret
fz_miss:                        ; remember where this one is drawn
    ld   hl,(fz_ent)
    ld   a,(fz_gen)
    ld   (hl),a
    inc  hl
    ex   de,hl
    ld   hl,(fz_src)
    ld   bc,4
    ldir
    ex   de,hl
    ld   de,(fz_scr)
    ld   (hl),e
    inc  hl
    ld   (hl),d
fz_draw:
    ld   hl,(fz_src)
    ld   de,fz_work
    ld   ix,fz_info
    ld   b,4
fz_res:
    push bc
    ld   a,(hl)
    inc  hl
    push hl
    ld   l,a
    ld   h,0
    add  hl,hl
    ld   bc,(fz_tab)
    add  hl,bc
    ld   a,(hl)             ; glyph number
    inc  hl
    ld   c,(hl)             ; attribute, bit 7 = figure
    ld   (ix+0),a
    ld   (ix+1),c
    inc  ix
    inc  ix
    ld   l,a
    ld   h,0
    add  hl,hl
    add  hl,hl
    add  hl,hl
    ld   bc,_zx_glyphs
    add  hl,bc
    ld   bc,8
    ldir
    pop  hl
    pop  bc
    djnz fz_res

    ld   hl,(fz_scr)
    ld   ix,fz_work
    ld   b,8
fz_line:
    ld   a,(ix+8)           ; byte 0 = cell 0, two pixels of cell 1
    rlca
    rlca
    and  0x03
    or   (ix+0)
    ld   (hl),a
    inc  l
    ld   a,(ix+16)          ; byte 1 = four pixels of cell 1, four of cell 2
    rrca
    rrca
    rrca
    rrca
    and  0x0f
    ld   c,a
    ld   a,(ix+8)
    add  a,a
    add  a,a
    and  0xf0
    or   c
    ld   (hl),a
    inc  l
    ld   a,(ix+24)          ; byte 2 = two pixels of cell 2, cell 3
    rrca
    rrca
    and  0x3f
    ld   c,a
    ld   a,(ix+16)
    rlca
    rlca
    rlca
    rlca
    and  0xc0
    or   c
    ld   (hl),a
    dec  l
    dec  l
    inc  h                  ; next pixel line of the character row
    inc  ix
    djnz fz_line

    ld   ix,fz_info         ; attributes: squares 0, 1, 2
    ld   hl,(fz_attr)
    ld   b,(ix+0)
    ld   c,(ix+1)
    ld   d,(ix+2)
    ld   e,(ix+3)
    call fz_pick            ; square 0: cell 0, else cell 1
    ld   (hl),a
    inc  hl
    ld   b,(ix+2)
    ld   c,(ix+3)
    ld   d,(ix+4)
    ld   e,(ix+5)
    call fz_pick            ; square 1: cell 1, else cell 2
    ld   (hl),a
    inc  hl
    ld   b,(ix+6)
    ld   c,(ix+7)
    ld   d,(ix+4)
    ld   e,(ix+5)
    call fz_pick            ; square 2: cell 3, else cell 2
    ld   (hl),a
    ld   a,(fz_bar)         ; the status bar: black text on the colour of the wall,
    or   a                  ; a player digit in the colour of the player
    ret  z
    ld   a,(fz_row23)
    or   a
    ret  z
    ld   ix,fz_info
    ld   hl,(fz_attr)
    ld   c,(ix+1)           ; square 0: cells 0 and 1
    ld   e,(ix+3)
    call fz_bartab
    ld   (hl),a
    inc  hl
    ld   c,(ix+3)           ; square 1: cells 1 and 2
    ld   e,(ix+5)
    call fz_bartab
    ld   (hl),a
    inc  hl
    ld   c,(ix+7)           ; square 2: cells 3 and 2
    ld   e,(ix+5)
    call fz_bartab
    ld   (hl),a
    ret

; C, E = attributes of the two cells of a square -> A = attribute on the bar
fz_bartab:
    ld   a,c
    bit  7,a
    jr   nz,fz_bartab1
    ld   a,e
    bit  7,a
    jr   nz,fz_bartab1
    ld   a,(_zx_bar_attr)
    ret
fz_bartab1:                  ; the digit keeps its ink, on the colour of the bar
    and  0x07
    ld   b,a
    ld   a,(_zx_bar_attr)
    and  0xf8
    or   b
    ret

; B,C = glyph and attribute of the main cell, D,E = of the other -> A = attribute
fz_pick:
    ld   a,b
    or   a
    jr   z,fz_other         ; main is blank
    ld   a,d
    or   a
    jr   z,fz_main          ; other is blank
    bit  7,e
    jr   z,fz_main          ; other is scenery
    bit  7,c
    jr   nz,fz_main         ; both figures
fz_other:
    ld   a,e
    and  0x7f
    ret
fz_main:
    ld   a,c
    and  0x7f
    ret

fz_tab:  defw 0
fz_src:  defw 0
fz_shd:  defw 0
fz_scr:  defw 0
fz_attr: defw 0
fz_sp:   defw 0
fz_blank: defb 0
fz_crow: defb 0
fz_gen:  defb 0
fz_ent:  defw 0
fz_g3:   defb 0
fz_bar:  defb 0
fz_row23: defb 0
fz_dptr: defw 0
fz_off:  defw 0
fz_dsrc: defw 0
fz_hi:   defw 0
fz_info: defs 8
fz_work: defs 32
fz_rowtab:                  ; address of pixel line 0, byte 1 of each character row
    defw 0x4001, 0x4021, 0x4041, 0x4061, 0x4081, 0x40a1, 0x40c1, 0x40e1
    defw 0x4801, 0x4821, 0x4841, 0x4861, 0x4881, 0x48a1, 0x48c1, 0x48e1
    defw 0x5001, 0x5021, 0x5041, 0x5061, 0x5081, 0x50a1, 0x50c1, 0x50e1
  __endasm;
}
