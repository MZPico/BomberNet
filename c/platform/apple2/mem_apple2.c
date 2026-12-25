/* The Apple II's memcpy, memset and memcmp (llvm-mos's are weak): the same
 * byte loops, with the vertical blank polled (apple2.s, a2_poll) at the
 * start and every 128 bytes. The game's logic has no other place where the
 * platform runs, and a blank it does not see makes the frame a TV field
 * longer (docs/port-apple2.md, the clock). */
#include <stddef.h>
#include <stdint.h>

void a2_poll(void);

__attribute__((no_builtin)) void *memcpy(void *__restrict__ d, const void *__restrict__ s, size_t n) {
  uint8_t *a = (uint8_t *)d;
  const uint8_t *b = (const uint8_t *)s;
  a2_poll();
  while (n) {
    uint8_t k = n > 128 ? 128 : (uint8_t)n, i;
    for (i = 0; i < k; i++) a[i] = b[i];
    a += k; b += k; n -= k;
    a2_poll();
  }
  return d;
}

__attribute__((no_builtin)) void *memmove(void *d, const void *s, size_t n) {
  uint8_t *a = (uint8_t *)d;
  const uint8_t *b = (const uint8_t *)s;
  if (a <= b || a >= b + n) return memcpy(d, s, n);
  a2_poll();
  while (n) { n--; a[n] = b[n]; if (!((uint8_t)n & 127)) a2_poll(); }
  return d;
}

__attribute__((no_builtin)) void __memset(char *p, char v, size_t n) {
  a2_poll();
  while (n) {
    uint8_t k = n > 128 ? 128 : (uint8_t)n, i;
    for (i = 0; i < k; i++) p[i] = v;
    p += k; n -= k;
    a2_poll();
  }
}

__attribute__((no_builtin)) void *memset(void *p, int v, size_t n) {
  __memset((char *)p, (char)v, n);
  return p;
}

__attribute__((no_builtin)) int memcmp(const void *x, const void *y, size_t n) {
  const uint8_t *a = (const uint8_t *)x, *b = (const uint8_t *)y;
  a2_poll();
  for (; n; n--, a++, b++) {
    if (*a != *b) return *a - *b;
    if (!((uint8_t)n & 127)) a2_poll();
  }
  return 0;
}
