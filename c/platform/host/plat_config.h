/* Host simulator (PC). */
#ifndef PLAT_CONFIG_H
#define PLAT_CONFIG_H
#define PLAT_ROWS 25
#define PLAT_JOY_TYPES 3
#define PLAT_NO_CLOCK 1         /* no CONNECTION LOST after 10 s of silence (core/netplay.c): the tests time their own */
#define JOY_800  1
#define JOY_1X03 2
extern uint8_t host_tone_played;   /* the ZX 48K's rule, for the tests: the first tone of a game frame heard only (core/player.c) */
#define PLAT_TONE_BUSY host_tone_played
void host_tones_due(void) __attribute__((weak));   /* netsim.c: a tone's time up, it ends (the tests time them) */
#define PLAT_TONES_DUE() do { if (host_tones_due) host_tones_due(); } while (0)
#endif
