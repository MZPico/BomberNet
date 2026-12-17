/* Input sources -> per-player key masks. The game logic only ever reads
 * players[i].keys, set once per frame here (with the presses held from the
 * frame's wait); that keeps the simulation deterministic for replay and
 * network lockstep. */
#include <stdint.h>
#include "game.h"

/* A local source's keys as they are now. */
uint8_t input_now(uint8_t source) ASM_ARGS {
  switch (source) {
  case INPUT_KBD_A: return plat_keys_a();
  case INPUT_KBD_B: return plat_keys_b();
  case INPUT_JOY1:  return plat_joy(0);
  case INPUT_JOY2:  return plat_joy(1);
  }
  return 0;                                 /* none, or the network's */
}

/* The keys pressed while the frame waited for its tick: plat_frame_sync
 * calls input_hold in its wait, present_frame clears them before its flush.
 * Slow work calls it too: the network device's JSON lines (netdev_soft.c),
 * the Spectrum's and the CPC's title flush (the lobby, bomber.c). Only
 * new presses are held, keys that were up at the source's last read: a tap
 * that comes and goes between two reads is seen by the next read, and a
 * key held across reads and let go in the wait is gone at once (holding it
 * would move a player a step too far now and then). A key let go in the
 * wait counts as up at the last read from then on: pressed again in the same
 * wait, it is a new press (a bomb; in the lobby, SPACE again after the one
 * held from a match). */
uint8_t input_held[INPUT_NET + 1];          /* per source (none and the network's stay 0) */
uint8_t input_last[INPUT_NET + 1];          /* per source: the keys down at its last read and ever since */

#if !defined(PLAT_ASM_HOLD) && !defined(PLAT_OWN_HOLD)   /* cpu/z80/loops.c on the Z80 machines; the Atari's and the PC's own */
void input_hold(void) {
  static uint8_t s, k;                      /* (static: smaller code on the Z80) */
  for (s = INPUT_KBD_A; s <= INPUT_JOY2; s++) {
    k = input_now(s);
    input_last[s] &= k;                     /* let go meanwhile: up at the last read from now on */
    input_held[s] |= k & (uint8_t)~input_last[s];
  }
}
#endif

/* A local source's keys for this game frame: those down now and those
 * newly pressed in the wait. Fire is a press, not a level: it passes on
 * the first frame it is down and not again until released, so a press
 * drops one bomb (held, the original dropped one every two cells). Whether
 * fire was down is the level at the last read: a tap let go in the wait
 * passes once, and the next tap passes again. Recordings and the network
 * carry the keys after this, so replays and lockstep see the same. */
uint8_t input_read(uint8_t source) {
  static uint8_t k, f;
  k = input_now(source);                          /* (none and the network's: 0) */
  f = input_last[source];
  input_last[source] = k;
  return (k | input_held[source]) & ((f & KEY_SPACE) ^ 0xff);
}

void input_poll(void) {
  uint8_t i;
  if (net_active) { net_lockstep_poll(); return; }
  for (i = 0; i < MAX_PLAYERS; i++) {
    if (!players[i].active) { players[i].keys = 0; continue; }
    players[i].keys = replay_active ? replay_keys[i] : input_read(players[i].input);
  }
}

uint8_t players_alive(void) {
  uint8_t i, n = 0;
  for (i = 0; i < MAX_PLAYERS; i++)
    if (players[i].active && players[i].state < P_DYING) n++;
  return n;
}

uint8_t players_finished(void) {
  uint8_t i;
  for (i = 0; i < MAX_PLAYERS; i++)
    if (players[i].active && !players[i].life_lost) return 0;
  return 1;
}
