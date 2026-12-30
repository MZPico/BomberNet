/* Players: setup, drawing, movement, death animation, bonus and exit tiles. */
#include <stdint.h>
#include <string.h>
#include "game.h"

/* per key (down, left, right, up): dx, dy */
static const int8_t move_deltas[4][2] = {
  {0, 1}, {-1, 0}, {1, 0}, {0, -1},
};

/* standing frames per player: player 0 keeps the original 0x8A/0x8C tiles,
 * players 1..3 use the former walking rows 0xA0..0xBF (see extract_data.py) */
static const uint8_t player_tiles[MAX_PLAYERS][2] = {
  {C_PLAYER_A, C_PLAYER_B}, {0xa0, 0xa2}, {0xa4, 0xa6}, {0xa8, 0xaa},
};

#ifdef HOST                                   /* (the host platforms keep these, with the prediction or without) */
uint8_t host_tone_played, host_old_played;    /* a tone in this game frame so far: now; before (the host's plat_tone and
                                                 frame sync keep both: the 48K's rule, below) */
uint16_t host_syncs;                          /* the frames shown (the host's frame sync counts): the time the lead is in */
uint16_t host_sim_frame;                      /* the frame whose logic runs (netplay.c, sim.c set it): a step sound's name */
#endif
#ifdef OWN_PREDICT
/* The step's sound (the original lost the direction here). A local player's
 * in a network match comes from the prediction (predict_players) when its
 * figure takes the step on the screen, d frames before the agreed frame
 * takes it: pred_owed counts, per player, the steps the prediction has
 * sounded that the frames shown have not made yet, and those make no sound
 * (players_anim_step). A step the prediction did not see coming (the map
 * opened) sounds when the agreed frame makes it; one it sounded that does
 * not come (a death, a round's end) is forgotten when the prediction no
 * longer has it. Display state: not hashed. */
uint8_t pred_owed[MAX_PLAYERS];
#ifdef PLAT_ASM_PREDICT
void step_tone(uint8_t anim) __z88dk_fastcall;   /* (cpu/z80/loops.c: the assembly predict_players' too) */
#else
NOINLINE static void step_tone(uint8_t anim) { plat_tone(((uint16_t)((anim >> 1) + 2) << 8) | 0x0a, 14); }
#endif
#ifdef PLAT_RUNAHEAD
#define STEP_QUIET sim_quiet              /* (a frame simulated again or not shown: no sound, nothing owed paid) */
extern uint16_t heard_to;                 /* (netplay.c) the newest frame played aloud: a step of a frame up to it
                                             sounded, or was paid, then (a guess dropped at a round's end shows such
                                             frames again, quiet): the prediction counts it no more */
#define PRED_UNHEARD(k) ((int8_t)(uint8_t)((k) - (uint8_t)heard_to) > 0)
#else
#define STEP_QUIET 0
#define PRED_UNHEARD(k) 1
#endif
#ifdef HOST
/* The local players' steps' sounds counted (sim.c SIM_PREDICT, netsim.c): every step shown; those
 * the prediction sounded and the agreed frame made later (the frames between summed), those sounded
 * when the agreed frame made them, those the prediction sounded that never came. And those heard
 * under the ZX 48K's rule, which the host platforms keep (host_tone_played: the first tone of a game
 * frame only; plat_config.h's PLAT_TONE_BUSY): now, and as they were with 0.4.0-rc3
 * (every step sounded when made: heard when no tone came before it in its frame). */
unsigned long host_steps, host_steps_early, host_steps_heard, host_steps_late, host_steps_extra, host_steps_lead,
              host_steps_audible, host_steps_audible_before;
static uint16_t host_heard[MAX_PLAYERS][PRED_WIN + 1];   /* host_syncs at each step owed, oldest first */
/* Doubles counted directly: each own step sound names its step's frame (the frame the
 * prediction steps in, past the one simulated, or the frame shown that makes it: host_sim_frame, which netplay.c and sim.c
 * set before a frame's logic); a frame named twice for the same player is a step sounded twice. */
unsigned long host_steps_double;
static uint16_t host_named[MAX_PLAYERS][16];
static uint8_t host_named_n[MAX_PLAYERS], host_named_at[MAX_PLAYERS], host_pk;   /* names kept (at most 16); the next place */
static void host_name(uint8_t i, uint16_t f) {
  uint8_t j;
  for (j = 0; j < host_named_n[i]; j++) if (host_named[i][j] == f) { host_steps_double++; break; }
  host_named[i][host_named_at[i]] = f;
  host_named_at[i] = (uint8_t)((host_named_at[i] + 1) & 15);
  if (host_named_n[i] < 16) host_named_n[i]++;
}
static void host_step(uint8_t i, uint8_t heard) {        /* a step shown (before its sound, if any) */
  if (net_active && net_table[i] >> 2 != net_slot) return;   /* (another machine's player: its sound as it was) */
  host_steps++;
  host_steps_audible_before += !host_old_played; host_old_played = 1;
  if (!heard) { host_steps_late++; host_steps_audible += !host_tone_played; host_name(i, host_sim_frame); return; }
  host_steps_heard++;
  host_steps_lead += (uint16_t)(host_syncs - host_heard[i][0]);
  memmove(host_heard[i], host_heard[i] + 1, sizeof host_heard[i] - sizeof host_heard[i][0]);
}
static void host_owed(uint8_t i, uint8_t was) {          /* pred_owed[i] changed from was (before the sound, if one) */
  if (pred_owed[i] > was) {
    host_steps_early++; host_steps_audible += !host_tone_played; host_heard[i][was] = host_syncs;
    host_name(i, (uint16_t)(host_sim_frame + (uint8_t)(host_pk - (uint8_t)host_sim_frame)));   /* (the step sounded: the
                                              first not sounded before; its frame from the low byte, past the one simulated) */
  }
  else host_steps_extra += was - pred_owed[i];
}
#define HOST_STEP(i, heard) host_step(i, heard)
#define HOST_OWED(i, was) host_owed(i, was)
#else
#define HOST_STEP(i, heard)
#define HOST_OWED(i, was)
#endif
#endif

void players_setup(uint8_t count) {
  uint8_t i;
  player_count = count;
  for (i = 0; i < MAX_PLAYERS; i++) {
    player_t *p = &players[i];
    p->active = i < count;
    /* network match: every player's keys arrive through the lockstep vector
     * (the local source is read by net_lockstep_poll), and the record must be
     * identical on every device because it is part of the state hash */
    p->input = net_active ? INPUT_NET : menu_inputs[i];
    p->tile_a = player_tiles[i][0];
    p->tile_b = player_tiles[i][1];
    p->score = 0;
    p->lives = 3;
    p->keys = 0;
    p->kills = 0;
    p->wins = 0;
    p->anim = 0;
    p->x = p->y = 0;
    p->state = P_STAND1;
    p->death_tick = 0;
    p->life_lost = 0;
  }
}

/* called by stage_start after generate_map placed the positions */
void players_stage_reset(void) {
  uint8_t i;
  for (i = 0; i < MAX_PLAYERS; i++) {
    player_t *p = &players[i];
    p->state = P_STAND1;
    p->death_tick = 0;
    p->life_lost = 0;
    p->kills = 0;
    p->anim = 0;                          /* (and its step bit: free to step at once) */
#ifdef OWN_PREDICT
#ifdef HOST
    { uint8_t was = pred_owed[i]; pred_owed[i] = 0; HOST_OWED(i, was); }
#endif
#endif
    if (p->lives == 0) p->active = 0;     /* out of the match: co-op with no lives left; gone from a network
                                             match (netplay.c), the only way to 0 lives in a deathmatch */
  }
#ifdef OWN_PREDICT
  memset(pred_owed, 0, sizeof pred_owed); /* (steps sounded that the stage's end took) */
#endif
}

/* write one player char; an enemy or fire under it starts dying */
#ifdef OWN_PREDICT
uint8_t under[MAX_PLAYERS * 4];           /* per player drawn, in order: the four cells its figure covers, as they
                                             were before it (put_player_char's order; for predict_players) */
static uint8_t *under_p;                  /* the next one */
#endif
static void put_player_char(player_t *p, uint8_t *c, uint8_t code) {
  uint8_t old = *c;
#ifdef OWN_PREDICT
  *under_p++ = old;
#endif
  *c = code;
  if (old >= C_ENEMY_BASE && p->state < P_DYING) {
    p->state = P_DYING;
    if (old >= C_FIRE) player_killed(p);
  }
}

/* Deathmatch scoring: the owner of the closest exploding bomb gets the kill
 * (+10, shown as 100); blowing yourself up costs 5. */
void player_killed(player_t *p) {
  uint8_t k;
  if (game_mode != GAME_DM) return;
  k = bomb_owner_near(p->x, p->y);
  if (&players[k] == p) {
    if (p->score >= 5) p->score -= 5;
    return;
  }
  players[k].kills++;
  players[k].score += 10;
}

uint8_t player_flash;                     /* bit per player: its drop pose is in the picture (not hashed: a picture's matter) */
static uint8_t draw_bit;                  /* the bit of the player being drawn */

/* state 0/1 standing, 6..13 dying. A bomb just dropped: the drop pose
 * (frame A) for one frame, and the player in the bomb's colour for it
 * (players_colours): the original's blink, which its table gave player 1. */
static void draw_player(player_t *p) {
  static uint8_t code;                    /* static: smaller code on the Z80 (sccz80 above all) */
  static uint8_t *c;
  if (p->state >= P_DYING) {
    code = 0x4e - (p->state - P_DYING) * 2;
  } else if (p->state == P_STAND0) {
    p->state = P_STAND1;
    code = p->tile_a;
#ifdef PLAT_RUNAHEAD
    if (!sim_quiet)
#endif
    player_flash |= draw_bit;
  } else {
    code = p->tile_b;
  }
  c = draw_at(p->x, p->y);
  put_player_char(p, c, code);
  put_player_char(p, c + 1, code + 1);
  put_player_char(p, c + SCREEN_W, code + 16);
  put_player_char(p, c + SCREEN_W + 1, code + 17);
  mark_tile(p->x, p->y);                  /* (last: a 6502 keeps nothing across the call) */
}

/* After every flush: the death frames (40h-5Fh) are green in the table and
 * there is no room for coloured copies, so the player's colour is patched
 * on; and a player whose drop pose has just been flushed gets the bomb's
 * colour (PLAYER_FLASH with its number) for that one frame.
 * In a network match the figures of this machine's players blink at a
 * round's start (own_blink, game.h): the bomb's colour too, where the figure
 * is shown (the prediction's cells, pred_at), four frames on, four off.
 * In the last frame on, after every player's colours (a platform redraws a
 * cell from its code, and another figure may share one), those cells' codes
 * are forgotten (shadow_vram), so the next flush draws them anew in their
 * own colours: a flush redraws only
 * a cell whose code changed (as the drop pose's do in the next frame). The
 * cells are the shown figure's, so they are marked (core/game.h) and the
 * next flush looks at them. A cell where another figure stands over this
 * one (players pass through each other) is not coloured. The Atari
 * (PLAT_FULL_FRAME) colours sprites, and puts their colours back itself. */
uint8_t own_blink;
#ifdef HOST
uint8_t host_own;
#endif
#ifdef OWN_SHOWN
uint8_t pred_moved, pred_at[2][MAX_PLAYERS];
#endif
#ifdef OWN_FIRST
uint8_t pred_was;
#endif
void players_colours(void) {
  static uint8_t i, c, bit, x, y, blink;   /* static: smaller code on the Z80 (sccz80 above all) */
#ifndef PLAT_PLAYER_SPRITES
  static uint8_t k, *d;
  static const uint8_t cell4[4] = {0, 1, SCREEN_W, SCREEN_W + 1};
#endif
  static player_t *p;
#ifndef PLAT_FULL_FRAME
  static uint8_t forget, fx[MAX_PLAYERS], fy[MAX_PLAYERS], *q;
  forget = 0;
#endif
  if (title_mode) return;                 /* the title and the lobby: no figures (players[] keeps the last match's,
                                             a dying one's colour would land in the menu box; #122) */
  blink = own_blink && (--own_blink & 4);
  for (i = 0, bit = 1; i < MAX_PLAYERS; i++, bit <<= 1) {
    p = &players[i];
    if (!p->active || p->life_lost) continue;
    c = i;
    x = p->x; y = p->y;
#ifdef OWN_SHOWN
    if (pred_moved & bit) { x = pred_at[0][i]; y = pred_at[1][i]; }
#endif
    if (player_flash & bit) c |= PLAYER_FLASH;
    else if (p->state >= P_DYING) ;
    else if (blink && OWN(i)) {
      c |= PLAYER_FLASH;
#ifndef PLAT_FULL_FRAME
      if ((own_blink & 7) == 4) {         /* the last frame on (not every one: no flicker between flush and colour) */
        forget |= bit; fx[i] = x; fy[i] = y;
      }
#endif
    }
    else continue;
#ifdef PLAT_PLAYER_SPRITES
    plat_player_colour(x, y, c);          /* (the sprite's: once, the whole figure) */
#else
    d = draw_at(x, y);
    for (k = 0; k < 4; k++)               /* the blink: only the cells that show this figure (codes tile_a .. +3,
                                             +16 .. +19: tile_b is tile_a + 2), not those of another figure over
                                             it, which would blink with it and could keep the colour */
      if (p->state >= P_DYING || !((uint8_t)(d[cell4[k]] - p->tile_a) & 0xec)) plat_player_colour(x + (k & 1), y + (k >> 1), c);
#endif
  }
#ifndef PLAT_FULL_FRAME
  for (i = 0, bit = 1; forget; i++, bit <<= 1)   /* after every player's colours: a platform redraws a cell from
                                                    its code, and another figure may share one of these cells */
    if (forget & bit) {
      forget &= (uint8_t)~bit;
      q = shadow_vram + row_off[fy[i]] + fx[i];
      q[0] = 0xff; q[1] = 0xff; q += SCREEN_W; q[0] = 0xff; q[1] = 0xff;
    }
#endif
  player_flash = 0;                       /* all of them in the picture now */
#ifdef OWN_FIRST
  pred_was = pred_moved;
#endif
#ifdef OWN_SHOWN
  pred_moved = 0;
#endif
}

void draw_players(void) {
  uint8_t i;
#ifdef OWN_PREDICT
  under_p = under;
#endif
  for (i = 0, draw_bit = 1; i < MAX_PLAYERS; i++, draw_bit <<= 1)
    if (players[i].active && !players[i].life_lost) draw_player(&players[i]);
}

/* Cursor keys move by one char when none of the four chars ahead is a wall,
 * pillar or fresh brick (in the draw buffer). Players pass through each other.
 * A player steps at most every second frame, but on its own rhythm (#65):
 * on the first frame a key is down, unless it stepped in the frame before
 * (bit 0 of anim, P_STEPPED: it rests this frame). A press therefore moves
 * the player in the frame it arrives, not up to a frame later on a fixed
 * beat. */
#if defined(OWN_PREDICT) && !defined(PLAT_ASM_PREDICT)
static player_t pred_q;                   /* the prediction's copy of a player (its x, y, anim, keys) */
#endif
#ifdef OWN_PREDICT
#define MOVED uint8_t                     /* 1: it stepped (the sound is the caller's) */
#define MOVE_NO return 0
#else
#define MOVED void
#define MOVE_NO return
#endif
#if defined(PLAT_ASM_PREDICT) && defined(PLAT_RUNAHEAD)
#define MOVE_SCOPE
uint8_t move_player(player_t *p) ASM_ARGS;   /* (also the assembly predict_players') */
#else
#define MOVE_SCOPE static
#endif
MOVE_SCOPE MOVED move_player(player_t *p) ASM_ARGS {
  static uint8_t k, d, x, y;              /* static: smaller code on the Z80 (sccz80 above all) */
  static const uint8_t *c;
  if (p->anim & P_STEPPED) { p->anim ^= P_STEPPED; MOVE_NO; }   /* stepped last frame: rests in this one */
  k = p->keys;
  if (k & KEY_DOWN) d = 0;
  else if (k & KEY_LEFT) d = 1;
  else if (k & KEY_RIGHT) d = 2;
  else if (k & KEY_UP) d = 3;
  else MOVE_NO;
  x = p->x + move_deltas[d][0];
  y = p->y + move_deltas[d][1];
  c = draw_at(x, y);
  #define BLOCKS(v) ((v) == C_WALL || (v) == C_PILLAR || (v) == C_BRICK)
  if (BLOCKS(c[0]) || BLOCKS(c[1]) || BLOCKS(c[SCREEN_W]) || BLOCKS(c[SCREEN_W + 1])) MOVE_NO;
  p->x = x;
  p->y = y;
  p->anim |= P_STEPPED;
#ifdef OWN_PREDICT
  return 1;                               /* (the step's sound: players_anim_step's or the prediction's) */
#else
  /* hook for walking animation (the original lost the direction here) */
  TONE(((uint16_t)((p->anim >> 1) + 2) << 8) | 0x0a, 14);
#endif
}

#ifdef OWN_PREDICT
/* Own-player prediction (display only; docs/net-timing.md): after a network
 * frame's logic, each local player alive is stepped on a copy of its
 * position and rhythm (pred_q, through move_player) over the pred_n frames
 * from pred_from whose keys this machine has sent and the others have not
 * agreed yet (pred_ring), against the walls as they are now; enemies, the
 * other players left out, of the coming bombs only ours shown (own_drop). When it ends elsewhere, only
 * the picture changes: the agreed figure's cells get back what was under them
 * (put_player_char kept it) where the figure still is, the figure is drawn at
 * the guess and its tile marked (the next frame's composite_frame restores
 * the map in both), and its drop pose loses its colour (it would go to the
 * agreed cells; OWN_FIRST: the pose comes with the key that drops the bomb). A wrong guess shows as a jump when the agreed frames arrive.
 * The Z80 has it in assembly (cpu/z80/loops.c, PLAT_ASM_PREDICT). */
#ifdef HOST
uint8_t pred_sx[MAX_PLAYERS], pred_sy[MAX_PLAYERS], pred_seen[MAX_PLAYERS];
#endif
uint8_t pred_from, pred_n;
#ifdef OWN_FIRST
uint8_t own_ok, own_again;
own_rec_t own_rec[MAX_PLAYERS];
#endif
#ifdef OWN_FIRST
/* A bomb of ours shown before its frame is agreed (display only; #180): the prediction meets a fire key it has sent,
 * the figure at drop_at: 1 and the bomb in the picture, under the figure, when place_bomb (bomb.c) would put one
 * there as things are now. It is drawn anew from the keys at every call, so one that does not come (its player dead,
 * the cell or the last record taken) is gone with the next picture. */
uint8_t drop_at[2];                       /* x, y */
static const uint8_t fig_off[4] = {0, 1, SCREEN_W, SCREEN_W + 1}, fig_add[4] = {0, 1, 16, 17};
NOINLINE static void drop_draw(void) {
  static uint8_t k, *c;
  c = draw_at(drop_at[0], drop_at[1]);
  for (k = 0; k < 4; k++)                 /* (another figure, fire: stay) */
    if (c[fig_off[k]] == C_SPACE) c[fig_off[k]] = (uint8_t)(C_BOMB_TILE + bomb_anim + fig_add[k]);
  mark_tile(drop_at[0], drop_at[1]);
}
#ifdef HOST
#pragma weak host_drop
void host_drop(uint8_t x, uint8_t y);     /* (a test's hook: netsim.c's bombs) */
#endif
NOINLINE uint8_t own_drop(void) {
  static uint8_t i;
  if (is_2x2_clear(map_at(drop_at[0], drop_at[1])) != C_SPACE) return 0;
  for (i = 0; i < BOMB_SLOTS; i++)
    if (bombs[i].state == BOMB_FREE) {
      drop_draw();
#ifdef HOST
      if (host_drop) host_drop(drop_at[0], drop_at[1]);
#endif
      return 1;
    }
  return 0;
}
/* the bombs dropped in the frame just played: in the map, in the picture only from the next frame on (draw_bombs comes
 * before place_bombs). Their keys are agreed, so not among those above: drawn here, or they would be gone for a frame. */
void own_dropped(void) {
  static uint8_t i;
  static bomb_t *b;
  for (i = 0, b = bombs; i < BOMB_SLOTS; i++, b++)
    if (b->state == BOMB_TICK1 && b->timer == 0) { drop_at[0] = b->x; drop_at[1] = b->y; drop_draw(); }
}
#endif

#ifndef PLAT_ASM_PREDICT
#ifdef OWN_FIRST
static own_rec_t *o;
NOINLINE static void fig_put(uint8_t in) {   /* the figure o in the picture, the cells under it kept; or out: back what
                                             was under it where the figure still is (not where another covers it) */
  static uint8_t k, code, *c;
  c = draw_at(o->x, o->y);
  for (k = 0; k < 4; k++) {
    code = (uint8_t)(o->code + fig_add[k]);
    if (in) { o->over[k] = c[fig_off[k]]; c[fig_off[k]] = code; }
    else if (c[fig_off[k]] == code)       /* (a bonus picked up in this frame, check_pickups: not back) */
      c[fig_off[k]] = (!bonus_present && (o->over[k] & 0xee) == C_BONUS_TILE) ? C_SPACE : o->over[k];
  }
}
#else
static void put4(uint8_t *c, uint8_t code, const uint8_t *u) {   /* the figure (u 0), or back what was under it
                                             where the figure still is (not where a player drawn later covers it) */
  static uint8_t k;
  static const uint8_t off[4] = {0, 1, SCREEN_W, SCREEN_W + 1}, add[4] = {0, 1, 16, 17};
  for (k = 0; k < 4; k++) {
    if (!u) c[off[k]] = (uint8_t)(code + add[k]);
    else if (c[off[k]] == (uint8_t)(code + add[k]))   /* (a bonus picked up in this frame, check_pickups: not back) */
      c[off[k]] = (!bonus_present && (u[k] & 0xee) == C_BONUS_TILE) ? C_SPACE : u[k];
  }
}
#endif

void predict_players(void) {
  static uint8_t i, k, t, n, bit, beat, pitch, *u;
  static player_t *p;
#ifdef OWN_FIRST
  static uint8_t fire, was;
#else
  if (!pred_n) return;                    /* nothing ahead (a run-ahead machine showing all it sent): the steps
                                             owed kept, as the assembly keeps them */
#endif
  for (i = 0, bit = 1, p = players, u = under; i < MAX_PLAYERS; i++, bit <<= 1, p++) {
    if (!p->active || p->life_lost) continue;
    u += 4;                               /* (this one's are u - 4: draw_players' order) */
    t = net_table[i];
    if ((t >> 2) != net_slot || p->state >= P_DYING) continue;
#ifdef OWN_FIRST
    o = &own_rec[i];
    if (!own_again) {                     /* where the agreed frame has it; own_again: where the last call left it */
      o->x = p->x; o->y = p->y;
      o->code = (player_flash & bit) ? p->tile_a : p->tile_b;   /* the code draw_player drew */
      memcpy(o->over, u - 4, 4);
    }
    fig_put(0);                           /* the figure out (its tile is marked: by draw_player, by the last call) */
    if (!own_again) own_dropped();
    fire = player_flash & bit;            /* (nothing ahead: the pose of the frame shown) */
    was = 0;
#endif
    pred_q.x = p->x; pred_q.y = p->y; pred_q.anim = p->anim;
    beat = tmr_player_anim.counter ? 2 : 0;   /* the next frame's beat (players_anim_step: every second frame) */
    for (n = 0, k = pred_from; k != (uint8_t)(pred_from + pred_n); k++) {
      pred_q.keys = pred_ring[k & (PRED_WIN - 1)][t & 3];
#ifdef OWN_FIRST
      if (!(pred_q.keys & KEY_SPACE)) fire = was = 0;   /* fire: the newest key's drop pose and its colour, with the bomb */
      else if (!was) {                    /* (was: the key before dropped one, so this is one read sent for two frames,
                                             the delay going up. One bomb: place_bomb refuses the second, a step on or
                                             not; after one that could not be dropped it tries again) */
        drop_at[0] = pred_q.x; drop_at[1] = pred_q.y; fire = was = own_drop();   /* (before the step) */
      }
#endif
      if (move_player(&pred_q) && PRED_UNHEARD(k)) {
        n++; pitch = pred_q.anim;         /* (the step's pitch: its frame's animation bit) */
#ifdef HOST
        if (n == pred_owed[i] + 1) host_pk = k;
#endif
      }
      pred_q.anim ^= beat; beat ^= 2;
    }
#ifdef OWN_FIRST
    if (!pred_n) ;                        /* nothing ahead (a run-ahead machine showing all it sent): the steps owed kept */
    else
#endif
    if (n > pred_owed[i]) {               /* a step more than sounded: the newest (one a frame: a delay raised by two
                                             catches up in the next), if the sound is free; else it waits a frame, or
                                             sounds when made */
      if (!PLAT_TONE_BUSY) {
#ifdef HOST
        k = pred_owed[i];
#endif
        pred_owed[i]++;
        HOST_OWED(i, k);
        step_tone(pitch);
      }
    } else {                              /* fewer: those past n will not come (a wrong guess), no sound again */
#ifdef HOST
      k = pred_owed[i];
#endif
      pred_owed[i] = n;
      HOST_OWED(i, k);
    }
#ifdef HOST
    pred_sx[i] = pred_q.x; pred_sy[i] = pred_q.y; pred_seen[i] = 1;
#endif
#ifdef OWN_FIRST
    k = (uint8_t)(pred_from + pred_n);    /* names the newest key: its pose in the picture before the wait and in the
                                             one after it, not in a later one that has sent nothing new (a run-ahead
                                             machine whose agreed frame stands, the delay going down) */
    if (o->blinked == k) fire = 0;
    else if (!own_again) o->blinked = fire ? k : (uint8_t)(k - 1);   /* (k - 1: none, also 256 frames on) */
    if (!own_again) { o->code = p->tile_b; player_flash &= (uint8_t)~bit; }   /* (an agreed drop's pose: shown with its key) */
    if (fire) { o->code = p->tile_a; player_flash |= bit; }
    if (fire || pred_q.x != o->x || pred_q.y != o->y) {
      pred_moved |= bit; pred_at[0][i] = pred_q.x; pred_at[1][i] = pred_q.y;   /* (the colours' cells: players_colours) */
    }
    o->x = pred_q.x; o->y = pred_q.y;
    fig_put(1);
#else
    if (pred_q.x == p->x && pred_q.y == p->y) continue;
#ifdef OWN_SHOWN
    pred_moved |= bit; pred_at[0][i] = pred_q.x; pred_at[1][i] = pred_q.y;   /* (the blink's cells: players_colours) */
#endif
    t = (player_flash & bit) ? p->tile_a : p->tile_b;   /* the code draw_player drew */
    player_flash &= (uint8_t)~bit;        /* (the drop pose's colour would go to the agreed cells: none) */
    put4(draw_at(p->x, p->y), t, u - 4);  /* (the agreed tile: marked by draw_player) */
    put4(draw_at(pred_q.x, pred_q.y), t, 0);
#endif
    mark_tile(pred_q.x, pred_q.y);
  }
}
#endif
#endif

/* Every frame: alive -> move (move_player keeps each player's rhythm).
 * Every 2nd frame: toggle the animation frame; dying -> step the death
 * animation (every 4th such frame) and raise life_lost at its end. */
void players_anim_step(void) {
  static uint8_t i, beat;
#ifdef OWN_PREDICT
  static uint8_t *o;
#endif
  static player_t *p;
  beat = tmr_player_anim.counter == 0;
  for (i = 0; i < MAX_PLAYERS; i++) {
    p = &players[i];
    if (!p->active) continue;
#ifdef OWN_PREDICT
    if (p->state < P_DYING && move_player(p) && !STEP_QUIET) {   /* the walking sound (the original lost the direction
                                                                   here), but for a step the prediction has sounded */
      o = &pred_owed[i];
      HOST_STEP(i, *o != 0);
      if (*o) --*o;
      else step_tone(p->anim);
    }
#else
    if (p->state < P_DYING) move_player(p);
#endif
    if (!beat) continue;
    p->anim ^= 2;
    if (p->state < P_DYING) continue;
    if (p->state == P_DEAD) { p->life_lost = 1; continue; }
    if (++p->death_tick < 4) continue;
    p->death_tick = 0;
    p->state++;
    TONE((uint16_t)p->state << 8, 32);
  }
}

/* On the EXIT tile: the stage is regenerated (no points). On the BONUS
 * tile: random 16..142 points (x10 on screen) and the bonus disappears. */
void check_pickups(void) {
  static uint8_t i;
  static player_t *p;
  for (i = 0; i < MAX_PLAYERS; i++) {
    p = &players[i];
    if (!p->active || p->state >= P_DYING) continue;
    if (exit_y == p->y && exit_x == p->x) {
      exit_present = 0;
      exit_touched = 1;
      return;
    }
    if (!bonus_present) continue;
    if (bonus_y != p->y || bonus_x != p->x) continue;
    bonus_present = 0;
    TONE(0x0100, 0x30);
    p->score += ((rnd() & 0x3f) << 1) | 0x10;
  }
}

/* closest alive player to (x,y); falls back to player 0 */
uint8_t nearest_player(uint8_t x, uint8_t y) {
  uint8_t i, best = 0;
  uint16_t best_d = 0xffff;
  for (i = 0; i < MAX_PLAYERS; i++) {
    player_t *p = &players[i];
    uint16_t d;
    if (!p->active || p->state >= P_DYING) continue;
    d = (p->x > x ? p->x - x : x - p->x) + (p->y > y ? p->y - y : y - p->y);
    if (d < best_d) { best_d = d; best = i; }
  }
  return best;
}

/* The item becomes visible once its brick is gone: both layers clear. */
void reveal_bonus(void) {
  if (bonus_revealed) return;
  if (is_2x2_clear(map_at(bonus_x, bonus_y)) != C_SPACE) return;
  if (is_2x2_clear(draw_at(bonus_x, bonus_y)) != C_SPACE) return;
  bonus_present = 1;
  bonus_revealed = 1;
}

void reveal_exit(void) {
  if (exit_revealed) return;
  if (is_2x2_clear(map_at(exit_x, exit_y)) != C_SPACE) return;
  if (is_2x2_clear(draw_at(exit_x, exit_y)) != C_SPACE) return;
  exit_present = 1;
  exit_revealed = 1;
  draw_exit();                        /* the original falls through into draw_exit */
}

/* fire on the item destroys it and queues an enemy spawn at that spot */
static void put_item_char(uint8_t *c, uint8_t code, uint8_t *present, uint8_t x, uint8_t y) {
  if (*c >= C_FIRE) {
    *present = 0;
    hit_x = x;
    hit_y = y;
    hit_pending = 1;
  }
  *c = code;
}

static void draw_item(uint8_t code, uint8_t *present, uint8_t x, uint8_t y) {
  uint8_t *c;
  if (!*present) return;
  c = draw_at(x, y);
  put_item_char(c, code, present, x, y);
  put_item_char(c + 1, code + 1, present, x, y);
  put_item_char(c + SCREEN_W, code + 16, present, x, y);
  put_item_char(c + SCREEN_W + 1, code + 17, present, x, y);
  mark_tile(x, y);
}

void draw_bonus(void) { draw_item(C_BONUS_TILE, &bonus_present, bonus_x, bonus_y); }
void draw_exit(void)  { draw_item(C_EXIT_TILE, &exit_present, exit_x, exit_y); }
