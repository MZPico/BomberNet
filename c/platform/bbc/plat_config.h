/* BBC Master 128, Mode 2 in shadow RAM (docs/port-bbc.md). */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#define PLAT_ROWS 25            /* the CRTC cut to the game's 25 character rows */
#define PLAT_JOY_TYPES 2
#define JOY_BBC 1               /* the analogue port's two sticks, read as digital */
#define PLAT_ASM_COMPOSITE 1    /* cpu/6502/loops.s */
#define PLAT_ASM_MARK 1         /* mark_tile, mark_blast, mark_rows in cpu/6502/loops.s */
#define NET_PLATFORM "bbc-master"   /* the relay's statistics: &pf= (docs/net-protocol.md) */
extern volatile uint8_t bbc_ticks;
#define PLAT_CLOCK bbc_ticks    /* +1 every TV frame (bbc.s): the match's silence (core/netplay.c) */
#define PLAT_CLOCK_QUARTER 12
#endif
