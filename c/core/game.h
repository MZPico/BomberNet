/*
 * BomberNet core - C port of the Sharp MZ-700 game (see ../../bomber.asm for the
 * original). Shared types, constants and globals. Nothing here depends on a
 * machine: see platform.h for what a port provides, netdev.h for the network.
 *
 * Conventions kept from the original:
 *   - every screen cell holds a "logical code" (see docs/original.md, Logical code map),
 *     translated to display code + attribute only when flushed to VRAM;
 *   - coordinates are (x = column 0..39, y = row 0..24); sprites are 2x2 chars;
 *   - two layers: map_layer (persistent stage) and draw_buf (the frame's picture:
 *     the map with the figures over it, brought up to date every frame).
 */
#ifndef GAME_H
#define GAME_H

#include <stdint.h>
#include "platform.h"
#include "netdev.h"

#define SCREEN_W 40
#define SCREEN_H 25
#define SCREEN_CELLS (SCREEN_W * SCREEN_H)
#define HUD_ROW 24

/* logical codes */
#define C_SPACE      0x20
#define C_COLON      0x21
#define C_BONUS_TILE 0x0a
#define C_EXIT_TILE  0x0e
#define C_BOMB_TILE  0x60
#define C_BRICK      0x80   /* 0x80..0x87 burning stages, 0x88 => gone */
#define C_WALL       0x88
#define C_PILLAR     0x89
#define C_PLAYER_A   0x8a
#define C_PLAYER_B   0x8c
#define C_LIVES_ICON 0x90
#define C_ENEMY_ICON 0x91
#define C_HUD_P      0x92   /* HUD letters P L M A Y D H I at 92h..99h (game_table) */
#define C_HUD_L      0x93
#define C_HUD_S      0x10   /* original HUD glyphs: S C O R E B O N U S, T=30h G=31h */
#define C_HUD_T      0x30
#define C_BOX_H      0x0c   /* message frame: horizontal, vertical, corners */
#define C_BOX_V      0x0d
#define C_BOX_TL     0x1c
#define C_BOX_TR     0x1d
#define C_PLAYER_DIGIT(i) (player_digit_codes[i])   /* coloured '1'..'4' */
#define C_BOX_BL     0xac
#define C_BOX_BR     0xad
#define C_ENEMY_BASE 0xc0   /* + type*4 + anim */
#define C_FIRE       0xe0   /* >= 0xe0 is fire */

/* enemy record */
#define ENEMY_SLOTS 8
#define ENEMY_FREE  0
#define ENEMY_ALIVE 1
#define ENEMY_DYING 2       /* 2..9 animation, 10 => freed */

typedef struct {
  uint8_t state;
  uint8_t x, y;
  uint8_t type;       /* 0..3, sprite colour and behaviour */
  uint8_t countdown;  /* reloaded from enemy_period */
  uint8_t dir;        /* 0 left, 1 right, 2 up, 3 down */
} enemy_t;

/* bomb record */
#define BOMB_SLOTS   8
#define BOMB_FREE    0
#define BOMB_TICK1   1      /* 1..4 ticking */
#define BOMB_EXPLODE 5      /* 5..12 explosion phases */
#define BOMB_ERASE   13
#define BOMB_END     14

typedef struct {
  uint8_t state;
  uint8_t x, y;
  uint8_t timer;
  uint8_t owner;      /* player index, for kill credit */
} bomb_t;

/* frame timers: counter wraps to 0 on reaching period */
typedef struct {
  uint8_t counter;
  uint8_t period;
} ftimer_t;

/* player states */
#define P_STAND0 0
#define P_STAND1 1
#define P_WALK   2          /* 2..5 unused walking frames (kept for features) */
#define P_DYING  6          /* 6..13 */
#define P_DEAD   13
#define P_STEPPED 1         /* in player_t.anim: stepped in the frame before (move_player) */

/* input sources */
#define INPUT_NONE  0
#define INPUT_KBD_A 1       /* cursor keys + SPACE */
#define INPUT_KBD_B 2       /* second key set (phase 1) */
#define INPUT_JOY1  3
#define INPUT_JOY2  4
#define INPUT_NET   5

#define MAX_PLAYERS 4

/* game modes */
#define GAME_COOP 0
#define GAME_DM   1         /* deathmatch: no enemies, last one standing */
#define DM_ROUNDS_TO_WIN 3

typedef struct {
  uint8_t active;      /* takes part in the match */
  uint8_t input;       /* INPUT_* */
  uint8_t keys;        /* key mask sampled this frame (the only input the logic sees) */
  uint8_t x, y;
  uint8_t state;       /* P_* */
  uint8_t anim;        /* 0/2, + P_STEPPED */
  uint8_t death_tick;  /* per-player death animation counter */
  uint8_t life_lost;   /* death animation finished */
  uint8_t lives;
  uint16_t score;
  uint8_t tile_a, tile_b;   /* standing frames: logical tile codes */
  uint8_t kills;       /* deathmatch: kills this round */
  uint8_t wins;        /* deathmatch: rounds won */
} player_t;

/* ---- globals (game.c) ---- */
extern const uint8_t player_digit_codes[MAX_PLAYERS];
extern player_t players[MAX_PLAYERS];
extern uint8_t player_count;
extern uint8_t menu_players;              /* chosen on the title screen */
extern uint8_t menu_inputs[MAX_PLAYERS];  /* INPUT_* per player, chosen on the title screen */
extern uint8_t menu_mode, game_mode;      /* GAME_COOP / GAME_DM */
extern uint16_t hi_score, time_left;
extern uint8_t stage;
extern uint8_t enemies_left, enemy_period;
extern uint8_t stage_cleared, exit_touched, timeout_flag;
extern uint8_t hit_pending, hit_spawned, hit_x, hit_y;
extern uint8_t bonus_x, bonus_y, bonus_present, bonus_revealed;
extern uint8_t exit_x, exit_y, exit_present, exit_revealed;
extern uint8_t enemy_anim, bomb_anim;
extern enemy_t enemies[ENEMY_SLOTS];
extern bomb_t bombs[BOMB_SLOTS];
extern ftimer_t tmr_player_anim, tmr_enemy_die, tmr_enemy_move, tmr_time;

/* ---- video.c ---- */
extern uint8_t draw_buf[SCREEN_CELLS];
extern uint8_t map_layer[SCREEN_CELLS];
extern uint8_t shadow_vram[SCREEN_CELLS];
extern uint8_t title_mode;   /* 1: flush translates through title_table (all 256 codes) */

extern const uint16_t row_off[SCREEN_H];   /* y * 40 */
#ifdef HOST
uint8_t *draw_at(uint8_t x, uint8_t y);       /* bounds-checked on the host */
uint8_t *map_at(uint8_t x, uint8_t y);
#else
#define draw_at(x, y) (draw_buf + row_off[(y)] + (x))
#define map_at(x, y)  (map_layer + row_off[(y)] + (x))
#endif
void put_tile(uint8_t *p, uint8_t code);      /* code, code+1 / code+16, code+17 */
void fill_2x2(uint8_t *p, uint8_t code);
uint8_t is_2x2_clear(const uint8_t *p);       /* returns 0x20 or the blocking code */
void print_string(uint8_t *p, const char *s) ASM_ARGS;
void print_num2(uint8_t *p, uint8_t v) ASM_ARGS;
void print_num5(uint8_t *p, uint16_t v) ASM_ARGS;       /* 5 digits + fixed trailing 0 */
void print_num4(uint8_t *p, uint16_t v) ASM_ARGS;       /* 4 digits + fixed trailing 0 (compact HUD) */
void hud_text(uint8_t *p, const char *s) ASM_ARGS;      /* ASCII A-Z/0-9/space -> game-mode glyphs */
void title_text(uint8_t *p, const char *s) ASM_ARGS;    /* ASCII -> title-mode codes (digits, '-', letters) */
void title_text_hl(uint8_t *p, const char *s) ASM_ARGS;
void title_text_dim(uint8_t *p, const char *s) ASM_ARGS;   /* greyed-out (blue) */ /* same, letters in yellow (hl_letters) */
void title_text_inv(uint8_t *p, const char *s) ASM_ARGS;   /* inverse video: the lobby's highlighted rows */
#define T_INV_SPACE 0xa9                                /* its space: the bar */
/* title-mode box glyphs (title_table) */
#define T_BOX_H  0x0c
#define T_BOX_TL 0x10
#define T_BOX_TR 0x11
#define T_BOX_BL 0x12
#define T_BOX_BR 0x13
#define T_BOX_V  0x15
#define T_ARR_DOWN 0x21
#define T_ARR_UP   0x22
#define T_ARR_RIGHT 0x23
#define T_ARR_LEFT  0x24
void clear_map(void);
void clear_buffers(void);
extern uint8_t screen_cleared;       /* 1 after clear_buffers until a platform's flush takes note */
extern uint8_t screen_gen;           /* + 1 at every clear_buffers */

/* What a game frame changed, by groups of four cells: bit k of a row's
 * word is the row's cells 4k..4k+3 (k 0..9), rows 0-23. Whatever writes
 * into map_layer or, in a game, into draw_buf marks the cells' groups in
 * .map: draw_buf there differs from the map. composite_frame copies those
 * groups only and moves their bits to .scr: draw_buf there differs from
 * the screen. So a flush need compare only the groups of .map | .scr, and
 * clears .scr (one that compares everything may leave it). */
#if defined(HOST) && !defined(DIRTY_CHECK)
#define DIRTY_CHECK 1                        /* the host simulator checks the marks (video.c) */
#endif
/* A machine short of memory and not of time builds without the marks
 * (PLAT_FULL_FRAME, the Atari): composite_frame copies the whole playfield,
 * the status line is drawn every frame, the flush compares all of it. */
#ifdef PLAT_FULL_FRAME
#define mark_tile(x, y) ((void)0)
#define mark_blast(x, y) ((void)0)
#define mark_rows(y, n, bits) ((void)0)
#define dirty_all() ((void)0)
#define dirty_settle() ((void)0)
#define composite_frame composite_full       /* (cpu/6502/loops.s has both) */
void composite_full(void);
#else
#define DIRTY_ROW 0x3ff                      /* all ten groups of a row */
typedef struct { uint16_t map, scr; } dirty_t;   /* (4 bytes: the assembly reads them) */
extern dirty_t dirty[HUD_ROW];
extern const uint16_t grp_bit[SCREEN_W / 4 + 1];   /* bit of group k (k 10: none) */
extern const uint16_t grp_span[SCREEN_W / 4 - 1];  /* bits of groups k..k+3 (of those there are) */
void mark_tile(uint8_t x, uint8_t y) ASM_ARGS;   /* the 2x2 tile at x, y (rows 0-22) */
void mark_blast(uint8_t x, uint8_t y) ASM_ARGS;  /* what an explosion at x, y can change (bomb.c) */
void mark_rows(uint8_t y, uint8_t n, uint16_t bits) ASM_ARGS;   /* these groups of n rows from y (rows 0-23 only:
                                                                    row 24, which fire reaches, is the status line's) */
void dirty_all(void);                        /* everything (clear_buffers, clear_map, a restored state) */
void dirty_settle(void);                     /* draw_buf's playfield is the map: the marks to .scr */
#endif
#ifdef DIRTY_CHECK
void dirty_check_flush(void);                /* the host's check of the marks, before its flush */
#endif

/* ---- input.c ---- */
void input_poll(void);                        /* sample every active player's source into .keys */
uint8_t players_alive(void);                  /* active players with state < P_DYING */
uint8_t players_finished(void);               /* 1 when no active player is still alive or dying */

/* ---- determinism (game.c) ----
 * The simulation is a pure function of (match_seed, per-frame input vector).
 * state_hash covers every variable the logic depends on; it is recomputed at
 * the end of each frame when hash_period != 0 and frame_no % hash_period == 0.
 * With replay_active the input vector comes from replay_keys[] instead of the
 * hardware (host replay, emulator harness, and later the network). */
extern uint16_t match_seed;               /* seeds the RNG at run_game */
extern uint16_t frame_no;                 /* game frames since run_game */
extern uint16_t state_hash;
extern uint8_t hash_period;               /* 0 = never hash */
extern uint8_t replay_active;
extern uint8_t replay_keys[MAX_PLAYERS];
void rng_seed(uint16_t seed);
void compute_state_hash(void);       /* full hash now (match start) */
void hash_frame_step(void);          /* per frame: slice of the map, or the hash frame */
extern uint16_t hh;                  /* hash state, for hash_run (platform.h) */
extern const uint8_t *hash_ptr;
extern uint16_t hash_n;

/* ---- network match (netplay.c) ----
 * Lockstep: every input_poll is one step; the local player's keys are sent
 * for step N+NET_DELAY and the step's input vector is awaited from the
 * device, then copied into players[].keys like a replay. */
#define FRAME_MS 60             /* one game frame on every platform: three 50 Hz TV frames */
#ifndef BUILD_ID                 /* (the tests may build another, an old one's) */
#define BUILD_ID  0x0801          /* bump on any change of the simulation or protocol (0x0700: the lasting rooms' lobby; 0x0800: the gone marker, a step on the key's first frame; 0x0801: a match places its players as a fresh machine does, #104, so an rc2 machine with a history is told to update) */
#endif
#define NET_OFF   0
#define NET_HOST  1
#define NET_JOIN  2
#define NET_DELAY_MIN 1      /* input delay in frames: measured by the relay in the lobby, sent in SETUP */
#define NET_DELAY_START 3    /* until the first round trip is measured */
#define NET_DELAY_MAX 8
extern uint8_t net_delay;         /* frames between a key press and its step; the relay sets it from the lobby round trips */
extern uint8_t menu_net;          /* NET_OFF / NET_HOST / NET_JOIN (title) */
extern uint8_t net_active;        /* a lockstep match is running */
extern uint8_t net_slot, net_slots, net_waiting;   /* net_slots: the room's (the card reads that many slots' input) */
extern uint8_t net_abort;         /* 0 none, else NETST_INROOM (the relay ended the match) / NETST_DESYNC /
                                     NETST_DROPPED / NET_ABORT_LOST / NET_ABORT_FAIL / NET_ABORT_BREAK; also the
                                     reason a BYE gives the relay (docs/net-protocol.md, "Diagnostics") */
#define NET_ABORT_BREAK 7          /* BREAK pressed: a forfeit */
#define NET_ABORT_NOLINK 8         /* the device has no link: CONNECTION LOST, no BYE (nothing would carry it) */
extern uint8_t net_brk_ok;        /* BREAK seen released since the match began: only then it counts */
#define NET_ABORT_LOST  9          /* no frame for 10 s, or the device lost its link: CONNECTION LOST */
#define NET_ABORT_FAIL  10         /* a NET command failed (its code in net_err): CONNECTION LOST too */
extern uint8_t net_err;           /* the match's device error: the failed command's code, else the device's last */
extern char net_code[5];
uint8_t input_read(uint8_t source);
uint8_t input_now(uint8_t source) ASM_ARGS;  /* the source's keys down now (input_read: and those held); called by cpu/z80 input_hold */
extern uint8_t input_held[INPUT_NET + 1];    /* per source: the keys newly down in the frame's wait (input_hold) */
extern uint8_t input_last[INPUT_NET + 1];    /* per source: the keys down at its last input_read */
void net_match_start(void);                  /* prime the first net_delay steps */
/* Seats: player p is played on device slot net_table[p] >> 2, local player
 * (net_table[p] & 3) there; 0xff = no seat. The relay deals the slots and
 * seats the players for each match, and sends the table in SETUP. */
extern uint8_t net_table[MAX_PLAYERS];
extern uint8_t net_total;                    /* players in the match (SETUP) */
extern uint8_t menu_local;                   /* local players on this device in a network game (1..3) */
void net_lockstep_poll(void);                /* one step: fills players[].keys */

/* ---- util ---- */
uint8_t rnd(void);
void tick_timer(ftimer_t *t);
void tick_timers(void);
void present_frame(void);                     /* the picture to the screen, then the wait for the frame's tick */

/* ---- frames (bomber.c) ---- */
void sim_frame_begin(void);                   /* a simulated frame's start: the timers, the status line, the map into the draw buffer */
#ifdef PLAT_RUNAHEAD
void frame_logic(uint8_t guessed);            /* the rest of a frame after its keys; guessed: not counted, not hashed */
#endif
uint8_t frame_ends(void);                     /* the stage or the round is over in the state as it is */

/* ---- run-ahead (docs/rollback-plan.md): a fast machine shows a frame ahead of the agreed one ---- */
#ifdef PLAT_RUNAHEAD
extern uint8_t sim_quiet;                     /* a frame simulated again, or guessed and not shown: no tones, no blink */
extern uint8_t sim_guessed;                   /* the live state is a guess; the snapshot holds the agreed frame */
#define TONE(code, len) (sim_quiet ? (void)0 : plat_tone(code, len))
void snap_save(void);                         /* the simulation's state, the agreed frame's */
void snap_restore(void);
#ifdef PLAT_SNAP_BANK                          /* the snapshot in a RAM bank (the 128K, platform/zx/snap_bank.c) */
typedef struct { const void *p; uint16_t n; } snap_part_t;
extern const snap_part_t snap_parts[];        /* what it holds: address and size, up to a size of 0 */
void snap_bank_save(void);                    /* the parts into the bank */
void snap_bank_restore(void);                 /* and back */
#else
const uint8_t *snap_map(void);                /* the agreed frame's map (the live one when nothing is guessed) */
#endif
uint8_t net_runahead_step(void);              /* a frame of a network match on this machine: 1 when it did it all */
extern uint8_t net_runahead_cap;              /* the lead allowed at most (a switch; 0: plain lockstep) */
uint8_t net_runahead_lead(void);              /* frames the screen is ahead of the agreed one (the tests) */
#else
#define TONE plat_tone
#endif

/* ---- own-player prediction (player.c, netplay.c): a lockstep machine draws
 * its own players' figures where its sent keys will take them (display only).
 * A machine with the run-ahead predicts past the frame it shows, from the
 * run-ahead's own keys; PLAT_NO_PREDICT: none. */
#if !defined(PLAT_NO_PREDICT) && !defined(OWN_PREDICT)
#define OWN_PREDICT 1
#endif
#ifdef OWN_PREDICT
#ifdef PLAT_RUNAHEAD
#define PRED_WIN 16                           /* netplay.c's own_keys */
#define pred_ring own_keys
#elif defined(PLAT_NO_OWN_FIRST) || defined(PLAT_FULL_FRAME)
#define PRED_WIN 8                            /* NET_DELAY_MAX frames ahead at most */
#else
#define PRED_WIN 16                           /* one more in own_first (before the wait), and a power of two */
#endif
extern uint8_t pred_ring[PRED_WIN][4];        /* our keys sent, by frame & (PRED_WIN - 1) (NET_BYTES each) */
extern uint8_t pred_from, pred_n;            /* predict_players: the frames to apply, from pred_from (its low byte) */
#define OWN_SHOWN 1
extern uint8_t pred_moved;                    /* predict_players: a bit per figure it drew elsewhere, at pred_at; */
extern uint8_t pred_at[2][MAX_PLAYERS];       /* x, then y (players_colours clears the bits: the blink's cells; a platform
                                                 with sprites for the figures puts its sprite there, PLAT_PLAYER_SPRITES) */
void predict_players(void);                   /* the local figures after pred_n more frames */
/* OWN_FIRST: a match's frame that has to wait for the others' keys shows the step of the key it has just sent before it
 * waits (own_first, netplay.c): the last picture is still in draw_buf, and only our figures move in it. */
#if !defined(PLAT_FULL_FRAME) && !defined(PLAT_PLAYER_SPRITES) && !defined(PLAT_NO_OWN_FIRST)   /* (cells to move, and marks) */
#define OWN_FIRST 1
extern uint8_t pred_was;                      /* pred_moved of the picture shown (players_colours) */
extern uint8_t own_ok;                        /* draw_buf holds the picture net_predict finished: own_first may move our figures in it */
extern uint8_t own_again;                     /* predict_players: 1 from own_first, from where the figures are shown */
extern uint8_t drop_at[2];                    /* own_drop: where the prediction meets a fire key */
uint8_t own_drop(void);                       /* 1: our bomb there shown ahead of its frame (player.c) */
void own_dropped(void);                       /* the bombs of the frame just played, into its picture */
typedef struct { uint8_t x, y, code, over[4], blinked; } own_rec_t;   /* (8 bytes: the assembly's too) */
extern own_rec_t own_rec[MAX_PLAYERS];        /* where a figure of ours is shown, the code it is shown with, the cells under it;
                                                 blinked: a drop pose shown before the wait, not again after it */
extern uint8_t hud_line[SCREEN_W];             /* the status line as it is shown (bomber.c) */
extern uint8_t flush_again;                   /* 1 in own_first's flush: not a frame's (the tests that count the flushes) */
#ifndef PLAT_SHOW_NOW                         /* own_first's picture to the screen at once, where only the frame sync does it */
#define PLAT_SHOW_NOW()
#endif
#endif
#ifndef PLAT_ASM_PREDICT
uint8_t pred_span(uint16_t to, uint16_t at);  /* frames to - at, 0 when at >= to, at most PRED_WIN (netplay.c) */
#endif
#ifdef HOST
int host_predspan_test(void);                 /* pred_span at its edges (netplay.c): 0 when right */
#endif
#ifdef PLAT_ASM_PREDICT
#define net_predict predict_players           /* (the assembly one takes the frames from netplay.c itself) */
#else
void net_predict(void);                       /* after a network frame's logic: predict_players over what is sent */
#endif
#endif

/* ---- map.c ---- */
void map_walls(void);                          /* outer wall + pillars into map_layer */
void generate_map(void);                       /* also places the active players */
void map_match_start(void);          /* every match: the stage generator's player cells as on a fresh machine */
void cell_to_screen(uint8_t *gx, uint8_t *gy);

/* ---- enemy.c ---- */
void clear_enemies(void);
void spawn_enemies(void);
void enemy_ai(void);
void draw_enemies(void);
void spawn_from_hit(void);

/* ---- bomb.c ---- */
void clear_bombs(void);
void place_bombs(void);
uint8_t bomb_owner_near(uint8_t x, uint8_t y);  /* owner of the closest exploding bomb */
void update_bombs(void);
void draw_bombs(void);

/* ---- player.c ---- */
void players_setup(uint8_t count);            /* activate players 0..count-1 with default inputs */
void players_stage_reset(void);               /* standing, alive, at their start positions */
void player_killed(player_t *p);              /* deathmatch credit when a player starts dying */
extern uint8_t player_flash;              /* (player.c) the drop poses in the picture, a bit per player */
void players_colours(void);              /* after flush: dying sprites keep the player colour */
void hud_colours(void);                       /* after flush: each player's lives in the player colour */
/* The own figures in a network match (display only: not hashed, not in the
 * snapshot, nothing sent): OWN(i), player i is played on this machine
 * (never in a local game); own_blink counts down the frames of the blink at
 * a round's (a stage's) start: those figures in PLAYER_FLASH's colour, four
 * frames on, four off (players_colours); their entries on the status line
 * in their colours for the whole match (plat_hud_own). */
#define OWN_BLINK_FRAMES 41           /* 2.4 s: five blinks of 4 frames, 4 apart (players_colours); the first frame
                                         after stage_start is off: its picture has no figures yet */
extern uint8_t own_blink;
#ifdef HOST
extern uint8_t host_own;                      /* (player.c) a replay's players taken as this machine's (sim.c SIM_OWN) */
#define OWN(i) (host_own ? host_own >> (i) & 1 : net_active && net_table[i] >> 2 == net_slot)
#elif defined(OWN_TEST)                       /* a test build's (-DOWN_TEST=1): these players taken as this machine's
                                                 in every game, a replay's too (its pictures: tools/atari_test.py) */
#define OWN(i) (OWN_TEST >> (i) & 1)
#else
#define OWN(i) (net_active && net_table[i] >> 2 == net_slot)
#endif
void draw_players(void);
void players_anim_step(void);
void check_pickups(void);
uint8_t nearest_player(uint8_t x, uint8_t y);  /* index of the closest alive player */
void reveal_bonus(void);
void reveal_exit(void);
void draw_bonus(void);
void draw_exit(void);

#endif
