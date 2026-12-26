/* Apple IIe (64 KB; the enhanced IIe, the IIc, the IIgs): the platform
 * layer (core/platform.h), step 1 of docs/port-apple2.md: local play.
 *
 * Screen: hi-res page 1 (280 x 192, $2000), the 40 x 24 cells of 7 x 8
 * pixels, look A: each cell the MZ glyph (its rightmost column dropped) in
 * one of hi-res's colours, a colour being the pixels of one phase (green and
 * violet: palette 0, orange and blue: palette 1, the byte's bit 7), white all
 * pixels (made 2 pixels wide, against colour fringes). The players green,
 * orange, blue and violet, players 3 and 4 hollow (a monochrome monitor
 * shows no colours). The status line (row 24) is drawn over the bottom wall
 * (PLAT_ROWS 24). When the screen switches between title and game every
 * code's 16 screen bytes (8 lines, even and odd columns) are made into
 * a2_planes, which the flush (apple2.s) copies.
 * Time: the IIe's vertical blank flag ($C019), polled (apple2.s): a frame is
 * 3 PAL fields, or 4,3,4,3,4 NTSC ones (3.6), the rate measured at the start.
 * Interrupts stay off.
 * Input: the keyboard tells the last key and whether some key is down: one
 * keyboard player, the arrows, fire Open Apple (button 0, its own line) or
 * SPACE; joystick 1 (paddles 0 and 1, fire button 1, and button 0 when the
 * keyboard does not play), joystick 2 through a splitter (paddles 2 and 3,
 * button 2). ESC cancels, DELETE or the left arrow deletes.
 * Sound: the speaker, clicked by the CPU while the game waits: in a game
 * frame only its first tone, at a third of its length (the 48K Spectrum's
 * rule). */
#include <stdint.h>
#include <string.h>
#include "game.h"
#include "tables.h"

#define REG(a) (*(volatile uint8_t *)(a))

void a2_poll(void);
void a2_flush_game(void);
void a2_flush_title(void);
void a2_beep(uint8_t half, uint16_t count);
uint16_t a2_paddles(void);
uint16_t a2_wait(uint8_t target);
void a2_auxmove(uint8_t to_aux);                   /* the firmware's AUXMOVE ($C311), from $3C/$3D-$3E/$3F to $42/$43 */
extern const uint8_t a2_row_lo[24], a2_row_hi[24];

/* the screen bytes of every code: plane l (line l) of the even columns at l * 256, the odd ones 2 KB on */
#ifdef A2_COMPACT                                   /* the network build: line l's byte at l * 256, the even and odd */
__attribute__((section(".lowbss.a2_planes"), aligned(256))) uint8_t a2_planes[2048];   /* columns' masks apart */
__attribute__((section(".lowbss.a2_masks"), aligned(256))) uint8_t a2_masks[512];
#else
__attribute__((section(".lowbss.a2_planes"), aligned(256))) uint8_t a2_planes[4096];
#endif

uint8_t a2_ntsc;
uint16_t a2_field;                                  /* a2_wait's loops in a TV field (plat_init) */
uint8_t a2_tone_played;

#ifdef APPLE2_TEST
/* the recording, written into auxiliary memory at $0800 by tools/apple2_test.py, which sets go;
 * read through the firmware's AUXMOVE (apple2.s). Each game frame's work in cycles goes to
 * auxiliary memory from $6000 on; the figures here, read once done is 1. */
#define REC_AUX 0x0800u
#define WORK_AUX 0x6000u
__attribute__((used)) volatile struct {
  uint8_t go, done, ntsc;
  uint16_t rec_len;                       /* (from the test) */
  uint16_t bad;                           /* the first record whose hash differs (its offset), 0: none */
  uint16_t late;                          /* game frames longer than 60 ms */
  uint16_t n;                             /* game frames timed */
  uint16_t ticks_start, frames_start;     /* (the clock at the first timed frame: the test compares it with the fields) */
  uint16_t field;                         /* a2_wait's loops a TV field */
  uint16_t ticks;                         /* the blanks counted, 16 bits (against the fields that passed: none missed?) */
} a2_test;
static uint16_t rec_pos = 16, frames;
static uint8_t timing, tick_seen;
#define ZP16(a) (*(volatile uint16_t *)(a))
static void a2_auxread(void *dst, uint16_t src, uint8_t n) {
  ZP16(0x3c) = src; ZP16(0x3e) = (uint16_t)(src + n - 1); ZP16(0x42) = (uint16_t)dst;
  a2_auxmove(0);
}
static void a2_auxwrite(uint16_t dst, const void *src, uint8_t n) {
  ZP16(0x3c) = (uint16_t)src; ZP16(0x3e) = (uint16_t)((uint16_t)src + n - 1); ZP16(0x42) = dst;
  a2_auxmove(1);
}
#endif

/* ---- menus and input ---- */
const char *const plat_joy_names[PLAT_JOY_TYPES] = {"NONE    ", "APPLE   "};
const char *const plat_kbd_a_alt_name = "ARROWS AND APPLE";

const char *plat_input_name(uint8_t input) {
  switch (input) {
  case INPUT_KBD_A: return "ARROWS AND APPLE";
  case INPUT_JOY1:  return "JOYSTICK 1      ";
  case INPUT_JOY2:  return "JOYSTICK 2      ";
  }
  return "";
}

uint8_t plat_input_allowed(uint8_t input) {         /* one keyboard player: it tells one key at a time */
  if (input == INPUT_JOY1 || input == INPUT_JOY2) return joy_type != JOY_NONE;
  return input == INPUT_KBD_A;
}

/* $C000: the last key (bit 7: pressed since $C010 was read), $C010: bit 7 some key is down */
/* The keyboard tells only the last key pressed and whether some key is still down: SPACE pressed while
 * an arrow is held hides the arrow, and its release does not show (the arrow still down). So SPACE counts
 * as down from its press while some key is, for 6 TV fields at most (the keyboard's repeat presses it again
 * while it is held), and while some key is down after it the last arrow goes on (Open Apple, its own line,
 * is the fire key a player holds). */
static uint8_t kb_last, kb_down, kb_new, kb_dir, kb_space, kb_space_at;
static void kb_poll(void) {
  uint8_t k = REG(0xc000);
  if (k & 0x80) {
    kb_last = kb_new = (uint8_t)(k & 0x7f);
    if (kb_last == ' ') kb_space = 1, kb_space_at = a2_ticks;
    else kb_dir = kb_last;
  }
  kb_down = (uint8_t)(REG(0xc010) & 0x80);           /* (and the strobe cleared) */
  if (!kb_down || (uint8_t)(a2_ticks - kb_space_at) > 6) kb_space = 0;
  if (!kb_down) kb_dir = 0;
}

uint8_t plat_keys_a(void) {
  uint8_t k = 0;
#ifdef APPLE2_TEST
  return title_mode && (frames & 1) ? KEY_SPACE : 0;
#endif
  kb_poll();
  if (kb_down)
    switch (kb_dir) {
    case 0x08: k = KEY_LEFT; break;
    case 0x15: k = KEY_RIGHT; break;
    case 0x0b: k = KEY_UP; break;
    case 0x0a: k = KEY_DOWN; break;
    }
  if (kb_space) k |= KEY_SPACE;
  if (REG(0xc061) & 0x80) k |= KEY_SPACE;            /* Open Apple: button 0 */
  return k;
}

uint8_t plat_keys_b(void) { return 0; }

static uint8_t playing(uint8_t input) {            /* a player of the menu plays with it */
  uint8_t i;
  for (i = 0; i < menu_players; i++) if (menu_inputs[i] == input) return 1;
  return 0;
}

/* The paddles, read in input_hold (the frame's wait, and once a late frame), at most once in two TV fields
 * (their timers must run out before they start again) and only for a joystick a player plays with;
 * plat_joy (the frame's read) takes what they read last. */
static uint8_t pdl_lo, pdl_hi, pdl_tick = 0x80;
static uint8_t pdl_skip, pdl_skipped;              /* plat_frame_sync: this frame's wait has less than a TV field left */
static void read_paddles(void) {
  uint16_t p;
  if (joy_type == JOY_NONE || (!playing(INPUT_JOY1) && !playing(INPUT_JOY2))) return;
  if ((uint8_t)(a2_ticks - pdl_tick) < 2) return;
  if (pdl_skip) return;                             /* a frame near late: last frame's */
  p = a2_paddles();                                 /* (1.9 ms) */
  pdl_lo = (uint8_t)p; pdl_hi = (uint8_t)(p >> 8);
  pdl_tick = a2_ticks;
}

uint8_t plat_joy(uint8_t n) {
  uint8_t k = 0, lo, hi;
  if (joy_type == JOY_NONE || !playing((uint8_t)(INPUT_JOY1 + n))) return 0;
  lo = (uint8_t)(n ? pdl_lo >> 2 : pdl_lo); hi = (uint8_t)(n ? pdl_hi >> 2 : pdl_hi);
  if (lo & 1) k |= KEY_LEFT;
  if (hi & 1) k |= KEY_RIGHT;
  if (lo & 2) k |= KEY_UP;
  if (hi & 2) k |= KEY_DOWN;
  if (n) { if (REG(0xc063) & 0x80) k |= KEY_SPACE; }
  else if ((REG(0xc062) & 0x80) || (!playing(INPUT_KBD_A) && (REG(0xc061) & 0x80))) k |= KEY_SPACE;
  return k;
}

/* the keys pressed meanwhile (core/input.c's, PLAT_OWN_HOLD: the paddles read here first) */
void input_hold(void) {
  uint8_t s, k;
  read_paddles();
  for (s = INPUT_KBD_A; s <= INPUT_JOY2; s++) {
    k = input_now(s);
    input_last[s] &= k;                             /* let go meanwhile: up at the last read from now on */
    input_held[s] |= k & (uint8_t)~input_last[s];
  }
}

uint8_t plat_key_char(void) {                       /* letters and digits, 8 delete, 13 RETURN, 0x1b ESC */
  uint8_t c;
  kb_poll();
  c = kb_new; kb_new = 0;
  if (c >= 'a' && c <= 'z') return (uint8_t)(c - 32);
  if ((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == 13 || c == 0x1b) return c;
  if (c == 0x7f || c == 0x08) return 8;
  return 0;
}

uint8_t plat_break(void) {
  kb_poll();
  return kb_down && kb_last == 0x1b;
}

/* ---- time ---- */
static uint8_t last_tick, ntsc_step;

void plat_frame_sync(void) {                        /* 60 ms: 3 PAL fields, or 4,3,4,3,4 NTSC ones (3.6) */
  uint8_t need = 3, target;
  a2_poll();
  if (a2_ntsc) { need = (ntsc_step & 1) ? 3 : 4; if (++ntsc_step == 5) ntsc_step = 0; }
  target = (uint8_t)(last_tick + need);
  {                                                 /* the paddles (1.9 ms) skipped in a frame near late, never twice running */
    uint8_t left = (uint8_t)(target - a2_ticks);
    pdl_skip = (uint8_t)((left < 2 || left >= 0x80) && !pdl_skipped);
    pdl_skipped = pdl_skip;
  }
#ifdef APPLE2_TEST
  a2_test.ticks += (uint8_t)(a2_ticks - tick_seen); tick_seen = a2_ticks;
  if (timing) {
    uint16_t w;                                     /* the work in a2_wait's loops (a2_field a TV field) */
    input_hold();                                   /* (first, as the wait's loop below has it: the paddles) */
    if ((uint8_t)(a2_ticks - last_tick) >= need) a2_test.late++, w = 0xffff;
    else w = (uint16_t)(need * a2_field - a2_wait(target));
    if (a2_test.n < 3000) a2_auxwrite(WORK_AUX + 2 * a2_test.n, &w, 2);
    a2_test.n++;
  }
#endif
  do { input_hold(); a2_poll(); }                   /* the keys pressed meanwhile (core/input.c), also after a late */
  while ((uint8_t)(target - a2_ticks) < 0x80 && a2_ticks != target);   /* frame, which does not wait */
  last_tick = a2_ticks;
  pdl_skip = 0;                                     /* (the title, the lobby: no frame to keep) */
  a2_tone_played = 0;                               /* a new frame: one tone again */
}

void plat_delay(void) {
  uint8_t t = a2_ticks;
  do a2_poll(); while (a2_ticks == t);
}

/* ---- sound: the MZ's tones on the speaker ----
 * The MZ's tone is 1108400 / ratio Hz for len * 0.93 ms: a half period of
 * ratio * 0.46 cycles here, len * 2062 / ratio clicks. a2_beep's period is
 * 38 + 7 * half cycles. */
void plat_tone(uint16_t ratio, uint8_t len) {
  uint16_t h, count;
  if (!title_mode) {
    if (a2_tone_played) return;
    a2_tone_played = 1;
  }
  if (ratio < 0x100) ratio = 0x100;
  h = (uint16_t)((ratio >> 4) + (ratio >> 8));       /* (ratio * 0.46 - 38) / 7, near enough */
  h = h > 260 ? 255 : (h > 5 ? h - 5 : 1);
  count = (uint16_t)((uint16_t)len * 129 / (ratio >> 4));   /* len * 2062 / ratio in 16 bits */
  if (!title_mode) count /= 3;
  if (count < 2) count = 2;
  a2_beep((uint8_t)h, count);
}

/* ---- screen ---- */
static uint8_t mode = 0xff;

/* a glyph row (bit 0 the leftmost pixel) as a screen byte in a colour, at an even (odd 0) or odd column */
static uint8_t expand(uint8_t g, uint8_t colour, uint8_t odd) {
  uint8_t ph, pal;
  switch (colour & 7) {
  case A2_GREEN:  ph = 1; pal = 0; break;
  case A2_VIOLET: ph = 0; pal = 0; break;
  case A2_ORANGE: ph = 1; pal = 0x80; break;
  case A2_BLUE:   ph = 0; pal = 0x80; break;
  default: return (uint8_t)((g | (g << 1)) & 0x7f);   /* white, 2 pixels wide */
  }
  /* a colour pixel is a pair of pixels (an even and the odd one after it on the line): lit when the
   * glyph has either, shown on its phase's pixel: bit i is on the line's even pixels when i ^ odd is even */
  g = (uint8_t)(ph ? g | (g << 1) : g | (g >> 1));
  return (uint8_t)((g & ((odd ^ ph) ? 0x2a : 0x55)) | pal);
}

/* expand() as tables, by colour (A2_WHITE..A2_BLUE, from 1), column parity and glyph row (plat_init) */
__attribute__((section(".lc1bss"))) static uint8_t exp_tab[5][2][128];   /* (bank 1) */
/* the colour each cell was drawn in by plat_player_colour and the status line's (1-5, | 0x40 inverse),
 * 0: as the flush draws it, which clears it (apple2.s): a cell already in its colour is not drawn again */
__attribute__((section(".lcbss"))) uint8_t a2_col[SCREEN_CELLS];

/* The language card's bank 1 (the glyphs and code tables, exp_tab: apple2.ld) in, and bank 2 (the
 * network code) back: two reads of a soft switch each, a compiler barrier (no table read moved across) */
#define BANK1() __asm__ volatile ("bit 0xc08b\n bit 0xc08b" ::: "memory")
#define BANK2() __asm__ volatile ("bit 0xc083\n bit 0xc083" ::: "memory")

static void make_exp(void) {
  uint8_t c, o, g;
  BANK1();
  for (c = 0; c < 5; c++)
    for (o = 0; o < 2; o++) {
      for (g = 0; g < 128; g++) exp_tab[c][o][g] = expand(g, (uint8_t)(c + 1), o);
      a2_poll();
    }
  BANK2();
}

static uint8_t row_of(const uint8_t *rows, uint8_t l, uint8_t colour) {
  uint8_t v = rows[l];
  if ((colour & A2_HOLLOW) && (l == 2 || l == 6)) v &= (uint8_t)~0x44;   /* the blocks' centres: columns 2 and 6 */
  return v;
}

static void make_planes(uint8_t title) {
  uint16_t c;
  uint8_t l;
  const uint8_t *gt = title ? a2_title_glyph : a2_game_glyph, *ct = title ? a2_title_colour : a2_game_colour;
  BANK1();
  for (c = 0; c < 256; c++) {
    uint8_t col = ct[c];
    const uint8_t *rows = a2_glyphs + (uint16_t)gt[c] * 8, *e0 = exp_tab[(col & 7) - 1][0], *e1 = exp_tab[(col & 7) - 1][1];
#ifdef A2_COMPACT
    {                                               /* a colour's byte is its pixels of both phases masked to one */
      uint8_t ph = (uint8_t)((col & 7) == A2_GREEN || (col & 7) == A2_ORANGE);
      uint8_t white = (uint8_t)((col & 7) == A2_WHITE);
      a2_masks[c] = white ? 0xff : (uint8_t)(ph ? 0xaa : 0xd5);           /* even columns: (odd ^ ph) ? 0x2a : 0x55 */
      a2_masks[256 + c] = white ? 0xff : (uint8_t)(ph ? 0xd5 : 0xaa);
      for (l = 0; l < 8; l++) {
        uint8_t v = row_of(rows, l, col);
        a2_planes[(uint16_t)l * 256 + c] = (uint8_t)(e0[v] | e1[v]);   /* (the two masks are complements: both phases) */
      }
    }
#else
    for (l = 0; l < 8; l++) {
      uint8_t v = row_of(rows, l, col);
      a2_planes[(uint16_t)l * 256 + c] = e0[v];
      a2_planes[2048 + (uint16_t)l * 256 + c] = e1[v];
    }
#endif
    a2_poll();
  }
  BANK2();
}

static void set_mode(uint8_t title) {               /* everything is drawn again */
  mode = title;
  make_planes(title);
  memset(shadow_vram, 0xff, SCREEN_CELLS);
  memset(a2_col, 0xff, SCREEN_CELLS);               /* unknown: the colouring draws, the flush's drawing clears it */
  kb_new = 0;                                       /* no key of the game for the text entry */
  memset((void *)0x2000, 0, 0x2000);
}

/* cell x of row y (of draw_buf) in a colour on screen row r (inverse: the bar of plat_hud_own), unless it is
 * already: in that colour, or drawn by the flush in its code's own colour, the same */
static void draw_cell(uint8_t x, uint8_t y, uint8_t r, uint8_t colour, uint8_t inverse) {
  uint16_t i = (uint16_t)y * SCREEN_W + x;
  uint8_t l, mark = (uint8_t)((colour & 7) | inverse), code = shadow_vram[i];
  const uint8_t *rows, *e;
  uint8_t *p;
  if (a2_col[i] == mark) return;
  BANK1();
  if (!a2_col[i] && !inverse && (mode ? a2_title_colour : a2_game_colour)[code] == colour) { a2_col[i] = mark; BANK2(); return; }
  a2_col[i] = mark;
  rows = a2_glyphs + (uint16_t)(mode ? a2_title_glyph : a2_game_glyph)[code] * 8;
  e = exp_tab[(colour & 7) - 1][x & 1];
  p = (uint8_t *)((uint16_t)a2_row_lo[r] | (uint16_t)a2_row_hi[r] << 8) + x;
  for (l = 0; l < 8; l++, p += 0x400) {
    uint8_t v = row_of(rows, l, colour);
    if (inverse) v = (uint8_t)(~v & 0x7f);
    *p = e[v];
  }
  BANK2();
}

static const uint8_t player_colours[MAX_PLAYERS] = {A2_GREEN, A2_ORANGE, A2_BLUE | A2_HOLLOW, A2_VIOLET | A2_HOLLOW};

void flush_screen(void) {
#ifdef APPLE2_TEST
  frames++;
  if (!title_mode && rec_pos + 6 <= a2_test.rec_len) {   /* the hash checked */
    uint8_t r[6];
    a2_auxread(r, REC_AUX + rec_pos, 6);
    if (hash_period && (r[4] | (uint16_t)(r[5] << 8)) != state_hash && !a2_test.bad) a2_test.bad = rec_pos;
    memcpy(replay_keys, r, 4); rec_pos += 6;
    if (!timing && frames > 40) { timing = 1; a2_test.ticks_start = a2_ticks; }
  } else if (!title_mode && !a2_test.done) {
    a2_test.done = 1;
  }
#endif
  if (mode != title_mode) set_mode(title_mode);
  if (title_mode) a2_flush_title();
  else a2_flush_game();
}

void plat_player_colour(uint8_t x, uint8_t y, uint8_t player) {
  draw_cell(x, y, y == HUD_ROW ? HUD_ROW - 1 : y, (player & PLAYER_FLASH) ? A2_WHITE : player_colours[player], 0);
}

void plat_hud_colour(uint8_t x, uint8_t n, uint8_t player, uint8_t blank) {
  uint8_t c = (uint8_t)(player_colours[player] & 7);
  (void)blank;
  for (; n; n--, x++)
    if ((a2_col + HUD_ROW * SCREEN_W)[x] != c) draw_cell(x, HUD_ROW, HUD_ROW - 1, c, 0);   /* (in it already: no call) */
}

/* a network match: this machine's player's entry inverse in the player's colour, every frame */
void plat_hud_own(uint8_t x, uint8_t n, uint8_t player) {
  for (; n; n--, x++) draw_cell(x, HUD_ROW, HUD_ROW - 1, (uint8_t)(player_colours[player] & 7), 0x40);
}

/* the variables out of main RAM (apple2.ld, by their sections): the C runtime zeroes .bss only */
extern uint8_t __low2bss_start[], __low2bss_size[], __page2bss_start[], __page2bss_size[], __bootbss_start[],
  __bootbss_size[], __lcebss_start[], __lcebss_size[], __lowfree_start[], __lowfree_size[], __text1bss_start[],
  __text1bss_size[], __text2bss_start[], __text2bss_size[], __text3bss_start[], __text3bss_size[],
  __text4bss_start[], __text4bss_size[];
#define ZERO(n) memset(__##n##_start, 0, (uint16_t)__##n##_size)

void plat_init(void) {
  uint16_t a, b;
  __asm__ volatile ("sei");
  ZERO(low2bss); ZERO(page2bss); ZERO(bootbss); ZERO(lcebss); ZERO(text1bss); ZERO(text2bss); ZERO(text3bss);
  ZERO(text4bss);
  if ((uint16_t)__lowfree_size) ZERO(lowfree);
  REG(0xc000) = 0;                                  /* 80STORE off */
  REG(0xc00c) = 0;                                  /* 80 columns off */
  REG(0xc05f) = 0;                                  /* AN3 on: no double hi-res */
  memset((void *)0x2000, 0, 0x2000);
  (void)REG(0xc050); (void)REG(0xc052); (void)REG(0xc054); (void)REG(0xc057);   /* hi-res page 1, full screen */
  /* the rate: a TV field is 20,280 cycles on PAL, 17,030 on NTSC: about 632 and 530 of a2_wait's loops */
  a2_wait((uint8_t)(a2_ticks + 1));
  a2_wait((uint8_t)(a2_ticks + 1));
  a = a2_wait((uint8_t)(a2_ticks + 1));
  b = a2_wait((uint8_t)(a2_ticks + 1));
  a2_ntsc = (uint8_t)(a + b < 2 * 581);       /* about 530 loops a field on NTSC, 632 on PAL */
  a2_field = (uint16_t)((a + b) >> 1);
  joy_type = JOY_APPLE;
  make_exp();
  set_mode(1);
#ifdef APPLE2_TEST
  a2_test.ntsc = a2_ntsc; a2_test.field = a2_field;
  while (!a2_test.go) a2_poll();
  {
    uint8_t h[16];
    a2_auxread(h, REC_AUX, 16);
    match_seed = h[4] | (uint16_t)(h[5] << 8);
    menu_mode = h[6]; menu_players = h[7];
    memcpy(menu_inputs, h + 8, 4);
#ifdef TEST_HASH_OFF
    hash_period = 0;                                /* a standalone game: no hash, nothing checked */
#else
    hash_period = h[12];
#endif
  }
  replay_active = 1;
#endif
  last_tick = a2_ticks;
}
