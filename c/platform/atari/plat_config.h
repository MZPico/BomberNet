/* Atari 800XL/130XE (64 KB), the screen of design D (docs/port-atari-xl.md). */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#define PLAT_ROWS 25            /* 24 field rows in ANTIC mode 4, the status line in mode 2 */
#define PLAT_JOY_TYPES 2
#define JOY_ATARI 1             /* the two joystick ports */
#define PLAT_ASM_COMPOSITE 1    /* cpu/6502/loops.s */
#define PLAT_OWN_HOLD 1         /* input_hold in plat_atari.c: the sticks only */
#define PLAT_PLAYER_SPRITES 1   /* plat_player_colour colours a player's sprite, wherever it is (core/game.h OWN_SHOWN) */
#define PLAT_FULL_FRAME 1       /* the whole picture every frame: no room for the marks (core/game.h), and time to spare */
#define NET_BINARY_INPUT 1      /* input lines as binary messages (the relay's bin=1): ~7 bytes on FujiNet's bus, not ~50 */
#define NET_PLATFORM "atari-xl"   /* the relay's statistics: &pf= (docs/net-protocol.md) */
#define PLAT_CLOCK (*(volatile uint8_t *)0x14)   /* RTCLOK, +1 every vertical blank: the match's silence (core/netplay.c) */
extern uint8_t ntsc;            /* 60 Hz (plat_atari.c) */
#define PLAT_CLOCK_QUARTER (ntsc ? 15 : 12)
void plat_tones_due(void);      /* POKEY's tones whose time is up: off (plat_atari.c); */
#define PLAT_TONES_DUE() plat_tones_due()   /* the network's waits too (core/platform.h) */
#endif
