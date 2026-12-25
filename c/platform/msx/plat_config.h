/* MSX1 with 64 KB, an MSX-DOS program: TMS9918 SCREEN 2, the PSG (docs/port-msx.md). */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#include "cpu.h"               /* ASM_ARGS */
#define PLAT_ROWS 24            /* 192 lines: the status line on top of the bottom wall, as on the Spectrum */
#define PLAT_JOY_TYPES 2
#define JOY_MSX 1               /* the two joystick ports, read through the PSG */
#define PLAT_ASM_COMPOSITE 1    /* cpu/z80/loops.c */
#define PLAT_ASM_HASH 1
#define PLAT_ASM_TEXT 1         /* print_string, hud_text, title_text* in cpu/z80/loops.c */
#define PLAT_ASM_HOLD 1         /* input_hold in cpu/z80/loops.c */
#define PLAT_ASM_MARK 1         /* mark_tile, mark_blast, mark_rows in cpu/z80/loops.c */
#define PLAT_ASM_PREDICT 1      /* predict_players in cpu/z80/loops.c */
#define NET_PLATFORM "msx"      /* the relay's statistics: &pf= (docs/net-protocol.md) */
extern uint16_t msx_ticks_10s;  /* TV frames in 10 s: 500, or 600 at 60 Hz (plat_msx.c) */
#define PLAT_CLOCK16 (*(volatile uint16_t *)0xfc9e)   /* JIFFY, the BIOS's: +1 every VDP interrupt (core/netplay.c) */
#define PLAT_CLOCK16_10S msx_ticks_10s
void plat_tones_due(void);      /* the PSG's tones whose time is up: off (plat_msx.c); */
#define PLAT_TONES_DUE() plat_tones_due()   /* the network's waits too (core/platform.h) */
#endif
