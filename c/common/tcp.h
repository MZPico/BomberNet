/* One TCP connection, non-blocking receive. Implemented per machine:
 * platform/zx/tcp_spectranet.c (Spectranet socket calls), and on the PC
 * platform/host/tcp_posix.c for tests. */
#ifndef TCP_H
#define TCP_H
#include <stdint.h>
/* In the 128K's bank 6 the functions are called by tcp_bank6.c's bank_call,
 * which pushes the arguments as sccz80 does (zsdcc: __smallc) */
#if defined(BANK6_MODULE) && defined(__SDCC)
#define TCP_ARGS __smallc
#else
#define TCP_ARGS
#endif
uint8_t tcp_present(void);                         /* 1: a network interface is fitted */
uint8_t tcp_open(const char *host, uint16_t port) TCP_ARGS; /* 0, else an error code (resolve, connect) */
uint8_t tcp_send(const uint8_t *buf, uint16_t n) TCP_ARGS; /* 0, else an error code */
int16_t tcp_recv(uint8_t *buf, uint16_t max) TCP_ARGS; /* bytes read, 0 = nothing waiting, -1 = closed */
void tcp_close(void);
#endif
