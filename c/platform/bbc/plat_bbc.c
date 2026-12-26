/* BBC Master 128: the platform layer (core/platform.h), step 1 of
 * docs/port-bbc.md: local play.
 *
 * Screen: Mode 2, 160 x 200 in 8 colours (the MZ-700's), the CRTC cut to the
 * game's 25 character rows (16,000 bytes at $3000 in the shadow RAM: the
 * whole of main RAM is the program's). A cell is 4 x 8 pixels, 16 bytes in a
 * row (two bytes across, the left byte's 8 rows first), at
 * $3000 + 640 row + 16 column: its glyph (tables.c, from the MZ characters)
 * ANDed with its ink's colour mask (bbc.s, bbc_draw). One ink a cell on
 * black, as on the MZ; the players' cells in their colours (green, yellow,
 * white, blue: the MZ's), which the flush keeps (cell_ink) until the code
 * changes, as the C64's colour RAM.
 * Time: the system VIA's CA1 (vertical sync, 50 Hz): a frame is 3 of them;
 * its T1 every 5 ms counts the tones down (bbc.s). The MOS is out once
 * plat_init runs: our interrupt through IRQ1V, no MOS calls, HAZEL paged in.
 * Input: the keyboard read key by key through the system VIA (its scan off):
 * key set A the cursor keys and SPACE (COPY when another player has key set
 * B), key set B W A S D and E; ESCAPE cancels (BREAK is a reset). The
 * analogue port's two sticks read as digital (the ADC's four channels in
 * turn, bbc.s), their buttons on the system VIA's PB4 and PB5.
 * Sound: the SN76489, voice 0 the steps, voice 1 the rest. */
#include <stdint.h>
#include <string.h>
#include "game.h"
#include "tables.h"

#define REG(a) (*(volatile uint8_t *)(a))
#define CRTC_A REG(0xfe00)
#define CRTC_D REG(0xfe01)
#define ULA_CTRL REG(0xfe20)
#define ULA_PAL REG(0xfe21)
#define SYS_ORB REG(0xfe40)
#define SYS_DDRA REG(0xfe43)
#define SYS_T1L REG(0xfe44)
#define SYS_T1H REG(0xfe45)
#define SYS_ACR REG(0xfe4b)
#define SYS_IFR REG(0xfe4d)
#define SYS_IER REG(0xfe4e)
#define SYS_ORA_NH REG(0xfe4f)
#define USR_T2L REG(0xfe68)
#define USR_T2H REG(0xfe69)
#define USR_ACR REG(0xfe6b)
#define USR_IFR REG(0xfe6d)
#define USR_IER REG(0xfe6e)
#define SEI() __asm__ volatile ("sei")
#define CLI() __asm__ volatile ("cli")

void bbc_irq(void);
void bbc_draw(void);
void bbc_flush_row(void);
void bbc_flush_tables(uint8_t title);
void bbc_clear(void);
void bbc_us_fold(void);
void snd_write(uint8_t b);
void bbc_rec_read(void);
extern uint16_t bbc_dscr;
extern const uint8_t *bbc_dg;
extern uint8_t bbc_dink, bbc_dinv;
extern uint8_t *bbc_fd, *bbc_fs, *bbc_fi;
extern uint16_t bbc_fv, bbc_fbits;
extern uint8_t bbc_fclear;
extern volatile uint8_t bbc_tone_q[3];
extern volatile uint8_t bbc_adc[4];
extern volatile uint32_t bbc_us_acc;
extern volatile uint16_t bbc_us_last;
extern uint8_t bbc_rec_buf[6], bbc_rec_bank;
extern uint16_t bbc_rec_off;

/* BBC colours: 0 black, 1 red, 2 green, 3 yellow, 4 blue, 5 magenta, 6 cyan, 7 white */
static const uint8_t player_colours[MAX_PLAYERS] = {2, 3, 7, 4};   /* the MZ's: green, yellow, white, blue */

/* ---- the microsecond clock: the user VIA's T2 (bbc.s) ---- */
#if defined(BBC_TEST) || defined(BBC_NETTIME)
#define BBC_TIMED 1
static uint32_t bbc_us(void) {
  uint32_t v;
  SEI();
  bbc_us_fold();
  v = bbc_us_acc;
  CLI();
  return v;
}
static uint32_t t_start;
#endif
#ifdef BBC_TEST
#include "rec_data.h"                     /* the recording's header and length (tools/build_bbc.py --test) */
#define REC_PER_BANK 2730u                /* records of 6 bytes in a 16 KB sideways RAM bank (from bank 5 on) */
#define TIMED_FRAMES REC_FRAMES
static uint16_t rec_n, frames;
static uint32_t t_flush_start;
#else
#define TIMED_FRAMES 0xffffu              /* BBC_NETTIME: every game frame (tools/bbc_match.py reads the figures) */
#endif
#ifdef BBC_TIMED
/* read by tools/bbc_test.py through MAME once done is 0x5a (the machine then stops); BBC_NETTIME, a network
 * build's frames timed: by tools/bbc_match.py at any time (done, bad and the mismatch unused) */
__attribute__((used, section(".data.bbc_low.test"))) struct {
  uint8_t done;                           /* 0x5a: finished (a value the memory had not before the program loaded) */
  uint8_t bad;                            /* 1: a hash differed */
  uint16_t bad_frame;                     /* the first frame whose hash differed */
  uint16_t late;                          /* game frames longer than 60 ms */
  uint16_t n;                             /* game frames timed */
  uint32_t flush;                         /* microseconds in the game flush, all frames */
  uint32_t work;                          /* microseconds of work, all frames */
  uint16_t longest;                       /* the longest frame's work, in 1/4 ms */
  uint16_t hist[256];                     /* frames by work in 1/4 ms (0-64 ms; longer in the last) */
  uint16_t got, want, nbad;               /* the first mismatch: our hash, the recording's; mismatches */
} bbc_test;
#endif

/* ---- menus and input ---- */
const char *const plat_joy_names[PLAT_JOY_TYPES] = {"NONE    ", "ANALOGUE"};
const char *const plat_kbd_a_alt_name = "CURSOR AND COPY ";

const char *plat_input_name(uint8_t input) {
  switch (input) {
  case INPUT_KBD_A: return "CURSOR AND SPACE";
  case INPUT_KBD_B: return "WASD AND E      ";
  case INPUT_JOY1:  return "JOYSTICK 1      ";
  case INPUT_JOY2:  return "JOYSTICK 2      ";
  }
  return "";
}

uint8_t plat_input_allowed(uint8_t input) {
  if (input == INPUT_JOY1 || input == INPUT_JOY2) return joy_type != JOY_NONE;
  return 1;
}

/* the internal key numbers (the column in bits 0-3, the row in 4-6): the system
 * VIA's port A selects one, its bit 7 reads it (the keyboard's scan off: the
 * addressable latch's bit 3 low, plat_init) */
enum {
  K_UP = 0x39, K_DOWN = 0x29, K_LEFT = 0x19, K_RIGHT = 0x79, K_SPACE = 0x62, K_COPY = 0x69,
  K_W = 0x21, K_A = 0x41, K_S = 0x51, K_D = 0x32, K_E = 0x22,
  K_ESCAPE = 0x70, K_DELETE = 0x59, K_RETURN = 0x49
};
static uint8_t key(uint8_t k) {
  uint8_t v;
  SEI();                                  /* (the interrupt writes the sound chip through the same port) */
  SYS_DDRA = 0x7f;
  SYS_ORA_NH = k;
  v = SYS_ORA_NH;
  CLI();
  return v & 0x80;
}

uint8_t plat_keys_a(void) {
  uint8_t k = 0;
#ifdef BBC_TEST
  return title_mode && (frames & 1) ? KEY_SPACE : 0;
#endif
  if (key(K_UP)) k |= KEY_UP;
  if (key(K_DOWN)) k |= KEY_DOWN;
  if (key(K_LEFT)) k |= KEY_LEFT;
  if (key(K_RIGHT)) k |= KEY_RIGHT;
  if (key(kbd_alt_fire ? K_COPY : K_SPACE)) k |= KEY_SPACE;
  return k;
}

uint8_t plat_keys_b(void) {
  uint8_t k = 0;
  if (key(K_W)) k |= KEY_UP;
  if (key(K_S)) k |= KEY_DOWN;
  if (key(K_A)) k |= KEY_LEFT;
  if (key(K_D)) k |= KEY_RIGHT;
  if (key(K_E)) k |= KEY_SPACE;
  return k;
}

/* the sticks: an axis at its high end is left or up (the ADC's channels 0, 1
 * the first stick's x, y; 2, 3 the second's); the buttons pull PB4, PB5 low */
uint8_t plat_joy(uint8_t n) {
  uint8_t k = 0, x = bbc_adc[n * 2], y = bbc_adc[n * 2 + 1];
  if (x >= 0xc0) k |= KEY_LEFT;
  else if (x < 0x40) k |= KEY_RIGHT;
  if (y >= 0xc0) k |= KEY_UP;
  else if (y < 0x40) k |= KEY_DOWN;
  if (!(SYS_ORB & (0x10 << n))) k |= KEY_SPACE;
  return k;
}

/* text entry: letters and digits, DELETE deletes, RETURN is 13, ESCAPE cancels */
static const uint8_t letter_keys[26] = {
  0x41, 0x64, 0x52, 0x32, 0x22, 0x43, 0x53, 0x54, 0x25, 0x45, 0x46, 0x56, 0x65,   /* A-M */
  0x55, 0x36, 0x37, 0x10, 0x33, 0x51, 0x23, 0x35, 0x63, 0x21, 0x42, 0x44, 0x61};  /* N-Z */
static const uint8_t digit_keys[10] = {0x27, 0x30, 0x31, 0x11, 0x12, 0x13, 0x34, 0x24, 0x15, 0x26};
uint8_t plat_key_char(void) {
  uint8_t i;
  if (key(K_ESCAPE)) return 0x1b;
  if (key(K_DELETE)) return 8;
  if (key(K_RETURN)) return 13;
  for (i = 0; i < 26; i++) if (key(letter_keys[i])) return (uint8_t)('A' + i);
  for (i = 0; i < 10; i++) if (key(digit_keys[i])) return (uint8_t)('0' + i);
  return 0;
}

uint8_t plat_break(void) {
  return key(K_ESCAPE);
}

/* ---- time ---- */
static uint8_t last_tick;

void plat_frame_sync(void) {                    /* 60 ms: 3 TV frames */
#ifdef BBC_TIMED
  if (t_start && bbc_test.n < TIMED_FRAMES) {
    uint32_t w = bbc_us() - t_start;
    uint16_t q = (uint16_t)(w >> 8);            /* about 1/4 ms (256 us) */
    bbc_test.work += w;
    bbc_test.hist[q > 255 ? 255 : q]++;
    if (q > bbc_test.longest) bbc_test.longest = q;
    bbc_test.n++;
    if ((uint8_t)(bbc_ticks - last_tick) > 3) bbc_test.late++;
  }
  t_start = 0;
#endif
  do input_hold();                              /* the keys pressed meanwhile (core/input.c), also after a late */
  while ((uint8_t)(bbc_ticks - last_tick) < 3); /* frame, which does not wait */
  last_tick = bbc_ticks;
#ifdef BBC_TIMED
  if (!title_mode) t_start = bbc_us();         /* the frame's work: from here to the next sync, the next flush included */
#endif
}

void plat_delay(void) {
  uint8_t t = bbc_ticks;
  while (bbc_ticks == t) ;
}

/* ---- sound: the MZ's tones on the SN76489, the game running on ----
 * frequency = 1108400 / ratio Hz; the chip's (4 MHz clock) is 125000 / N,
 * N 10 bits: N = ratio * 0.11278 (7391 / 65536), an octave up while it is
 * too low for 10 bits. The MZ's length is about 0.93 ms a unit; the
 * interrupt counts the tones down in 5 ms (bbc.s). */
void plat_tone(uint16_t ratio, uint8_t len) {
  uint8_t v = len == 14 ? 0 : 1, q = (uint8_t)(((uint16_t)len * 3 + 8) >> 4);
  uint32_t n = ((uint32_t)ratio * 7391u) >> 16;
  if (!ratio) return;
  while (n > 1023) n >>= 1;
  if (!n) n = 1;
  SEI();
  snd_write((uint8_t)(0x80 | v << 5 | (n & 15)));
  snd_write((uint8_t)(n >> 4));
  snd_write((uint8_t)(0x90 | v << 5 | 1));      /* loud: attenuation 2 dB */
  bbc_tone_q[v] = q ? q : 1;
  CLI();
}

/* ---- screen ---- */
static uint8_t mode = 0xff;
static uint8_t cell_ink[SCREEN_CELLS];          /* each cell's colour mask as drawn, | 0x80 inverse */

static void set_mode(uint8_t title) {           /* everything is drawn again */
  mode = title;
  memset(shadow_vram, 0xff, SCREEN_CELLS);
}

#define R(y) (0x3000 + (y) * 640u)
static const uint16_t row_addr[SCREEN_H] = {   /* each row's first cell on the screen */
  R(0), R(1), R(2), R(3), R(4), R(5), R(6), R(7), R(8), R(9), R(10), R(11), R(12), R(13), R(14), R(15), R(16), R(17),
  R(18), R(19), R(20), R(21), R(22), R(23), R(24)};
static uint16_t cell_addr(uint8_t x, uint8_t y) {
  return (uint16_t)(row_addr[y] + x * 16u);
}

/* one row's groups in bits (bbc.s: bbc_flush_row), draw_buf cleared after them when clear */
static void flush_row(uint8_t y, uint16_t bits, uint8_t clear) {
  uint16_t i = row_off[y];
  bbc_fd = draw_buf + i;
  bbc_fs = shadow_vram + i;
  bbc_fi = cell_ink + i;
  bbc_fv = row_addr[y];
  bbc_fbits = bits;
  bbc_fclear = clear;
  bbc_flush_row();
}

void flush_screen(void) {
  uint8_t y;
#ifdef BBC_TEST
  frames++;
  if (!title_mode && rec_n < REC_FRAMES) {       /* the record: the keys, the hash as it stood */
    bbc_rec_bank = (uint8_t)(5 + rec_n / REC_PER_BANK);
    bbc_rec_off = (uint16_t)(rec_n % REC_PER_BANK * 6);
    bbc_rec_read();
    if (hash_period && (bbc_rec_buf[4] | (uint16_t)(bbc_rec_buf[5] << 8)) != state_hash) {
      if (!bbc_test.bad) {
        bbc_test.bad = 1; bbc_test.bad_frame = rec_n;
        bbc_test.got = state_hash; bbc_test.want = bbc_rec_buf[4] | (uint16_t)(bbc_rec_buf[5] << 8);
      }
      bbc_test.nbad++;
    }
    memcpy(replay_keys, bbc_rec_buf, 4);
    rec_n++;
  }
#endif
  if (mode != title_mode) set_mode(title_mode);
  if (title_mode) {                             /* everything compared and cleared */
    bbc_flush_tables(1);
    for (y = 0; y < SCREEN_H; y++) {
      flush_row(y, 0x3ff, 0x80);
      if ((y & 3) == 3) input_hold();           /* a whole new screen takes about 0.2 s */
    }
    return;
  }
#ifdef BBC_TEST
  t_flush_start = bbc_us();
#endif
  bbc_flush_tables(0);
  for (y = 0; y < HUD_ROW; y++) {               /* the marked groups only (core/platform.h) */
    uint16_t bits = dirty[y].map | dirty[y].scr;
    if (!bits) continue;
    dirty[y].scr = 0;
    flush_row(y, bits, 0);
  }
  flush_row(HUD_ROW, 0x3ff, 0x80);              /* the status line, cleared */
#ifdef BBC_TEST
  if (rec_n <= REC_FRAMES) bbc_test.flush += bbc_us() - t_flush_start;
  if (rec_n >= REC_FRAMES && !bbc_test.done) {   /* the background: green, yellow (frames late) or red (a hash differed) */
    uint8_t c = bbc_test.bad ? 1 : bbc_test.late ? 3 : 2;
    ULA_PAL = (uint8_t)(c ^ 7);                   /* logical colour 0 */
    bbc_test.done = 0x5a;
    for (;;) ;                                   /* stop: tools/bbc_test.py reads the figures */
  }
#endif
}

/* a game cell in another colour (or inverse), when it is not so already */
static void recolour(uint16_t i, uint8_t x, uint8_t y, uint8_t c, uint8_t inv) {
  uint8_t ink = bbc_ink[c], a = shadow_vram[i];
  uint8_t mark = (uint8_t)(ink | (inv & 0x80));
  if (a == 0xff || cell_ink[i] == mark) return;  /* (0xff: the next flush draws it) */
  cell_ink[i] = mark;
  bbc_dscr = cell_addr(x, y);
  bbc_dg = bbc_glyphs + (bbc_game_glo[a] | (uint16_t)bbc_game_ghi[a] << 8);
  bbc_dink = ink;
  bbc_dinv = inv;
  bbc_draw();
}

void plat_player_colour(uint8_t x, uint8_t y, uint8_t player) {
  uint8_t c = (player & PLAYER_FLASH) ? ((player & 3) == 3 ? 7 : 4) : player_colours[player];   /* the bombs' blue; white for the blue player */
  recolour((uint16_t)(y * SCREEN_W + x), x, y, c, 0);
}

void plat_hud_colour(uint8_t x, uint8_t n, uint8_t player, uint8_t blank) {
  (void)blank;
  for (; n; n--, x++) recolour((uint16_t)(HUD_ROW * SCREEN_W + x), x, HUD_ROW, player_colours[player], 0);
}

/* a network match: this machine's player's entry as a bar in the player's colour, the letters black */
void plat_hud_own(uint8_t x, uint8_t n, uint8_t player) {
  for (; n; n--, x++) recolour((uint16_t)(HUD_ROW * SCREEN_W + x), x, HUD_ROW, player_colours[player], 0xff);
}

/* ---- the machine ---- */
static const uint8_t crtc_mode2[14] = {
  127, 80, 98, 0x28,                            /* horizontal: as the MOS's Mode 2 */
  38, 0, 25, 31,                                /* vertical: 39 rows of 8 lines (312), 25 shown, the sync centring them */
  0, 7, 0x20, 8,                                /* no interlace, 8 lines a row, no cursor */
  0x06, 0x00};                                  /* the screen at $3000 (in 8-byte units: $0600) */

void plat_init(void) {
  uint8_t r;
  SEI();
  /* the MOS out: no interrupt but ours */
  REG(0xfe4e) = 0x7f; REG(0xfe4d) = 0x7f;       /* the system VIA */
  USR_IER = 0x7f; USR_IFR = 0x7f;               /* the user VIA */
  REG(0xfe08) = 0x03;                           /* the ACIA reset */
  *(void (**)(void))0x204 = bbc_irq;            /* IRQ1V */
  /* the screen: Mode 2, 25 rows, in the shadow RAM, black until drawn */
  for (r = 0; r < 16; r++) ULA_PAL = (uint8_t)(r << 4 | 7);   /* all black while the screen is cleared */
  for (r = 0; r < 14; r++) { CRTC_A = r; CRTC_D = crtc_mode2[r]; }
  ULA_CTRL = 0xf4;                              /* Mode 2: 2 MHz, 20 characters a line (80 bytes), no flash */
  bbc_clear();
  REG(0xfe34) = 0x09;                           /* ACCCON: HAZEL, the shadow screen shown */
  for (r = 0; r < 16; r++) ULA_PAL = (uint8_t)(r << 4 | ((r & 7) ^ 7));   /* logical n: colour n (8-15 not flashing) */
  /* the keyboard read key by key (the scan off: the latch's bit 3 low); the sound chip silent */
  SYS_ORB = 0x03;
  snd_write(0x9f); snd_write(0xbf); snd_write(0xdf); snd_write(0xff);
  /* the timers: the system VIA's T1 every 5 ms (the tones), the user VIA's T2 the microsecond clock */
  SYS_ACR = (uint8_t)((SYS_ACR & 0x3f) | 0x40); /* T1 free-running */
  SYS_T1L = (uint8_t)4998; SYS_T1H = (uint8_t)(4998 >> 8);
  USR_ACR = (uint8_t)(USR_ACR & 0xdf);          /* T2 timed: it counts on past 0 */
  USR_T2L = 0xff; USR_T2H = 0xff;
  bbc_us_last = 0xffff;
  REG(0xfe18) = 0;                              /* the ADC (the Master's at $FE18): channel 0, 8 bits */
  REG(0xfe4e) = 0x80 | 0x02 | 0x40 | 0x10;      /* the system VIA: CA1 (vsync), T1, CB1 (the ADC) */
  joy_type = JOY_NONE;                          /* no stick unless asked for: an empty port reads anything */
  set_mode(1);
#ifdef BBC_TEST
  match_seed = rec_head[4] | (uint16_t)(rec_head[5] << 8);
  menu_mode = rec_head[6]; menu_players = rec_head[7];
  memcpy(menu_inputs, rec_head + 8, 4);
#ifdef TEST_HASH_OFF
  hash_period = 0;                               /* a standalone game: no hash, nothing checked */
#else
  hash_period = rec_head[12];
#endif
  replay_active = 1;
  joy_type = JOY_BBC;                            /* the recordings' players 3 and 4 have the sticks */
#endif
  CLI();
  last_tick = bbc_ticks;
}
