/*
 * A networked machine on the PC, for the lobby's tests (tools/lobby_test.py):
 * the whole game with the software network device (common/netdev_soft.c)
 * over a WebSocket to a relay, its keys and menu set by commands on stdin,
 * its state reported on stdout. Several of these play in one room.
 *
 *   tools/build_netsim.sh        (builds c/build/netsim)
 *   NET_RELAY=127.0.0.1:8765 c/build/netsim
 *
 * Commands, one per line, read at every frame:
 *   keys <hex>       plat_keys_a's keys from now on (KEY_* bits); keysb: plat_keys_b's
 *   tap <hex>        these keys of plat_keys_a's down and up again within the next frame's wait,
 *                    which calls input_hold then, as a real machine's does: a press shorter than a
 *                    frame, never down when the game reads its keys
 *   ltap <hex>       these keys of plat_keys_a's down and up again while the next line of the relay's is taken
 *                    (netdev_soft.c line: a tap in the lobby's burst of rows; "T linetap" when done)
 *   gap <hex>        these keys of plat_keys_a's, down, up and down again within the next frame's wait
 *   brk 0|1          BREAK up or down (plat_break; plat_key_char gives 0x1b)
 *   type <LETTERS>   typed one by one, each down for 2 frames and up for 2
 *   set <var> <n>    menu_net, menu_local, menu_mode, menu_players, input1 (player 1's input)
 *   mkeys/mkeysb <hex>  as keys/keysb, but only in a match: dropped in the lobby, and let go when
 *                    the match is over (a test's keys must not start the next match)
 *   brkidle          BREAK down (and held) from the second frame running without logic and no box
 *                    (a stage's or a round's idle frames); prints "B frame"
 *   brkat <n>        BREAK down (and held) from the first look at it in a match with frame_no n or
 *                    more (n = 16k - 1: the frame forfeited is a hashed one, and its hash must not
 *                    go out: tools/lobby_test.py forfeithash); prints "B frame". frame_no counts
 *                    agreed frames only (a guessed one leaves it), so on a run-ahead build too it is
 *                    the agreed timeline's; but the run-ahead's catch-up may take several agreed
 *                    frames in one step without a look, so there BREAK may come a frame or two later
 *   clearat <n>      the stage cleared in game frame n (stage_cleared set at the end of that agreed
 *                    frame's logic: give every machine of the match the same n, or they differ)
 *   quit
 * Output: a line "S key value ..." whenever the state changes,
 * "L row hl text" whenever a lobby row changes, and "G mask frame seed"
 * whenever the players gone from the match (input INPUT_NONE: the relay's
 * gone marker, netplay.c) change, from the deal of every agreed vector
 * (a game frame's, an idle frame's, a box's; the same on a run-ahead
 * machine, which may take several agreed frames before a flush): their
 * bits, the game frame, the match.
 * Built with -DPLAT_RUNAHEAD (tools/build_netsim.sh -DPLAT_RUNAHEAD -o
 * build/netsim_ra) it runs a frame ahead as the browser and the PC do,
 * with NETSIM_IDLE ms of idle time reported a frame (default 20).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <time.h>
#include <unistd.h>
#include <fcntl.h>
#include "game.h"

extern const char *net_relay_host;
extern uint16_t net_relay_port;
extern uint8_t net_win_over;
extern char lobby_lines[8][31];
extern uint8_t lobby_hl;

static uint8_t keys_a, keys_b, break_down, ret_down, tap_keys, gap_keys, ltap_keys;
void input_hold(void);
void host_line(void) {                           /* ltap: the keys down and up again while a relay's line is taken */
  if (ltap_keys && title_mode) { uint8_t k = keys_a; keys_a |= ltap_keys; input_hold(); keys_a = k; ltap_keys = 0; puts("T linetap"); }
}
static unsigned tones, oktones;                  /* plat_tone calls: the entry's error tone; the others */
static char typing[16];
static uint8_t type_pos, type_tick;
static unsigned long ms_frame = 60;
static unsigned clear_at;
static uint8_t mkeys_on, brk_idle;
static unsigned brk_at;
#ifdef PLAT_RUNAHEAD
uint8_t plat_frame_idle = 20;
static unsigned ra_shown, ra_wrong, ra_off;
#endif

/* NETSIM_BOT=seed: in a match, plat_keys_a's keys from a random walker (as sim.c's bot: a key held
 * 4-35 frames; NETSIM_BOT_HOLD=n: 1..n frames), stepped at every game flush. NETSIM_PRED_LOG=file: a
 * line per game flush of a match, every player's position in the frame simulated last and the one shown
 * (the own-player prediction, core/player.c), for tools' statistics. That frame is the agreed one but
 * on a run-ahead build (netsim_ra) whose lead is above 0: then it is a guess, and the line ends with
 * the lead (the frames guessed). */
static unsigned bot_on, bot_hold_max = 32, bot_base = 4;
static uint8_t bot_keys, bot_hold;
static FILE *pred_log;
#ifdef OWN_PREDICT
extern uint8_t pred_sx[MAX_PLAYERS], pred_sy[MAX_PLAYERS], pred_seen[MAX_PLAYERS];
#endif
static void bot_step(void) {
  uint8_t r;
  if (bot_hold) { bot_hold--; return; }
  r = (uint8_t)(rand() & 15);
  bot_hold = (uint8_t)(bot_base - 1 + (rand() % bot_hold_max));
  bot_keys = (r < 4) ? (KEY_UP << r) : (r < 6 ? KEY_SPACE : 0);
  if (r >= 6 && r < 10) bot_keys = KEY_UP << (r - 6);
}
uint8_t plat_keys_a(void) { return (bot_on && !title_mode && net_active) ? bot_keys : keys_a; }
uint8_t plat_keys_b(void) { return keys_b; }
uint8_t plat_break(void) {
  if (brk_at && !title_mode && net_active && frame_no >= brk_at) {   /* (once; the first look: frame_break) */
    break_down = 1; brk_at = 0;
    printf("B %u\n", frame_no);
  }
  return break_down;
}
uint8_t plat_key_char(void) {
  if (break_down) return 0x1b;
  if (ret_down) return 13;                       /* RETURN/ENTER */
  if (typing[type_pos] && (type_tick & 3) < 2) return (uint8_t)typing[type_pos];
  return 0;
}
static unsigned long step_tones;                 /* the steps' (core/player.c step_tone) in a match */
extern uint8_t host_tone_played, host_old_played;
extern uint16_t host_syncs;
/* A match's tones, timed as on the machines whose tones end only where the
 * program looks (the MZ-800's 8253, the AY of the 128K and the CPC, POKEY):
 * a tone is due len * 0.94 ms after its start and ends at the first look
 * after that, in the frame sync's wait (as the busy wait does, at once)
 * or in a network wait (PLAT_TONES_DUE, core/platform.h). The longest heard
 * (one cut by the next tone too: it sounded as long),
 * and how many sounded 15 ms or more past their time (tools/lobby_test.py
 * tonelen: next to none, however long a late input keeps a frame waiting). A new
 * tone cuts one still sounding (one tone generator, the MZ's). */
static struct timespec tone_t0;
static double tone_due;                          /* ms after tone_t0; 0: no tone */
static unsigned long tones_timed, tones_long;
static double tone_max;
static double ms_between(const struct timespec *a, const struct timespec *b) {
  return (double)(b->tv_sec - a->tv_sec) * 1000.0 + (double)(b->tv_nsec - a->tv_nsec) / 1e6;
}
static void tone_ended(double len) {            /* (ended, or cut by the next: either way it sounded len ms) */
  tones_timed++;
  if (len > tone_max) tone_max = len;
  if (len >= tone_due + 15) tones_long++;
  tone_due = 0;
}
void host_tones_due(void) {
  struct timespec now;
  double t;
  if (!tone_due) return;
  clock_gettime(CLOCK_MONOTONIC, &now);
  if ((t = ms_between(&tone_t0, &now)) >= tone_due) tone_ended(t);
}
void plat_tone(uint16_t ratio, uint8_t len) {
  if (ratio == 0x0a0a) tones++;
  else if (title_mode) oktones++;                /* (a match's sounds apart) */
  else {
    struct timespec now;
    if (len == 14 && (ratio & 0xff) == 0x0a) step_tones++;
    host_tone_played = host_old_played = 1;       /* (core/player.c: the 48K's first tone of a frame, now and before) */
    clock_gettime(CLOCK_MONOTONIC, &now);
    if (tone_due) tone_ended(ms_between(&tone_t0, &now));
    tone_t0 = now; tone_due = len * 0.94;
  }
}
static void tone_in_wait(const struct timespec *now, const struct timespec *until) {   /* a wait to until: */
  double t;                                      /* a tone due in it ends then (the busy wait's look) */
  if (tone_due && ms_between(&tone_t0, until) >= tone_due)
    tone_ended((t = ms_between(&tone_t0, now)) > tone_due ? t : tone_due);
}
void plat_delay(void) {
  struct timespec now, until;
  clock_gettime(CLOCK_MONOTONIC, &now);
  until = now; until.tv_nsec += 20000000L;
  if (until.tv_nsec >= 1000000000L) { until.tv_nsec -= 1000000000L; until.tv_sec++; }
  tone_in_wait(&now, &until);
  clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &until, 0);
}
uint8_t plat_joy(uint8_t n) { (void)n; return 0; }
void plat_init(void) {}
const char *const plat_joy_names[PLAT_JOY_TYPES] = {"NONE   ", "MZ-800 ", "MZ-1X03"};
static const char *const input_names[6] = {"", "CURSOR AND SPACE", "WASD AND E      ", "JOYSTICK 1      ", "JOYSTICK 2      ", ""};
const char *plat_input_name(uint8_t input) { return input_names[input]; }
uint8_t plat_input_allowed(uint8_t input) {
  return input == INPUT_KBD_A || input == INPUT_KBD_B || (joy_type != JOY_NONE && (input == INPUT_JOY1 || input == INPUT_JOY2));
}
const char *const plat_kbd_a_alt_name = "CURSOR AND CR   ";
void plat_player_colour(uint8_t x, uint8_t y, uint8_t player) { (void)x; (void)y; (void)player; }
void plat_hud_colour(uint8_t x, uint8_t n, uint8_t player, uint8_t blank) { (void)x; (void)n; (void)player; (void)blank; }
void plat_hud_own(uint8_t x, uint8_t n, uint8_t p) { (void)x; (void)n; (void)p; }

/* returns 1 for a key change: the rest waits for the next frame, so that every key state is seen
 * by at least one frame however late this process runs (a tap must never vanish in one read) */
static int command(char *l) {
  char *a = strtok(l, " \t\r\n"), *b = strtok(0, " \t\r\n"), *c = strtok(0, " \t\r\n");
  if (!a) return 0;
  if ((!strcmp(a, "mkeys") || !strcmp(a, "mkeysb")) && b) {   /* in a match only (dropped in the lobby) */
    if (!title_mode) { if (a[5]) keys_b = (uint8_t)strtoul(b, 0, 16); else keys_a = (uint8_t)strtoul(b, 0, 16); mkeys_on = 1; }
    return 1;
  }
  else if (!strcmp(a, "brkidle")) brk_idle = 1;
  else if (!strcmp(a, "brkat") && b) brk_at = (unsigned)atoi(b);
  else if (!strcmp(a, "keys") && b) keys_a = (uint8_t)strtoul(b, 0, 16);
  else if (!strcmp(a, "keysb") && b) keys_b = (uint8_t)strtoul(b, 0, 16);
  else if (!strcmp(a, "brk") && b) break_down = (uint8_t)atoi(b);
  else if (!strcmp(a, "ret") && b) ret_down = (uint8_t)atoi(b);
  else if (!strcmp(a, "tap") && b) tap_keys = (uint8_t)strtoul(b, 0, 16);
  else if (!strcmp(a, "gap") && b) gap_keys = (uint8_t)strtoul(b, 0, 16);
  else if (!strcmp(a, "ltap") && b) ltap_keys = (uint8_t)strtoul(b, 0, 16);
  else if (!strcmp(a, "type") && b) { strncpy(typing, b, sizeof(typing) - 1); type_pos = 0; type_tick = 0; }
  else if (!strcmp(a, "set") && b && c) {
    uint8_t v = (uint8_t)atoi(c);
    if (!strcmp(b, "menu_net")) menu_net = v;
    else if (!strcmp(b, "menu_local")) menu_local = v;
    else if (!strcmp(b, "menu_mode")) menu_mode = v;
    else if (!strcmp(b, "menu_players")) menu_players = v;
    else if (!strcmp(b, "input1")) menu_inputs[0] = v;   /* player 1's input (INPUT_*) */
  } else if (!strcmp(a, "clearat") && b) clear_at = (unsigned)atoi(b);
  else if (!strcmp(a, "quit")) exit(0);
  return !strcmp(a, "keys") || !strcmp(a, "keysb") || !strcmp(a, "brk") || !strcmp(a, "ret") || !strcmp(a, "tap") || !strcmp(a, "gap");
}

static void read_commands(void) {
  static char buf[4096];
  static size_t n;
  ssize_t r = -1;
  char *nl;
  int key;
  if (n < sizeof(buf) - 1) {
    r = read(0, buf + n, sizeof(buf) - 1 - n);
    if (r == 0) exit(0);                        /* stdin closed: the test is over */
    if (r > 0) n += (size_t)r;
    buf[n] = 0;
  }
  while ((nl = strchr(buf, '\n')) != 0) {      /* the lines up to the first key change */
    *nl = 0;
    key = command(buf);
    memmove(buf, nl + 1, n - (size_t)(nl + 1 - buf) + 1);
    n -= (size_t)(nl + 1 - buf);
    if (key) break;
  }
}

#ifdef OWN_FIRST
/* The S line's bombs (core/player.c own_drop): ours dropped in the agreed game; those shown before their frame; shown
 * and never dropped; bomb cells gone for one picture; our drop poses (a pose: the pictures in a row with it), the most pictures one took.
 * drop_seen: 1 drawn (own_drop said so), 2 in a picture shown with its four cells filled; drop_age: the agreed frames since. */
static unsigned long bombs_own, bombs_early, bombs_extra, bombs_gaps, bombs_blinks, bombs_long;
static uint8_t drop_seen[SCREEN_H][SCREEN_W], drop_age[SCREEN_H][SCREEN_W];
void host_drop(uint8_t x, uint8_t y) { if (!drop_seen[y][x]) drop_seen[y][x] = 1; drop_age[y][x] = 0; }
#define IS_BOMB(c) (((c) & 0xe0) == 0x60)
static void bombs_shown(void) {                    /* at a flush, own_first's too */
  static uint8_t p1[HUD_ROW * SCREEN_W], p2[HUD_ROW * SCREEN_W];
  unsigned i;
  for (i = 0; i < HUD_ROW * SCREEN_W; i++) {
    if (drop_seen[i / SCREEN_W][i % SCREEN_W] == 1 && draw_buf[i] != C_SPACE && draw_buf[i + 1] != C_SPACE &&
        draw_buf[i + SCREEN_W] != C_SPACE && draw_buf[i + SCREEN_W + 1] != C_SPACE)   /* (the bomb, or a figure on it:
                                                                                         no cell of it left empty) */
      drop_seen[i / SCREEN_W][i % SCREEN_W] = 2;
    if (IS_BOMB(p2[i]) && p1[i] == C_SPACE && IS_BOMB(draw_buf[i])) bombs_gaps++;
  }
  for (i = 0; i < MAX_PLAYERS; i++) {
    static uint8_t run[MAX_PLAYERS];
    if (!(player_flash >> i & 1) || net_table[i] >> 2 != net_slot) { run[i] = 0; continue; }
    if (!run[i]++) bombs_blinks++;
    if (run[i] > bombs_long) bombs_long = run[i];
  }
  memcpy(p2, p1, sizeof p1); memcpy(p1, draw_buf, sizeof p1);
}
static void bombs_agreed(void) {
  uint8_t i, x, y;
  for (i = 0; i < BOMB_SLOTS; i++) {
    const bomb_t *b = &bombs[i];
    if (b->state != BOMB_TICK1 || b->timer || net_table[b->owner] >> 2 != net_slot) continue;
    bombs_own++; bombs_early += drop_seen[b->y][b->x] == 2; drop_seen[b->y][b->x] = 0;
  }
  for (y = 0; y < SCREEN_H; y++)
    for (x = 0; x < SCREEN_W; x++)
      if (drop_seen[y][x] && ++drop_age[y][x] > 20) { bombs_extra += drop_seen[y][x] == 2; drop_seen[y][x] = 0; }
}
#endif

static void report(void) {
  static char last[640], rows[8][32];
  static uint8_t hl = 0xff;
  char s[640];
  uint8_t r;
  snprintf(s, sizeof(s), "S menu %u title %u frame %u hash %04x active %u abort %u slot %u total %u table %02x%02x%02x%02x delay %u "
           "code %.4s mode %u wins %u%u%u%u score %u,%u,%u,%u seed %04x p1 %u,%u,%u p2 %u,%u,%u bombs %u%u%u%u "
           "stage %u lives %u%u%u%u playing %u%u%u%u winover %u errtones %u tones %u",
           title_mode && shadow_vram[(SCREEN_H - PLAT_ROWS + 20) * SCREEN_W + 3] == T_ARR_UP,   /* the title's menu, not the lobby */
           title_mode, frame_no, state_hash, net_active, net_abort, net_slot, net_total,
           net_table[0], net_table[1], net_table[2], net_table[3], net_delay, net_code, game_mode,
           players[0].wins, players[1].wins, players[2].wins, players[3].wins,
           players[0].score, players[1].score, players[2].score, players[3].score, match_seed,
           players[0].x, players[0].y, players[0].state, players[1].x, players[1].y, players[1].state,
           bombs[0].state, bombs[1].state, bombs[2].state, bombs[3].state,
           stage, players[0].lives, players[1].lives, players[2].lives, players[3].lives,
           players[0].active, players[1].active, players[2].active, players[3].active, net_win_over, tones, oktones);
#ifdef OWN_PREDICT
#ifdef OWN_FIRST
  snprintf(s + strlen(s), sizeof(s) - strlen(s), " drops %lu,%lu,%lu,%lu,%lu,%lu", bombs_own, bombs_early, bombs_extra, bombs_gaps,
           bombs_blinks, bombs_long);
#endif
  {                                              /* the steps' sounds (core/player.c host_step): shown, sounded ahead,
                                                    of those come, the frames early summed, sounded when made, the
                                                    ahead ones that did not come; the sounds; the own steps heard
                                                    under the 48K's rule, now and with 0.4.0-rc3; the own steps
                                                    sounded twice (by their frames) */
    extern unsigned long host_steps, host_steps_early, host_steps_heard, host_steps_late, host_steps_extra, host_steps_lead,
                         host_steps_audible, host_steps_audible_before, host_steps_double;
    snprintf(s + strlen(s), sizeof(s) - strlen(s), " steps %lu,%lu,%lu,%lu,%lu,%lu,%lu,%lu,%lu,%lu", host_steps, host_steps_early,
             host_steps_heard, host_steps_lead, host_steps_late, host_steps_extra, step_tones, host_steps_audible,
             host_steps_audible_before, host_steps_double);
  }
#endif
  snprintf(s + strlen(s), sizeof(s) - strlen(s), " tonelen %lu,%lu,%.0f", tones_timed, tones_long, tone_max);
#ifdef PLAT_RUNAHEAD
  if (net_active && !title_mode) snprintf(s + strlen(s), sizeof(s) - strlen(s), " lead %u", net_runahead_lead());
  snprintf(s + strlen(s), sizeof(s) - strlen(s), " ra_shown %u ra_wrong %u ra_off %u", ra_shown, ra_wrong, ra_off);
  {                                              /* (core/netplay.c) frames played aloud twice; guesses dropped 2 back or more */
    extern unsigned long host_ra_reloud, host_ra_deep_drops;
    snprintf(s + strlen(s), sizeof(s) - strlen(s), " ra_reloud %lu ra_deep %lu", host_ra_reloud, host_ra_deep_drops);
  }
#endif
  {                                              /* the highlight as the screen has it (the lobby's box: the bar's
                                                    T_INV_SPACE at its rows' left): where the machine moved it before
                                                    the relay's lines say so, lobby_hl (the L lines) */
    uint8_t bar = 0;
    if (title_mode)
      for (r = 0; r < 8; r++)
        if (shadow_vram[(SCREEN_H - PLAT_ROWS + 11 + r) * SCREEN_W + 4] == T_INV_SPACE) bar |= (uint8_t)(1 << r);
    snprintf(s + strlen(s), sizeof(s) - strlen(s), " bar %02x", bar);
  }
  if (strcmp(s, last)) { strcpy(last, s); puts(s); }
  for (r = 0; r < 8; r++)
    if (strcmp(rows[r], lobby_lines[r]) || ((hl ^ lobby_hl) & (1 << r))) {
      strcpy(rows[r], lobby_lines[r]);
      printf("L %u %u %s\n", r, (lobby_hl >> r) & 1, lobby_lines[r]);
    }
  hl = lobby_hl;
  fflush(stdout);
}

static struct timespec next;
void plat_frame_sync(void) {                     /* the frame's pace, then the commands */
  struct timespec now;
  clock_gettime(CLOCK_MONOTONIC, &now);
  if (!next.tv_sec) next = now;
  input_hold();                                  /* the keys pressed meanwhile, as a real machine's wait */
  if (tap_keys) {                                /* a tap in the wait: down, held (core/input.c), up */
    uint8_t k = keys_a;
    keys_a |= tap_keys;
    input_hold();
    keys_a = k; tap_keys = 0;
  }
  if (gap_keys) {                                /* let go and pressed again in the wait */
    keys_a &= (uint8_t)~gap_keys;
    input_hold();
    keys_a |= gap_keys; gap_keys = 0;
    input_hold();
  }
  next.tv_nsec += (long)ms_frame * 1000000L;
  while (next.tv_nsec >= 1000000000L) { next.tv_nsec -= 1000000000L; next.tv_sec++; }
  if (now.tv_sec < next.tv_sec || (now.tv_sec == next.tv_sec && now.tv_nsec < next.tv_nsec)) {
    tone_in_wait(&now, &next);
    clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &next, 0);
  }
  else next = now;                               /* late: no catching up */
  host_tones_due();
  if (typing[type_pos] && ++type_tick == 4) { type_tick = 0; type_pos++; }
  host_tone_played = host_old_played = 0;        /* a game frame: a tone heard again (the 48K's rule) */
  host_syncs++;
  read_commands();
}

void flush_screen(void) {
  static uint8_t was_title = 1;
  static uint16_t last_frame = 0xffff;
  static uint8_t still;
  uint8_t i;
#ifdef OWN_FIRST
  if (!title_mode && net_active) bombs_shown();
  if (flush_again) {                               /* own_first's (netplay.c), before a wait: no frame of its own */
#ifdef DIRTY_CHECK
    dirty_check_flush();                           /* (every cell moved is marked) */
#endif
    memcpy(shadow_vram, draw_buf, HUD_ROW * SCREEN_W);
    memset(draw_buf + HUD_ROW * SCREEN_W, C_SPACE, SCREEN_W);
    for (i = 0; i < HUD_ROW; i++) dirty[i].scr = 0;
    return;
  }
#endif
  if (title_mode && !was_title && mkeys_on) keys_a = keys_b = mkeys_on = 0;   /* the match over: its keys let go */
  was_title = title_mode;
  if (!title_mode && net_active && frame_no == last_frame && draw_buf[9 * SCREEN_W + 8] != C_BOX_TL) still++;
  else still = 0;                                  /* (a round's first frame after its box: once, not twice) */
  if (brk_idle && still >= 2) {                    /* frames without logic, no box: idle frames */
    break_down = 1; brk_idle = 0;
    printf("B %u\n", frame_no);
  }
  last_frame = title_mode ? 0xffff : frame_no;
  /* a title frame draws everything anew; a game frame keeps the playfield
   * in draw_buf (platform.h, the dirty groups): only the status row is
   * cleared, and the marks the flush has taken note of */
#ifdef DIRTY_CHECK
  if (!title_mode) dirty_check_flush();
#endif
  if (pred_log && !title_mode && net_active) {
    fprintf(pred_log, "F %u %u %u", frame_no, net_delay, bot_on ? bot_keys : keys_a);
    for (i = 0; i < MAX_PLAYERS; i++) {
      const player_t *p = &players[i];
#ifdef OWN_PREDICT
      uint8_t seen = pred_seen[i], sx = seen ? pred_sx[i] : p->x, sy = seen ? pred_sy[i] : p->y;
      pred_seen[i] = 0;
#else
      uint8_t seen = 0, sx = p->x, sy = p->y;
#endif
      fprintf(pred_log, " %u,%u,%u,%u,%u,%u,%u,%u,%u", p->active && !p->life_lost, p->state, net_table[i] != 0xff && net_table[i] >> 2 == net_slot,
              p->x, p->y, seen, sx, sy, p->keys);
    }
#ifdef PLAT_RUNAHEAD
    fprintf(pred_log, " lead %u", net_runahead_lead());
#endif
    fputc('\n', pred_log);
  }
  if (bot_on && !title_mode && net_active) bot_step();
  memcpy(shadow_vram, draw_buf, SCREEN_CELLS);
  if (title_mode) memset(draw_buf, C_SPACE, SCREEN_CELLS);
  else {
    memset(draw_buf + HUD_ROW * SCREEN_W, C_SPACE, SCREEN_W);
    for (i = 0; i < HUD_ROW; i++) dirty[i].scr = 0;
  }
  report();
}

/* clearat: in the agreed frame clear_at's logic (bomber.c's hook: a run-ahead machine's guesses are
 * undone, and stage_cleared with them) */
void host_agreed_frame(void) {
#ifdef OWN_FIRST
  if (net_active) bombs_agreed();
#endif
  if (clear_at && net_active && frame_no == clear_at) { stage_cleared = 1; clear_at = 0; }
}

#ifdef PLAT_RUNAHEAD
/* The guesses' count (the S line's ra_*): the agreed frames that were shown
 * as a guess before (ra_shown); those where another machine's player stood
 * elsewhere in the guess than in the agreed frame (ra_wrong: a player shown
 * late counts too, and catches up); and those where it stood where the
 * agreed game did not have it in the 8 frames up to that one (ra_off: past
 * a stop or round a turn, a cell the picture then takes back). Counted
 * over the machine's whole run. */
static struct { uint16_t frame; uint8_t x[MAX_PLAYERS], y[MAX_PLAYERS]; } ra_ring[16], ra_hist[16];
void host_ra_frame(uint16_t frame, uint8_t guessed) {
  uint8_t i, j, n = (uint8_t)(frame & 15), w = 0, o = 0, on;
  if (!guessed && frame == 0)                     /* a match's first frame: no guess yet, no history */
    for (i = 0; i < 16; i++) ra_ring[i].frame = ra_hist[i].frame = 0xffff;
  if (guessed) {
    ra_ring[n].frame = frame;
    for (i = 0; i < MAX_PLAYERS; i++) { ra_ring[n].x[i] = players[i].x; ra_ring[n].y[i] = players[i].y; }
    return;
  }
  ra_hist[n].frame = frame;
  for (i = 0; i < MAX_PLAYERS; i++) { ra_hist[n].x[i] = players[i].x; ra_hist[n].y[i] = players[i].y; }
  if (ra_ring[n].frame != frame) return;
  ra_ring[n].frame = 0xffff;
  ra_shown++;
  for (i = 0; i < MAX_PLAYERS && i < net_total; i++) {
    if (net_table[i] == 0xff || net_table[i] >> 2 == net_slot || players[i].state >= P_DYING) continue;
    if (ra_ring[n].x[i] == players[i].x && ra_ring[n].y[i] == players[i].y) continue;
    w = 1;
    for (on = 0, j = 0; j < 9 && !on; j++) {
      uint8_t h = (uint8_t)((frame - j) & 15);
      on = ra_hist[h].frame == (uint16_t)(frame - j) && ra_hist[h].x[i] == ra_ring[n].x[i] && ra_hist[h].y[i] == ra_ring[n].y[i];
    }
    if (!on) o = 1;
  }
  ra_wrong += w; ra_off += o;
}
#endif

/* the G line: after every agreed vector dealt (a game frame's, an idle frame's, a box's), the players
 * gone and the game frame then (frame_no stands still in a box: the same on every machine) */
void host_dealt(void) {
  static uint8_t gone;
  uint8_t i, g = 0;
  for (i = 0; i < MAX_PLAYERS; i++)
    if (players[i].input == INPUT_NONE) g |= (uint8_t)(1 << i);
  if (g != gone) { gone = g; printf("G %x %u %04x\n", g, frame_no, match_seed); }
}

void game_main(void);

int main(void) {
  static char host[64];
  const char *relay = getenv("NET_RELAY"), *v;
  strncpy(host, relay ? relay : "127.0.0.1:8765", sizeof(host) - 1);
  if (strchr(host, ':')) { net_relay_port = (uint16_t)atoi(strchr(host, ':') + 1); *strchr(host, ':') = 0; }
  net_relay_host = host;
  if ((v = getenv("NETSIM_MS"))) ms_frame = strtoul(v, 0, 10);
  if ((v = getenv("NETSIM_LOST_MS"))) host_lost_ms = (uint16_t)atoi(v);   /* the match's silence (core/netplay.c); none without it */
#ifdef PLAT_RUNAHEAD
  if ((v = getenv("NETSIM_IDLE"))) plat_frame_idle = (uint8_t)atoi(v);
#endif
#ifdef OWN_PREDICT
  if (getenv("NETSIM_PREDSPAN")) return host_predspan_test();   /* (built with -DPLAT_RUNAHEAD: the run-ahead's span) */
#endif
  if ((v = getenv("NETSIM_BOT"))) { bot_on = 1; srand((unsigned)atoi(v)); }
  if ((v = getenv("NETSIM_BOT_HOLD"))) {
    int n = atoi(v);
    if (n < 1 || n > 256) { fprintf(stderr, "NETSIM_BOT_HOLD: 1..256\n"); return 2; }
    bot_hold_max = (unsigned)n; bot_base = 1;
  }
  if ((v = getenv("NETSIM_PRED_LOG"))) {
    pred_log = fopen(v, "w");
    if (!pred_log) { perror(v); return 2; }
    setvbuf(pred_log, 0, _IOLBF, 0);
  }
  fcntl(0, F_SETFL, fcntl(0, F_GETFL) | O_NONBLOCK);
  setvbuf(stdout, 0, _IOLBF, 0);
  game_main();
  return 0;
}
