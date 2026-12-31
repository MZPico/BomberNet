/*
 * BOMBER - main flow: title screen, stage life cycle, HUD, frame loop.
 * Frame order is the same as the original main loop (1275h) because the
 * collision rules depend on what is already in the draw buffer.
 */
#include <stdint.h>
#include "game.h"
#include "data.h"
#include "version.h"               /* GAME_VERSION, on the title */
#include <string.h>
#ifdef HOST
#include <stdio.h>
#include <stdlib.h>
void host_agreed_frame(void) __attribute__((weak));   /* the frame's logic done, an agreed frame (the tests) */
#endif

/* per stage: enemy count, enemy behaviour-cycle period; stage 5+ uses the last row */
static const uint8_t stage_table[5][2] = {
  {1, 0x10}, {2, 0x15}, {3, 0x1a}, {4, 0x1f}, {4, 0x24},
};

static void load_stage_params(void) {
  uint8_t s = stage < 6 ? stage : 5;
  enemies_left = stage_table[s - 1][0];
  enemy_period = stage_table[s - 1][1];
  if (game_mode == GAME_DM) enemies_left = 0;   /* arena: no monsters */
}

/* ---- HUD (row 24) ----
 * Drawn into hud_line, and only when something it shows changed (it cost 2
 * ms a frame on the Spectrum); every frame copies the line into the status
 * row, which the flush clears (platform.h). PLAT_FULL_FRAME: drawn into the
 * row every frame. */
#ifdef PLAT_FULL_FRAME
#define hud_line (draw_buf + HUD_ROW * SCREEN_W)   /* drawn every frame, into the row (core/game.h) */
#else
uint8_t hud_line[SCREEN_W];
#endif

/* 3-4 players: "n ddddd<man>c " per player (10 chars), time only with 3 */
static void draw_hud_compact(void) {
  uint8_t *p = hud_line;
  uint8_t i;
  for (i = 0; i < player_count; i++) {
    player_t *pl = &players[i];
    if (pl->score > hi_score) hi_score = pl->score;
    p[0] = C_PLAYER_DIGIT(i);
    print_num4(p + 2, pl->score);
    p[7] = C_LIVES_ICON; p[8] = (game_mode == GAME_DM) ? pl->wins : pl->lives;
    p += 10;
  }
  if (player_count < 4) {
    p[0] = C_HUD_T;
    print_num5(p + 1, time_left);
    p[6] = C_SPACE;
    p[7] = C_ENEMY_ICON; p[8] = enemies_left;
  }
}

/* multiplayer HUD: "P1 000000 <man>3  P2 000000 <man>3  T0970 <enemy>1 S01" */
static void draw_hud_multi(void) {
  uint8_t *p = hud_line;
  uint8_t i;
  if (player_count > 2) { draw_hud_compact(); return; }
  for (i = 0; i < player_count; i++) {
    player_t *pl = &players[i];
    if (pl->score > hi_score) hi_score = pl->score;
    p[0] = C_HUD_P; p[1] = C_PLAYER_DIGIT(i);
    print_num5(p + 3, pl->score);
    p[10] = C_LIVES_ICON; p[11] = (game_mode == GAME_DM) ? pl->wins : pl->lives;
    p += 13;
  }
  p[0] = C_HUD_T;
  print_num5(p + 1, time_left);
  p[6] = C_SPACE;                     /* drop the fixed trailing 0 */
  p[7] = C_ENEMY_ICON; p[8] = enemies_left;
  p[10] = C_HUD_S; print_num2(p + 11, stage);
}

static void draw_hud(void) {
  uint8_t *p = hud_line;
  uint16_t score = players[0].score;
  if (player_count > 1) { draw_hud_multi(); return; }
  print_string(p, str_hud_score);
  print_string(p + 13, str_hud_bonus);
  print_string(p + 33, str_hud_stage);
  print_num2(p + 37, stage);
  if (score > hi_score) hi_score = score;
  print_num5(p + 6, score);
  print_num5(p + 19, time_left);
  p[24] = C_SPACE;                    /* blank the fixed 6th digit of the time */
}

static void draw_hud_icons(void) {
  uint8_t *p = hud_line + 25;
  if (player_count > 1) return;
  p[0] = C_LIVES_ICON; p[1] = C_COLON; p[2] = players[0].lives;
  p[4] = C_ENEMY_ICON; p[5] = C_COLON; p[6] = enemies_left;   /* columns 29-31: a blank before STG */
}

#ifdef PLAT_FULL_FRAME
static void hud_update(void) {
  draw_hud();
  draw_hud_icons();
}
#else
/* what the status line shows: drawn again when a value changed */
static struct {
  uint16_t time, score[MAX_PLAYERS];
  uint8_t count, mode, stage, enemies, lives[MAX_PLAYERS], wins[MAX_PLAYERS];
} hud_now, hud_shown;                        /* (hud_shown zeros at first: never a real line, count >= 1) */
static void hud_update(void) {
  hud_now.time = time_left;
  hud_now.score[0] = players[0].score; hud_now.score[1] = players[1].score;
  hud_now.score[2] = players[2].score; hud_now.score[3] = players[3].score;
  hud_now.count = player_count; hud_now.mode = game_mode; hud_now.stage = stage; hud_now.enemies = enemies_left;
  hud_now.lives[0] = players[0].lives; hud_now.lives[1] = players[1].lives;
  hud_now.lives[2] = players[2].lives; hud_now.lives[3] = players[3].lives;
  hud_now.wins[0] = players[0].wins; hud_now.wins[1] = players[1].wins;
  hud_now.wins[2] = players[2].wins; hud_now.wins[3] = players[3].wins;
  if (!memcmp(&hud_now, &hud_shown, sizeof hud_now)) return;
  hud_shown = hud_now;
  memset(hud_line, C_SPACE, SCREEN_W);
  draw_hud();
  draw_hud_icons();
}
#endif

/* after the flush: each player's lives icon and count in the player's colour,
 * like the player's number (the idea: Milan Stava's ESP-01 Spectrum port);
 * in a network match the entries of this machine's players, all of each
 * (its number to its count), as bars in their colours (plat_hud_own), the
 * lives too: each cell written once a frame in its final look (the lives
 * plain first, then in the bar, showed plain on a screen drawn directly
 * whenever the beam passed between the two: the lives count flickered) */
void hud_colours(void) {
  static uint8_t i, x, step, blank;                  /* static: smaller code on the Z80 (sccz80 above all) */
  if (title_mode || player_count < 2) return;
  x = 10; step = 13; blank = 3;                      /* the lives icon and count, see draw_hud_multi */
  if (player_count > 2) { x = 7; step = 10; blank = 2; }           /* the score on the left */
  for (i = 0; i < player_count; i++, x += step) {
    if (OWN(i)) plat_hud_own(x + 3 - step, step - 1, i);   /* the entry: the icon is at its step - 3 */
    else plat_hud_colour(x, 2, i, blank);
  }
}

/* Every 20 frames: time -= 10. At zero the bricks and items vanish. */
static void time_tick(void) {
  if (tmr_time.counter != 0) return;
  if (time_left) { time_left -= 10; return; }
  if (timeout_flag) return;
  clear_map();
  map_walls();
  timeout_flag = 1;
  exit_present = 0;
  bonus_present = 0;
  bonus_revealed = 1;
  exit_revealed = 1;
  bonus_y = 0;
  exit_x = 0;
}

/* ---- frames ---- */
void sim_frame_begin(void) {
#ifdef OWN_FIRST
  own_ok = 0;                          /* (draw_buf: no longer the picture shown) */
#endif
  tick_timers();
  hud_update();
#ifndef PLAT_FULL_FRAME
  memcpy(draw_at(0, HUD_ROW), hud_line, SCREEN_W);
#endif
  composite_frame();
}

#ifndef PLAT_RUNAHEAD
static void frame_logic_(void);
#define frame_logic(guessed) frame_logic_()     /* (no argument: a few bytes on the Z80) */
#endif

static void frame_common(void) {        /* a frame without keys: the previous picture out, then its start */
  present_frame();
  sim_frame_begin();
}

static void frame_break(void) {
  if (!plat_break()) net_brk_ok = 1;               /* (a BREAK held from before the match does not count) */
  else if (net_brk_ok) net_abort = NET_ABORT_BREAK;   /* leaves the match, local or network */
}

static void frame(void) {
  frame_break();
  present_frame();
#ifdef PLAT_RUNAHEAD
  if (!(net_active && net_runahead_cap && net_runahead_step()))   /* the agreed frames again, then the guessed
                                                  ones (netplay.c); cap 0: plain lockstep, its own path below */
#endif
  {
    input_poll();                      /* (before the picture's start: a wait in a match shows our own step first,
                                          own_first, in the last picture) */
    sim_frame_begin();
    frame_logic(0);
  }
#ifdef OWN_PREDICT
  if (net_active) net_predict();       /* our figures where the keys we sent take them (display only) */
#endif
}

/* the frame after its keys (every player's keys for it in players[].keys);
 * guessed: a run-ahead machine's guess of it, neither counted nor hashed */
#ifdef PLAT_RUNAHEAD
void frame_logic(uint8_t guessed) {
#else
static void frame_logic_(void) {
#endif
  update_bombs();
  draw_bombs();
  place_bombs();
  players_anim_step();
  enemy_ai();
  draw_bonus();
  draw_exit();
  draw_enemies();
  reveal_bonus();
  reveal_exit();
  draw_players();
  spawn_from_hit();
  check_pickups();
  time_tick();
#ifdef PLAT_RUNAHEAD
  if (guessed) return;
#endif
#ifdef HOST
  if (host_agreed_frame) host_agreed_frame();   /* (a test's hook: netsim.c's clearat) */
#endif
  frame_no++;
  if (hash_period) {
    hash_frame_step();
    /* (not after net_abort: BREAK, a failed command or the silence came before this frame's vector, which
       was simulated without keys; its hash would void the match as a desync) */
    if (net_active && !net_abort && (frame_no % hash_period) == 0) net_hash(frame_no, state_hash);
  }
}

/* animations only: no input, no AI */
static void frame_no_input(void) {
  frame_common();
  draw_bombs();
  draw_bonus();
  draw_exit();
  draw_enemies();
  draw_players();
  update_bombs();
}

static void frame_minimal(void) {
  frame_common();
  draw_bonus();
  draw_exit();
  draw_players();
}

/* A frame without the logic's keys (a stage's or a round's end, the bonus
 * count) is still a lockstep step in a network match: its vector is dealt
 * (the gone marker counts) and its keys go unused. Every machine keeps
 * sending, so the relay never sees a stretch of silence: a bonus count is
 * 7 s, and a machine a frame behind the others then (a delay switch in
 * flight) was marked gone after 5 s; and a slow machine slows everybody
 * down instead of falling behind. */
static uint8_t brk_off;                   /* the match decided (its last idle frames): BREAK does not forfeit */
static void net_step(void) {
  if (net_active) {
    if (brk_off) net_brk_ok = 0;         /* (nor in the waits: wait_check) */
    else frame_break();                  /* BREAK forfeits here too: the match goes on */
    input_poll();
  }         /* (its lockstep step; one caller of net_lockstep_poll: smaller on the 6502) */
}

static void idle_frames(uint8_t n) {
  while (n-- && !net_abort) { frame_no_input(); net_step(); }   /* (a network match over: no more of them) */
}

static void frame_counted(void) {        /* the bonus count's */
  frame_minimal();
  net_step();
}

/* The title has a blank row under the logo; a machine with 24 text rows
 * does without it, and everything below moves up by one. */
#define TITLE_UP (SCREEN_H - PLAT_ROWS)
#define TR(r) ((r) - TITLE_UP)

/* ---- title screen ---- */
static void title_init(void) {
  uint8_t i;
  static const uint8_t demo_x[4] = {0x0b, 0x13, 0x1a, 0x22};
  title_mode = 1;
  clear_buffers();
  clear_enemies();
  for (i = 0; i < 4; i++) {
    enemies[i].state = ENEMY_ALIVE;
    enemies[i].x = demo_x[i];
    enemies[i].y = TR(7);
    enemies[i].type = i;
  }
  clear_bombs();
}

/* ---- title menu: UP/DOWN pick a row, LEFT/RIGHT change its value ----
 * rows: MODE, PLAYERS, JOYSTICK, then one input row per player */
static uint8_t menu_item, menu_prev_keys, menu_locked, lobby_keys;   /* locked: lobby owns the keys */
static const char *const mode_names[2] = {"COOP      ", "DEATHMATCH"};

/* with two keyboard players, player A fires with CR (SPACE is next to WASD);
 * applied when the game starts, the title itself always listens to SPACE */
static uint8_t menu_fire_cr;
/* players whose keys are read on this machine: all of them locally, the
 * LOCAL row's count in a network game */
static uint8_t local_count(void) { return menu_net != NET_OFF ? menu_local : menu_players; }
static void update_fire_key(void) {
  uint8_t i;
  menu_fire_cr = 0;
  for (i = 0; i < local_count(); i++)
    if (menu_inputs[i] == INPUT_KBD_B) menu_fire_cr = 1;
}

#define input_allowed(in) plat_input_allowed(in)

static uint8_t input_used(uint8_t in, uint8_t except) {
  uint8_t i;
  for (i = 0; i < local_count(); i++)
    if (i != except && menu_inputs[i] == in) return 1;
  return 0;
}

/* next allowed and unused input for player i in direction dir */
static void input_cycle(uint8_t i, int8_t dir) {
  uint8_t in = menu_inputs[i], n;
  for (n = 0; n < 4; n++) {
    in = (uint8_t)((in - 1 + 4 + dir) % 4 + 1);      /* 1..4 */
    if (input_allowed(in) && !input_used(in, i)) { menu_inputs[i] = in; return; }
  }
}

/* keep the assignment valid after MODE/PLAYERS/JOYSTICK changes */
static void menu_validate(void) {
  uint8_t i, maxp = 0;
  for (i = INPUT_KBD_A; i <= INPUT_JOY2; i++)        /* as many local players as usable inputs */
    if (input_allowed(i)) maxp++;
#ifdef PLAT_ONE_INPUT                                     /* one usable input: no offline deathmatch (the MODE row stays COOP) */
  if (maxp < 2 && menu_net == NET_OFF) menu_mode = GAME_COOP;
#endif
  if (menu_mode == GAME_DM && menu_players < 2) menu_players = 2;
  if (menu_net != NET_OFF) {                              /* the room counts the players: LOCAL only */
    if (menu_local > 3) menu_local = 3;                   /* menu rows: 4 fixed + 3 */
    if (menu_local > maxp) menu_local = maxp;
    if (menu_local < 1) menu_local = 1;
  } else if (menu_players > maxp) menu_players = maxp;
  for (i = 0; i < local_count(); i++)
    if (!input_allowed(menu_inputs[i]) || input_used(menu_inputs[i], i)) input_cycle(i, 1);
  update_fire_key();
}

static const char *const net_names[3] = {"OFF   ", "HOST  ", "JOIN  "};
#define MENU_FIXED 4        /* MODE, NETWORK, PLAYERS (LOCAL in a network game), JOYSTICK */
#define MENU_PLAYER_ROWS local_count()
#define NAME_LEN 8
/* the player's name for the room's lobby, '-' blank (RAM only: lost on a reset); the NAME row,
 * after the player rows in a network game, opens its entry with SPACE */
static char menu_name[NAME_LEN + 1] = "--------";
#define MENU_NAME_ROW (MENU_FIXED + local_count())

/* rows: MODE, NETWORK (only with a NET device), PLAYERS (offline) or LOCAL
 * (the players at this machine; the room counts them all), JOYSTICK, then
 * one input row per (local) player */
static void menu_change(int8_t dir) {
  switch (menu_item) {
  case 0: menu_mode ^= 1; break;
  case 1:                                                    /* greyed out without a NET device */
    if (net_device == NETDEV_NET) menu_net = (uint8_t)((menu_net + 3 + dir) % 3);
    break;
  case 2:
    if (menu_net != NET_OFF) {
      if (dir > 0 && menu_local < 3) menu_local++;
      if (dir < 0 && menu_local > 1) menu_local--;
    } else {
      if (dir > 0 && menu_players < 4) menu_players++;
      if (dir < 0 && menu_players > 1) menu_players--;
    }
    break;
  case 3: joy_type = (uint8_t)((joy_type + PLAT_JOY_TYPES + dir) % PLAT_JOY_TYPES); break;
  default: if (menu_item != MENU_NAME_ROW) input_cycle(menu_item - MENU_FIXED, dir); break;
  }
  menu_validate();
}

#define MENU_X 3
#define MENU_W 34
#define MENU_Y TR(10)
#define MENU_H 10           /* frame rows 10..19: up to 4 fixed rows + 4 player rows */

static void draw_title_box(void) {
  uint8_t r;
  uint8_t *p = draw_at(MENU_X, MENU_Y);
  for (r = 0; r < MENU_H; r++, p += SCREEN_W) {       /* block fills: this runs every title frame */
    if (r == 0 || r == MENU_H - 1) { memset(p, T_BOX_H, MENU_W); continue; }
    memset(p + 1, C_SPACE, MENU_W - 2);
    p[0] = T_BOX_V; p[MENU_W - 1] = T_BOX_V;
  }
  *draw_at(MENU_X, MENU_Y) = T_BOX_TL;
  *draw_at(MENU_X + MENU_W - 1, MENU_Y) = T_BOX_TR;
  *draw_at(MENU_X, MENU_Y + MENU_H - 1) = T_BOX_BL;
  *draw_at(MENU_X + MENU_W - 1, MENU_Y + MENU_H - 1) = T_BOX_BR;
}

static uint8_t title_ticks;

/* the menu's tone for a key that acts (one call: llvm-mos copies plat_tone into every caller) */
NOINLINE static void key_tone(void) { plat_tone(0x030a, 14); }

static void menu_row(uint8_t row, const char *label, uint8_t digit, const char *value, uint8_t selected) {
  uint8_t *p = draw_at(MENU_X + 2, MENU_Y + 1 + row);
  p[0] = selected ? T_ARR_RIGHT : C_SPACE;
  title_text(p + 2, label);
  if (digit) p[2 + 7] = digit;
  if (selected) title_text_hl(p + 13, value); else title_text(p + 13, value);
}

/* a row that cannot be chosen (the cursor skips it) */
static void menu_row_dim(uint8_t row, const char *label, const char *value) {
  uint8_t *p = draw_at(MENU_X + 2, MENU_Y + 1 + row);
  p[0] = C_SPACE;
  title_text_dim(p + 2, label);
  title_text_dim(p + 13, value);
}

/* the title's keys: key set A, and player 1's stick or keys too (fire is SPACE), as in lobby_frame */
static uint8_t menu_keys(void) {
  uint8_t k = plat_keys_a();
  if (menu_inputs[0] != INPUT_KBD_A) k |= input_now(menu_inputs[0]);
  return k;
}

static void title_menu(void) {
  uint8_t k = menu_locked ? lobby_keys : menu_keys(), i, rows, *p;
  uint8_t edge = k & ~menu_prev_keys;
  char num[2];
  menu_prev_keys = k;
  rows = MENU_FIXED + MENU_PLAYER_ROWS + (menu_net != NET_OFF);   /* + NAME in a network game */
  if (menu_locked) edge = 0;
  if ((edge & KEY_UP) && menu_item > 0) {
    menu_item--;
    if (menu_item == 1 && net_device != NETDEV_NET) menu_item = 0;     /* skip the greyed NETWORK row */
    plat_tone(0x020a, 14);
  }
  if ((edge & KEY_DOWN) && menu_item < rows - 1) {
    menu_item++;
    if (menu_item == 1 && net_device != NETDEV_NET) menu_item = 2;
    plat_tone(0x020a, 14);
  }
  if (edge & KEY_LEFT) { menu_change(-1); key_tone(); }
  if (edge & KEY_RIGHT) { menu_change(1); key_tone(); }
  if (menu_item >= rows) menu_item = rows - 1;
  if (menu_item == 1 && net_device != NETDEV_NET) menu_item = 2;

  draw_title_box();
  title_text(draw_at(5, TR(21)), "HI-SCORE");
  print_num5(draw_at(14, TR(21)), hi_score);
  title_text(draw_at(22, TR(21)), "SCORE");
  print_num5(draw_at(28, TR(21)), players[0].score);
  if (!menu_locked) {                       /* (the lobby draws its own lines in the box) */
    menu_row(0, "MODE", 0, mode_names[menu_mode], menu_item == 0);
    if (net_device == NETDEV_NET) menu_row(1, "NETWORK", 0, net_names[menu_net], menu_item == 1);
    else menu_row_dim(1, "NETWORK", "NONE");
    num[0] = '0' + (uint8_t)local_count(); num[1] = 0;    /* PLAYERS, or LOCAL: the players at this machine */
    menu_row(2, menu_net != NET_OFF ? "LOCAL" : "PLAYERS", 0, num, menu_item == 2);
    menu_row(3, "JOYSTICK", 0, plat_joy_names[joy_type], menu_item == 3);
    for (i = 0; i < local_count(); i++)
      menu_row(MENU_FIXED + i, "PLAYER", C_PLAYER_DIGIT(i),
               (menu_inputs[i] == INPUT_KBD_A && menu_fire_cr) ? plat_kbd_a_alt_name : plat_input_name(menu_inputs[i]),
               menu_item == MENU_FIXED + i);
    if (menu_net != NET_OFF) menu_row(MENU_NAME_ROW, "NAME", 0, menu_name, menu_item == MENU_NAME_ROW);
    p = draw_at(3, TR(20));
    p[0] = T_ARR_UP; p[1] = T_ARR_DOWN; title_text(p + 3, "SELECT");
    p[11] = T_ARR_LEFT; p[12] = T_ARR_RIGHT; title_text(p + 14, "CHANGE");
    title_ticks++;
    if (title_ticks & 0x10) title_text_hl(draw_at(8, TR(22)), "PUSH SPACE TO START GAME");
  }
  p = draw_at(2, TR(23));
  title_text(p, "COPYRIGHT  C  2026  MZPICO");
  p[10] = 0x17; p[12] = 0x18;               /* the original's "(" ")" glyphs */
  {                                         /* version at the right end of the line: "V0.3.1"; a */
    const char *v = GAME_VERSION;           /* pre-release's "0.4.0-RC1" fills columns 29-37, no V */
    uint8_t c, n = (uint8_t)strlen(v);
    p = draw_at(38 - n, TR(23));
    if (n < 9) p[-1] = 'V';
    while ((c = (uint8_t)*v++) != 0)        /* 19h = '.', 40h = '-' in the title table; letters direct */
      *p++ = c > '9' ? c & 0xdf : c == '.' ? 0x19 : c == '-' ? 0x40 : (uint8_t)(c - '0');
  }
}

static void title_frame(void) {
  present_frame();
  tick_timers();
  title_menu();
  memcpy(draw_buf, title_logo, 240);
  print_string(draw_at(2, TR(24)), str_copyright);
  print_string(draw_at(4, TR(7)), str_legend_row7);
  print_string(draw_at(5, TR(8)), str_legend_row8);
  put_tile(draw_at(2, TR(7)), C_PLAYER_B);
  draw_enemies();
  if (tmr_player_anim.counter == 0) {
    bomb_anim ^= 2;
    enemy_anim ^= 2;
  }
}

/* ---- the room's lobby (docs/rooms-design.md, docs/net-protocol.md
 * "Lasting rooms") ----
 * The relay drives it: it sends the box's lines (LINE), the next match
 * (SETUP), a room picked from the list (GO) and whether BREAK is its
 * business (FLAGS, the start's countdown), as messages from address 127;
 * the machine draws the lines and sends its keys back (KEYS, which also
 * counts the messages received: the relay keeps at most 4 unacknowledged,
 * what the device queues), and IDLE when nothing else went up for a while.
 * The box holds 8 rows of 30 columns; the code entry and the errors use the
 * same rows. */
#define RELAY      127                /* the relay's address */
#define UP_IDLE    0x80
#define UP_HELLO   0x81
#define UP_KEYS    0x82
#define UP_END     0x83
#define UP_FORFEIT 0x84
#define UP_BYE     0x85               /* why this machine gave up, or saw the match end (docs/net-protocol.md, "Diagnostics") */
#define BYE_LOBBY  0x10               /* a BYE from the lobby: 10h | the device's state (DROPPED) */
#define BYE_OLD    0x11               /* RELAY TOO OLD: no word since HELLO */
#define BYE_DEAF   0x12               /* BREAK left a countdown deaf for LB_DEAF frames */
#define DN_LINE    1
#define DN_SETUP   2
#define DN_GO      3
#define DN_FLAGS   4
#define DN_MENU    5                  /* the rows UP and DOWN move the highlight over, all the entries' rows (HELLO version 2) */
#define FLAG_BREAK 1                  /* FLAGS bit 0: BREAK goes to the relay (KEYS bit 0x80) */
#define KEY_BREAK  0x80
#define LB_ROWS 8
#define LB_COLS 30
#define LB_IDLE 64                    /* lobby frames without a message up: IDLE (about 4 s) */
#define LB_OLD  50                    /* lobby frames after HELLO without a word: an old relay (3 s) */
#define LB_DEAF 170                   /* lobby frames without a word from the relay: BREAK leaves even in the
                                         countdown, a link gone silent (10 s: above the countdown's quiet,
                                         FLAGS' wait and the count, for a member sitting out) */
char lobby_lines[LB_ROWS][LB_COLS + 1];   /* the box's rows (public: the tests read them) */
uint8_t lobby_hl;                         /* the highlighted rows (inverse bars), a bit each */
static uint8_t lb_count;              /* relay messages received since the join (mod 256) */
static uint8_t lb_acked, lb_keys;     /* what the last KEYS said */
static uint8_t lb_quiet, lb_wait;     /* lobby frames since a message went up; since HELLO without a word */
static uint8_t lb_deaf;               /* lobby frames since the last word from the relay (up to 255) */
static uint8_t lb_heard, lb_flags, lb_setup, lb_go;
static uint8_t lb_brk;                /* BREAK counts: released since entering the lobby and since it last
                                         acted (an act zeroes it, as entering does) */
static uint8_t lb_held;               /* keys down since the lobby began: not pressed until released (the SPACE
                                         that confirmed the code must not pick a room from the list) */
static uint8_t lb_ack;                /* lobby frames left for the relay to answer a press with the menu's tone:
                                         a highlighted row's LINE, the rows a key changes (the cursor, the
                                         mode, LISTED, REMOVE, a joiner's own row: AWAY, SITS OUT; the list's
                                         room; the room picked, as it opens: kept across the join), or FLAGS
                                         changed (the countdown's start and cancel). A key the relay does
                                         nothing with is silent: a joiner's arrows, UP on the list's first
                                         room, a member's keys but BREAK in the countdown. (lb_keys is kept
                                         across a join too: the list's SPACE held into the room arms no tone
                                         here; the relay, starting a member at keys 0, sees it pressed) */
static uint8_t lb_ans;                /* a press answered: the messages just read */
/* The highlight moved here, before the relay's answer (#188). MENU names the rows UP and DOWN move it to (a bit
 * each: an entry's first row), every row of those entries, and the number of the last KEYS with a key pressed
 * that the relay has taken (KEYS carries its number). A press of UP or DOWN moves the bar to the next entry at once, as the relay will,
 * and the box shows it there (lb_pred) until MENU's count reaches that press's KEYS: the lines before that MENU
 * have the relay's highlight, with every press of ours in it. A press we cannot follow (none further that way: the
 * menu's end, or the list's next page; LEFT and RIGHT; SPACE) waits for the relay as ever, and so does every press
 * after it until it is counted (lb_blind): the bar is never moved from a place the relay may have left. LB_OUT
 * lobby frames without the count (a relay gone quiet) end both. PLAT_NO_LOCAL_BAR: none of it (the Apple II: no
 * room; HELLO says lobby version 1), the bar moves with the relay's lines. */
#ifdef PLAT_NO_LOCAL_BAR
#define LB_VERSION 1                  /* HELLO's: no MENU wanted */
#else
#define LB_VERSION 2
#define LB_OUT 250
static uint8_t lb_menu, lb_all;       /* MENU: the entries' first rows (bits), every row of theirs */
static uint8_t lb_one, lb_bits;       /* the bar where our press took it: its first row, its rows (bits) */
static uint8_t lb_pred;               /* the box shows it there */
static uint8_t lb_blind;              /* a press of ours not followed here is not counted yet: no bar of ours moves */
static uint8_t lb_ksent, lb_kwant;    /* the last KEYS' number (they are numbered from the join, mod 256); that of
                                         the one with our last press */
static uint8_t lb_out;                /* lobby frames left for its count */
NOINLINE static void lb_press(uint8_t e) {   /* keys pressed (KEYS goes up with them next): UP or DOWN moves the bar */
  static uint8_t b;                     /* (static, and a function of its own: lobby's locals are dear on the Z80) */
  lb_kwant = lb_ksent + 1; lb_out = LB_OUT;
  if (!(e & (uint8_t)~(KEY_UP | KEY_DOWN)) && !lb_blind) {   /* (with another key: the relay's to sort out) */
    b = lb_pred ? lb_one : (uint8_t)(lobby_hl & lb_menu);
    b &= (uint8_t)-b;                   /* where it is: its first row's bit */
    while (b) {
      if (e & KEY_DOWN) b <<= 1; else b >>= 1;
      if (b & lb_menu) {
        lb_one = b; lb_pred = 1;
        lb_bits = (uint8_t)(b | ((uint8_t)(b << 1) & lb_all & (uint8_t)~lb_menu));   /* (and its second row, if it has one) */
        key_tone(); lb_ack = 0;         /* its tone now, none again with the answer */
        return;
      }
    }
  }
  if (lb_all != lb_menu) lb_pred = 0;   /* the list (its entries take two rows): that press may turn the page, and the
                                           lines of the new one come well before MENU: no bar of ours on them (in the
                                           host's menu the bar stays where the relay will have it) */
  lb_blind = 1;                         /* not followed: until it is counted the bar is the relay's to move */
}
#endif
#define LB_ACK 24                     /* (1.4 s: a list's pick takes two round trips, at the delay's most
                                         8 x 60 ms each, and the join) */
static uint8_t lb_chosen[4];          /* the host's chosen code for HELLO; zeros: a random one */
static uint8_t lb_msg[32];            /* a message in or out (static: off the stack) */
#ifndef PLAT_NO_LOCAL_BAR
NOINLINE static void lb_menu_set(void) {  /* MENU */
  lb_menu = lb_msg[1]; lb_all = lb_msg[2];
  if (!lb_menu || !((uint8_t)(lb_msg[3] - lb_kwant) & 0x80))   /* our last press is in the lines (or no row is
                                           ours to move to: a countdown) */
    lb_out = lb_pred = lb_blind = 0;
}
#endif

/* KEYS up: the keys as last read, the count of the relay's messages taken */
NOINLINE static void lb_up(void) {
  lb_msg[0] = UP_KEYS; lb_msg[1] = lb_keys; lb_msg[2] = lb_acked = lb_count;
#ifndef PLAT_NO_LOCAL_BAR
  lb_msg[3] = ++lb_ksent;               /* its number: MENU says the last the relay took with a key pressed */
  net_msg_send(RELAY, lb_msg, 4);
#else
  net_msg_send(RELAY, lb_msg, 3);
#endif
  lb_quiet = 0;
}

static void lb_clear(void) {
  memset(lobby_lines, 0, sizeof(lobby_lines)); lobby_hl = 0;
#ifndef PLAT_NO_LOCAL_BAR
  lb_out = lb_pred = lb_blind = 0;      /* (no bar of ours in the code entry, a message's box, the next room) */
#endif
}

NOINLINE static void lb_line(uint8_t row, const char *s) {      /* a row, centred */
  uint8_t n = (uint8_t)strlen(s);
  char *d = lobby_lines[row];
  n = (uint8_t)((LB_COLS - n) / 2);
  memset(d, ' ', n);
  strcpy(d + n, s);
}

/* a source's keys for the lobby: those down now and the presses its frame
 * wait held (core/input.c), which a lobby loop slower than a tap would miss
 * (right after a match: 60 ms and more on the Spectrum). A held press is down
 * for this frame and up in the next: the relay sees it go down and up. The
 * code entry takes only SPACE from the wait: a short Q (the Spectrum's UP, a
 * letter) must not step the letter. */
static uint8_t lb_latch;              /* the held presses that count: KEY_SPACE in the code entry, else all */
static uint8_t lb_now;                /* the keys down at the read and at every hold since the last one */
static uint8_t lobby_source(uint8_t s) {
  uint8_t k = input_now(s);
  lb_now |= k & input_last[s];        /* (input_hold drops a key let go meanwhile from input_last) */
  input_last[s] = k;                  /* the wait holds what goes down after this read */
  return k | (input_held[s] & lb_latch);
}

/* a title frame with the lines in the box; returns the new key edges. The
 * keys, the typed key and BREAK are read together, before the frame's wait:
 * read on either side of it, a key pressed or let go in the wait would count
 * twice (a typed Q, then its edge as UP; CAPS SHIFT + SPACE let go, then SPACE) */
static uint8_t lobby_brk, lobby_chr;
static uint8_t lobby_read(void) {       /* the keys read; returns the new key edges */
  uint8_t k, edge;
  lb_now = 0;
  k = lobby_source(INPUT_KBD_A);
  if (menu_inputs[0] != INPUT_KBD_A) k |= lobby_source(menu_inputs[0]);   /* player 1's joystick too (a joystick host starts) */
  lobby_brk = plat_break();
  lobby_chr = plat_key_char();
  if (lobby_chr == 13) { k |= KEY_SPACE; lb_now |= KEY_SPACE; }   /* RETURN/ENTER is SPACE (held: as a key held) */
  edge = k & ~menu_prev_keys;         /* before title_menu records this frame's keys */
  lobby_keys = k;
  return edge;
}
static void lobby_rows(void) {          /* the lines into the box */
  uint8_t r, hl = lobby_hl;
#ifndef PLAT_NO_LOCAL_BAR
  if (lb_out && !--lb_out) lb_pred = lb_blind = 0;   /* (never counted: the relay's picture) */
  if (lb_pred) hl = (uint8_t)((hl & ~lb_all) | lb_bits);   /* the bar where our press took it */
#endif
  for (r = 0; r < LB_ROWS; r++) {
    uint8_t *p = draw_at(MENU_X + 2, MENU_Y + 1 + r);
    if (hl & (1 << r)) { memset(p - 1, T_INV_SPACE, LB_COLS + 2); title_text_inv(p, lobby_lines[r]); }   /* a bar */
    else title_text(p, lobby_lines[r]);
  }
}
static void lobby_title(void) {         /* the picture out and the next one's title, its box empty */
  menu_locked = 1;
  title_frame();
  menu_locked = 0;
}
static uint8_t lobby_frame(void) {
  uint8_t edge = lobby_read();
  lobby_title();
  lobby_rows();
  return edge;
}

static void lobby_message(const char *l1, const char *l2) {   /* two lines for 3 s */
  uint8_t n;
  lb_clear();
  lb_line(3, l1); lb_line(4, l2);
  for (n = 0; n < 60; n++) lobby_frame();
}

static void lobby_error(uint8_t r) {
  static char line[17];
  strcpy(line, "NETWORK ERROR 00");
  line[14] = '0' + r / 10; line[15] = '0' + r % 10;
  lobby_message(r == 6 ? "BUILD MISMATCH" : r == 7 ? "ROOM NOT FOUND OR FULL" : r == 9 ? "NO CONNECTION" : line,
                r == 6 ? "UPDATE TO THE LATEST VERSION" : "");
}

static const char code_alphabet[] = "ABCDEFGHJKLMNPQRSTUVWXYZ";
static const char name_alphabet[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";

/* The room code (len 4, from code_alphabet) or the player's name (len 8,
 * A-Z and 0-9), typed into buf ('-' blank): type the letters (the cursor
 * advances; digits too, where the machine reads them), or step through the
 * alphabet with UP/DOWN and move with LEFT/RIGHT; DEL clears a letter. The
 * cursor starts on the first blank: typing appends to the old name. A code
 * ends with SPACE (or RETURN) with four letters, or with none: a host's
 * random code, a joiner's list of the open rooms; with one to three, SPACE
 * gets the error tone. A name ends with SPACE, whatever it holds. BREAK
 * cancels and puts buf back as it was. Returns 0 = cancelled. */
static uint8_t lobby_enter_code(char *buf, uint8_t len) {
  uint8_t pos, i, n, edge, key, last_key = 0xff, host = menu_net == NET_HOST, size;
  static char line[NAME_LEN * 2];
  const char *q, *alpha = len == 4 ? code_alphabet : name_alphabet;
  size = (uint8_t)strlen(alpha);
  for (pos = 0; pos < len - 1 && buf[pos] != '-'; pos++) {}
  memcpy(lb_msg, buf, len);                   /* for BREAK (lb_msg is free until the room) */
  lb_latch = KEY_SPACE;
  memset(input_held, 0, sizeof input_held);   /* the title's: its SPACE, held until let go, is no press here */
  for (;;) {
    for (i = n = 0; i < len; i++) {
      line[i * 2] = buf[i]; line[i * 2 + 1] = ' ';
      if (buf[i] != '-') n++;
    }
    line[len * 2 - 1] = 0;
    lb_clear();
    lb_line(1, len != 4 ? "TYPE YOUR NAME" : host ? "CHOOSE A ROOM CODE" : "TYPE THE ROOM CODE");
    lb_line(3, line);
    lb_line(6, len != 4 ? "SPACE OK" : n == 0 ? (host ? "SPACE RANDOM CODE" : "SPACE LIST OF ROOMS")
               : n == 4 ? (host ? "SPACE HOST" : "SPACE JOIN") : "");
    lb_line(7, "BREAK CANCEL");
    edge = lobby_frame();
    title_text_hl(draw_at(MENU_X + 2, MENU_Y + 4), lobby_lines[3]);   /* the typed line in yellow, as the menu's values */
    *draw_at(MENU_X + 17 - len + pos * 2, MENU_Y + 5) = T_ARR_UP;      /* under the line, centred */
    key = ((lobby_keys & KEY_SPACE) && lobby_chr != 0x1b) ? 0 : lobby_chr;   /* fire: not a typed key (a Sinclair
                                                                            stick's fire is 0, DEL); BREAK stays BREAK */
    if (key != last_key) {                /* a key typed: not a direction too (the Spectrum's Q A O P) */
      last_key = key;
      if (key == 0x1b) { memcpy(buf, lb_msg, len); return 0; }
      if (key == 8) {                     /* DEL: this letter, or the one before when this is blank */
        if (pos > 0 && buf[pos] == '-') pos--;
        buf[pos] = '-';
        continue;
      }
      if (key) {
        q = strchr(alpha, key);
        if (q) {
          buf[pos] = (char)key;
          if (pos < len - 1) pos++;
          key_tone();
        } else plat_tone(0x0a0a, 14);     /* I, O and digits are not used in codes */
        continue;
      }
    }
    if (key) continue;                    /* a key held: no direction (the Spectrum's Q A O P) */
    if (edge & KEY_SPACE) edge = KEY_SPACE;   /* SPACE alone: n counts buf as shown (no step with it) */
    if (edge & (KEY_UP | KEY_DOWN)) {
      q = strchr(alpha, buf[pos]);
      i = q ? (uint8_t)(q - alpha) : 0xff;                               /* blank: UP gives A, DOWN the last */
      if (edge & KEY_UP) i = i >= size - 1 ? 0 : i + 1;
      else i = (uint8_t)(i - 1) >= size - 1 ? size - 1 : i - 1;
      buf[pos] = alpha[i];
      key_tone();
    }
    if ((edge & KEY_RIGHT) && pos < len - 1) pos++;
    if ((edge & KEY_LEFT) && pos > 0) pos--;
    if (edge & KEY_SPACE) {
      if (len != 4 || n == 0 || n == 4) return 1;
      plat_tone(0x0a0a, 14);              /* a code of one to three letters */
    }
  }
}

/* BYE (FORFEIT for BREAK): [code, why, at (16 bits), err] for the relay's log. In a match (why under 10h:
 * net_abort) at is its frame, err net_err; in the lobby the frames since the relay's last message, and the
 * device's last error. A dead link takes it nowhere, which is fine */
static net_status_t lb_st;
static void lb_bye(uint8_t why) {
  static uint16_t at;
  lb_msg[0] = why == NET_ABORT_BREAK ? UP_FORFEIT : UP_BYE;
  lb_msg[1] = why;
  at = frame_no; lb_msg[4] = net_err;
  if (why & BYE_LOBBY) { at = lb_deaf; lb_msg[4] = lb_st.last_error; }
  lb_msg[2] = (uint8_t)at; lb_msg[3] = (uint8_t)(at >> 8);
  net_msg_send(RELAY, lb_msg, 5);
}

/* leave the room (why: a BYE first, 0 none); the device keeps its message queue, so drain it: a line
 * from this room must not be counted in the next */
static void lobby_leave(uint8_t why) {
  uint8_t from;
  if (why) lb_bye(why);
  net_leave();
  while (net_msg_recv(&from, lb_msg)) {}
}

/* create a room (code 0) or join one, then HELLO; 0 = in the room */
static uint8_t lobby_join(const char *code) {
  static uint8_t settings[16];
  uint8_t r, len;
  lb_clear();
  lb_line(3, "CONNECTING");
  lobby_frame();
  net_slots = NET_SLOTS;
  r = code ? net_join(BUILD_ID, code, &net_slot, &net_slots, settings, &len)
           : net_create(BUILD_ID, NET_SLOTS, settings, 0, net_code, &net_slot);
  if (r) { lobby_error(r); return r; }
  lb_count = lb_acked = lb_quiet = lb_wait = lb_heard = lb_flags = lb_go = lb_deaf = 0;
#ifndef PLAT_NO_LOCAL_BAR
  lb_menu = lb_ksent = lb_kwant = 0;    /* (lb_clear above: no bar of ours) */
#endif
  lb_msg[0] = UP_HELLO; lb_msg[1] = LB_VERSION; lb_msg[2] = menu_local; lb_msg[3] = menu_mode;   /* version 2: MENU */
  memcpy(lb_msg + 4, lb_chosen, 4);
  memcpy(lb_msg + 8, menu_name, NAME_LEN);          /* the name: ends at its first '-' */
  net_msg_send(RELAY, lb_msg, 8 + NAME_LEN);
  return 0;
}

/* from the title: the code, then the room; 1 = in a room */
static uint8_t lobby_open(void) {
  uint8_t blank;
  memset(net_code, '-', 4);
  if (!lobby_enter_code(net_code, 4)) return 0;
  blank = net_code[0] == '-';
  memset(lb_chosen, 0, 4);
  if (menu_net == NET_HOST) {
    if (!blank) memcpy(lb_chosen, net_code, 4);
    return !lobby_join(0);
  }
  return !lobby_join(blank ? "LIST" : net_code);
}

/* The lobby, until a match starts (1) or this machine leaves the room for
 * the title (0). BREAK leaves, or during the countdown (FLAGS) goes to the
 * relay; either way only after BREAK has been seen released since the last
 * FLAGS change and since the lobby began (a press held across must not act
 * twice: sit out, then leave). */
static uint8_t lobby(void) {
  uint8_t len, from, k, r;
  uint16_t seed, start;
  lb_setup = lb_brk = lb_ack = 0;     /* (a press before a match or a leave is no press here) */
  lb_held = lb_latch = 0xff;
  memset(input_held, 0, sizeof input_held);   /* pressed before: no press here (as a key held into the lobby) */
  kbd_alt_fire = 0;                   /* the lobby listens to SPACE */
  input_last[INPUT_KBD_A] = input_last[menu_inputs[0]] = 0xff;   /* a key down at the first read has been
                                         down since before (lb_held): the match read another fire key (CR) or
                                         another input; one let go in the first wait is up from then on */
  for (;;) {
    /* A frame: the picture out and its wait, the keys read and sent at once, the relay's messages taken, their
     * lines drawn for the next picture. (Until 0.4.0 the keys went out a frame's wait after their read, and lines
     * were shown a frame after they came: on a link slower than a few ms a key's answer was on the screen 4 lobby
     * frames after the key, now 2; #188.) lobby_title leaves the box empty, lobby_rows draws the lines into it.
     * The presses held while the relay's lines were taken (netdev_soft.c line, input_hold: a tap in a burst of
     * them, a room's rows) are the next read's: present_frame drops what is held, so they are put back, but for
     * a key down since that read (the Spectrum's SPACE that BREAK dropped stays dropped). */
    k = input_held[INPUT_KBD_A]; r = input_held[menu_inputs[0]];
    lobby_title();
    input_held[INPUT_KBD_A] |= k & (uint8_t)~input_last[INPUT_KBD_A];
    input_held[menu_inputs[0]] |= r & (uint8_t)~input_last[menu_inputs[0]];
    lobby_read();
    memset(input_held, 0, sizeof input_held);   /* read: what is held from here on is the next read's */
    k = lobby_keys;
    lb_held &= lb_now;                /* let go, at a read or in between: a press again (SPACE held from a
                                         match, let go and pressed again before the lobby's next read) */
    k &= (uint8_t)~lb_held;
    if (lb_deaf != 255) lb_deaf++;
    if (lobby_brk) {
      k &= (uint8_t)~KEY_SPACE;       /* (on the Spectrum BREAK is CAPS SHIFT + SPACE: its SPACE counts */
      lb_held |= (uint8_t)(lobby_keys & KEY_SPACE);   /* only after it was let go, CAPS SHIFT let go first or not) */
      if (lb_brk) {
        if (!(lb_flags & FLAG_BREAK)) { lobby_leave(0); return 0; }
        if (lb_deaf >= LB_DEAF) { lobby_leave(BYE_DEAF); return 0; }
        k |= KEY_BREAK;               /* one press, sent: it acts again only after a release */
        lb_brk = 0;
      }
    } else lb_brk = 1;
    r = k & (uint8_t)~lb_keys;        /* the presses going up; in a member's countdown only BREAK acts (the
                                         countdown's end would answer the others: FLAGS off, rows; a host that
                                         joined, armed to remove, gets no tone for disarming) */
    if ((lb_flags & FLAG_BREAK) && menu_net != NET_HOST) r &= KEY_BREAK;
    if (r) lb_ack = LB_ACK;
    else if (lb_ack) lb_ack--;
#ifndef PLAT_NO_LOCAL_BAR
    if ((k & (uint8_t)~lb_keys) && lb_menu) lb_press(k & (uint8_t)~lb_keys);   /* (the presses as they are: r has lost
                                           them where only BREAK gets the tone) */
#endif
    if (k != lb_keys || lb_count != lb_acked) {
      lb_keys = k;
      lb_up();
    } else if (++lb_quiet >= LB_IDLE) {
      lb_msg[0] = UP_IDLE;
      net_msg_send(RELAY, lb_msg, 1);
      lb_quiet = 0;
    }
    while ((len = net_msg_recv(&from, lb_msg)) != 0) {
      if (from != RELAY) continue;
      lb_count++; lb_heard = 1; lb_deaf = 0;
      switch (lb_msg[0]) {
      case DN_LINE:
        if (len < 2) break;
        r = lb_msg[1] & 7;
        len -= 2; if (len > LB_COLS) len = LB_COLS;
        memcpy(lobby_lines[r], lb_msg + 2, len); lobby_lines[r][len] = 0;
        if (lb_msg[1] & 0x80) { lobby_hl |= (uint8_t)(1 << r); lb_ans = 1; }   /* (a highlighted row: answers) */
        else lobby_hl &= (uint8_t)~(1 << r);
        break;
      case DN_SETUP:                  /* mode, total players, the seat table, the delay */
        if (len < 8) break;
        menu_mode = lb_msg[1] & 1;
        net_total = lb_msg[2] > MAX_PLAYERS ? MAX_PLAYERS : lb_msg[2];
        memcpy(net_table, lb_msg + 3, MAX_PLAYERS);
        net_delay = lb_msg[7] < NET_DELAY_MIN ? NET_DELAY_MIN : lb_msg[7] > NET_DELAY_MAX ? NET_DELAY_MAX : lb_msg[7];
        lb_setup = 1;
        break;
#ifndef PLAT_NO_LOCAL_BAR
      case DN_MENU:                   /* the rows the highlight moves over, the rows of all the entries */
        if (len >= 4) lb_menu_set();
        break;
#endif
      case DN_GO:                     /* the list room: join that code */
        if (len < 5) break;
        memcpy(net_code, lb_msg + 1, 4);
        lb_go = 1;
        break;
      case DN_FLAGS:
        if (len < 2 || lb_msg[1] == lb_flags) break;
        lb_flags = lb_msg[1]; lb_ans = 1; /* (BREAK needs no release here: one down at the last read has acted or
                                         was held from before, lb_brk 0 either way; one going down as FLAGS
                                         comes, the Spectrum's CAPS SHIFT a frame after SPACE, acts) */
        break;
      }
    }
    if (lb_count != lb_acked) lb_up();   /* what came is acknowledged now, not at the next frame's keys: the relay
                                         times its NOPs by it for the match's delay, and sends its next lines */
    if (lb_ans) {                     /* a press answered: its tone */
      if (lb_ack && !lb_setup) key_tone();   /* (not FLAGS off as the match starts) */
      lb_ack = lb_ans = 0;
    }
    if (lb_go) {                      /* leave the list, join the room; full meanwhile: the list again */
      lobby_rows();                   /* (the list stays on the screen while the room is joined) */
      lobby_leave(0);
      r = lobby_join(net_code);
      if (r == 7) { lb_ack = 0; r = lobby_join("LIST"); }   /* (the list's lines answer nothing) */
      if (r) return 0;
      continue;
    }
    net_status(&lb_st);
    if (lb_st.state == NETST_DROPPED || lb_st.state == NETST_NOLINK) {
      lobby_leave(lb_st.state == NETST_DROPPED ? BYE_LOBBY | NETST_DROPPED : 0);   /* (no link: no BYE) */
      if (lb_st.state == NETST_DROPPED) lobby_message("ROOM CLOSED", "OR CONNECTION LOST"); else lobby_error(9);
      return 0;
    }
    if (lb_st.state == NETST_RUNNING && lb_setup && net_ready(1, &seed, &start) == 0 && seed != 0xffff) {
      match_seed = seed;
      lb_clear();                     /* the lines of before the match are stale after it */
#ifndef PLAT_NO_LOCAL_BAR
      lb_menu = 0;                    /* (and MENU: the relay sends it anew after the match) */
#endif
      net_slot = lb_st.slot;          /* the relay deals the slots anew for each match */
      menu_players = net_total;
      return 1;
    }
    if (!lb_heard && ++lb_wait >= LB_OLD) {
      lobby_leave(BYE_OLD);
      lobby_message("RELAY TOO OLD", "");
      return 0;
    }
    lobby_rows();
#ifdef HOST
    if (getenv("SIM_LOBBY_DEBUG")) fprintf(stderr, "lobby state=%u count=%u flags=%u setup=%u row5=%s\n", lb_st.state, lb_count, lb_flags, lb_setup, lobby_lines[5]);
#endif
  }
}

/* returns when a game starts: a local one on SPACE, a network match from the lobby */
static void title_screen(void) {
  title_init();
  kbd_alt_fire = 0;                    /* the title starts on SPACE */
  update_fire_key();
  for (;;) {
    while (menu_keys() & KEY_SPACE) title_frame();     /* release a held SPACE first */
    do { title_frame(); } while (!(menu_keys() & KEY_SPACE));
    if (menu_net == NET_OFF || net_device != NETDEV_NET) {   /* a local game: a seed of its own, from the frames
                                         the title ran (a replay brings its own seed; #123) */
      if (!replay_active) match_seed += title_ticks;
      return;
    }
    menu_prev_keys |= KEY_SPACE;                      /* the entry opens on the press: its edges start from it */
    if (menu_item == MENU_NAME_ROW) {                 /* SPACE on NAME: the name, then the cursor on top (SPACE starts) */
      lobby_enter_code(menu_name, NAME_LEN);
      menu_item = 0;
    }
    else if (lobby_open() && lobby()) return;
  }
}

/* ---- stage life cycle ---- */
static void stage_start(void) {
  time_left = 1000;
  timeout_flag = 0;
  stage_cleared = 0;
  bonus_present = exit_present = 0;
  hit_spawned = hit_pending = 0;
  bonus_revealed = exit_revealed = 0;
  exit_touched = 0;
  player_flash = 0;                   /* a drop pose of the last match left (BREAK in its frame): not this one's */
  load_stage_params();
  clear_enemies();
#ifdef OWN_FIRST
  own_ok = 0;                         /* (own_first: the last stage's picture is gone) */
#endif
  spawn_enemies();
  clear_bombs();
  clear_buffers();
  clear_map();
  map_walls();
  generate_map();
  players_stage_reset();
  composite_map();
  dirty_settle();                     /* (the composite of the first frame has nothing to do) */
  bonus_present = exit_present = 0;   /* hidden until their brick burns (original 1268h) */
  if (game_mode == GAME_DM) {         /* no items in the arena */
    bonus_revealed = exit_revealed = 1;
    exit_x = exit_y = 0;
  }
  if (hash_period) compute_state_hash();
  title_mode = 0;
  own_blink = OWN_BLINK_FRAMES;       /* this machine's figures blink (display only, game.h) */
}

static void time_bonus(void) {
  while (time_left) {
    uint8_t i;
    frame_counted();
    if (net_abort) return;              /* (the match over: the count stops, run_match returns) */
    plat_tone(0x0a00, 10);
    time_left -= 10;
    for (i = 0; i < MAX_PLAYERS; i++)
      if (players[i].active && players[i].state < P_DYING) players[i].score++;
  }
  frame_counted();
  frame_counted();
}

/* one stage; returns 0 = stage cleared, 1 = exit taken (replay), 2 = player died */
static uint8_t play_stage(void) {
  for (;;) {
    frame();
    if (net_abort) return 3;
    if (players_finished()) return 2;
    if (exit_touched) return 1;
    if (stage_cleared) return 0;
  }
}

/* all active players are dead: each loses a life; the match ends when
 * nobody has lives left */
static uint8_t lose_lives(void) {
  uint8_t i, remaining = 0;
  for (i = 0; i < MAX_PLAYERS; i++) {
    player_t *p = &players[i];
    if (!p->active) continue;
    if (p->lives) p->lives--;
    if (p->lives) remaining++;
  }
  return remaining;
}

/* ---- deathmatch ---- */

#ifdef PLAT_RUNAHEAD
static uint8_t round_running(void);
/* what play_stage and run_deathmatch look at after a frame: a run-ahead
 * machine must not act on it from a guessed frame */
uint8_t frame_ends(void) {
  if (net_abort) return 1;
  if (game_mode == GAME_DM) return !round_running() || timeout_flag;
  return players_finished() || exit_touched || stage_cleared;
}
#endif

/* 1 while more than one player is alive or someone is still dying */
static uint8_t round_running(void) {
  uint8_t i, alive = 0, dying = 0;
  for (i = 0; i < MAX_PLAYERS; i++) {
    player_t *p = &players[i];
    if (!p->active) continue;
    if (p->state < P_DYING) alive++;
    else if (!p->life_lost) dying++;
  }
  return alive > 1 || dying;
}

/* winner index, or 0xff for a draw: last one standing, else most kills */
static uint8_t round_winner(void) {
  uint8_t i, best = 0xff, best_kills = 0, tie = 0, alive = 0, last = 0;
  for (i = 0; i < MAX_PLAYERS; i++) {
    player_t *p = &players[i];
    if (!p->active) continue;
    if (p->state < P_DYING) { alive++; last = i; }
    if (p->input == INPUT_NONE) continue;    /* gone from a network match: its bombs' kills win it nothing */
    if (p->kills > best_kills) { best_kills = p->kills; best = i; tie = 0; }
    else if (p->kills == best_kills && best != 0xff) tie = 1;
  }
  if (alive == 1) return last;
  return tie ? 0xff : best;
}

/* framed message box centred on the arena: columns 8..31, rows 9..14 */
#define BOX_X 8
#define BOX_W 24
#define BOX_Y 9
#define BOX_H 6

static void draw_box(void) {
  uint8_t r, c;
  mark_rows(BOX_Y, BOX_H, (1 << ((BOX_X + BOX_W + 3) / 4)) - (1 << (BOX_X / 4)));   /* its groups, the text's too */
  for (r = 0; r < BOX_H; r++) {
    uint8_t *p = draw_at(BOX_X, BOX_Y + r);
    uint8_t edge = (r == 0 || r == BOX_H - 1);
    for (c = 0; c < BOX_W; c++) p[c] = edge ? C_BOX_H : C_SPACE;
    if (!edge) { p[0] = C_BOX_V; p[BOX_W - 1] = C_BOX_V; }
  }
  *draw_at(BOX_X, BOX_Y) = C_BOX_TL;
  *draw_at(BOX_X + BOX_W - 1, BOX_Y) = C_BOX_TR;
  *draw_at(BOX_X, BOX_Y + BOX_H - 1) = C_BOX_BL;
  *draw_at(BOX_X + BOX_W - 1, BOX_Y + BOX_H - 1) = C_BOX_BR;
}

static void box_line(uint8_t row, const char *s) {
  uint8_t len = (uint8_t)strlen(s), i;
  uint8_t *p = draw_at(BOX_X + (BOX_W - len) / 2, row);
  hud_text(p, s);
  for (i = 0; i < len; i++)                 /* '1'..'4' after "PLAYER " in colour */
    if (i >= 7 && s[i] >= '1' && s[i] <= '4' && s[i - 1] == ' ' && s[0] == 'P') p[i] = C_PLAYER_DIGIT(s[i] - '1');
}

/* framed message in the middle of the arena until fire is pressed (min 40 frames) */
static const char the_match[] = "THE MATCH";
static void show_message(const char *l1, const char *l2) {
  uint8_t n = 40, i, any;
  for (;;) {
    if (l2 != the_match) frame_break(); /* a forfeit in a round's box too: a network match goes on behind it */
    else net_brk_ok = 0;                /* not once the match is won, nor in its waits (wait_check): its END
                                           must go out, not a FORFEIT */
    frame_minimal();
    draw_box();
    box_line(BOX_Y + 2, l1);
    box_line(BOX_Y + 3, l2);
    input_poll();
    any = 0;
    for (i = 0; i < MAX_PLAYERS; i++)
      if (players[i].active && (players[i].keys & KEY_SPACE)) any = 1;
    /* after a network match ended (abort) the player records still read the
     * lockstep vector, which no longer arrives: listen to the local keys
     * (only then: a local game must see nothing but the players' own input,
     * or recordings do not replay; menu_net, not player 1's input, which is
     * INPUT_NONE when player 1 went first) */
    if (!net_active && menu_net != NET_OFF && ((plat_keys_a() | plat_keys_b()) & KEY_SPACE)) any = 1;
    if (net_abort) return;              /* the network match is over: nobody's fire comes any more */
    if (n) n--;
    else if (any) return;
  }
}

/* Rounds until a player has won DM_ROUNDS_TO_WIN. A network match also ends
 * at a round's start with one player left, the others gone (netplay.c's
 * deal; players_stage_reset took them out): that player wins the match,
 * which the relay counts; with none left (only a seatless machine still in
 * the match) it ends without a box, which would wait for a fire nobody can
 * press. */
static const char *win_line(char *line, uint8_t w) {
  strcpy(line, "PLAYER 1 WINS");
  line[7] = '1' + w;
  return line;
}

static void run_deathmatch(void) {
  char line[14];                      /* (on the stack: the CPC's room is in its variables) */
  uint8_t w, i, n;
  players_setup(menu_players);
  stage = 1;
  for (;;) {
    if (net_abort) return;              /* (over in the last round's idle frames or box: not the next arena) */
    stage_start();
    n = players_alive();                /* (every player in the match stands at a round's start) */
    if (n < 2) {
      if (n) show_message(win_line(line, nearest_player(0, 0)), the_match);   /* (the only one there is) */
      return;
    }
    do { frame(); } while (round_running() && !timeout_flag && !net_abort);
    if (net_abort) return;
    brk_off = 1;                        /* (perhaps the last round: BREAK waits for the box, a round's box forfeits) */
    idle_frames(10);
    brk_off = 0;
    w = round_winner();
    if (w == 0xff) {
      show_message("DRAW", "PRESS FIRE");
    } else {
      players[w].wins++;
      if (players[w].wins >= DM_ROUNDS_TO_WIN) {
        show_message(win_line(line, w), the_match);
        return;
      }
      show_message(win_line(line, w), "THE ROUND");
    }
    for (i = 0; i < MAX_PLAYERS; i++) players[i].keys = 0;
    stage++;
  }
}

static void run_match(void) {
  game_mode = menu_mode;
  kbd_alt_fire = menu_fire_cr;
  rng_seed(match_seed);
  map_match_start();                  /* (the last match's player cells: map.c) */
  frame_no = 0;
  hit_x = hit_y = 0;                  /* hashed: as on a machine that never played */
  tmr_player_anim.counter = tmr_enemy_die.counter = tmr_enemy_move.counter = 0;
  tmr_time.counter = 2;
  enemy_anim = bomb_anim = 0;
  if (game_mode == GAME_DM) { run_deathmatch(); return; }
  players_setup(menu_players);
  stage = 1;
  for (;;) {
    if (net_abort) return;              /* (over in a stage's end or its bonus count: not the next stage) */
    stage_start();
    switch (play_stage()) {
    case 3:
      return;                         /* network match aborted */
    case 0:
      idle_frames(20);
      time_bonus();
      stage++;
      plat_delay();
      break;
    case 1:
      idle_frames(5);
      break;
    default:
      plat_delay();
      if (lose_lives() == 0) {
        brk_off = 1;                  /* game over: its END goes out, not a FORFEIT */
        idle_frames(5);
        return;                       /* game over */
      }
      break;
    }
  }
}

/* A local game, or network matches in a row: after each one the room's
 * lobby, until this machine leaves the room */
static void run_game(void) {
  uint8_t reason;
  for (;;) {
    net_abort = net_waiting = net_brk_ok = brk_off = 0;   /* an aborted network match must not end this one */
    if (menu_net != NET_OFF && net_device == NETDEV_NET) {
      hash_period = 16;
      net_match_start();
    }
    run_match();
    if (!net_active) return;
    reason = net_abort;
    net_active = net_abort = 0;
    if (reason) {                     /* why: a forfeit (our players drop out, the others play on), a lost
                                         link, or the relay ended it (a desync, nobody left; the lines say why) */
      if (reason != NET_ABORT_NOLINK) lb_bye(reason);   /* (no link: no BYE, nothing would carry it) */
      if (reason == NETST_DROPPED || reason >= NET_ABORT_NOLINK) {   /* the link lost, or the relay gave up on us */
        lobby_leave(0);
        show_message("CONNECTION LOST", "PRESS FIRE");
        return;
      }
    } else {                          /* the end as this machine saw it: the relay compares and scores */
      static uint8_t i, *m;
      lb_msg[0] = UP_END;
      lb_msg[1] = (uint8_t)frame_no; lb_msg[2] = (uint8_t)(frame_no >> 8);
      lb_msg[3] = (uint8_t)state_hash; lb_msg[4] = (uint8_t)(state_hash >> 8);
      lb_msg[5] = game_mode; lb_msg[6] = stage;
      for (i = 0, m = lb_msg + 7; i < MAX_PLAYERS; i++, m += 3) {
        m[0] = players[i].wins; m[1] = (uint8_t)players[i].score; m[2] = (uint8_t)(players[i].score >> 8);
      }
      net_msg_send(RELAY, lb_msg, 19);
    }
    title_init();
    lb_clear();
    if (!lobby()) return;
  }
}

#ifdef HOST
void game_main(void)
#else
void main(void)
#endif
{
  plat_init();
  net_detect();
  clear_buffers();
  hi_score = 0;
  players_setup(1);
  for (;;) {
    title_screen();
    run_game();
  }
}
