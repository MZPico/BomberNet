/* Screen layers and cell helpers (portable C). */
#include <stdint.h>
#include <string.h>
#include "game.h"
#ifdef DIRTY_CHECK
#include <assert.h>
#endif

uint8_t draw_buf[SCREEN_CELLS];
uint8_t map_layer[SCREEN_CELLS];
uint8_t shadow_vram[SCREEN_CELLS];
uint8_t title_mode;
#ifndef PLAT_FULL_FRAME
dirty_t dirty[HUD_ROW];
#endif

const uint16_t row_off[SCREEN_H] = {
    0,  40,  80, 120, 160, 200, 240, 280, 320, 360, 400, 440, 480,
  520, 560, 600, 640, 680, 720, 760, 800, 840, 880, 920, 960,
};

#ifdef HOST
#include <assert.h>
uint8_t *draw_at(uint8_t x, uint8_t y) {
  assert(x < SCREEN_W && y < SCREEN_H);
  return draw_buf + row_off[y] + x;
}

uint8_t *map_at(uint8_t x, uint8_t y) {
  assert(x < SCREEN_W && y < SCREEN_H);
  return map_layer + row_off[y] + x;
}
#endif

#ifndef PLAT_FULL_FRAME
/* The groups a game frame changed (game.h); cpu/z80/loops.c and
 * cpu/6502/loops.s have them in assembly (PLAT_ASM_MARK). */
const uint16_t grp_bit[SCREEN_W / 4 + 1] = {1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 0};
const uint16_t grp_span[SCREEN_W / 4 - 1] = {0xf, 0x1e, 0x3c, 0x78, 0xf0, 0x1e0, 0x3c0, 0x380, 0x300};   /* groups k..k+3 */
#ifndef PLAT_ASM_MARK
void mark_rows(uint8_t y, uint8_t n, uint16_t bits) ASM_ARGS {
  dirty_t *d = dirty + y;
#ifdef HOST
  assert(n && y + n <= HUD_ROW);
#endif
  for (; n; n--, d++) d->map |= bits;
}

void mark_tile(uint8_t x, uint8_t y) ASM_ARGS {
#ifdef HOST
  assert(x < SCREEN_W - 1 && y < HUD_ROW - 1);
#endif
  mark_rows(y, 2, grp_bit[x >> 2] | grp_bit[(x + 1) >> 2]);   /* (x 39 would be the wall: never) */
}

/* an explosion at x, y: the cross of its arms, 2 cells wide, 4 out
 * (blast_pattern): rows y, y+1 from x-4 to x+5 (four groups at most), and
 * columns x, x+1 from y-4 to y+5. Marked here once for the whole blast, not
 * cell by cell in blast_cell_* of bomb.c (see the zsdcc note there). */
void mark_blast(uint8_t x, uint8_t y) ASM_ARGS {
  uint8_t y0 = y > 4 ? y - 4 : 0, y1 = y < HUD_ROW - 5 ? y + 5 : HUD_ROW - 1;
  mark_rows(y, 2, grp_span[x > 4 ? (x - 4) >> 2 : 0]);
  mark_rows(y0, y1 - y0 + 1, grp_bit[x >> 2] | grp_bit[(x + 1) >> 2]);
}
#endif

void dirty_all(void) {
  mark_rows(0, HUD_ROW, DIRTY_ROW);
}

/* draw_buf is the map again (composite_map over a cleared buffer, at a
 * stage's start): what was marked is for the flush only */
void dirty_settle(void) {
  uint8_t y;
  for (y = 0; y < HUD_ROW; y++) { dirty[y].scr |= dirty[y].map; dirty[y].map = 0; }
}
#endif

/* 2x2 tile from a 16-wide tile sheet: code, code+1 / code+16, code+17 */
void put_tile(uint8_t *p, uint8_t code) {
  p[0] = code;
  p[1] = code + 1;
  p[SCREEN_W] = code + 16;
  p[SCREEN_W + 1] = code + 17;
}

void fill_2x2(uint8_t *p, uint8_t code) {
  p[0] = code;
  p[1] = code;
  p[SCREEN_W] = code;
  p[SCREEN_W + 1] = code;
}

uint8_t is_2x2_clear(const uint8_t *p) {
  if (p[0] != C_SPACE) return p[0];
  if (p[1] != C_SPACE) return p[1];
  if (p[SCREEN_W] != C_SPACE) return p[SCREEN_W];
  return p[SCREEN_W + 1];
}

#ifndef PLAT_ASM_TEXT
void print_string(uint8_t *p, const char *s) ASM_ARGS {
  while (*s) *p++ = (uint8_t)*s++;
}
#endif

#ifndef PLAT_ASM_TEXT                 /* cpu/z80/loops.c on the Z80 machines */
/* digits are logical codes 0..9; no division (sccz80 calls a slow helper) */
void print_num2(uint8_t *p, uint8_t v) ASM_ARGS {
  uint8_t q = 0;
  while (v >= 10) { v -= 10; q++; }
  p[0] = q;
  p[1] = v;
}

static const uint16_t pow10[4] = {10000, 1000, 100, 10};

NOINLINE void print_num5(uint8_t *p, uint16_t v) ASM_ARGS {
  uint8_t i;
  for (i = 0; i < 4; i++) {
    uint16_t d = pow10[i];
    uint8_t q = 0;
    while (v >= d) { v -= d; q++; }
    *p++ = q;
  }
  *p++ = (uint8_t)v;
  *p = 0;                       /* the original always shows a trailing 0 */
}

void print_num4(uint8_t *p, uint16_t v) ASM_ARGS {
  uint8_t i;
  if (v > 9999) v = 9999;
  for (i = 1; i < 4; i++) {
    uint16_t d = pow10[i];
    uint8_t q = 0;
    while (v >= d) { v -= d; q++; }
    *p++ = q;
  }
  *p++ = (uint8_t)v;
  *p = 0;
}
#endif

/* game-mode glyph for each letter A..Z (0 = not available) */
const uint8_t hud_letters[26] = {          /* public: cpu/z80/loops.c reads it */
  0x95, 0x15, 0x11, 0x97, 0x14, 0xbe, 0x31, 0x98, 0x99, 0x00, 0x8f, 0x93, 0x94,
  0x17, 0x12, 0x92, 0x00, 0x13, 0x10, 0x30, 0x18, 0x9e, 0x8e, 0x9f, 0x96, 0x00,
};

#ifndef PLAT_ASM_TEXT
void hud_text(uint8_t *p, const char *s) ASM_ARGS {
  while (*s) {
    uint8_t c = (uint8_t)*s++;
    if (c >= 'A' && c <= 'Z') c = hud_letters[c - 'A'];
    else if (c >= '0' && c <= '9') c -= '0';
    else c = C_SPACE;
    *p++ = c;
  }
}
#endif

/* title mode: letters and space are direct, digits are codes 0..9, '-' is
 * 40h; anything else would hit the logo graphics, so it becomes a space */
#ifndef PLAT_ASM_TEXT
void title_text(uint8_t *p, const char *s) ASM_ARGS {
  while (*s) {
    uint8_t c = (uint8_t)*s++;
    if (c >= '0' && c <= '9') c -= '0';
    else if (c == '-') c = 0x40;
    else if (!((c >= 'A' && c <= 'Z') || c == ' ')) c = C_SPACE;
    *p++ = c;
  }
}
#endif

/* yellow text in title mode: letters 60h-79h, digits 7Ah-7Fh / 25h-28h, dash 29h */
/* greyed-out menu text (blue): letters only */
#ifndef PLAT_ASM_TEXT
void title_text_dim(uint8_t *p, const char *s) ASM_ARGS {
  while (*s) {
    uint8_t c = (uint8_t)*s++;
    *p++ = (c >= 'A' && c <= 'Z') ? (uint8_t)(0xe0 + (c - 'A')) : C_SPACE;
  }
}
#endif

#ifndef PLAT_ASM_TEXT
void title_text_hl(uint8_t *p, const char *s) ASM_ARGS {
  while (*s) {
    uint8_t c = (uint8_t)*s++;
    if (c >= 'A' && c <= 'Z') c = 0x60 + (c - 'A');
    else if (c >= '0' && c <= '5') c = 0x7a + (c - '0');
    else if (c >= '6' && c <= '9') c = 0x25 + (c - '6');
    else if (c == '-') c = 0x29;
    else c = C_SPACE;
    *p++ = c;
  }
}
#endif

/* inverse video in title mode (a light bar, dark text: the lobby's highlighted
 * rows), on codes the title never draws: A-L 80h-8Bh, M-Z 8Eh-9Bh, digits
 * 9Eh-A7h, dash A8h, anything else the space A9h (T_INV_SPACE) */
#ifndef PLAT_ASM_TEXT
void title_text_inv(uint8_t *p, const char *s) ASM_ARGS {
  while (*s) {
    uint8_t c = (uint8_t)*s++;
    if (c >= 'A' && c <= 'Z') c = (uint8_t)(c + (c < 'M' ? 0x80 - 'A' : 0x82 - 'A'));
    else if (c >= '0' && c <= '9') c = (uint8_t)(c + 0x9e - '0');
    else c = c == '-' ? 0xa8 : T_INV_SPACE;
    *p++ = c;
  }
}
#endif

void clear_map(void) {
  memset(map_layer, C_SPACE, SCREEN_CELLS);
  dirty_all();
}

/* draw buffer to spaces, shadow to 0xff so the next flush repaints everything */
uint8_t screen_cleared;       /* set here: the next flush repaints everything (a platform may shortcut) */
uint8_t screen_gen;           /* counts the clears: what a platform drew over the flush is gone */

void clear_buffers(void) {
  memset(draw_buf, C_SPACE, SCREEN_CELLS);
  memset(shadow_vram, 0xff, SCREEN_CELLS);
  screen_cleared = 1;
  screen_gen++;
  dirty_all();
}

#ifndef PLAT_ASM_COMPOSITE
/* the stage over the frame's drawing: non-space map cells win */
void composite_map(void) {
  uint16_t i;
  for (i = 0; i < SCREEN_CELLS; i++)
    if (map_layer[i] != C_SPACE) draw_buf[i] = map_layer[i];
}

/* composite_map at the start of a frame, when only the status row is drawn
 * (the idea: Milan Stava's ESP-01 port): the playfield is a copy of the map.
 * draw_buf's rows 0-23 are the previous frame's picture (the flush keeps
 * them, platform.h), which differs from the map only in the groups marked
 * in .map of dirty: only those are copied (all of them with
 * PLAT_FULL_FRAME, where this is composite_full). */
void composite_frame(void) {
  uint16_t i;
#ifdef PLAT_FULL_FRAME
  memcpy(draw_buf, map_layer, HUD_ROW * SCREEN_W);
#else
  uint8_t y, *d = draw_buf, *m = map_layer;
  uint16_t bits;
  for (y = 0; y < HUD_ROW; y++, d += SCREEN_W, m += SCREEN_W) {
    uint8_t k;
    bits = dirty[y].map;
    if (!bits) continue;
    dirty[y].map = 0;
    dirty[y].scr |= bits;
    for (k = 0; bits; k += 4, bits >>= 1)
      if (bits & 1) { d[k] = m[k]; d[k + 1] = m[k + 1]; d[k + 2] = m[k + 2]; d[k + 3] = m[k + 3]; }
  }
#endif
  for (i = HUD_ROW * SCREEN_W; i < SCREEN_CELLS; i++)
    if (map_layer[i] != C_SPACE) draw_buf[i] = map_layer[i];
#ifdef DIRTY_CHECK
  assert(!memcmp(draw_buf, map_layer, HUD_ROW * SCREEN_W));   /* every change to either layer was marked */
#endif
}
#endif

#ifdef DIRTY_CHECK
/* before a game flush: every cell that differs from the screen is in a group
 * marked in .map or .scr (a flush that skips the others misses nothing) */
void dirty_check_flush(void) {
  uint16_t i;
  for (i = 0; i < HUD_ROW * SCREEN_W; i++)
    assert(draw_buf[i] == shadow_vram[i] || ((dirty[i / SCREEN_W].map | dirty[i / SCREEN_W].scr) >> (i % SCREEN_W / 4) & 1));
}
#endif
