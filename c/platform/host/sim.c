/*
 * Host platform: the whole game on a PC, with a key bot, recording and
 * replay, and a stub of the network card.
 *
 *   tools/build_host.sh          (builds c/build/sim with ASan and UBSan)
 *   c/build/sim [frames] [seed]
 *
 * A key bot presses SPACE on the title, then walks in random directions and
 * drops bombs. The screen is dumped as text at a few points and at the end.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "game.h"
#include "data.h"
#include "tables.h"

static unsigned long frames, budget = 20000, tones, vram_writes;

/* ---- record / replay (SIM_RECORD=file, SIM_REPLAY=file) ----
 * File: 16-byte header "BNR1", seed lo/hi, mode, players, inputs[4], hash_period,
 * pad; then one record per game frame (flush with title_mode == 0):
 * keys[4] fed to the frame that follows, then state_hash lo/hi as it stood at
 * that flush (= hash at the end of the previous frame).
 * SIM_REPLAY=old SIM_REHASH=new: new gets old's header and keys, with the
 * hashes of this build (after a change of the simulation; the frame budget
 * must reach the end of old). */
static FILE *rec_out, *rec_in;
static unsigned long rec_frames, mismatches;
static void record_replay_step(void);
static void pred_line(void);
static unsigned pred_d;                   /* SIM_PREDICT (below) */
static unsigned long pred_checked, pred_wrong, pred_unexplained;
static uint8_t vram[SCREEN_CELLS], vattr[SCREEN_CELLS];
static unsigned max_stage, deaths, exits, cleared, kills, bricks_burnt;
static uint8_t last_lives, last_stage, last_enemies, last_title = 1;

/* ---- scripted deathmatch scenario (SIM_DM=1): P1 bombs P2 in the corner ---- */
static int scenario;
static uint8_t scn_keys(void) {
  if (title_mode) {
    if (frames == 2) return KEY_RIGHT;                    /* MODE -> deathmatch */
    return (frames >= 6 && frames < 9) ? KEY_SPACE : 0;
  }
  if (frames == 12) {                                     /* place P2 next to P1, open a lane down */
    unsigned r;
    players[1].x = 5; players[1].y = 1;
    for (r = 1; r < 12; r++) memset(map_layer + r * SCREEN_W + 1, C_SPACE, 4);
    dirty_all();                                          /* (the map changed behind the game's back) */
    return KEY_SPACE;
  }
  if (frames > 12 && frames < 40) return KEY_DOWN;
  if (frames > 230 && frames < 236) return KEY_SPACE;     /* leave the result box */
  return 0;
}

static uint8_t brk_done;                  /* SIM_BREAK_DYING (below): BREAK pressed */

/* ---- key bot ---- */
static uint8_t bot_keys, bot_hold;

uint8_t plat_keys_a(void) {
  if (scenario) return scn_keys();
  if (title_mode) return (frames & 1) && !brk_done ? KEY_SPACE : 0;   /* press/release SPACE (SIM_BREAK_DYING: stays) */
  if (bot_hold == 0) {
    uint8_t r = rand() & 15;
    bot_hold = 4 + (rand() & 31);
    bot_keys = (r < 4) ? (KEY_UP << r) : (r < 6 ? KEY_SPACE : 0);
    if (r >= 6 && r < 10) bot_keys = KEY_UP << (r - 6);
  }
  bot_hold--;
  return bot_keys;
}


uint8_t plat_keys_b(void) { return (scenario || menu_net) ? 0 : (uint8_t)(rand() & 0x1f); }
uint8_t plat_key_char(void) { return 0; }
/* SIM_BREAK_DYING=1: BREAK as soon as a figure is dying (a local game left in its death animation, #122);
 * then 100 title frames, counting the cells players_colours colours in them (none: the title has no figures) */
static uint8_t brk_dying;
static unsigned long brk_title, title_painted;
uint8_t plat_break(void) {
  unsigned i;
  if (!brk_dying || brk_done || title_mode) return 0;
  for (i = 0; i < MAX_PLAYERS; i++)
    if (players[i].active && !players[i].life_lost && players[i].state >= P_DYING) { brk_done = 1; return 1; }
  return 0;
}
#ifdef PLAT_RUNAHEAD
uint8_t plat_frame_idle = 20;             /* (a run-ahead build, -DPLAT_RUNAHEAD: for SIM_PREDCHECK of a run-ahead dump) */
#endif
static unsigned long step_tones;          /* the steps' (player.c step_tone) in a game frame */
extern uint8_t host_tone_played, host_old_played;   /* (core/player.c: the 48K's first tone of a frame, now and before) */
static uint8_t tone_rule_off;                       /* SIM_PREDCHECK of a 128K: no such rule */
void plat_tone(uint16_t ratio, uint8_t len) {
  tones++;
  if (title_mode) return;
  if (len == 14 && (ratio & 0xff) == 0x0a) step_tones++;
  if (!tone_rule_off) host_tone_played = 1;
  host_old_played = 1;
}
void plat_delay(void) {}
uint8_t plat_joy(uint8_t n) { (void)n; return 0; }
extern uint16_t host_syncs;
/* SIM_OWN=mask (a replay): those players taken as this machine's, as in a network match (core/player.c
 * OWN): after every game frame's colours, every cell of the field in the colour it must have. In a
 * frame of the blink each own figure alive, wherever it is shown (the prediction's with SIM_PREDICT),
 * in the bomb's colour (the cells that show it: not another figure over it); every other cell in its
 * code's colour, but for a drop pose's frame (the bomb's colour, in the four cells of its player) and
 * a death frame (its player's colour); a colour left from an earlier frame fails too. The status
 * line's own entries in their bars (each cell once: no plat_hud_colour for them), the others not.
 * Counted, and printed at the end. SIM_OWN_LONG=1: the blink goes on all through the recording
 * (where figures meet). */
static unsigned long own_frames, own_blinks, own_bad, own_bars, own_stray;
static uint8_t painted[SCREEN_CELLS];       /* plat_player_colour's cells since the last check: 80h | its argument */
static void own_check(void) {
  static const uint8_t bar[MAX_PLAYERS] = {0x04, 0x06, 0x07, 0x71};
  unsigned i, k, x, step, n;
  uint8_t on = own_blink & 4;            /* (players_colours counted it down: this frame's) */
  if (!host_own || title_mode) { memset(painted, 0, sizeof painted); return; }
  own_frames++;
  for (i = 0; i < HUD_ROW * SCREEN_W; i++) {
    uint8_t c = draw_buf[i], f = 0, a = painted[i], q = a & 3, ok;   /* (the picture: a game flush keeps rows 0-23) */
    uint8_t blinking = a && (a & PLAYER_FLASH) && on && (host_own >> q & 1) && players[q].state < P_DYING;
    for (k = 0; k < MAX_PLAYERS; k++) {
      const player_t *p = &players[k];
      if (!p->active || p->life_lost || p->state >= P_DYING) continue;
      if (!((uint8_t)(c - p->tile_a) & 0xec)) f = (uint8_t)(k + 1);   /* tile_a..+3, +16..+19 (tile_b = tile_a + 2) */
    }
    if (f && on && (host_own >> (f - 1) & 1)) {   /* an own figure in the blink: in the bomb's colour now */
      ok = a && vattr[i] == (f == 4 ? 0x70 : 0x10);
      if (ok) own_blinks++;
      else if (!a && vattr[i] == game_table[c * 2 + 1]) ok = 1, own_stray++;   /* a code of the figure left outside
                                                     it for a frame (the prediction's put4: a bonus picked up), plain */
    } else if (vattr[i] == game_table[c * 2 + 1]) ok = 1;   /* its code's colour */
    else if (!a) ok = 0;                 /* a colour left from an earlier frame */
    else if (blinking) ok = 0;           /* the blink on a cell that does not show the own figure */
    else ok = 1;                         /* a drop pose's or a death frame's colour (players_colours, as before) */
    if (!ok) {
      if (own_bad < 5) printf("own: frame %u, cell %u (code %02x, figure %u) coloured %02x (painted %02x), not %02x\n",
                              frame_no, i, c, f, vattr[i], a, game_table[c * 2 + 1]);
      own_bad++;
    }
  }
  memset(painted, 0, sizeof painted);
  if (player_count < 2) return;
  x = 0; step = 13; n = 12;
  if (player_count > 2) { step = 10; n = 9; }
  for (k = 0; k < player_count; k++, x += step)
    for (i = 0; i < n; i++) {
      uint8_t v = vattr[HUD_ROW * SCREEN_W + x + i];
      if (host_own >> k & 1) { if (v == bar[k]) own_bars++; else own_bad++; }
      else if ((v & 0x0f) != 0) own_bad++;
    }
}
static int own_long;                        /* SIM_OWN_LONG=1: the blink never ends (more figures meet in it) */
void plat_frame_sync(void) {   /* a game frame: a tone heard again */
  own_check();
  if (own_long && own_blink < 9) own_blink = (uint8_t)(own_blink + 32);   /* (the same phase, 32 frames later) */
  host_tone_played = host_old_played = 0; host_syncs++;
}
void plat_init(void) {}
const char *const plat_joy_names[PLAT_JOY_TYPES] = {"NONE   ", "MZ-800 ", "MZ-1X03"};
static const char *const input_names[6] = {"", "CURSOR AND SPACE", "WASD AND E      ", "JOYSTICK 1      ", "JOYSTICK 2      ", ""};
const char *plat_input_name(uint8_t input) { return input_names[input]; }
uint8_t plat_input_allowed(uint8_t input) {
  return input == INPUT_KBD_A || input == INPUT_KBD_B ||
         (joy_type != JOY_NONE && (input == INPUT_JOY1 || input == INPUT_JOY2));
}
const char *const plat_kbd_a_alt_name = "CURSOR AND CR   ";

static char glyph(uint8_t c) {
  if (c == C_SPACE) return ' ';
  if (c < 10) return '0' + c;
  if (c == C_WALL) return '#';
  if (c == C_PILLAR) return '+';
  if (c >= 0x80 && c < 0x88) return '%';
  if (c >= C_FIRE) return '*';
  if (c >= 0x60 && c < 0x70) return 'o';
  if (c >= 0xc0 && c < 0xe0) return 'E';
  if (c >= 0x8a && c < 0x8e) return 'P';
  if (c >= 0x9a && c < 0x9e) return 'P';
  if (c == 0x90) return 'L';
  if (c == 0x91) return 'e';
  if (c >= 0xa0 && c < 0xc0) return 'P';
  if ((c >= 0x0a && c < 0x0c) || (c >= 0x1a && c < 0x1c)) return 'B';
  if ((c >= 0x0e && c < 0x10) || (c >= 0x1e && c < 0x20)) return 'X';
  if (c >= 0x41 && c < 0x5b) return (char)c;
  if (c >= 0x10 && c < 0x1a) return 'h';
  if (c == C_COLON) return ':';
  if (c == C_BOX_H) return '-';
  if (c == C_BOX_V) return '|';
  if (c == C_BOX_TL || c == C_BOX_TR || c == C_BOX_BL || c == C_BOX_BR) return '+';
  if (c >= 0x92 && c <= 0x99) return "PLMAYDHI"[c - 0x92];
  if (c == 0x8e) return 'W';
  if (c == 0x8f) return 'K';
  if (c >= 0x22 && c < 0x40) return '~';
  if (c >= 0x40 && c < 0x60) return 'p';
  return '?';
}

static void dump(const char *why) {
  unsigned y, x;
  printf("---- %s: frame %lu, score %u, stage %u, lives %u, enemies %u, time %u\n",
         why, frames, players[0].score, stage, players[0].lives, enemies_left, time_left);
  for (y = 0; y < SCREEN_H; y++) {
    putchar('|');
    for (x = 0; x < SCREEN_W; x++) putchar(glyph(shadow_vram[y * SCREEN_W + x]));
    puts("|");
  }
}

static void finish(void) {
  dump("end");
  printf("frames=%lu tones=%lu vram_writes=%lu max_stage=%u cleared=%u exits=%u deaths=%u kills=%u\n",
         frames, tones, vram_writes, max_stage, cleared, exits, deaths, kills);
  exit(0);
}

void flush_screen(void) {
  unsigned i;
  frames++;
  if (!title_mode && (rec_out || rec_in)) record_replay_step();
  /* a title frame draws everything anew: all of draw_buf compared and
   * cleared; a game frame keeps the playfield in draw_buf (platform.h), and
   * only the groups marked in dirty[] can differ from the screen (checked
   * first); the status row is compared and cleared */
  if (!title_mode) dirty_check_flush();
  pred_line();
  for (i = 0; i < SCREEN_CELLS; i++) {
    uint8_t a = draw_buf[i];
    const uint8_t *t;
    if (title_mode || i >= HUD_ROW * SCREEN_W) draw_buf[i] = C_SPACE;
    else if (i % 4 == 0 && !((dirty[i / SCREEN_W].map | dirty[i / SCREEN_W].scr) >> (i % SCREEN_W / 4) & 1)) { i += 3; continue; }
    if (a == shadow_vram[i]) continue;
    t = (title_mode ? title_table : game_table) + a * 2;
    shadow_vram[i] = a;
    vram[i] = t[0];
    vattr[i] = t[1];
    vram_writes++;
  }
  if (!title_mode) for (i = 0; i < HUD_ROW; i++) dirty[i].scr = 0;
  if (getenv("SIM_SEEDS") && !title_mode && last_title) printf("game seed %04x\n", match_seed);   /* a game's first flush (#123) */
  last_title = title_mode;
  if (brk_done && title_mode && ++brk_title == 100) {
    printf("break_dying: %lu title frames, %lu cells coloured in them\n", brk_title, title_painted);
    exit(title_painted ? 3 : 0);
  }
  if (stage > max_stage) max_stage = stage;
  if (players[0].lives < last_lives) deaths++;
  if (exit_touched && !title_mode) exits++;
  if (stage_cleared && stage != last_stage) cleared++;
  if (enemies_left < last_enemies) kills += last_enemies - enemies_left;
  last_lives = players[0].lives; last_stage = stage; last_enemies = enemies_left;
  if (scenario) {
    static int shown;
    if (!shown && shadow_vram[9 * SCREEN_W + 8] == C_BOX_TL) { shown = 1; dump("result box"); }
    if (frames == 240) dump("after the box");
  } else {
    if (frames == 3) dump("title");
    if (frames == 40) dump("first stage frame");
    if (frames == 400) dump("in play");
  }
  if (frames >= budget) {
    if (rec_out) { fclose(rec_out); printf("recorded %lu game frames\n", rec_frames); }
    if (rec_in) printf("replay: %lu frames compared, %lu mismatches\n", rec_frames, mismatches);
    finish();
  }
}

void plat_player_colour(uint8_t x, uint8_t y, uint8_t player) {
  static const uint8_t attrs[MAX_PLAYERS] = {0x40, 0x60, 0x70, 0x10};
  vattr[y * SCREEN_W + x] = (player & PLAYER_FLASH) ? ((player & 3) == 3 ? 0x70 : 0x10) : attrs[player & 3];
  painted[y * SCREEN_W + x] = (uint8_t)(0x80 | player);
  if (title_mode && brk_done) title_painted++;
  if (host_own && !title_mode && shadow_vram[y * SCREEN_W + x] == 0xff) {   /* a cell coloured from a forgotten code */
    if (own_bad < 5) printf("own: frame %u, cell %u,%u coloured with its code forgotten\n", frame_no, x, y);
    own_bad++;
  }
}

void plat_hud_colour(uint8_t x, uint8_t n, uint8_t player, uint8_t blank) {
  (void)blank;
  if (host_own >> player & 1) {            /* an own entry's lives plain before its bar: a flicker where the
                                              screen is drawn directly (core/bomber.c hud_colours) */
    if (own_bad < 5) printf("own: frame %u, player %u's lives drawn plain under its bar\n", frame_no, player);
    own_bad++;
  }
  for (; n; n--, x++) plat_player_colour(x, HUD_ROW, player);
}

void plat_hud_own(uint8_t x, uint8_t n, uint8_t player) {   /* as the MZ-800: the player's colour as the paper */
  static const uint8_t attrs[MAX_PLAYERS] = {0x04, 0x06, 0x07, 0x71};
  for (; n; n--, x++) vattr[HUD_ROW * SCREEN_W + x] = attrs[player & 3];
}
#include "uc.h"
/* ---- host stub of the MZPico NET device (SIM_NET=1): loop-back room ----
 * Implements the port-level contract of docs/net-protocol.md for one peer:
 * REVD/INFO detection, a room whose only member is this machine (all slots
 * echo slot 0's input), so the lockstep code path can run on the host. */
static int stub_net;
static uint8_t st4[4], stptr, cmd, params[64], plen, need, out[64], olen, optr, in_room, running;
static uint16_t out_frames[256][1];    /* keys per frame for the echo room */
static uint8_t fr_keys[256][16];
static uint16_t fr_avail = 0xffff;
static void set_out(const uint8_t *d, uint8_t n) { memcpy(out, d, n); olen = n; optr = 0; st4[0] = n ? UC_ST_OUTPUT : 0; st4[2] = n; }
static void set_err(uint8_t code) { st4[0] = UC_ST_ERROR; st4[2] = code; olen = 0; }
static uint16_t P16(uint8_t i) { return params[i] | (params[i + 1] << 8); }
static void exec_cmd(void) {
  uint8_t o[34] = {0};
  st4[1] = cmd; st4[0] = 0;
  switch (cmd) {
  case cmdREVD: o[2] = 0x4d; o[3] = 1; set_out(o, 4); break;
  case cmdX_INFO: o[0] = 1; o[3] = 0x01 | UC_INFO_NET; set_out(o, 16); break;
  case cmdN_STATUS: o[0] = running ? NETST_RUNNING : in_room ? NETST_INROOM : NETST_READY; o[1] = 0; o[2] = in_room; o[3] = in_room; set_out(o, 8); break;
  case cmdN_CREATE: if (P16(0) != NET_GAME_ID) { set_err(10); break; } in_room = 1; running = 0; fr_avail = 0xffff; memcpy(o, "TEST\r", 5); o[5] = 0; set_out(o, 6); break;
  case cmdN_JOIN: set_err(7); break;
  case cmdN_LEAVE: in_room = running = 0; break;
  case cmdN_READY: if (!in_room) { set_err(8); break; } running = params[0]; o[0] = 0x34; o[1] = 0x12; o[2] = o[3] = 0; if (!running) o[0] = o[1] = o[2] = o[3] = 0xff; set_out(o, 4); break;
  case cmdN_SEND: { uint16_t f = P16(0); if (!running) { set_err(8); break; } memset(fr_keys[f & 255], 0, 16); memcpy(fr_keys[f & 255], params + 2, 4); if (fr_avail == 0xffff || f > fr_avail) fr_avail = f; break; }
  case cmdN_POLL: { uint16_t f = P16(0); if (!running) { set_err(8); break; } o[0] = (uint8_t)fr_avail; o[1] = (uint8_t)(fr_avail >> 8); if (fr_avail != 0xffff && f <= fr_avail) memcpy(o + 2, fr_keys[f & 255], 16); set_out(o, 18); break; }
  case cmdN_HASH: break;
  case cmdN_MSG: break;
  case cmdN_RECV: o[0] = 0xff; set_out(o, 34); break;
  default: set_err(1); break;
  }
}
static uint8_t param_len(uint8_t c) {
  switch (c) {
  case cmdN_CREATE: return 23;
  case cmdN_JOIN: return 0xff;  /* string-terminated after 4 fixed bytes */
  case cmdN_READY: return 1;
  case cmdN_SEND: return 6;
  case cmdN_POLL: return 2;
  case cmdN_HASH: return 4;
  case cmdN_MSG: return 34;
  default: return 0;
  }
}
void uc_cmd(uint8_t c) {
  if (!stub_net) return;
  if (c == cmdSTSR) { stptr = 0; return; }
  cmd = c; plen = 0; need = param_len(c); stptr = 0; olen = 0;
  if (need == 0) exec_cmd(); else st4[0] = UC_ST_BUSY;
}
void uc_wr(uint8_t d) {
  if (!stub_net || !(st4[0] & UC_ST_BUSY)) return;
  if (plen < sizeof(params)) params[plen++] = d;
  if (cmd == cmdN_JOIN) { if (plen > 4 && d < 0x20) exec_cmd(); return; }
  if (plen >= need) exec_cmd();
}
uint8_t uc_rd(void) {
  if (!stub_net) return 0xff;
  stptr = 0;
  if (optr < olen) { uint8_t v = out[optr++]; if (optr == olen) st4[0] &= ~UC_ST_OUTPUT; return v; }
  return 0;
}
void uc_status4(uint8_t *s) {
  if (!stub_net) { memset(s, 0xff, 4); return; }
  memcpy(s, st4, 4);
}
void uc_read(uint8_t *d, uint16_t n) { while (n--) *d++ = uc_rd(); }
void uc_wstr(const char *s) { while (*s) uc_wr((uint8_t)*s++); uc_wr(0x0d); }

static void bot_fill_keys(void) {
  unsigned i;
  for (i = 0; i < MAX_PLAYERS; i++) {
    static uint8_t hold[MAX_PLAYERS], cur[MAX_PLAYERS];
    if (!players[i].active) { replay_keys[i] = 0; continue; }
    if (hold[i] == 0) {
      uint8_t r = rand() & 15;
      static int hmax = -1;
      if (hmax < 0) {                     /* SIM_BOT_HOLD=n: 1..n frames held (default 4..35) */
        hmax = getenv("SIM_BOT_HOLD") ? atoi(getenv("SIM_BOT_HOLD")) : 0;
        if (hmax < 0 || hmax > 255) hmax = 0;
      }
      hold[i] = hmax ? (uint8_t)(1 + rand() % hmax) : 4 + (rand() & 31);
      cur[i] = (r < 4) ? (KEY_UP << r) : (r < 6 ? KEY_SPACE : 0);
      if (r >= 6 && r < 10) cur[i] = KEY_UP << (r - 6);
    }
    hold[i]--;
    replay_keys[i] = cur[i];
  }
}

/* called at every flush of a game frame */
static FILE *rehash_out;
static int rehash_err;
static void record_replay_step(void) {
  uint8_t rec[6];
  if (rec_out) {
    bot_fill_keys();
    memcpy(rec, replay_keys, 4);
    rec[4] = (uint8_t)state_hash; rec[5] = (uint8_t)(state_hash >> 8);
    fwrite(rec, 1, 6, rec_out);
    rec_frames++;
  } else if (rec_in) {
    uint16_t h;
    if (fread(rec, 1, 6, rec_in) != 6) {
      printf("replay: end of file after %lu frames, %lu mismatches\n", rec_frames, mismatches);
      if (host_own) {
        printf("own: %lu frames, %lu figure cells blinked (%lu stray ones plain), %lu status-line cells in bars, %lu wrong\n",
               own_frames, own_blinks, own_stray, own_bars, own_bad);
        if (own_bad || (!own_blinks && (host_own & ((1 << player_count) - 1)))) exit(3);
      }
      if (pred_d) {
        printf("predict: delay %u, %lu shown frames checked, %lu differ (deaths, round ends, the map opened), %lu unexplained\n",
               pred_d, pred_checked, pred_wrong, pred_unexplained);
#ifdef OWN_PREDICT
        {                                 /* the local steps' sounds (core/player.c host_step) */
          extern unsigned long host_steps, host_steps_early, host_steps_heard, host_steps_late, host_steps_extra,
                               host_steps_lead, host_steps_audible, host_steps_audible_before, host_steps_double;
          printf("steps: %lu shown, %lu sounded ahead (%lu came, %.2f frames early on average; %lu did not), "
                 "%lu when made, %lu sounds in all (%lu twice); heard (the 48K's first tone of a frame) %lu, with 0.4.0-rc3 %lu\n",
                 host_steps, host_steps_early, host_steps_heard,
                 host_steps_heard ? (double)host_steps_lead / host_steps_heard : 0.0, host_steps_extra,
                 host_steps_late, step_tones, host_steps_double, host_steps_audible, host_steps_audible_before);
          /* every sound a step's, ahead or when made; as many of them heard as before at least (the
           * prediction's waits for a frame whose sound is free); one ahead that did not come is a figure shown
           * where the agreed game never took it (counted in pred_wrong); those that came at least d / 2
           * frames early on average (d but for one waiting for a frame with no other sound: here every
           * player is local, and the 48K hears one tone a frame) */
          if (step_tones != host_steps_early + host_steps_late || host_steps_extra > pred_wrong ||
              host_steps_audible < host_steps_audible_before || host_steps_double ||
              (host_steps_heard && 2 * host_steps_lead < host_steps_heard * pred_d)) {
            printf("steps: WRONG\n"); exit(3);
          }
        }
#endif
        if (pred_unexplained) exit(3);
      }
      if (rehash_out) {                   /* (the old hashes' mismatches are expected: only a failed write fails) */
        if (fclose(rehash_out) != 0 || rehash_err) { fprintf(stderr, "SIM_REHASH: the new recording was not written\n"); exit(2); }
        exit(0);
      }
      exit(mismatches ? 1 : 0);
    }
    h = rec[4] | (rec[5] << 8);
    if (rehash_out) {                     /* the same keys, this build's hashes */
      if (fwrite(rec, 1, 4, rehash_out) != 4 || fputc((uint8_t)state_hash, rehash_out) == EOF ||
          fputc((uint8_t)(state_hash >> 8), rehash_out) == EOF) rehash_err = 1;
    }
    if (h != state_hash) {
      if (mismatches < 10)
        printf("replay: HASH MISMATCH at game frame %lu (frame_no %u): file %04x, here %04x\n",
               rec_frames, frame_no, h, state_hash);
      mismatches++;
    }
    memcpy(replay_keys, rec, 4);
    rec_frames++;
    { extern uint16_t host_sim_frame; host_sim_frame = (uint16_t)(rec_frames - 1); }   /* (the frame these keys feed) */
  }
}


/* ---- own-player prediction statistics (SIM_REPLAY=file SIM_PREDICT=d SIM_PRED_LOG=out): every
 * player taken as local, its keys of the next d records as the keys sent and not agreed yet; a line
 * per game flush as netsim.c's NETSIM_PRED_LOG ---- */
static uint8_t *all_keys;
static unsigned long all_n;
static FILE *pred_log;
#ifdef OWN_PREDICT                       /* (a build with -DPLAT_NO_PREDICT has none of it) */
extern uint8_t pred_sx[MAX_PLAYERS], pred_sy[MAX_PLAYERS], pred_seen[MAX_PLAYERS];
void host_agreed_frame(void) {
  unsigned f, i;
  if (!pred_d) return;
  net_slot = 0;
  for (i = 0; i < MAX_PLAYERS; i++) net_table[i] = (uint8_t)i;
  for (f = 0; f < pred_d; f++) {
    unsigned long k = rec_frames + f;
    for (i = 0; i < MAX_PLAYERS; i++) pred_ring[k & (PRED_WIN - 1)][i] = k < all_n ? all_keys[k * 6 + i] : 0;
  }
  pred_from = (uint8_t)rec_frames; pred_n = (uint8_t)pred_d;
  predict_players();
}
/* SIM_PREDICT also checks the prediction: the figure shown at a flush must stand where the agreed game
 * has the player d flushes later, unless the player died meanwhile, the frames between had no logic
 * (a round's or a stage's end, a box), the stage started anew, or the guess fell short where the map
 * opened (a brick burnt away: the prediction only knows the walls as they are). Any other difference
 * fails the replay (exit status 3). */
static struct { uint8_t seen, x, y, ax, ay; uint16_t frame; } pred_hist[16][MAX_PLAYERS];
static unsigned long pred_j;
static unsigned mdist(int x0, int y0, int x1, int y1) { return (unsigned)(abs(x0 - x1) + abs(y0 - y1)); }
static uint8_t pred_map[16][SCREEN_CELLS];   /* the picture at each flush of the history (what the steps test) */
/* a guess that fell short is explained only by the way opening between the guess and the agreed cell:
 * a cell of the rectangle the two figures span that blocked a step then (move_player: a wall or a
 * brick that has just begun to burn) and does not now */
static int map_opened(const uint8_t *then, int x0, int y0, int x1, int y1) {
  int x, y, xa = x0 < x1 ? x0 : x1, xb = (x0 > x1 ? x0 : x1) + 1, ya = y0 < y1 ? y0 : y1, yb = (y0 > y1 ? y0 : y1) + 1;
  for (y = ya; y <= yb; y++)
    for (x = xa; x <= xb; x++) {
      uint8_t c = then[y * SCREEN_W + x], n = draw_buf[y * SCREEN_W + x];
      if ((c == C_WALL || c == C_BRICK) && n != C_WALL && n != C_BRICK) return 1;
    }
  return 0;
}
static void pred_line(void) {
  unsigned i;
  if (!pred_d || title_mode) return;
  if (pred_log) fprintf(pred_log, "F %u %u 0", frame_no, pred_d);
  for (i = 0; i < MAX_PLAYERS; i++) {
    const player_t *p = &players[i];
    uint8_t seen = pred_seen[i];
    if (pred_log)
      fprintf(pred_log, " %u,%u,1,%u,%u,%u,%u,%u,%u", p->active && !p->life_lost, p->state, p->x, p->y, seen,
              seen ? pred_sx[i] : p->x, seen ? pred_sy[i] : p->y, p->keys);
    if (pred_j >= pred_d) {
      unsigned o = (unsigned)((pred_j - pred_d) & 15);
      if (pred_hist[o][i].seen) {
        pred_checked++;
        if (pred_hist[o][i].x != p->x || pred_hist[o][i].y != p->y) {
          int ax = pred_hist[o][i].ax, ay = pred_hist[o][i].ay, sx = pred_hist[o][i].x, sy = pred_hist[o][i].y;
          pred_wrong++;
          if (!(p->state >= P_DYING || !p->active || p->life_lost ||
                (uint16_t)(frame_no - pred_hist[o][i].frame) < pred_d ||
                mdist(ax, ay, p->x, p->y) > pred_d ||
                (mdist(ax, ay, sx, sy) + mdist(sx, sy, p->x, p->y) == mdist(ax, ay, p->x, p->y) &&
                 map_opened(pred_map[o], sx, sy, p->x, p->y)))) {
            if (pred_unexplained < 5)
              printf("predict: player %u at frame %u shown at %u,%u, the agreed game %u flushes later at %u,%u\n",
                     i + 1, pred_hist[o][i].frame, sx, sy, pred_d, p->x, p->y);
            pred_unexplained++;
          }
        }
      }
    }
    pred_hist[pred_j & 15][i].seen = seen;
    pred_hist[pred_j & 15][i].x = seen ? pred_sx[i] : p->x;
    pred_hist[pred_j & 15][i].y = seen ? pred_sy[i] : p->y;
    pred_hist[pred_j & 15][i].ax = p->x;
    pred_hist[pred_j & 15][i].ay = p->y;
    pred_hist[pred_j & 15][i].frame = frame_no;
    pred_seen[i] = 0;
  }
  memcpy(pred_map[pred_j & 15], draw_buf, SCREEN_CELLS);   /* (after every player's check: with d = 16 the same entry) */
  pred_j++;
  if (pred_log) fputc('\n', pred_log);
}

#else
static void pred_line(void) {}
#endif

void game_main(void);

static void setup_from_env(void) {
  const char *v;
  if ((v = getenv("SIM_MODE"))) menu_mode = (uint8_t)atoi(v);
  if ((v = getenv("SIM_PLAYERS"))) menu_players = (uint8_t)atoi(v);
  if ((v = getenv("SIM_SEED"))) match_seed = (uint16_t)strtoul(v, 0, 0);
  if ((v = getenv("SIM_HASH"))) hash_period = (uint8_t)atoi(v);
  if ((v = getenv("SIM_OWN"))) host_own = (uint8_t)strtoul(v, 0, 0);
  own_long = getenv("SIM_OWN_LONG") != 0;
  brk_dying = getenv("SIM_BREAK_DYING") != 0;
  stub_net = getenv("SIM_NET") != 0;
  if ((v = getenv("SIM_NET_HOST"))) { stub_net = 1; menu_net = NET_HOST; menu_local = menu_players; }   /* all seats local: the stub has no joiners */
  if (menu_players > 2) joy_type = JOY_800;
}

#ifdef OWN_PREDICT

/* SIM_PREDCHECK=file: the C predict_players against a Z80 build's assembly one, call by call: each
 * record the machine's state as the assembly took it and the picture, marks and drop poses it left
 * (tools/lockstep_zx.py PREDDUMP: 6 bytes run-ahead, abort, dropped, pred_from, pred_n, net_slot; net_table 4,
 * players 64, its key ring 64 (16 frames), under 16, bonus_present 1, the 48K's
 * tone_played 1 (PLAT_TONE_BUSY: its step sound waits; FFh: a 128K, none), heard_to 2 (a run-ahead build's: the newest
 * frame played aloud), own_again 1 (own_first's call), bombs 40, bomb_anim 1,
 * map_layer 1000, then the draw
 * buffer 1000, dirty 96, player_flash 1, pred_owed 4 (the steps sounded ahead), own_rec 32, pred_moved 1, pred_at 8
 * before and after). Exit status 1 on a difference. */
#define PC_HDR (6 + 4 + 64 + 64 + 16 + 1 + 1 + 2 + 1 + 40 + 1 + 1000)
#define PC_ST (1000 + 96 + 1 + 4 + 32 + 1 + 8)
#ifdef OWN_FIRST
#define PC_REC(post) memcmp(own_rec, (post) + 1101, 32)
#else
#define PC_REC(post) 0
#endif
extern uint8_t under[MAX_PLAYERS * 4], player_flash, pred_owed[MAX_PLAYERS];
static int predcheck(const char *path) {
  static uint8_t r[PC_HDR + 2 * PC_ST];
  unsigned long n = 0, bad = 0, moved = 0, sounded = 0, skipped = 0, skipped_heard = 0, again = 0;
  FILE *f = fopen(path, "rb");
  if (!f) { perror(path); return 2; }
  while (fread(r, 1, sizeof r, f) == sizeof r) {
    const uint8_t *pre = r + PC_HDR, *post = pre + PC_ST;
    unsigned k;
    net_slot = r[5];
    memcpy(net_table, r + 6, 4);
    memcpy(players, r + 10, 64);
    for (k = 0; k < r[4] && k < PRED_WIN; k++) {
      uint8_t fr = (uint8_t)(r[3] + k);
      memcpy(pred_ring[fr & (PRED_WIN - 1)], r + 74 + (fr & 15) * 4, 4);
    }
    memcpy(under, r + 138, 16);
    bonus_present = r[154];
    tone_rule_off = r[155] == 0xff; host_tone_played = r[155] == 1;
#ifdef PLAT_RUNAHEAD
    { extern uint16_t heard_to; heard_to = (uint16_t)(r[156] | r[157] << 8); }
#else
    if (r[0] && (uint8_t)(r[156] - r[3]) < 0x80) skipped_heard++;   /* (a run-ahead dump in a lockstep build: frames up to
                                                                        heard_to among the predicted ones, which it cannot leave out) */
#endif
    memcpy(draw_buf, pre, 1000); memcpy(dirty, pre + 1000, 96); player_flash = pre[1096]; memcpy(pred_owed, pre + 1097, 4);
    pred_moved = pre[1133]; memcpy(pred_at, pre + 1134, 8); again += r[158];
#ifdef OWN_FIRST
    memcpy(own_rec, pre + 1101, 32); own_again = r[158];
#endif
    memcpy(bombs, r + 159, 40); bomb_anim = r[199]; memcpy(map_layer, r + 200, 1000);
    if (r[4] > PRED_WIN) { skipped++; continue; }
    if (!r[1] && !r[2]) { pred_from = r[3]; pred_n = r[4]; predict_players(); }
    if (memcmp(pre, post, 1097)) moved++;
    if (memcmp(pre + 1097, post + 1097, 4)) sounded++;
    if (memcmp(draw_buf, post, 1000) || memcmp(dirty, post + 1000, 96) || player_flash != post[1096] ||
        memcmp(pred_owed, post + 1097, 4) || PC_REC(post) || pred_moved != post[1133] ||
        memcmp(pred_at, post + 1134, 8)) {
      if (bad < 5) {
        unsigned i;
        printf("predcheck: call %lu differs (from %u, n %u):", n, r[3], r[4]);
        for (i = 0; i < 1000; i++) if (draw_buf[i] != post[i]) printf(" cell %u,%u C %02x asm %02x", i % 40, i / 40, draw_buf[i], post[i]);
        if (memcmp(dirty, post + 1000, 96)) printf(" (marks)");
        if (player_flash != post[1096]) printf(" (flash C %02x asm %02x)", player_flash, post[1096]);
        if (memcmp(pred_owed, post + 1097, 4))
          printf(" (owed C %u %u %u %u asm %u %u %u %u)", pred_owed[0], pred_owed[1], pred_owed[2], pred_owed[3],
                 post[1097], post[1098], post[1099], post[1100]);
        if (PC_REC(post)) printf(" (own_rec)");
        if (pred_moved != post[1133] || memcmp(pred_at, post + 1134, 8)) printf(" (moved C %02x asm %02x)", pred_moved, post[1133]);
        printf("\n");
      }
      bad++;
    }
    n++;
  }
  printf("predcheck: %lu calls, %lu that changed the picture, %lu the steps owed, %lu differ, %lu past the host's ring skipped, %lu before a wait\n",
         n, moved, sounded, bad, skipped, again);
#ifdef OWN_FIRST
  own_again = 0;
#endif
  if (skipped_heard)                      /* (build it with -DPLAT_RUNAHEAD for a run-ahead machine's dump) */
    printf("predcheck: %lu calls with frames played aloud already among those predicted: this build has no heard_to\n", skipped_heard);
  if (n < 100 || !moved) printf("predcheck: too little to go by (100 calls at least, some that changed the picture)\n");
  return n >= 100 && moved && !bad ? 0 : 1;
}

#endif

int nettest(void);
int main(int argc, char **argv) {
  const char *v;
#ifdef OWN_PREDICT
  if ((v = getenv("SIM_PREDCHECK"))) return predcheck(v);
  if (getenv("SIM_PREDSPAN")) return host_predspan_test();
#endif
  if (getenv("SIM_NETTEST")) { stub_net = 1; return nettest(); }
  if (argc > 1) budget = strtoul(argv[1], 0, 10);
  scenario = getenv("SIM_DM") != 0;
  srand(argc > 2 ? atoi(argv[2]) : 1);
  setup_from_env();
  if ((v = getenv("SIM_RECORD"))) {
    uint8_t hdr[16] = {'B', 'N', 'R', '1'};
    rec_out = fopen(v, "wb");
    if (!rec_out) { perror(v); return 2; }
    if (!hash_period) hash_period = 1;
    hdr[4] = (uint8_t)match_seed; hdr[5] = (uint8_t)(match_seed >> 8);
    hdr[6] = menu_mode; hdr[7] = menu_players;
    memcpy(hdr + 8, menu_inputs, 4); hdr[12] = hash_period;
    fwrite(hdr, 1, 16, rec_out);
    replay_active = 1;
  } else if ((v = getenv("SIM_REPLAY"))) {
    uint8_t hdr[16];
    rec_in = fopen(v, "rb");
    if (!rec_in || fread(hdr, 1, 16, rec_in) != 16 || memcmp(hdr, "BNR1", 4)) { fprintf(stderr, "bad replay %s\n", v); return 2; }
    match_seed = hdr[4] | (hdr[5] << 8); menu_mode = hdr[6]; menu_players = hdr[7];
    memcpy(menu_inputs, hdr + 8, 4); hash_period = hdr[12];
    if (menu_players > 2) joy_type = JOY_800;
    replay_active = 1;
#ifdef OWN_PREDICT
    if ((v = getenv("SIM_PREDICT"))) {      /* the whole file's keys, to look ahead */
      long at = ftell(rec_in);
      pred_d = (unsigned)atoi(v);
      if (pred_d > PRED_WIN) { fprintf(stderr, "SIM_PREDICT: at most %u (the key ring)\n", PRED_WIN); return 2; }
      fseek(rec_in, 0, SEEK_END);
      all_n = (unsigned long)(ftell(rec_in) - at) / 6;
      all_keys = malloc(all_n * 6 + 6);
      fseek(rec_in, at, SEEK_SET);
      if (fread(all_keys, 6, all_n, rec_in) != all_n) return 2;
      fseek(rec_in, at, SEEK_SET);
      if ((v = getenv("SIM_PRED_LOG"))) pred_log = fopen(v, "w");
    }
#endif
    if ((v = getenv("SIM_REHASH"))) {     /* a new recording: this one's header and keys, the hashes of this build */
      rehash_out = fopen(v, "wb");
      if (!rehash_out) { perror(v); return 2; }
      if (fwrite(hdr, 1, 16, rehash_out) != 16) rehash_err = 1;
    }
  }
  game_main();
  return 0;
}
