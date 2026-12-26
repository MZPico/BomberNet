/* The Picopad (docs/port-picopad.md): the platform functions, written against
 * hw.h, so the same file runs on the device (hw_pico.c) and on the desktop
 * (hw_sdl.c). Modelled on the browser's port (c/platform/web/plat_web.c).
 *
 * Screen: the same 40 x 25 cells of 8 x 8 as the Amiga, the ST, the PC and
 * the browser, from the Amiga's tables (c/platform/amiga/tables.c: the MZ's
 * glyphs, its 16 colours in RGB565); 320 x 200 in the middle of the LCD's
 * 320 x 240, a black band of 20 lines above and below. Each changed cell is
 * sent as one 8 x 8 block (the device: an LCD window over SPI, no frame
 * buffer in RAM).
 * Buttons: the D-pad and A (fire) are key set A; B is BREAK (and cancels a
 * text entry), X deletes a letter; Y is left free (the Picopad's loader
 * convention: back to the menu). Room codes and names are entered with the
 * D-pad (core/bomber.c, lobby_enter_code).
 * Sound: a square wave of 1108400 / ratio Hz (the MZ's 8253) for
 * len * 0.93 ms, one channel.
 * A replay (hw_recording, the tests): the recording's keys and hashes, from
 * the title on, every hash checked, as the browser's WEB_TEST. */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "game.h"
#include "tables.h"
#include "hw.h"

#define TOP ((HW_H - SCREEN_CELLS / SCREEN_W * 8) / 2)   /* the letterbox: 20 lines */

/* ---- the screen ---- */
static uint16_t colours[16];
static uint8_t mode = 0xff;

static void cell(uint8_t x, uint8_t y, uint8_t g, uint8_t col) {
  const uint8_t *s = amiga_glyphs + ((uint16_t)g << 3);
  uint16_t px[64], *d = px, fg = colours[col & 15], bg = colours[0];
  uint8_t l, b;
  for (l = 0; l < 8; l++)
    for (b = 0x80; b; b >>= 1) *d++ = (s[l] & b) ? fg : bg;
  hw_block8((uint16_t)x * 8, (uint16_t)(TOP + y * 8), px);
}

static uint8_t buttons;                   /* read once a frame (plat_frame_sync) and in the waits */
static uint8_t fire_held;                 /* fire down when a game started: ignored until released */

static void set_mode(uint8_t title) {
  mode = title;
  memset(shadow_vram, 0xff, SCREEN_CELLS);
  /* the press that started the game would drop a bomb at once (the switch is instant) */
  if (!title) fire_held = (buttons & HW_A) != 0;
}

/* ---- a replay ---- */
static const uint8_t *rec;                /* NULL: a normal run */
static uint16_t rec_len, rec_pos = 16, frames, test_bad, test_n;

void flush_screen(void) {
  uint16_t i;
  uint8_t a;
  frames++;
  if (rec && !title_mode && rec_pos + 6 <= rec_len) {   /* the hash checked */
    if (hash_period && (rec[rec_pos + 4] | (uint16_t)(rec[rec_pos + 5] << 8)) != state_hash && !test_bad)
      test_bad = rec_pos;
    memcpy(replay_keys, rec + rec_pos, 4); rec_pos += 6; test_n++;
  }
  if (mode != title_mode) set_mode(title_mode);
  if (title_mode) {
    for (i = 0; i < SCREEN_CELLS; i++) {
      a = draw_buf[i]; draw_buf[i] = C_SPACE;
      if (a == shadow_vram[i]) continue;
      shadow_vram[i] = a;
      cell((uint8_t)(i % SCREEN_W), (uint8_t)(i / SCREEN_W), amiga_title_glyph[a], amiga_title_colour[a]);
    }
  } else {
    for (i = 0; i < HUD_ROW * SCREEN_W; i++) {   /* rows 0-23 (composite_frame writes them all), then the status line */
      a = draw_buf[i];
      if (a == shadow_vram[i]) continue;
      shadow_vram[i] = a;
      cell((uint8_t)(i % SCREEN_W), (uint8_t)(i / SCREEN_W), amiga_game_glyph[a], amiga_game_colour[a]);
    }
    for (i = HUD_ROW * SCREEN_W; i < SCREEN_CELLS; i++) {
      a = draw_buf[i]; draw_buf[i] = C_SPACE;
      if (a == shadow_vram[i]) continue;
      shadow_vram[i] = a;
      cell((uint8_t)(i - HUD_ROW * SCREEN_W), HUD_ROW, amiga_game_glyph[a], amiga_game_colour[a]);
    }
  }
  hw_flushed();
  if (rec && !title_mode && rec_pos + 6 > rec_len) {   /* the recording replayed: the result, done */
    hw_present();
    printf("frames %u bad %u\n", test_n, test_bad);
    hw_exit(test_bad ? 1 : 0);
  }
}

/* a line in the black band above the picture (the letterbox: the platform's own, the core never draws
 * there): the Wi-Fi's state (tcp_lwip.c, tcp_desk.c). The title's charset: A-Z, 0-9, space, dash. */
void picopad_status(const char *text) {
  uint8_t x, c;
  for (x = 0; x < SCREEN_W; x++) {
    c = *text ? (uint8_t)*text++ : ' ';
    if (c >= '0' && c <= '9') c = (uint8_t)(c - '0');
    else if (c == '-') c = 0x40;
    else if (!(c >= 'A' && c <= 'Z')) c = C_SPACE;
    {
      const uint8_t *g = amiga_glyphs + ((uint16_t)amiga_title_glyph[c] << 3);
      uint16_t px[64], *d = px, fg = colours[amiga_title_colour[c] & 15], bg = colours[0];
      uint8_t l, b;
      for (l = 0; l < 8; l++)
        for (b = 0x80; b; b >>= 1) *d++ = (g[l] & b) ? fg : bg;
      hw_block8((uint16_t)x * 8, (TOP - 8) / 2, px);
    }
  }
  hw_present();
}

void plat_player_colour(uint8_t x, uint8_t y, uint8_t player) {
  player = (player & PLAYER_FLASH) ? 1 : (uint8_t)(8 + (player & 3));   /* 1: the bombs' blue */
  cell(x, y, amiga_game_glyph[shadow_vram[(uint16_t)y * SCREEN_W + x]], player);
}

void plat_hud_colour(uint8_t x, uint8_t n, uint8_t player, uint8_t blank) {
  (void)blank;
  for (; n; n--, x++) cell(x, HUD_ROW, amiga_game_glyph[shadow_vram[HUD_ROW * SCREEN_W + x]], (uint8_t)(8 + player));
}

/* a network match: this machine's player's entry as a bar, black letters on the player's colour
 * (the inverse glyphs 80h above, tools/make_amiga_tables.py) */
void plat_hud_own(uint8_t x, uint8_t n, uint8_t player) {
  for (; n; n--, x++) cell(x, HUD_ROW, (uint8_t)(amiga_game_glyph[shadow_vram[HUD_ROW * SCREEN_W + x]] | 0x80), (uint8_t)(8 + player));
}

/* ---- menus and input ---- */
const char *const plat_joy_names[PLAT_JOY_TYPES] = {"NONE    "};
const char *const plat_kbd_a_alt_name = "BUTTONS         ";
const char *plat_input_name(uint8_t input) { return input == INPUT_KBD_A ? "BUTTONS         " : ""; }
uint8_t plat_input_allowed(uint8_t input) { return rec || input == INPUT_KBD_A; }   /* one player a Picopad (a replay: its players) */

static uint8_t read_buttons(void) {
  buttons = hw_buttons();
  if (fire_held && !(buttons & HW_A)) fire_held = 0;
  return buttons;
}

uint8_t plat_keys_a(void) {
  uint8_t k = 0, b;
  if (rec) return title_mode && (frames & 1) ? KEY_SPACE : 0;   /* a replay: SPACE starts the game */
  b = read_buttons();
  if (b & HW_UP) k |= KEY_UP;
  if (b & HW_DOWN) k |= KEY_DOWN;
  if (b & HW_LEFT) k |= KEY_LEFT;
  if (b & HW_RIGHT) k |= KEY_RIGHT;
  if ((b & HW_A) && !fire_held) k |= KEY_SPACE;
  return k;
}

uint8_t plat_keys_b(void) { return 0; }
uint8_t plat_joy(uint8_t n) { (void)n; return 0; }

uint8_t plat_key_char(void) {             /* text entry: B cancels, X deletes; letters come from the D-pad */
  uint8_t b = rec ? 0 : read_buttons();
  if (b & HW_B) return 0x1b;
  if (b & HW_X) return 8;
  return 0;
}

uint8_t plat_break(void) { return rec ? 0 : (read_buttons() & HW_B) != 0; }

/* ---- time ---- */
static uint32_t next_frame;
uint8_t plat_frame_idle;

static void wait_until(uint32_t t) {      /* the frame's wait: input_hold every few ms, so a short press is kept */
  int32_t left;
  while ((left = (int32_t)(t - hw_ms())) > 0) {
    hw_sleep_ms(left > 4 ? 4 : (uint16_t)left);
    input_hold();
  }
}

void plat_frame_sync(void) {              /* FRAME_MS of the millisecond clock */
  uint32_t now;
  int32_t left;
  hw_present();
  if (rec) { hw_sleep_ms(0); return; }    /* a replay: as fast as it goes */
  now = hw_ms();
  if (next_frame == 0 || (int32_t)(now - next_frame) > FRAME_MS) next_frame = now;   /* the start, or far behind */
  next_frame += FRAME_MS;
  left = (int32_t)(next_frame - now);
  plat_frame_idle = left < 1 ? 0 : left > 255 ? 255 : (uint8_t)left;   /* the run-ahead's lead */
  wait_until(next_frame);
  input_hold();                           /* at least once, a late frame too (docs/portability.md) */
}

void plat_delay(void) {                   /* a TV frame's worth: 20 ms */
  hw_present();
  if (rec) { hw_sleep_ms(0); return; }
  wait_until(hw_ms() + 20);
}

/* ---- sound ---- */
void plat_tone(uint16_t ratio, uint8_t len) {
  if (!ratio || rec) return;
  hw_tone((uint16_t)(1108400UL / ratio), (uint16_t)(len * 238U / 256U + 1));
}

/* ---- start ---- */
void plat_init(void) {
  uint8_t i;
  for (i = 0; i < 16; i++) {              /* the palette, 4 bits a gun -> RGB565 */
    uint16_t c = amiga_palette[i], r = (c >> 8) & 15, g = (c >> 4) & 15, b = c & 15;
    colours[i] = (uint16_t)(((r << 1 | r >> 3) << 11) | ((g << 2 | g >> 2) << 5) | (b << 1 | b >> 3));
  }
  hw_fill(0, 0, HW_W, HW_H, colours[0]);
  joy_type = JOY_NONE;
  set_mode(1);
  rec = hw_recording(&rec_len);
  if (rec) {                              /* the header checked: the title reads the menu's values as indices */
    uint8_t bad = rec_len < 16 || memcmp(rec, "BNR1", 4) || rec[6] > GAME_DM || rec[7] < 1 || rec[7] > MAX_PLAYERS;
    for (i = 8; i < 12; i++) if (rec[i] < INPUT_KBD_A || rec[i] > INPUT_JOY2) bad = 1;
    if (bad) { printf("not a recording: its header (BNR1, mode, players, inputs)\n"); hw_exit(2); }
    match_seed = rec[4] | (uint16_t)(rec[5] << 8);
    menu_mode = rec[6]; menu_players = rec[7];
    memcpy(menu_inputs, rec + 8, 4);
    hash_period = rec[12];
    replay_active = 1;
  }
}
