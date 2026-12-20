/* Host simulator (PC). */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#define PLAT_ROWS 25
#define PLAT_JOY_TYPES 3
#define JOY_800  1
#define JOY_1X03 2
extern uint8_t host_tone_played;   /* the ZX 48K's rule, for the tests: the first tone of a game frame heard only (core/player.c) */
#define PLAT_TONE_BUSY host_tone_played
#endif
