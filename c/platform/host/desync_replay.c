/*
 * A network match replayed offline from a relay's desync record (the relay's
 * "DESYNC replay" line; tools/desync_replay.py writes this program's input):
 * the match as every machine should have run it, with the seed, the SETUP
 * and each frame's dealt vector as the relay passed the inputs on. Prints
 * "hash <frame> <hash>" at every hashed frame, so that the hash the relay
 * got from each machine can be checked against the right one.
 *
 *   stdin:  seed mode total t0 t1 t2 t3 delay
 *           then one line per frame from 0: the vector, NET_SLOTS * NET_BYTES
 *           bytes as hex (32 digits)
 *
 * Built by tools/desync_replay.py. It includes core/bomber.c to run its
 * match loop (run_match) without the title and the lobby.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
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

/* the screen contract (platform.h): a title frame clears draw_buf, a game
 * frame its status row; the marks shown are cleared */
void flush_screen(void) {
  unsigned i;
  for (i = 0; i < SCREEN_CELLS; i++)
    if (title_mode || i >= HUD_ROW * SCREEN_W) draw_buf[i] = C_SPACE;
  if (!title_mode) for (i = 0; i < HUD_ROW; i++) dirty[i].scr = 0;
}

/* the network: the recorded vectors */
#define MAX_FRAMES 4096
static uint8_t vec[MAX_FRAMES][NET_SLOTS * NET_BYTES];
static unsigned nframes;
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
  if (f >= nframes) { net_abort = NET_ABORT_LOST; *av = 0xffff; memset(k, 0, NET_SLOTS * NET_BYTES); return 0; }
  *av = f;
  memcpy(k, vec[f], NET_SLOTS * NET_BYTES);
  return 0;
}
uint8_t net_hash(uint16_t f, uint16_t h) { printf("hash %u %u\n", f, h); return 0; }
uint8_t net_msg_send(uint8_t to, const uint8_t *d, uint8_t l) { (void)to; (void)d; (void)l; return 0; }
uint8_t net_msg_recv(uint8_t *from, uint8_t *d) { (void)from; (void)d; return 0; }

int main(void) {
  unsigned seed, mode, total, t[4], delay, i;
  char line[256];
  if (!fgets(line, sizeof line, stdin) ||
      sscanf(line, "%u %u %u %u %u %u %u %u", &seed, &mode, &total, &t[0], &t[1], &t[2], &t[3], &delay) != 8) {
    fprintf(stderr, "desync_replay: bad header\n");
    return 2;
  }
  while (nframes < MAX_FRAMES && fgets(line, sizeof line, stdin)) {
    for (i = 0; i < NET_SLOTS * NET_BYTES; i++) {
      unsigned b;
      if (sscanf(line + 2 * i, "%2x", &b) != 1) break;
      vec[nframes][i] = (uint8_t)b;
    }
    if (i < NET_SLOTS * NET_BYTES) break;
    nframes++;
  }
  plat_init();
  clear_buffers();
  hi_score = 0;
  menu_net = NET_HOST;                    /* as lobby() leaves the game for a match */
  menu_mode = (uint8_t)(mode & 1);
  net_total = (uint8_t)(total > MAX_PLAYERS ? MAX_PLAYERS : total);
  menu_players = net_total;
  for (i = 0; i < 4; i++) net_table[i] = (uint8_t)t[i];
  net_delay = (uint8_t)(delay < NET_DELAY_MIN ? NET_DELAY_MIN : delay > NET_DELAY_MAX ? NET_DELAY_MAX : delay);
  match_seed = (uint16_t)seed;
  net_slot = 0;
  net_abort = net_waiting = net_brk_ok = brk_off = 0;
  hash_period = 16;
  net_match_start();
  run_match();
  printf("end %u\n", frame_no);
  return 0;
}
