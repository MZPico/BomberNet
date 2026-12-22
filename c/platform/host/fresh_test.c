/*
 * A network match must not depend on what the machine played before: every
 * machine of a match runs it from the seed and the SETUP alone, one fresh
 * from loading and one that has played other matches alike. (Until 0.4.0
 * generate_map read the last stage's player cells, and a machine that had
 * played before placed the players and the bricks otherwise: a desync at the
 * match's start, the MZ-800 that stayed on against fresh emulators.)
 *
 * The targets (co-op and deathmatch, 2 to 4 players, without keys and with
 * pseudo-random keys for up to 3200 frames: deaths, game over, later stages,
 * rounds, a machine gone mid-match) run fresh in a child process each; then
 * again after each history (matches as varied, a 1-player game among them)
 * and after all the histories in a row, in one process. The hashes of every
 * hashed frame must be the fresh ones. tools/fresh_test.sh builds and runs
 * it. It includes core/bomber.c to run its match loop (run_match) without
 * the title and the lobby.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <unistd.h>
#include <sys/wait.h>
#include "../../core/bomber.c"

const char *const plat_joy_names[PLAT_JOY_TYPES] = {"NONE", "MZ-800", "MZ-1X03"};
const char *plat_input_name(uint8_t input) { (void)input; return ""; }
uint8_t plat_input_allowed(uint8_t input) { return input == INPUT_KBD_A || input == INPUT_KBD_B; }
const char *const plat_kbd_a_alt_name = "";
uint8_t plat_keys_a(void) { return 0; }
uint8_t plat_keys_b(void) { return 0; }
uint8_t plat_key_char(void) { return 0; }
uint8_t plat_break(void) { return 0; }
void plat_tone(uint16_t ratio, uint8_t len) { (void)ratio; (void)len; }
void plat_delay(void) {}
uint8_t plat_joy(uint8_t n) { (void)n; return 0; }
void plat_frame_sync(void) {}
void plat_init(void) {}
void plat_player_colour(uint8_t x, uint8_t y, uint8_t p) { (void)x; (void)y; (void)p; }
void plat_hud_colour(uint8_t x, uint8_t n, uint8_t p, uint8_t b) { (void)x; (void)n; (void)p; (void)b; }
void plat_hud_own(uint8_t x, uint8_t n, uint8_t p) { (void)x; (void)n; (void)p; }
void flush_screen(void) {                 /* the screen contract (platform.h) */
  unsigned i;
  for (i = 0; i < SCREEN_CELLS; i++)
    if (title_mode || i >= HUD_ROW * SCREEN_W) draw_buf[i] = C_SPACE;
  if (!title_mode) for (i = 0; i < HUD_ROW; i++) dirty[i].scr = 0;
}

/* the network: each slot's keys a function of the frame (none for a case
 * without a key seed), the host's delay byte from its first sent frame on;
 * a gone slot's marker from a frame on */
#define LAST_FRAME 3200
static uint16_t hashes[LAST_FRAME / 16];
static unsigned end_frame, key_seed, gone_from;
static uint8_t gone_slot;
static uint8_t keys_of(unsigned f, unsigned s) {    /* directions, now and then fire */
  unsigned v = (f * 2654435761u) ^ (s * 40503u) ^ key_seed;
  if (!key_seed) return 0;
  v ^= v >> 13; v *= 0x5bd1e995u; v ^= v >> 15;
  return (uint8_t)((v & 0x0f) | (((v >> 8) & 15) == 0 ? KEY_SPACE : 0));
}
uint8_t net_device = NETDEV_NET;
uint8_t net_win_over;                    /* (netdev.h: STATS reads it) */
void net_detect(void) {}
uint8_t net_status(net_status_t *st) { memset(st, 0, sizeof *st); st->state = NETST_RUNNING; return 0; }
uint8_t net_create(uint16_t b, uint8_t s, const uint8_t *x, uint8_t l, char c[5], uint8_t *sl) { (void)b; (void)s; (void)x; (void)l; (void)c; (void)sl; return 10; }
uint8_t net_join(uint16_t b, const char *c, uint8_t *s, uint8_t *ss, uint8_t *x, uint8_t *l) { (void)b; (void)c; (void)s; (void)ss; (void)x; (void)l; return 10; }
uint8_t net_leave(void) { return 0; }
uint8_t net_ready(uint8_t r, uint16_t *s, uint16_t *f) { (void)r; (void)s; (void)f; return 10; }
uint8_t net_send(uint16_t f, const uint8_t k[NET_BYTES]) { (void)f; (void)k; return 0; }
uint8_t net_poll(uint16_t f, uint16_t *av, uint8_t k[NET_SLOTS * NET_BYTES]) {
  unsigned s;
  memset(k, 0, NET_SLOTS * NET_BYTES);
  if (f >= net_delay) {
    for (s = 0; s < NET_SLOTS; s++) k[s * NET_BYTES] = keys_of(f, s);
    k[NET_BYTES - 1] = net_delay;
  }
  if (f >= gone_from) memset(k + gone_slot * NET_BYTES, 0xff, NET_BYTES);
  *av = f;
  return 0;
}
uint8_t net_hash(uint16_t f, uint16_t h) {
  if (f && f <= LAST_FRAME) hashes[f / 16 - 1] = h;
  if (f >= end_frame) net_abort = NET_ABORT_LOST;   /* enough: the match ends here */
  return 0;
}
uint8_t net_msg_send(uint8_t to, const uint8_t *d, uint8_t l) { (void)to; (void)d; (void)l; return 0; }
uint8_t net_msg_recv(uint8_t *from, uint8_t *d) { (void)from; (void)d; return 0; }

#define NEVER 0xffff
struct kase { uint8_t mode, players; uint16_t seed; unsigned keys, end, gone; uint8_t gone_slot; };
static const struct kase targets[] = {
  {GAME_COOP, 2, 0x4f48, 0, 64, NEVER, 0}, {GAME_COOP, 3, 0x4f48, 0, 64, NEVER, 0}, {GAME_COOP, 4, 0x1111, 0, 3200, NEVER, 0},
  {GAME_COOP, 2, 0x2222, 7, 3200, NEVER, 0}, {GAME_COOP, 3, 0x3333, 9, 3200, NEVER, 0}, {GAME_COOP, 4, 0x4444, 11, 3200, NEVER, 0},
  {GAME_DM, 2, 0x5555, 13, 3200, NEVER, 0}, {GAME_DM, 4, 0x6666, 17, 3200, NEVER, 0},
  {GAME_COOP, 3, 0x7777, 19, 3200, 400, 2}, {GAME_DM, 3, 0x8888, 23, 3200, 300, 1},
};
static const struct kase histories[] = {
  {GAME_COOP, 4, 0x0101, 31, 3200, NEVER, 0}, {GAME_COOP, 2, 0x0202, 37, 3200, NEVER, 0}, {GAME_DM, 4, 0x0303, 41, 3200, NEVER, 0},
  {GAME_COOP, 3, 0x0404, 43, 3200, 200, 1}, {GAME_DM, 3, 0x0505, 47, 1000, 100, 2}, {GAME_COOP, 1, 0x0606, 53, 3200, NEVER, 0},
  {GAME_COOP, 4, 0x0707, 59, 1500, NEVER, 0},
};
#define NT (sizeof targets / sizeof targets[0])
#define NH (sizeof histories / sizeof histories[0])

static void play(const struct kase *k) {  /* as lobby() leaves the game for a match, then run_game's start */
  static const uint8_t table[4] = {0, 4, 8, 12};
  menu_net = NET_HOST;
  menu_mode = k->mode;
  menu_players = net_total = k->players;
  memcpy(net_table, table, 4);
  net_delay = 5;
  net_slot = 0;
  match_seed = k->seed;
  key_seed = k->keys; end_frame = k->end; gone_from = k->gone; gone_slot = k->gone_slot;
  memset(hashes, 0, sizeof hashes);
  net_abort = net_waiting = net_brk_ok = brk_off = 0;
  hash_period = 16;
  net_match_start();
  run_match();
  net_active = 0;
}

static uint16_t fresh[NT][LAST_FRAME / 16];
static unsigned fails, runs;

static void check(unsigned a, const char *after) {
  unsigned f;
  runs++;
  for (f = 0; f < LAST_FRAME / 16; f++)
    if (hashes[f] != fresh[a][f]) {
      printf("FAIL target %u (%s, %u players, seed %04x) after %s: frame %u hash %04x, fresh %04x\n", a,
             targets[a].mode ? "deathmatch" : "co-op", targets[a].players, targets[a].seed, after, (f + 1) * 16,
             hashes[f], fresh[a][f]);
      fails++;
      return;
    }
}

int main(void) {
  unsigned a, b;
  char what[32];
  plat_init();
  clear_buffers();
  for (a = 0; a < NT; a++) {              /* fresh: a child process plays the target first */
    int fd[2], st;
    if (pipe(fd)) { perror("pipe"); return 2; }
    if (fork() == 0) {
      close(fd[0]);
      play(&targets[a]);
      if (write(fd[1], hashes, sizeof hashes) != (ssize_t)sizeof hashes) _exit(2);
      _exit(0);
    }
    close(fd[1]);
    if (read(fd[0], fresh[a], sizeof fresh[a]) != (ssize_t)sizeof fresh[a]) { fprintf(stderr, "target %u: no hashes\n", a); return 2; }
    close(fd[0]);
    wait(&st);
  }
  for (b = 0; b < NH; b++)                /* after each history */
    for (a = 0; a < NT; a++) {
      play(&histories[b]);
      play(&targets[a]);
      snprintf(what, sizeof what, "history %u", b);
      check(a, what);
    }
  for (a = 0; a < NT; a++) {              /* after all of them */
    for (b = 0; b < NH; b++) play(&histories[b]);
    play(&targets[a]);
    check(a, "all the histories");
  }
  printf("%u targets, %u runs after other matches, %u differ from the fresh run\n", (unsigned)NT, runs, fails);
  return fails ? 1 : 0;
}
