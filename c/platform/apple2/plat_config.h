/* Apple IIe 64 KB (enhanced IIe, IIc, IIgs), hi-res (docs/port-apple2.md). */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#include <stdint.h>
#define PLAT_ROWS 24            /* hi-res is 192 lines, 24 rows: the status line over the bottom wall (the flush) */
#define PLAT_JOY_TYPES 2
#define JOY_APPLE 1             /* the game port: joystick 1 (paddles 0, 1), joystick 2 (2, 3) through a splitter */
#define PLAT_ASM_COMPOSITE 1    /* cpu/6502/loops.s */
#define PLAT_ASM_MARK 1         /* mark_tile, mark_blast, mark_rows in cpu/6502/loops.s */
#define PLAT_ASM_HASH 1         /* hash_run in cpu/6502/loops.s, polling the vertical blank (CPU_POLL) */
#define PLAT_OWN_HOLD 1         /* input_hold in plat_apple2.c: the paddles read there, in the wait */
#define NET_PLATFORM "apple2"   /* the relay's statistics: &pf= (docs/net-protocol.md) */
extern volatile uint8_t a2_ticks;   /* apple2.s: +1 at every vertical blank seen (polled) */
#define PLAT_CLOCK a2_ticks     /* the match's silence (core/netplay.c) */
extern uint8_t a2_ntsc;         /* 60 Hz (plat_apple2.c) */
#define PLAT_CLOCK_QUARTER (a2_ntsc ? 15 : 12)
extern uint8_t a2_tone_played;  /* the speaker: the first tone of a game frame only (plat_apple2.c) */
#define PLAT_TONE_BUSY a2_tone_played
#define PLAT_NO_OWN_FIRST 1     /* no room for it in the network build, and at 1 MHz it is seldom the one that waits (core/game.h) */
#define PLAT_NO_LOCAL_BAR 1     /* nor for the lobby's bar moved here: it moves with the relay's lines (core/bomber.c lb_press) */
#endif
