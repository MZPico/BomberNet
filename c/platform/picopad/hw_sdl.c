/* hw.h on the desktop (docs/port-picopad.md): the Picopad's LCD as an SDL2
 * window (2x), its buttons on the keyboard, its tone through SDL audio.
 *
 *   bombernet-picopad [--replay rec.bnr] [--headless] [--shot n:file.ppm ...] [--exit n]
 *                     [--sd card.img] [--relay host:port] [--ctl]
 *
 * Keys: the arrows (the D-pad), Z or SPACE (A), X or ESC (B),
 * BACKSPACE or C (X), V (Y). --headless (or PICOPAD_HEADLESS=1): no window,
 * no audio, the frame buffer only; --shot writes it as a PPM after the n-th
 * hw_present (the tests' screenshots); --exit ends after the n-th.
 * --sd: the SD card, an image of a FAT card (sd_image.c; none: no card, so
 * no Wi-Fi file: NETWORK NONE); --relay: another relay than the build's;
 * --ctl: the test hooks on stdin and stdout (ctl.c). */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <SDL.h>
#include "hw.h"

void ctl_start(void), ctl_poll(void);     /* ctl.c */
extern uint8_t ctl_buttons;
extern const char *sd_image_path;         /* sd_image.c */
extern const char *net_relay_host;        /* c/common/netdev_soft.c */
extern uint16_t net_relay_port;

static uint16_t fb[HW_W * HW_H];
static int headless, presents, quit_code = -1, exit_after;
static SDL_Window *win;
static SDL_Renderer *ren;
static SDL_Texture *tex;
static SDL_AudioDeviceID audio;
static uint8_t *rec_data;
static uint16_t rec_size;
#define MAX_SHOTS 8
static int shot_at[MAX_SHOTS], shots;
static const char *shot_file[MAX_SHOTS];

void hw_block8(uint16_t x, uint16_t y, const uint16_t px[64]) {
  uint16_t *d = fb + (uint32_t)y * HW_W + x;
  int l;
  for (l = 0; l < 8; l++, d += HW_W, px += 8) memcpy(d, px, 16);
}

void hw_fill(uint16_t x, uint16_t y, uint16_t w, uint16_t h, uint16_t colour) {
  uint16_t i, j;
  for (j = y; j < y + h && j < HW_H; j++)
    for (i = x; i < x + w && i < HW_W; i++) fb[(uint32_t)j * HW_W + i] = colour;
}

static void write_ppm(const char *name) {
  FILE *f = fopen(name, "wb");
  uint32_t i;
  if (!f) { perror(name); hw_exit(3); }   /* a screenshot asked for and not written: the run fails */
  fprintf(f, "P6\n%d %d\n255\n", HW_W, HW_H);
  for (i = 0; i < HW_W * HW_H; i++) {     /* RGB565 -> 8 bits a gun */
    uint16_t c = fb[i];
    uint8_t r = (uint8_t)(c >> 11), g = (uint8_t)((c >> 5) & 63), b = (uint8_t)(c & 31);
    fputc(r << 3 | r >> 2, f); fputc(g << 2 | g >> 4, f); fputc(b << 3 | b >> 2, f);
  }
  fclose(f);
}

static void events(void) {
  SDL_Event e;
  if (headless) return;
  while (SDL_PollEvent(&e))
    if (e.type == SDL_QUIT) quit_code = 0;
}

void hw_screenshot(const char *file) { write_ppm(file); }   /* ctl.c */

void hw_present(void) {
  int i;
  presents++;
  for (i = 0; i < shots; i++) if (shot_at[i] == presents) write_ppm(shot_file[i]);
  if (exit_after && presents >= exit_after) hw_exit(0);
  ctl_poll();
  if (headless) return;
  SDL_UpdateTexture(tex, NULL, fb, HW_W * 2);
  SDL_RenderClear(ren);
  SDL_RenderCopy(ren, tex, NULL, NULL);
  SDL_RenderPresent(ren);
  events();
}

uint8_t hw_buttons(void) {
  const Uint8 *k;
  uint8_t b = ctl_buttons;
  ctl_poll();
  if (headless) return b;
  events();
  if (quit_code >= 0) hw_exit(quit_code);
  k = SDL_GetKeyboardState(NULL);
  if (k[SDL_SCANCODE_UP]) b |= HW_UP;
  if (k[SDL_SCANCODE_DOWN]) b |= HW_DOWN;
  if (k[SDL_SCANCODE_LEFT]) b |= HW_LEFT;
  if (k[SDL_SCANCODE_RIGHT]) b |= HW_RIGHT;
  if (k[SDL_SCANCODE_Z] || k[SDL_SCANCODE_SPACE]) b |= HW_A;
  if (k[SDL_SCANCODE_X] || k[SDL_SCANCODE_ESCAPE]) b |= HW_B;
  if (k[SDL_SCANCODE_C] || k[SDL_SCANCODE_BACKSPACE]) b |= HW_X;
  if (k[SDL_SCANCODE_V]) b |= HW_Y;
  return b;
}

uint32_t hw_ms(void) { return SDL_GetTicks(); }

void hw_sleep_ms(uint16_t ms) {
  events();
  ctl_poll();
  if (ms) SDL_Delay(ms);
}

/* ---- the tone: a square wave from the audio callback ---- */
static volatile uint32_t tone_half, tone_left;   /* samples a half period, samples left */
#define RATE 22050
static void audio_cb(void *u, Uint8 *s, int n) {
  static uint32_t phase;
  int16_t *o = (int16_t *)s;
  (void)u;
  for (n /= 2; n; n--) {
    if (!tone_left || !tone_half) { *o++ = 0; continue; }
    tone_left--;
    *o++ = (phase++ / tone_half) & 1 ? 4000 : -4000;
  }
}
static uint32_t tone_end;
void hw_tone(uint16_t hz, uint16_t ms) {
  tone_end = hw_ms() + ms;
  if (!audio || !hz) return;
  SDL_LockAudioDevice(audio);
  tone_half = RATE / 2 / hz ? RATE / 2 / hz : 1;
  tone_left = (uint32_t)RATE * ms / 1000;
  SDL_UnlockAudioDevice(audio);
}
uint8_t hw_tone_busy(void) { return (int32_t)(tone_end - hw_ms()) > 0; }

/* ---- the replay, the exit (the files: sdfile.c over sd_image.c) ---- */

const uint8_t *hw_recording(uint16_t *len) { *len = rec_size; return rec_data; }

void hw_exit(int code) {
  if (audio) SDL_CloseAudioDevice(audio);
  SDL_Quit();
  exit(code);
}

void bomber_main(void);
int main(int argc, char **argv) {          /* the core's main is compiled as bomber_main (tools/build_picopad.py) */
  int i;
  const char *h = getenv("PICOPAD_HEADLESS");
  headless = h && *h == '1';
  for (i = 1; i < argc; i++) {
    if (!strcmp(argv[i], "--headless")) headless = 1;
    else if (!strcmp(argv[i], "--ctl")) ctl_start();
    else if (!strcmp(argv[i], "--sd") && i + 1 < argc) sd_image_path = argv[++i];
    else if (!strcmp(argv[i], "--relay") && i + 1 < argc) {
      static char host[64];
      char *c;
      snprintf(host, sizeof host, "%s", argv[++i]);
      c = strrchr(host, ':');
      if (c) { *c = 0; net_relay_port = (uint16_t)atoi(c + 1); }
      net_relay_host = host;
    }
    else if (!strcmp(argv[i], "--exit") && i + 1 < argc) exit_after = atoi(argv[++i]);
    else if (!strcmp(argv[i], "--replay") && i + 1 < argc) {
      FILE *f = fopen(argv[++i], "rb");
      long n;
      if (!f) { perror(argv[i]); return 2; }
      fseek(f, 0, SEEK_END); n = ftell(f); fseek(f, 0, SEEK_SET);
      if (n < 16 || n > 65535) { fprintf(stderr, "%s: not a recording\n", argv[i]); return 2; }
      rec_data = malloc((size_t)n);
      if (!rec_data || fread(rec_data, 1, (size_t)n, f) != (size_t)n) return 2;
      rec_size = (uint16_t)n;
      fclose(f);
    } else if (!strcmp(argv[i], "--shot") && i + 1 < argc && shots < MAX_SHOTS) {
      char *c = strchr(argv[++i], ':');
      if (!c) { fprintf(stderr, "--shot n:file.ppm\n"); return 2; }
      shot_at[shots] = atoi(argv[i]); shot_file[shots++] = c + 1;
    } else { fprintf(stderr, "usage: %s [--replay rec.bnr] [--headless] [--shot n:file.ppm] [--exit n] [--sd card.img] [--relay host:port] [--ctl]\n", argv[0]); return 2; }
  }
  if (SDL_Init(SDL_INIT_TIMER | (headless ? 0 : SDL_INIT_VIDEO | SDL_INIT_AUDIO))) {
    fprintf(stderr, "SDL_Init: %s\n", SDL_GetError());
    return 1;
  }
  if (!headless) {
    SDL_AudioSpec want, have;
    win = SDL_CreateWindow("BomberNet - Picopad", SDL_WINDOWPOS_UNDEFINED, SDL_WINDOWPOS_UNDEFINED, HW_W * 2, HW_H * 2, 0);
    ren = win ? SDL_CreateRenderer(win, -1, 0) : NULL;
    tex = ren ? SDL_CreateTexture(ren, SDL_PIXELFORMAT_RGB565, SDL_TEXTUREACCESS_STREAMING, HW_W, HW_H) : NULL;
    if (!tex) { fprintf(stderr, "SDL: %s\n", SDL_GetError()); return 1; }
    memset(&want, 0, sizeof want);
    want.freq = RATE; want.format = AUDIO_S16SYS; want.channels = 1; want.samples = 512; want.callback = audio_cb;
    audio = SDL_OpenAudioDevice(NULL, 0, &want, &have, 0);   /* none: silent */
    if (audio) SDL_PauseAudioDevice(audio, 0);
  }
  bomber_main();
  return 0;
}
