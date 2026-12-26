/* The desktop build's test hooks (hw_sdl.c --ctl; tools/crossplay.py's
 * Picopad, tools/picopad_match.py): commands on stdin, one a line, served in
 * every wait, answers and the frames' hashes on stdout:
 *
 *   k BUTTONS        the buttons held (hw.h's HW_* bits, hex), as if pressed
 *   r NAME N ID      -> "r ID HEX": N bytes of a core variable (the table below); ID echoed, so that
 *                    an answer is never taken for another request's
 *   w NAME HEX       the bytes written into it (the menu's values, the code)
 *   s FILE           the screen as a PPM (hw_sdl.c)
 *   x                quit (the relay sees the connection close)
 *
 *   f FRAME HASH     a game frame of a network match, FRAME % 16 == 1: its
 *                    state hash (frame - 1's, computed at its end) and
 *   m FRAME HEX      the agreed frame's map (snap_map), as the browser's ?trace=1
 *
 * Nothing of this is in the device build. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include "game.h"
#include "netdev.h"
#include "hw.h"

extern char lobby_lines[8][31];
extern uint8_t lobby_hl;
extern uint8_t picopad_wifi_state;         /* tcp_desk.c */
void hw_screenshot(const char *file);    /* hw_sdl.c */
uint8_t ctl_buttons;                      /* hw_sdl.c ORs them into hw_buttons */
static int on;

static const struct { const char *name; void *p; uint16_t n; } vars[] = {
  {"title_mode", &title_mode, 1}, {"state_hash", &state_hash, 2}, {"frame_no", &frame_no, 2},
  {"menu_net", &menu_net, 1}, {"menu_mode", &menu_mode, 1}, {"menu_players", &menu_players, 1},
  {"menu_local", &menu_local, 1}, {"net_code", net_code, 4}, {"net_active", &net_active, 1},
  {"net_abort", &net_abort, 1}, {"net_slot", &net_slot, 1}, {"net_delay", &net_delay, 1},
  {"net_table", net_table, MAX_PLAYERS}, {"net_total", &net_total, 1}, {"players", players, sizeof players},
  {"lobby_lines", lobby_lines, sizeof lobby_lines}, {"lobby_hl", &lobby_hl, 1}, {"net_device", &net_device, 1},
  {"wifi_state", &picopad_wifi_state, 1},
};

void ctl_start(void) {
  on = 1;
  fcntl(0, F_SETFL, fcntl(0, F_GETFL) | O_NONBLOCK);
  setvbuf(stdout, NULL, _IOLBF, 0);
}

static void command(char *l) {
  char name[32];
  unsigned v, n, i, k, id = 0;
  if (l[0] == 'k' && sscanf(l + 1, "%x", &v) == 1) { ctl_buttons = (uint8_t)v; return; }   /* (the frame's wait holds a press) */
  if (l[0] == 'x') hw_exit(0);
  if (l[0] == 's' && l[1] == ' ') { hw_screenshot(l + 2); return; }
  if ((l[0] == 'r' || l[0] == 'w') && sscanf(l + 1, "%31s", name) == 1) {
    for (i = 0; i < sizeof vars / sizeof vars[0] && strcmp(vars[i].name, name); i++) {}
    if (l[0] == 'r' && sscanf(l + 1, "%*s %u %u", &n, &id) < 1) n = 0xffff;
    if (!strcmp(name, "map_layer")) {       /* the agreed frame's map */
      const uint8_t *m = snap_map();
      printf("r %u ", id);
      for (k = 0; k < 1000; k++) printf("%02x", m[k]);
      printf("\n");
      return;
    }
    if (i == sizeof vars / sizeof vars[0]) { if (l[0] == 'r') printf("r %u -\n", id); return; }
    if (l[0] == 'r') {
      if (n > vars[i].n) n = vars[i].n;
      printf("r %u ", id);
      for (k = 0; k < n; k++) printf("%02x", ((uint8_t *)vars[i].p)[k]);
      printf("\n");
    } else {
      char *h = strchr(l + 2, ' ');
      for (k = 0; h && h[1] && h[2] && k < vars[i].n; k++, h += 2) {
        if (sscanf(h + 1, "%2x", &v) != 1) break;
        ((uint8_t *)vars[i].p)[k] = (uint8_t)v;
      }
    }
  }
}

void ctl_poll(void) {                     /* the commands that came, every one served */
  static char line[4096];
  static size_t len;
  static uint8_t busy;                    /* (a command that reads the buttons comes back here: not again) */
  char c;
  if (!on || busy) return;
  busy = 1;
  ssize_t r;
  while ((r = read(0, &c, 1)) == 1) {
    if (c == '\n') { line[len] = 0; len = 0; command(line); }
    else if (len < sizeof line - 1) line[len++] = c;
  }
  if (r == 0) hw_exit(0);                 /* the test that drives it is gone (its stdin closed): so is the program */
  busy = 0;
}

void hw_poll(void) { ctl_poll(); }

void hw_flushed(void) {
  static uint16_t last = 0xffff;
  uint16_t k;
  if (!on) return;
  if (!title_mode && net_active && frame_no % 16 == 1 && frame_no != last) {
    const uint8_t *m = snap_map();
    last = frame_no;
    printf("f %u %04x\nm %u ", frame_no, state_hash, frame_no);
    for (k = 0; k < 1000; k++) printf("%02x", m[k]);
    printf("\n");
  }
  ctl_poll();
}
