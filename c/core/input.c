/* Input sources -> per-player key masks. The game logic only ever reads
 * players[i].keys, set once per frame here (with the presses held from the
 * frame's wait); that keeps the simulation deterministic for replay and
 * network lockstep. */
#include <stdint.h>
#include "game.h"

/* A local source's keys as they are now. */
uint8_t input_now(uint8_t source) {
  switch (source) {
  case INPUT_KBD_A: return plat_keys_a();
  case INPUT_KBD_B: return plat_keys_b();
  case INPUT_JOY1:  return plat_joy(0);
  case INPUT_JOY2:  return plat_joy(1);
  }
  return 0;                                 /* none, or the network's */
}

/* The keys pressed while the frame waited for its tick: plat_frame_sync
 * calls input_hold in its wait, present_frame clears them before it. A
 * press that comes and goes between two reads is still seen by the next
 * read; a key let go is gone a frame later at most. */
uint8_t input_held[INPUT_NET + 1];          /* per source (none and the network's stay 0) */

#ifndef PLAT_ASM_HOLD                       /* cpu/z80/loops.c on the Z80 machines */
void input_hold(void) {
  static uint8_t s;                         /* (static: smaller code on the Z80) */
  for (s = INPUT_KBD_A; s <= INPUT_JOY2; s++) input_held[s] |= input_now(s);
}
#endif

/* A local source's keys for this game frame: those down now and those
 * pressed in the wait. Fire is a press, not a level: it passes on the
 * first frame it is down and not again until released, so a press drops
 * one bomb (held, the original dropped one every two cells). Whether fire
 * was down is the level at the read, not with the held keys: a tap let go
 * in the wait passes once, and the next tap passes again. Recordings and
 * the network carry the keys after this, so replays and lockstep see the
 * same. */
uint8_t input_read(uint8_t source) {
  static uint8_t fire_was[INPUT_NET + 1], k, f;   /* per source: KEY_SPACE if fire was down at the last read */
  k = input_now(source);                          /* (none and the network's: 0) */
  f = fire_was[source];
  fire_was[source] = k & KEY_SPACE;
  return (k | input_held[source]) & (f ^ 0xff);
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
