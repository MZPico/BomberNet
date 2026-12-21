/* Sharp MZ-700 / MZ-800 (MZ-700 mode). */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#include "cpu.h"               /* ASM_ARGS */
#define PLAT_ROWS 25            /* text rows: the status line has its own row */
#define PLAT_JOY_TYPES 3
#define JOY_800  1              /* MZ-800/MZ-1500 digital sticks on ports F0h/F1h */
#define JOY_1X03 2              /* MZ-700 (and MZ-1500) analogue MZ-1X03 on E008h, timed at VBLK */
#define PLAT_ASM_COMPOSITE 1    /* composite_map and hash_run are assembly (plat_mz.c) */
#define PLAT_ASM_HASH 1
#define PLAT_ASM_TEXT 1         /* print_string, hud_text, title_text* in cpu/z80/loops.c */
#define PLAT_ASM_HOLD 1         /* input_hold in cpu/z80/loops.c */
#define PLAT_ASM_MARK 1         /* mark_tile, mark_blast, mark_rows in cpu/z80/loops.c */
#define PLAT_ASM_PREDICT 1      /* predict_players in cpu/z80/loops.c */
#define PLAT_TONE_BUSY_VAR mz_tone_on
#define PLAT_TONE_BUSY_AT _mz_tone_on   /* one tone generator, a new tone cuts: the prediction's step waits (loops.c) */
void plat_tones_due(void);      /* a tone sounded long enough: off (plat_mz.c); */
#define PLAT_TONES_DUE() plat_tones_due()   /* the network's waits too (core/platform.h) */
uint8_t mz_clock(void);         /* the 8253's counter 1 (down, 15611 Hz): its high byte, upwards, about 60
                                   a second (plat_mz.c): the match's silence (core/netplay.c) */
#define PLAT_CLOCK mz_clock()
#define PLAT_CLOCK_QUARTER 15
#endif
