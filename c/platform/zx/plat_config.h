/* ZX Spectrum 48K. */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#include "cpu.h"               /* ASM_ARGS */
#define PLAT_NET_NO_ADAPT 1     /* as the host it keeps the lobby's delay (core/netplay.c): no room for the rest */
#define PLAT_ROWS 24            /* the status line is shown on top of the bottom wall */
#define PLAT_JOY_TYPES 4        /* what INPUT_JOY1 is; the Sinclair sticks are key sets */
#define JOY_KEMPSTON 1          /* port 1Fh */
#define JOY_FULLER   2          /* port 7Fh */
#define JOY_CURSOR   3          /* Cursor / Protek / AGF: keys 5 6 7 8 and 0 */
#define PLAT_ASM_COMPOSITE 1    /* cpu/z80/loops.c */
#define PLAT_ASM_HASH 1
#define CPU_ASM_NETLINE 1       /* the input lines of common/netdev_soft.c in cpu/z80/netline.c
                                   (unused with NET_BINARY_INPUT) */
#define NET_BINARY_INPUT 1      /* input lines as binary messages (the relay's bin=1): about 7 bytes, not 50 */
#define PLAT_ASM_TEXT 1         /* print_string, hud_text, title_text* in cpu/z80/loops.c */
#define PLAT_ASM_HOLD 1         /* input_hold in cpu/z80/loops.c */
#define PLAT_HOLD_BREAK 1       /* ... which drops the SPACE of BREAK (CAPS SHIFT + SPACE) */
#define PLAT_ASM_MARK 1         /* mark_tile, mark_blast, mark_rows in cpu/z80/loops.c */
#define PLAT_ASM_PREDICT 1      /* predict_players in cpu/z80/loops.c */
#ifdef ZX128                    /* the relay's statistics: &pf= (docs/net-protocol.md) */
#define NET_PLATFORM_AT 0x5daa  /* bank 6 writes "&pf=element-zx-128k" or "&pf=zx-spectrum-next" there */
#define PLAT_RUNAHEAD 1         /* a frame ahead of the agreed one in a match (docs/rollback-plan.md): only on a
                                   Next or an eLeMeNt that bank 6 found and set to turbo (ZX128_TURBO_AT, tcp_bank6.c);
                                   at 3.5 MHz the lead stays 0 */
#define ZX128_TURBO_AT 0x5dbf   /* bank 6 writes bit 0 there when it set the CPU to 14 MHz or more, bit 1 on a
                                   Next (plat_zx.c then reads its video rate at every frame), else 0 (plat_init) */
extern uint16_t zx_ticks_10s;   /* TV frames in 10 s: 500, or more on a Next at 60 Hz or VGA 2 to 6 (plat_zx.c) */
void plat_tones_due(void);      /* the AY's tones whose time is up: off (plat_zx.c); */
#define PLAT_TONES_DUE() plat_tones_due()   /* the network's waits too (core/platform.h) */
#define PLAT_SNAP_BANK 4        /* the snapshot of the run-ahead in RAM bank 4, not in the program (snap_bank.c):
                                   about 1.2 KB of code and variables less above C000h */
#else
#define NET_PLATFORM "zx-spectrum-48k"
#define PLAT_TONE_BUSY_VAR tone_played
#define PLAT_TONE_BUSY_AT _tone_played   /* the beeper: the first tone of a game frame only (plat_zx.c); the prediction's
                                            step waits (loops.c) */
#endif
#define PLAT_CLOCK16 (*(volatile uint16_t *)0x5c78)   /* FRAMES, the ROM's, a TV frame each: the match's silence (core/netplay.c) */
#ifdef ZX128
#define PLAT_CLOCK16_10S zx_ticks_10s
#else
#define PLAT_CLOCK16_10S 500
#endif
#endif
