/* Global game state, random generator, frame timers. */
#include <stdint.h>
#include <string.h>
#include "game.h"

const uint8_t player_digit_codes[MAX_PLAYERS] = {0xae, 0xaf, 0xbc, 0xbd};
player_t players[MAX_PLAYERS];
uint8_t player_count;
uint8_t menu_players = 1;
uint8_t menu_local = 1;
uint8_t menu_inputs[MAX_PLAYERS] = {INPUT_KBD_A, INPUT_KBD_B, INPUT_JOY1, INPUT_JOY2};
uint8_t menu_mode = GAME_COOP, game_mode = GAME_COOP;
uint8_t joy_type = JOY_NONE;
uint8_t kbd_alt_fire;
uint16_t hi_score, time_left;
uint8_t stage;
uint8_t enemies_left, enemy_period;
uint8_t stage_cleared, exit_touched, timeout_flag;
uint8_t hit_pending, hit_spawned, hit_x, hit_y;
uint8_t bonus_x, bonus_y, bonus_present, bonus_revealed;
uint8_t exit_x, exit_y, exit_present, exit_revealed;
uint8_t enemy_anim, bomb_anim;
enemy_t enemies[ENEMY_SLOTS];
bomb_t bombs[BOMB_SLOTS];

/* [counter, period]; periods as in the original (1ECBh) */
ftimer_t tmr_player_anim = {0, 2};
ftimer_t tmr_enemy_die   = {0, 4};
ftimer_t tmr_enemy_move  = {0, 2};
ftimer_t tmr_time        = {2, 20};

static uint16_t rand_seed = 0xbc6e;
uint16_t match_seed = 0xbc6e;
uint16_t frame_no;
uint16_t state_hash;
uint8_t hash_period;
uint8_t replay_active;
uint8_t replay_keys[MAX_PLAYERS];

void rng_seed(uint16_t seed) { rand_seed = seed ? seed : 1; }

/* hh = rotl16(hh) ^ byte + 9E37h per byte. The byte loop is assembly on the
 * Z80 (hash_run in the platform layer, over hash_ptr/hash_n): the C version at ~200 T
 * per byte cost three frames per hash and showed as a hitch every 16 frames. */
uint16_t hh;
const uint8_t *hash_ptr;
uint16_t hash_n;
static void h8(uint8_t b) { hh = (uint16_t)(((hh << 1) | (hh >> 15)) ^ b) + 0x9e37; }
static void h16(uint16_t v) { h8((uint8_t)v); h8((uint8_t)(v >> 8)); }
static void hbytes(const uint8_t *p, uint16_t n) {
#ifdef PLAT_ASM_HASH
  hash_ptr = p; hash_n = n; hash_run();
#else
  while (n--) h8(*p++);
#endif
}

/* The map (1000 bytes) is not hashed in one go: hash_frame_step hashes a
 * few rows every frame of the period into map_acc, and the hash frame folds
 * the accumulator in with the small records. Same schedule on every device,
 * so the hashes still compare; any divergence shows within one period. */
static uint16_t map_acc = 0x5a5a;
static void hash_scalars(void);

/* The records are hashed as these bytes, the same on every machine: each
 * player's fields in order with the score low byte first, then the bombs'
 * and the enemies' fields. Where the records lie in memory exactly so
 * (little-endian, no padding: the Z80, the 6502, the PC) they are hashed
 * as they lie, which is fast; the sizes are checked here, so that a
 * compiler that pads them stops the build. A machine that stores them
 * otherwise (the 68000: big-endian, structures padded to even sizes) sets
 * PLAT_HASH_PORTABLE and hashes field by field. */
#ifdef PLAT_HASH_PORTABLE
static void hash_records(void) {
  uint8_t i, j;
  for (i = 0; i < MAX_PLAYERS; i++) {
    const player_t *p = &players[i];
    h8(p->active); h8(p->input); h8(p->keys); h8(p->x); h8(p->y); h8(p->state); h8(p->anim);
    h8(p->death_tick); h8(p->life_lost); h8(p->lives); h16(p->score);
    h8(p->tile_a); h8(p->tile_b); h8(p->kills); h8(p->wins);
  }
  for (j = 0; j < BOMB_SLOTS; j++) {
    const bomb_t *b = &bombs[j];
    h8(b->state); h8(b->x); h8(b->y); h8(b->timer); h8(b->owner);
  }
  for (j = 0; j < ENEMY_SLOTS; j++) {
    const enemy_t *e = &enemies[j];
    h8(e->state); h8(e->x); h8(e->y); h8(e->type); h8(e->countdown); h8(e->dir);
  }
}
#else
typedef char player_record_is_16_bytes[sizeof(player_t) == 16 ? 1 : -1];
typedef char bomb_record_is_5_bytes[sizeof(bomb_t) == 5 ? 1 : -1];
typedef char enemy_record_is_6_bytes[sizeof(enemy_t) == 6 ? 1 : -1];
static void hash_records(void) {
  hbytes((const uint8_t *)players, sizeof(players));
  hbytes((const uint8_t *)bombs, sizeof(bombs));
  hbytes((const uint8_t *)enemies, sizeof(enemies));
}
#endif

/* every frame after frame_no++ (hash_period != 0): the period's slice.
 * Frame k of the period hashes rows k-1 .. k of k * SCREEN_H / (period - 1)
 * (floor), worked out by a running count over the period's consecutive
 * frames, not by dividing every frame; a power-of-two period (16) takes
 * k by a mask. */
static uint8_t hs_row;                /* rows the period has hashed so far */
static uint16_t hs_rem;               /* k * SCREEN_H mod (period - 1) */
void hash_frame_step(void) {
  uint8_t k, r0, r1;
  if (hash_period < 2) { compute_state_hash(); return; }
  k = (hash_period & (hash_period - 1)) ? (uint8_t)(frame_no % hash_period)
                                        : (uint8_t)frame_no & (uint8_t)(hash_period - 1);
  if (k == 0) {                       /* hash frame: records + accumulated map */
    hh = 0x5a5a;
    hash_records();
    h16(map_acc);
    hash_scalars();
    state_hash = hh;
    map_acc = 0x5a5a;
    return;
  }
  if (k == 1) hs_row = 0, hs_rem = 0;
  r0 = hs_row;
  hs_rem += SCREEN_H;
  while (hs_rem >= (uint8_t)(hash_period - 1)) { hs_rem -= (uint8_t)(hash_period - 1); hs_row++; }
  r1 = hs_row;
  if (r1 > r0) {
    hh = map_acc;
    hbytes(map_layer + r0 * SCREEN_W, (uint16_t)(r1 - r0) * SCREEN_W);
    map_acc = hh;
  }
}

/* full hash of the state right now (match start, hash_period 1) */
void compute_state_hash(void) {
  hh = 0x5a5a;
  hash_records();
  hbytes(map_layer, SCREEN_CELLS);
  hash_scalars();
  state_hash = hh;
  map_acc = 0x5a5a;
}

static void hash_scalars(void) {
  h16(rand_seed); h16(time_left); h16(frame_no);
  h8(stage); h8(enemies_left); h8(enemy_period); h8(stage_cleared); h8(exit_touched);
  h8(timeout_flag); h8(hit_pending); h8(hit_spawned); h8(hit_x); h8(hit_y);
  h8(bonus_x); h8(bonus_y); h8(bonus_present); h8(bonus_revealed);
  h8(exit_x); h8(exit_y); h8(exit_present); h8(exit_revealed);
  h8(enemy_anim); h8(bomb_anim); h8(game_mode); h8(player_count);
  h8(tmr_player_anim.counter); h8(tmr_enemy_die.counter); h8(tmr_enemy_move.counter); h8(tmr_time.counter);
}

/* 16-bit xorshift (full period). The original mixed its seed with the Z80
 * R register; that does not exist on the host build, so a proper generator
 * is used instead. */
uint8_t rnd(void) {
  uint16_t v = rand_seed;
  v ^= v << 7;
  v ^= v >> 9;
  v ^= v << 8;
  rand_seed = v;
  return (uint8_t)v;
}

void tick_timer(ftimer_t *t) {
  uint8_t c = t->counter + 1;
  t->counter = (c >= t->period) ? 0 : c;
}

/* Advance all frame timers, then present the frame. */
/* tmr_explode and tmr_enemy_die are ticked by their users only (as in the
 * original 19A7h); ticking them here too made a single dying enemy never
 * reach the zero count that advances its animation. */
/* The frame's start: the timers, the previous frame's picture to the screen,
 * then the wait for the frame's tick. The flush comes before the wait, right
 * after the logic that drew the picture: a key's effect is on the screen
 * within the logic's and the flush's time. (Before 0.3.0 the wait came
 * first and the picture after it, so a machine with time to spare idled
 * between the logic and the picture: 20 to 28 ms on the MZ-800, 50 on a
 * PC; docs/net-timing.md.) The replay tools count the flushes as the
 * frames: the flush stays the first thing of a frame. */
void tick_timers(void) {
  tick_timer(&tmr_player_anim);
  tick_timer(&tmr_enemy_move);
  tick_timer(&tmr_time);
}

void present_frame(void) {
  memset(input_held, 0, sizeof input_held);   /* the keys of this frame's flush and wait only (input.c;
                                                 the Spectrum's title flush holds them too) */
  flush_screen();
  players_colours();
  hud_colours();
  plat_frame_sync();
}

#ifdef PLAT_RUNAHEAD
/* ---- the snapshot: everything the state hash covers, and what else the
 * logic reads between frames (docs/rollback-plan.md) ---- */
uint8_t sim_quiet, sim_guessed;
#ifdef PLAT_SNAP_BANK
/* The 128K's: the snapshot in a RAM bank of its own (PLAT_SNAP_BANK,
 * platform/zx/snap_bank.c), the parts as this table lists them, one after
 * the other from C000h there. The same state as the struct below; no
 * snap_map (the bank is not to be read through a pointer: nothing on the
 * Spectrum asks for the agreed map). */
const snap_part_t snap_parts[] = {
  {players, sizeof players}, {enemies, sizeof enemies}, {bombs, sizeof bombs},
  {&tmr_player_anim, sizeof tmr_player_anim}, {&tmr_enemy_die, sizeof tmr_enemy_die},
  {&tmr_enemy_move, sizeof tmr_enemy_move}, {&tmr_time, sizeof tmr_time},
  {&rand_seed, sizeof rand_seed}, {&map_acc, sizeof map_acc}, {&hh, sizeof hh}, {&hs_rem, sizeof hs_rem}, {&hs_row, sizeof hs_row},
  {&time_left, sizeof time_left}, {&frame_no, sizeof frame_no}, {&state_hash, sizeof state_hash},
  {&stage, sizeof stage}, {&enemies_left, sizeof enemies_left}, {&enemy_period, sizeof enemy_period},
  {&stage_cleared, sizeof stage_cleared}, {&exit_touched, sizeof exit_touched}, {&timeout_flag, sizeof timeout_flag},
  {&hit_pending, sizeof hit_pending}, {&hit_spawned, sizeof hit_spawned}, {&hit_x, sizeof hit_x}, {&hit_y, sizeof hit_y},
  {&bonus_x, sizeof bonus_x}, {&bonus_y, sizeof bonus_y}, {&bonus_present, sizeof bonus_present}, {&bonus_revealed, sizeof bonus_revealed},
  {&exit_x, sizeof exit_x}, {&exit_y, sizeof exit_y}, {&exit_present, sizeof exit_present}, {&exit_revealed, sizeof exit_revealed},
  {&enemy_anim, sizeof enemy_anim}, {&bomb_anim, sizeof bomb_anim},
  {map_layer, sizeof map_layer},
  {0, 0}
};
void snap_save(void) { snap_bank_save(); }
void snap_restore(void) { snap_bank_restore(); dirty_all(); }   /* as below */
#else
static struct {
  player_t players[MAX_PLAYERS]; enemy_t enemies[ENEMY_SLOTS]; bomb_t bombs[BOMB_SLOTS];
  ftimer_t tmr[4];
  uint16_t rand_seed, map_acc, hh, hs_rem, time_left, frame_no, state_hash;
  uint8_t hs_row, stage, enemies_left, enemy_period, stage_cleared, exit_touched, timeout_flag,
          hit_pending, hit_spawned, hit_x, hit_y, bonus_x, bonus_y, bonus_present, bonus_revealed,
          exit_x, exit_y, exit_present, exit_revealed, enemy_anim, bomb_anim;
  uint8_t map[SCREEN_CELLS];
} snap;
#define SNAP(dir, a, b) (dir ? memcpy(&(a), &(b), sizeof(a)) : memcpy(&(b), &(a), sizeof(b)))
static void snap_copy(uint8_t save) {       /* save: the live state into the snapshot; else back */
  SNAP(save, snap.players, players); SNAP(save, snap.enemies, enemies); SNAP(save, snap.bombs, bombs);
  SNAP(save, snap.tmr[0], tmr_player_anim); SNAP(save, snap.tmr[1], tmr_enemy_die);
  SNAP(save, snap.tmr[2], tmr_enemy_move); SNAP(save, snap.tmr[3], tmr_time);
  SNAP(save, snap.rand_seed, rand_seed); SNAP(save, snap.map_acc, map_acc); SNAP(save, snap.hh, hh);
  SNAP(save, snap.hs_rem, hs_rem); SNAP(save, snap.hs_row, hs_row);
  SNAP(save, snap.time_left, time_left); SNAP(save, snap.frame_no, frame_no); SNAP(save, snap.state_hash, state_hash);
  SNAP(save, snap.stage, stage); SNAP(save, snap.enemies_left, enemies_left); SNAP(save, snap.enemy_period, enemy_period);
  SNAP(save, snap.stage_cleared, stage_cleared); SNAP(save, snap.exit_touched, exit_touched); SNAP(save, snap.timeout_flag, timeout_flag);
  SNAP(save, snap.hit_pending, hit_pending); SNAP(save, snap.hit_spawned, hit_spawned); SNAP(save, snap.hit_x, hit_x); SNAP(save, snap.hit_y, hit_y);
  SNAP(save, snap.bonus_x, bonus_x); SNAP(save, snap.bonus_y, bonus_y); SNAP(save, snap.bonus_present, bonus_present); SNAP(save, snap.bonus_revealed, bonus_revealed);
  SNAP(save, snap.exit_x, exit_x); SNAP(save, snap.exit_y, exit_y); SNAP(save, snap.exit_present, exit_present); SNAP(save, snap.exit_revealed, exit_revealed);
  SNAP(save, snap.enemy_anim, enemy_anim); SNAP(save, snap.bomb_anim, bomb_anim);
  SNAP(save, snap.map, map_layer);
}
void snap_save(void) { snap_copy(1); }
void snap_restore(void) { snap_copy(0); dirty_all(); }   /* the map and the picture (netplay.c's draw_keep): all of it */
const uint8_t *snap_map(void) { return sim_guessed ? snap.map : map_layer; }
#endif
#endif

