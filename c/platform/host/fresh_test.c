/*
 * A network match must not depend on what the machine played before: every
 * machine of a match runs it from the seed and the SETUP alone, one fresh
 * from loading and one that has played other matches alike. (Until 0.4.0
 * generate_map read the last stage's player cells, and a machine that had
 * played before placed the players and the bricks otherwise: a desync at the
 * match's start, the MZ-800 that stayed on against fresh emulators.)
 *
 * Each case (co-op and deathmatch, 2 to 4 players, no keys) runs fresh in a
 * child process, then again after each other case in one process; the
 * hashes of frames 16 to 64 must be the fresh ones. tools/fresh_test.sh
 * builds and runs it. It includes core/bomber.c to run its match loop
 * (run_match) without the title and the lobby.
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
void flush_screen(void) {                 /* the screen contract (platform.h) */
  unsigned i;
  for (i = 0; i < SCREEN_CELLS; i++)
    if (title_mode || i >= HUD_ROW * SCREEN_W) draw_buf[i] = C_SPACE;
  if (!title_mode) for (i = 0; i < HUD_ROW; i++) dirty[i].scr = 0;
}

/* the network: no key pressed anywhere, the host's delay byte from its first sent frame */
#define LAST_FRAME 64
static uint16_t hashes[LAST_FRAME / 16];
uint8_t net_device = NETDEV_NET;
void net_detect(void) {}
uint8_t net_status(net_status_t *st) { memset(st, 0, sizeof *st); st->state = NETST_RUNNING; return 0; }
uint8_t net_create(uint16_t b, uint8_t s, const uint8_t *x, uint8_t l, char c[5], uint8_t *sl) { (void)b; (void)s; (void)x; (void)l; (void)c; (void)sl; return 10; }
uint8_t net_join(uint16_t b, const char *c, uint8_t *s, uint8_t *ss, uint8_t *x, uint8_t *l) { (void)b; (void)c; (void)s; (void)ss; (void)x; (void)l; return 10; }
uint8_t net_leave(void) { return 0; }
uint8_t net_ready(uint8_t r, uint16_t *s, uint16_t *f) { (void)r; (void)s; (void)f; return 10; }
uint8_t net_send(uint16_t f, const uint8_t k[NET_BYTES]) { (void)f; (void)k; return 0; }
uint8_t net_poll(uint16_t f, uint16_t *av, uint8_t k[NET_SLOTS * NET_BYTES]) {
  memset(k, 0, NET_SLOTS * NET_BYTES);
  if (f >= net_delay) k[NET_BYTES - 1] = net_delay;
  *av = f;
  return 0;
}
uint8_t net_hash(uint16_t f, uint16_t h) {
  if (f && f <= LAST_FRAME) hashes[f / 16 - 1] = h;
  if (f >= LAST_FRAME) net_abort = NET_ABORT_LOST;   /* enough: the match ends here */
  return 0;
}
uint8_t net_msg_send(uint8_t to, const uint8_t *d, uint8_t l) { (void)to; (void)d; (void)l; return 0; }
uint8_t net_msg_recv(uint8_t *from, uint8_t *d) { (void)from; (void)d; return 0; }

struct kase { uint8_t mode, players; uint16_t seed; };
static const struct kase cases[] = {
  {GAME_COOP, 2, 0x4f48}, {GAME_COOP, 3, 0x4f48}, {GAME_COOP, 4, 0x4f48}, {GAME_COOP, 3, 0x1234},
  {GAME_DM, 2, 0x4f48}, {GAME_DM, 3, 0x4f48}, {GAME_DM, 4, 0x9abc},
};
#define NCASES (sizeof cases / sizeof cases[0])

static void play(const struct kase *k) {  /* as lobby() leaves the game for a match, then run_game's start */
  static const uint8_t table[4] = {0, 4, 8, 12};
  menu_net = NET_HOST;
  menu_mode = k->mode;
  menu_players = net_total = k->players;
  memcpy(net_table, table, 4);
  net_delay = 5;
  net_slot = 0;
  match_seed = k->seed;
  memset(hashes, 0, sizeof hashes);
  net_abort = net_waiting = net_brk_ok = brk_off = 0;
  hash_period = 16;
  net_match_start();
  run_match();
  net_active = 0;
}

int main(void) {
  static uint16_t fresh[NCASES][LAST_FRAME / 16];
  unsigned a, b, f, fails = 0, runs = 0;
  plat_init();
  clear_buffers();
  for (a = 0; a < NCASES; a++) {          /* fresh: a child process plays the case first */
    int fd[2], st;
    if (pipe(fd)) { perror("pipe"); return 2; }
    if (fork() == 0) {
      close(fd[0]);
      play(&cases[a]);
      if (write(fd[1], hashes, sizeof hashes) != (ssize_t)sizeof hashes) _exit(2);
      _exit(0);
    }
    close(fd[1]);
    if (read(fd[0], fresh[a], sizeof fresh[a]) != (ssize_t)sizeof fresh[a]) { fprintf(stderr, "case %u: no hashes\n", a); return 2; }
    close(fd[0]);
    wait(&st);
  }
  for (a = 0; a < NCASES; a++)
    for (b = 0; b < NCASES; b++) {
      if (a == b) continue;
      play(&cases[b]);                    /* the machine's history */
      play(&cases[a]);
      runs++;
      for (f = 0; f < LAST_FRAME / 16; f++)
        if (hashes[f] != fresh[a][f]) {
          printf("FAIL %s %u players seed %04x after %s %u players: frame %u hash %04x, fresh %04x\n",
                 cases[a].mode ? "deathmatch" : "co-op", cases[a].players, cases[a].seed,
                 cases[b].mode ? "deathmatch" : "co-op", cases[b].players, (f + 1) * 16, hashes[f], fresh[a][f]);
          fails++;
          break;
        }
    }
  printf("%u cases, %u runs after another match, %u differ from the fresh run\n", (unsigned)NCASES, runs, fails);
  return fails ? 1 : 0;
}
