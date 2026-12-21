/* Amstrad CPC 464/664/6128, Mode 1. */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#include "cpu.h"               /* ASM_ARGS */
#define PLAT_ROWS 25            /* 40 x 25 cells of 8 x 8 pixels: the status line has its own row */
#define PLAT_JOY_TYPES 2
#define JOY_CPC 1               /* the joystick port (matrix line 9), a second stick on line 6 through a splitter */
#define PLAT_ASM_COMPOSITE 1    /* cpu/z80/loops.c */
#define PLAT_ASM_HASH 1
#define CPU_ASM_NETLINE 1       /* the input lines of common/netdev_soft.c in cpu/z80/netline.c
                                   (unused with NET_BINARY_INPUT) */
#define NET_BINARY_INPUT 1      /* input lines as binary messages (the relay's bin=1): about 7 bytes, not 50 */
#define PLAT_ASM_TEXT 1         /* print_string, hud_text, title_text* in cpu/z80/loops.c */
#define PLAT_ASM_HOLD 1         /* input_hold in cpu/z80/loops.c */
#define PLAT_ASM_MARK 1         /* mark_tile, mark_blast, mark_rows in cpu/z80/loops.c */
#define PLAT_ASM_PREDICT 1      /* predict_players in cpu/z80/loops.c */
#define NET_PLATFORM "amstrad-cpc"   /* the relay's statistics: &pf= (docs/net-protocol.md) */
extern volatile uint8_t cpc_ticks;
#define PLAT_CLOCK cpc_ticks    /* 300 a second (plat_cpc.c): the match's silence (core/netplay.c) */
#define PLAT_CLOCK_QUARTER 75
void plat_tones_due(void);      /* the AY's tones whose time is up: off (plat_cpc.c); */
#define PLAT_TONES_DUE() plat_tones_due()   /* the network's waits too (core/platform.h) */
#endif
