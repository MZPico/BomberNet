#!/usr/bin/env python3
"""Headless ZX Spectrum 48K for tests: the 'zx' package (pip install zx) with
a few helpers: load the program into memory, run to an address, hold keys,
read and write memory, save the screen as a PNG.

With spectranet=True the machine also has a Spectranet, emulated at the level
of its programming interface: calls through IXCALL (3FFDh) are answered here
with real sockets (socket, connect, send, recv, pollfd, close,
gethostbyname), with the registers and flags of the Spectranet ROM, and the
control register (033Bh) mirrors the border as the real one does. The
program under test is unchanged. relay=(host, port) sends every connection
there instead (the local reference relay); None uses the real network.

With bank6=<file> the machine is a 128K Spectrum: the 128 ROM starts up,
the file goes into RAM page 6 (the build/zx128 network driver), and the
program starts with ROM 1 (48K BASIC) and page 0 selected, as after the
build's tape loader. read/poke at C000h and above reach the page selected
now (BANKM, 5B5Ch, which the program keeps with the port).

With esp01=True the machine is an eLeMeNt ZX with its ESP-01 (class Esp01):
the ZXi ID register, the UART and an ESP8266 AT firmware behind it, enough
for the build/zx128 driver (platform/zx/tcp_esp01*.c), which runs unchanged.
With esp01='next' it is a ZX Spectrum Next in 128K mode with its ESP (class
NextEsp): the Next's registers, its UART and the same firmware. With
esp01='mb03' it is a plain 128K Spectrum with an MB03+ interface (class
Mb03Esp): the same UART and module, no eLeMeNt, no turbo.

Turbo: the eLeMeNt's CPU speed (ZXi register e_zxi_030) and the Next's
(nextreg 07h) run the Z80 faster in the same 50 Hz TV frames: a TV frame is
then several of the package's frames (quanta of 70908 T-states), the frame
interrupt only in the first; now() stays in 3.5 MHz T-states of real time
(the clock the tools and the UART's timing count in). The contention of the
package's 3.5 MHz ULA stays in every quantum (the real machines have none
at turbo): about 1 % slower, the safe side. The effective clock: the
eLeMeNt's as its speed register says (TURBO_MHZ overrides any turbo
speed); the Next's 28 MHz as 22.5 MHz by default (NEXT_28_MHZ: its wait
states, measured on a real Next at 22.5 MHz and more), its 7 and 14 MHz
as they are. NEXT_NO_TURBO=1: a Next that refuses turbo (nextreg 07h's
bits 5:4 stay 0); ELEMENT_NO_SPEED=1: an eLeMeNt firmware without the
speed register (reads FFh).

The Next's video rate: NEXT_HZ=60 starts it at 60 Hz (nextreg 05h bit 2,
which a test may also change while the machine runs, as F3 does): the 128K
frame is then 60192 T-states, not 70908. NEXT_PENTAGON=1: nextreg 03h's
Pentagon display timing, 71680 T-states and 50 Hz whatever 05h says. And the clock of the video timing
(NEXT_TIMING, nextreg 11h: VGA 0 to 6 28 to 33 MHz, HDMI VGA 0's) runs the
whole machine: a TV frame is 70908 (60192) of the CPU's T-states at 3.5 MHz,
in 70908 x 28 / clock MHz (60192 x ...) T-states of real time. Away from
VGA 0 / HDMI at 50 Hz the TV frames go through the turbo's quanta (a
TV frame shorter than a quantum is a shortened one)."""
import os, re, select, socket, struct, sys, time, zlib
import zx
from zx._device import KeyStroke
from zx._keyboard import KEYS, Keyboard
from zx._data import Spectrum128

ORG = 24000


def sym_from_map(path, name):
    m = re.search(r'^%s\s+= \$([0-9A-F]+)' % re.escape(name), open(path).read(), re.M)
    if not m: raise KeyError(name)
    return int(m.group(1), 16)


class Esp01:
    """The eLeMeNt ZX's UART with an ESP-01 behind it, as the eLeMeNt ZX
    Programmer's Reference 1.28 and the Wi-Fi BIOS 2.0 (Busy and Hood)
    describe them:
    - ZXi register FFh of the eLeMeNt (select 783Bh, read 793Bh) reads E1h,
      the MB03+'s (select 703Bh, read 773Bh) is absent (FFh); register 5 at
      703Bh/713Bh bit 0 is the module's power, register 30h at 7C3Bh/7D3Bh,
      written 1, erases the receive FIFO;
    - 133Bh: read the status (bit 0 a byte waiting, 1 sending, 2 the FIFO
      full, 3 256 bytes or more, 4 1024 or more), write a byte to send;
      143Bh: read the next byte received. 115200 Bd: a byte every 304
      T-states both ways; the receive FIFO holds 2048 bytes, more are lost.
    - The ESP: AT, ATE0 (echo until then), AT+CIPMUX/CIPDINFO/CIPRECVMODE/
      CIPMODE, AT+CIPSTART="TCP",... (a real connection, to relay=(host,
      port) when given), AT+CIPCLOSE, AT+CIPSEND in CIPMODE=1: transparent,
      every byte to the socket and back, until "+++" alone (20 ms of silence
      before and after). Anything else answers ERROR.
    When it has nothing to deliver it waits up to 2 ms of real time per
    emulated millisecond, so that the relay's timeouts mean something."""
    BYTE_T = 3500000 * 10 // 115200
    GUARD_T = 70000                                # 20 ms
    FIFO = 2048                                    # the receive FIFO
    EXPECT = ('api.mzpico.com', 80)                # what CIPSTART must name when the program has no relay field

    def expect(self):
        """The relay the program names: its net_relay_cfg (c/common/netdev_soft.c, which
        tools/set_relay.py rewrites): BNRELAY, the host in 46 bytes, the port little-endian."""
        mem = self.z.read(0x5b00, 0xa500, page=0)
        i = mem.find(b'BNRELAY\0')
        if i < 0: return self.EXPECT
        f = mem[i + 8:i + 56]
        return f[:46].split(b'\0')[0].decode('latin-1'), f[46] | f[47] << 8

    def __init__(self, z, relay):
        self.z, self.relay = z, relay
        self.sel = {}                              # ZXi select register per pair (high byte of the select port)
        self.reg5 = 0x01                           # the module powered
        self.fifo = bytearray()                    # what the Spectrum can read
        self.out = bytearray()                     # what the ESP has said and is still on the wire
        self.out_t = 0                             # when the next byte of out lands in the FIFO
        self.tx_free = 0
        self.sleep_t = 0
        self.lost = 0
        self.overflow = False
        self.speed = 0                             # e_zxi_030, the CPU speed (00 3.5 MHz .. 03 20 MHz, 04-07 overclock)
        self.reset()

    MHZ = (3.5, 7.0, 14.0, 20.0, 22.0, 28.0, 28.0, 30.0)   # e_zxi_030's speeds

    def mult(self):
        """the CPU clock in units of 3.5 MHz"""
        if not self.speed & 7: return 1
        return float(os.environ.get('TURBO_MHZ', self.MHZ[self.speed & 7])) / 3.5

    def reset(self):
        self.echo, self.cipmode, self.transparent = True, 0, False
        self.line = bytearray()
        self.plus, self.last_tx = 0, 0
        if getattr(self, 'sock', None): self.z.drop(self.sock)
        self.sock = None
        self.commands = []

    def say(self, text):
        if not self.out: self.out_t = max(self.out_t, self.z.now())
        self.out += text.encode() if isinstance(text, str) else text

    def _deliver(self):
        now = self.z.now()
        if self.transparent and self.sock and len(self.out) < 512 and not self.z.cut:   # cut: the link silent
            try:
                r, _, _ = select.select([self.sock], [], [], 0)
                if r:
                    d = self.sock.recv(4096)
                    if d: self.say(d)
                    else: self.sock.close(); self.sock = None
            except OSError:
                self.sock = None
        while self.out and self.out_t <= now:
            if len(self.fifo) < self.FIFO: self.fifo.append(self.out[0])
            else: self.lost += 1; self.overflow = True
            del self.out[0]
            self.out_t += self.BYTE_T
        if self.plus and now - self.last_tx >= self.GUARD_T:
            if self.plus == 3: self.transparent = False    # +++ alone: back to commands, the connection stays
            elif self.sock and not self.z.cut:             # a + or ++ that ended a payload: data after all
                try: self.sock.sendall(b'+' * self.plus)
                except OSError: self.sock = None
            self.plus = 0
        if not self.fifo and not self.out and self.transparent and now - self.sleep_t > 3500:
            self.sleep_t = now
            if self.sock: select.select([self.sock], [], [], 0.002)

    def status(self):
        self._deliver()
        n = len(self.fifo)
        return ((1 if n else 0) | (2 if self.z.now() < self.tx_free else 0) | (4 if n >= 2048 else 0) |
                (8 if n >= 256 else 0) | (16 if n >= 1024 else 0))

    def read(self):
        self._deliver()
        return self.fifo.pop(0) if self.fifo else 0xff

    def write(self, b):
        now = self.z.now()
        self.tx_free = max(now, self.tx_free) + self.BYTE_T
        if not self.reg5 & 1: return
        if self.transparent:
            if b == 0x2b and (self.plus or now - self.last_tx >= self.GUARD_T) and self.plus < 3:
                self.plus += 1                     # perhaps the escape: held back
            else:
                data = b'+' * self.plus + bytes([b]); self.plus = 0
                if self.sock and not self.z.cut:
                    try: self.sock.sendall(data)
                    except OSError: self.sock = None
            self.last_tx = now
            return
        self.last_tx = now
        if self.echo: self.say(bytes([b]))
        if b == 10:
            line = self.line.decode('latin-1').strip(); self.line = bytearray()
            if line: self.command(line)
        else: self.line.append(b)

    def command(self, c):
        self.commands.append(c)
        ok = '\r\nOK\r\n'
        if c == 'AT': self.say(ok)
        elif c == 'ATE0': self.echo = False; self.say(ok)
        elif c in ('AT+CIPMUX=0', 'AT+CIPDINFO=0', 'AT+CIPRECVMODE=0', 'AT+CIPRECVMODE=1'): self.say(ok)
        elif c in ('AT+CIPMODE=0', 'AT+CIPMODE=1'): self.cipmode = int(c[-1]); self.say(ok)
        elif c == 'AT+CIPCLOSE':
            if self.sock: self.z.drop(self.sock); self.sock = None; self.say('CLOSED\r\n' + ok)
            else: self.say('\r\nERROR\r\n')
        elif c.startswith('AT+CIPSTART="TCP","'):
            m = re.match(r'AT\+CIPSTART="TCP","([^"]+)",(\d+)$', c)
            if self.relay and (not m or (m.group(1), int(m.group(2))) != self.expect()):
                # sent to the local relay whatever it names, but it must name the program's relay: a
                # command built from swapped arguments (the host's pointer as the port) fails here
                print(f'ESP: CIPSTART names {c!r}, not {self.expect()}', file=sys.stderr, flush=True)
                self.say('\r\nERROR\r\n'); return
            try:
                s = socket.create_connection(self.relay if self.relay else (m.group(1), int(m.group(2))), timeout=10)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.sock = s; self.say('CONNECT\r\n' + ok)
            except (OSError, AttributeError):
                self.say('\r\nERROR\r\nCLOSED\r\n')
        elif c == 'AT+CIPSEND' and self.cipmode == 1 and self.sock:
            self.say(ok + '\r\n>'); self.transparent = True; self.plus = 0
        else: self.say('\r\nERROR\r\n')

    def port_in(self, addr):
        hi = addr >> 8
        if hi == 0x13: return self.status()
        if hi == 0x14: return self.read()
        if hi == 0x79:
            r = self.sel.get(0x78)
            if r == 0x30 and os.environ.get('ELEMENT_NO_SPEED'): return 0xff   # a firmware without the speed register
            return 0xe1 if r == 0xff else self.speed if r == 0x30 else 0x00
        if hi == 0x71: return self.reg5 if self.sel.get(0x70) == 5 else 0xff
        return 0xff                                # no MB03+ (773Bh), the rest unused here

    def port_out(self, addr, v):
        hi = addr >> 8
        if hi in (0x78, 0x70, 0x7c): self.sel[hi] = v
        elif hi == 0x13: self.write(v)
        elif hi == 0x79 and self.sel.get(0x78) == 0x30 and not os.environ.get('ELEMENT_NO_SPEED'): self.speed = v & 7
        elif hi == 0x71 and self.sel.get(0x70) == 5:
            if v & 1 and not self.reg5 & 1:        # powered up: a fresh module after its start-up text
                self.reset(); self.out_t = self.z.now() + 3500000 // 2; self.out = bytearray(b'\r\nready\r\n')
            self.reg5 = v
        elif hi == 0x7d and self.sel.get(0x7c) == 0x30 and v == 1:
            self.fifo = bytearray()


class Mb03Esp(Esp01):
    """A plain 128K Spectrum with an MB03+ interface: the same UART and module
    as the eLeMeNt's (the Wi-Fi BIOS 2.0 serves both), its ZXi register FFh
    at 703Bh/773Bh reading 30h; no eLeMeNt registers (793Bh reads FFh), so
    no speed register: the Z80 at 3.5 MHz."""
    def port_in(self, addr):
        hi = addr >> 8
        if hi == 0x79: return 0xff
        if hi == 0x77: return 0x30 if self.sel.get(0x70) == 0xff else 0xff
        return super().port_in(addr)

    def port_out(self, addr, v):
        if addr >> 8 in (0x78, 0x79): return       # the eLeMeNt's registers: not there
        super().port_out(addr, v)


class NextEsp(Esp01):
    """The ZX Spectrum Next's ESP UART and the registers around it, from the
    core's ports.txt and nextreg.txt (gitlab.com/SpectrumNext/
    ZX_Spectrum_Next_FPGA, cores/zxnext):
    - nextregs through 243Bh (select) and 253Bh (value): 00h the machine ID
      (0Ah), 02h bit 7 holds the ESP in reset (released: a fresh module after
      its start-up text), 11h the video timing (which 28 MHz clock; timing=
      chooses it), 7Fh a user register, 83h bit 4 the UART's ports.
    - 133Bh read: bit 0 a byte waiting, 1 the 64-byte transmit buffer full,
      2 the receive buffer overflowed (cleared by the read), 3 it is 3/4
      full, 4 the transmit buffer empty; 143Bh write: the prescaler's bits
      6:0 (bit 7 = 0) or 13:7 (bit 7 = 1); 153Bh: bit 6 the Pi's UART
      instead of the ESP's, bit 4 with bits 2:0 the prescaler's bits 16:14;
      163Bh: bits 4:3 the frame (11 = 8 bits), bit 7 empties the FIFOs.
      The receive buffer holds 512 bytes; a byte written to a full
      transmit buffer is lost (counted with garbled). With the Pi's UART
      selected the ESP's bytes are neither seen nor sent.
    The module hears the Spectrum only with the ESP's UART selected, its
    ports on, 8 bits a frame and a prescaler within 2 % of 115200 Bd at the
    clock of the video timing; else what is sent is lost (the module
    answers nothing). The eLeMeNt's ZXi ports read FFh."""
    FIFO = 512
    CLK = (28000000, 28571429, 29464286, 30000000, 31000000, 32000000, 33000000, 27000000)
    # the system clock of the video timing, which also runs the CPU and the ULA: HDMI (7) is VGA 0's
    # (the core's system PLL, cores/zxnext/src/pll; ports.txt's 27 MHz is the UART's figure above)
    SYS_CLK = (28000000, 28571429, 29464286, 30000000, 31000000, 32000000, 33000000, 28000000)

    def __init__(self, z, relay, timing=0):
        self.nr_sel = 0
        self.nregs = {0x00: 0x0a, 0x02: 0x00, 0x03: 0x44 if os.environ.get('NEXT_PENTAGON') else 0x22,   # bits 6:4 the timing
                      0x05: 0x04 if os.environ.get('NEXT_HZ') == '60' else 0x00,
                      0x07: 0x00, 0x11: timing, 0x7f: 0xff, 0x83: 0xff}
        self.uart_sel, self.frame, self.prescaler = 0x00, 0x18, 0
        self.garbled = 0                           # bytes sent while the UART was set wrong
        super().__init__(z, relay)

    def mult(self):
        """the CPU clock in units of 3.5 MHz: nextreg 07h bits 1:0 (3.5, 7, 14, 28 MHz); NEXT_NO_TURBO=1: a Next
        that refuses turbo (bits 5:4 stay 0)"""
        sp = 0 if os.environ.get('NEXT_NO_TURBO') else self.nregs[0x07] & 3
        if not sp: return 1
        if os.environ.get('TURBO_MHZ'): return float(os.environ['TURBO_MHZ']) / 3.5
        return (2, 4, float(os.environ.get('NEXT_28_MHZ', 22.5)) / 3.5)[sp - 1]

    def tv(self):
        """(the CPU's T-states at 3.5 MHz in a TV frame, the TV frame's length in real 3.5 MHz T-states):
        nextreg 05h bit 2 (60 Hz) and the clock of nextreg 11h"""
        t = (71680 if (self.nregs[0x03] & 0x70) == 0x40 else         # the Pentagon's display timing forces 50 Hz
             60192 if self.nregs[0x05] & 4 else 70908)
        clk = self.SYS_CLK[self.nregs[0x11] & 7]
        return t, (t if clk == 28000000 else t * 28000000 / clk)

    def baud_ok(self):
        if not self.prescaler: return False
        return abs(self.CLK[self.nregs[0x11] & 7] / self.prescaler - 115200) < 115200 * 0.02

    def heard(self):
        return (not self.uart_sel & 0x40 and self.nregs[0x83] & 0x10 and (self.frame & 0x18) == 0x18
                and self.baud_ok())

    def status(self):
        if self.uart_sel & 0x40: return 0x10                        # the Pi's UART: nothing there, transmit empty
        self._deliver()
        n, now = len(self.fifo), self.z.now()
        ov, self.overflow = self.overflow, False
        return ((1 if n else 0) | (2 if self.tx_free - now > 63 * self.BYTE_T else 0) | (4 if ov else 0) |
                (8 if n >= self.FIFO * 3 // 4 else 0) | (16 if now >= self.tx_free else 0))

    def read(self):
        if self.uart_sel & 0x40: return 0x00                        # the Pi's UART: empty
        return super().read()

    def write(self, b):
        now = self.z.now()
        if self.tx_free - now > 63 * self.BYTE_T:                   # the 64-byte transmit buffer full: the byte is lost
            self.garbled += 1; return
        if self.uart_sel & 0x40: self.tx_free = max(now, self.tx_free) + self.BYTE_T; return   # to the Pi's UART
        if self.heard(): return super().write(b)
        self.tx_free = max(now, self.tx_free) + self.BYTE_T
        self.garbled += 1

    def port_in(self, addr):
        hi = addr >> 8
        if hi == 0x13: return self.status()
        if hi == 0x14: return self.read()
        if hi == 0x15: return self.uart_sel & 0x47
        if hi == 0x16: return self.frame
        if hi == 0x25:
            if self.nr_sel == 0x07:                                 # bits 5:4 the speed now, 1:0 the one set
                return (self.nregs[0x07] & 3) | (0 if os.environ.get('NEXT_NO_TURBO') else (self.nregs[0x07] & 3) << 4)
            return self.nregs.get(self.nr_sel, 0x00)
        return 0xff

    def port_out(self, addr, v):
        hi = addr >> 8
        if hi == 0x13: self.write(v)
        elif hi == 0x14:
            if v & 0x80: self.prescaler = (self.prescaler & ~0x3f80) | (v & 0x7f) << 7
            else: self.prescaler = (self.prescaler & ~0x7f) | (v & 0x7f)
        elif hi == 0x15:
            self.uart_sel = v
            if v & 0x10: self.prescaler = (self.prescaler & 0x3fff) | (v & 7) << 14
        elif hi == 0x16:
            self.frame = v & 0x7f
            if v & 0x80:                               # both FIFOs emptied: what had arrived by now goes with them
                self._deliver(); self.fifo = bytearray(); self.overflow = False; self.tx_free = self.z.now()
        elif hi == 0x24: self.nr_sel = v
        elif hi == 0x25:
            r = self.nr_sel
            if r in (0x00, 0x01, 0x0e, 0x0f, 0x11): return         # read only (11h: in config mode only)
            if r == 0x02:
                if v & 0x80: self.reg5 = 0                          # held in reset
                elif self.nregs[0x02] & 0x80:                       # released: a fresh module after its start-up text
                    self.reset(); self.reg5 = 1
                    self.out_t = self.z.now() + 3500000 // 2; self.out = bytearray(b'\r\nready\r\n')
                self.nregs[0x02] = v & 0x80
            elif r == 0x07: self.nregs[r] = v & 3
            else: self.nregs[r] = v


class ZX(zx.Spectrum):
    IXCALL = 0x3ffd

    def __init__(self, spectranet=False, relay=('127.0.0.1', 8765), bank6=None, esp01=False):
        kb = Keyboard()
        kb._state = [0xff] * 8                     # the package keeps it in the class: one per machine here
        self.kb = kb
        if bank6: super().__init__(headless=True, keyboard=kb, model=Spectrum128)
        else: super().__init__(headless=True, keyboard=kb)
        self.bank6 = bank6
        self.hit = False
        self.bps = set()                           # our breakpoints (set_breakpoint): the stops step() reports
        self.ports = {}                            # low port byte -> value (or a function giving it): joystick interfaces
        self.spectranet = spectranet
        self.relay = relay
        self.cut = False                           # True: the network link goes silent, the connection kept open
        self.kept = []                             # the sockets the machine closed while cut: their close lost too
                                                   # (a Wi-Fi lost under the modem): nothing in, nothing out
        self.socks = {}
        self.sn_calls = 0
        self.esp = (NextEsp(self, relay, int(os.environ.get('NEXT_TIMING', 0))) if esp01 == 'next'
                    else Mb03Esp(self, relay) if esp01 == 'mb03' else Esp01(self, relay) if esp01 else None)
        self.FL = 70908 if bank6 else 69888        # T-states per TV frame
        self._tb = False                           # turbo: a TV frame is several quanta (_turbo_*)
        self._t_off = 0                            # now()'s offset after a time in turbo
        self.set_on_input_callback(self._input)
        if esp01: self.set_on_output_callback(self._output)
        self.reset_and_wait()                      # ROM start-up: system variables, IM 1, IY
        self._counted_ahead = self.ticks_since_int >= (70908 if bank6 else 69888)   # ended at a frame's end, counted
        if spectranet:
            self.set_breakpoint(self.IXCALL)
            # the API jump table the game checks with the interface paged in
            # (no paging here: it is written over the ROM's copy of the font)
            for i in range(14): self.poke(0x3e00 + 3 * i, b'\xc3')
            if bank6:                              # the 48K BASIC ROM, paged in to run the game: its image is
                mem = self._SpectrumState__memory  # at 4 x 16K (the package's write() misplaces ROM bytes)
                for i in range(14): mem[0x10000 + 0x3e00 + 3 * i] = 0xc3
        if bank6: self.write(0xc000, open(bank6, 'rb').read(), ram_page=6)

    def log_ay(self):
        """from now on the AY's register writes in self.ay_log: (now(), register, value)
        (tools/lockstep_zx.py TONELEN: how long the tones sound)"""
        self.ay_log, self.ay_reg = [], 0
        self.set_on_output_callback(self._output)

    def _output(self, addr, value):
        if getattr(self, 'ay_log', None) is not None:
            if addr & 0xc002 == 0xc000: self.ay_reg = value          # FFFDh: the register
            elif addr & 0xc002 == 0x8000: self.ay_log.append((self.now(), self.ay_reg, value))   # BFFDh: its value
        if self.esp and (addr & 0xff) == 0x3b: self.esp.port_out(addr & 0xffff, value)

    def _input(self, addr):
        if self.esp and (addr & 0xff) == 0x3b: return self.esp.port_in(addr & 0xffff)
        if self.spectranet and (addr & 0xffff) == 0x033b:
            return 0xf8 | (self.border_colour & 7)     # the control register mirrors the border
        low = addr & 0xff
        if low in self.ports: return self.ports[low]() if callable(self.ports[low]) else self.ports[low]
        if low & 1: return 0xff                    # no device on this port
        return self._Spectrum__on_input(addr)      # keyboard and tape (port FEh)

    # ---- Spectranet programming interface ----
    def _cstr(self, addr):
        b = bytearray()
        while True:
            c = self.read8(addr + len(b))
            if not c: return b.decode('latin-1')
            b.append(c)

    def _sn_return(self, a=None, bc=None, carry=False, zero=False):
        if a is None: a = self.af >> 8
        f = (self.af & 0xbe) | (0x01 if carry else 0) | (0x40 if zero else 0)
        self.af = (a << 8) | f
        if bc is not None: self.bc = bc & 0xffff
        self.pc = self.read16(self.sp)             # the RET of the call
        self.sp = (self.sp + 2) & 0xffff

    def _sn_call(self):
        self.sn_calls += 1
        fn, a, bc, de, hl = self.ix, self.af >> 8, self.bc, self.de, self.hl
        try:
            if fn == 0x3e27:                       # GETHOSTBYNAME HL = name, DE = 4 bytes
                name = self._cstr(hl)
                ip = b'\x0a\x00\x00\x01' if self.relay else socket.inet_aton(socket.gethostbyname(name))
                self.poke(de, ip); self._sn_return(a=0)
            elif fn == 0x3e00:                     # SOCKET C = type -> A = fd
                fd = next(i for i in range(4) if i not in self.socks)
                self.socks[fd] = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self._sn_return(a=fd)
            elif fn == 0x3e0f:                     # CONNECT A = fd, DE = IP, BC = port
                ip = socket.inet_ntoa(self.read(de, 4))
                self.socks[a].connect(self.relay if self.relay else (ip, bc))
                self.socks[a].setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self._sn_return(a=0)
            elif fn == 0x3e12:                     # SEND A = fd, DE = data, BC = length
                if not self.cut: self.socks[a].sendall(self.read(de, bc))   # cut: lost on the way
                self._sn_return(bc=bc)
            elif fn == 0x3e24:                     # POLLFD A = fd -> Z = not ready, C = reason
                s = self.socks[a]
                # an emulated Spectrum runs far faster than real time; waiting
                # a moment when nothing is there keeps its timeouts (counted in
                # TV frames) meaningful against a real server
                r, _, _ = select.select([s], [], [], 0.003)
                if not r or self.cut: self._sn_return(zero=True, bc=bc & 0xff00)
                elif not s.recv(1, socket.MSG_PEEK): self._sn_return(bc=(bc & 0xff00) | 0x02)
                else: self._sn_return(bc=(bc & 0xff00) | 0x04)
            elif fn == 0x3e15:                     # RECV A = fd, DE = buffer, BC = size -> BC = got
                d = self.socks[a].recv(bc); self.poke(de, d); self._sn_return(bc=len(d))
                self.rxlog = (getattr(self, 'rxlog', b'') + d)[-3000:]
            elif fn == 0x3e03:                     # CLOSE A = fd
                s = self.socks.pop(a, None)
                if s: self.drop(s)
                self._sn_return()
            elif fn >= 0x4000:                     # a routine of the game's own, run paged in: tcp_spectranet.c's
                s = self.socks[a]                  # rx_size (A = fd -> NZ = the W5100's RX_RSR not 0)
                r, _, _ = select.select([s], [], [], 0)
                self._sn_return(zero=not (r and not self.cut and s.recv(1, socket.MSG_PEEK)))
            else:
                raise RuntimeError(f'Spectranet call {fn:04x} not emulated')
        except (OSError, KeyError, StopIteration) as e:
            self._sn_return(a=0xfa, carry=True)

    def on_breakpoint(self):
        self.hit = True                            # the quantum ends here, pc is at the address

    def set_breakpoint(self, addr):
        self.bps.add(addr)
        super().set_breakpoint(addr)

    def _spurious(self):
        """a stop at no breakpoint of ours, run on: the package also stops after a RET
        that is the byte before a breakpoint (pc at the RET's return address). Since
        #84 input_hold calls plat_break in the title and the lobby, many times in each
        frame's wait, and plat_break's RET is the byte before plat_frame_sync, a
        breakpoint of lockstep_zx: a machine's quanta there were a few instructions,
        its emulated time crawled in the lobby while the others' ran on, and the
        match began with the Next frames behind the 48K (A's run-ahead never needed
        a guess: "lead 0 100 %")"""
        if self.hit and self.pc not in self.bps:
            self.hit = False
            return True
        return False

    def drop(self, sock):
        """the machine closes a connection: with the link cut, the close is lost on the way too (the socket
        kept open, silent, as a real dead link leaves the relay's end)"""
        if self.cut: self.kept.append(sock)
        else: sock.close()

    def now(self):
        """T-states since start (69888 per TV frame, 70908 on the 128K). A quantum
        that ends past a TV frame's end (at the frame's end, or at a breakpoint
        reached in the instruction that crossed it) has counted the frame
        already, but its ticks run on until the next quantum takes the
        interrupt: those count in the old frame. (Inside a quantum, in the
        port callbacks, the frame is not counted yet: no correction there.)
        At turbo: real time in 3.5 MHz T-states, the CPU's ticks divided by its
        speed (_turbo_boundary)."""
        if self._tb:                                            # (_tb_pending: the next run takes the ticks modulo FL)
            t = self.ticks_since_int - (self.FL if self._tb_pending else 0)
            return self._tb_T0 + (self._tb_cpu + t - self._tb_sub) / self._tb_m
        return (self.frame_count - getattr(self, '_counted_ahead', False)) * self.FL + self.ticks_since_int + self._t_off

    def turbo(self):
        """the CPU clock in units of 3.5 MHz (the machine's speed register)"""
        return self.esp.mult() if self.esp else 1

    def tv(self):
        """(the CPU's T-states at 3.5 MHz in a TV frame, its real length in 3.5 MHz T-states): FL and FL
        but on a Next at 60 Hz or another clock (NextEsp.tv)"""
        return self.esp.tv() if isinstance(self.esp, NextEsp) else (self.FL, self.FL)

    def _tb_frame(self, ov):
        """a new TV frame at turbo (the ov ticks past the quantum's end already in it): its budget of
        CPU ticks, the rate of now(); a first quantum that would run past the budget is shortened"""
        m = self.turbo()
        t, real = self.tv()
        self._tb_budget = round(t * m)                          # the CPU's ticks in this TV frame
        self._tb_m = m if real == t else self._tb_budget / real # CPU ticks per real T-state
        self._tb_real = real
        left = self._tb_budget - self._tb_cpu
        if left < self.FL - ov:                                 # (a 60 Hz frame at 3.5 MHz: shorter than a quantum)
            self._tb_sub = self.FL - left
            self.ticks_since_int = self.FL + self._tb_sub
            self.suppress_interrupts = True                     # the package takes no interrupt that far into its
            self._tb_int = True                                 # frame: the frame's own, at the next quantum's start
        else: self._tb_sub = ov

    def _turbo_enter(self):
        """at a TV frame's end (the quantum ran past it): the next TV frame at turbo"""
        ov = self.ticks_since_int - self.FL
        self._tb = True
        self._tb_T0 = self.frame_count * self.FL + self._t_off   # (the frame counted: _counted_ahead)
        self._tb_cpu = ov
        self._tb_frame(ov)
        self._tb_pending = True
        self.suppress_interrupts = False

    def _turbo_boundary(self):
        """a quantum ran past its end (ticks_since_int >= FL): the next quantum is the
        rest of this TV frame (no interrupt; shortened to what the frame has left) or
        the next TV frame (its interrupt); -> True for a new TV frame"""
        ov = self.ticks_since_int - self.FL
        self._tb_cpu += self.ticks_since_int - self._tb_sub
        self._tb_pending = True
        left = self._tb_budget - self._tb_cpu
        if left <= 0:                                           # the TV frame is over
            self._tb_T0 += self._tb_real
            self._tb_cpu = -left
            self.suppress_interrupts = False
            if self.turbo() == 1 and self.tv() == (self.FL, self.FL):   # back to 3.5 MHz, 50 Hz: now() goes on from here
                self._tb = False
                self._t_off = int(self._tb_T0 + self._tb_cpu - ov) - self.frame_count * self.FL
                return True
            self._tb_frame(ov)                                  # the new quantum starts there
            return True
        self.suppress_interrupts = True                         # more of the same TV frame
        if left >= self.FL - ov: self._tb_sub = ov
        else:
            self._tb_sub = self.FL - left                       # a shorter quantum: what the frame has left
            self.ticks_since_int = self.FL + self._tb_sub       # (the next run takes it modulo FL)
        return False

    def load(self, binary, org=ORG):
        data = open(binary, 'rb').read()
        self.poke(org, data, page=0)
        self.pc = org
        if self.bank6:                             # ROM 1 and page 0 (BANKM and port 7FFDh), then the program
            stub = bytes([0x3e, 0x10, 0x01, 0xfd, 0x7f, 0xed, 0x79, 0x32, 0x5c, 0x5b, 0xc3]) + org.to_bytes(2, 'little')
            self.poke(0x5d00, stub)                # below C000h (the 128 menu has page 7 there), in the
            self.pc = 0x5d00                       # loader's area, which the game uses later
        return len(data)

    def _offsets(self, addr, n, page=None):
        """Memory image offsets of addr .. addr + n - 1 (128K: the page at C000h)."""
        if not self.bank6 or addr + n <= 0xc000: return [(addr, n)]
        if page is None: page = self._SpectrumState__memory[0x5b5c] & 7
        base = self._SpectrumState__RAM_PAGE_IMAGE_OFFSETS[page] - 0xc000
        if addr >= 0xc000: return [(base + addr, n)]
        return [(addr, 0xc000 - addr), (base + 0xc000, addr + n - 0xc000)]

    def read(self, addr, size, page=None):
        mem = self._SpectrumState__memory
        return b''.join(bytes(mem[o:o + k]) for o, k in self._offsets(addr, size, page))

    def poke(self, addr, data, page=None):
        """Write bytes into RAM (the package's own write() handles 48K pages awkwardly)."""
        mem = self._SpectrumState__memory
        data = bytes(data)
        for o, k in self._offsets(addr, len(data), page):
            mem[o:o + k] = data[:k]; data = data[k:]

    def run_until(self, addr, max_seconds=10.0):
        """Run until the instruction at addr is about to execute. Breakpoints
        stay set (the package cannot clear them); hits elsewhere are passed."""
        self.set_breakpoint(addr)
        end = self.now() + int(max_seconds * 3500000)
        while self.now() < end:
            if self.step() == addr: return
        raise TimeoutError(f'{addr:04x} not reached, pc={self.pc:04x}')

    def step(self):
        """One quantum (to the next breakpoint or the end of a TV frame);
        returns the breakpoint address, or None.
        A breakpoint reached past a TV frame's end is reported twice: the
        next quantum takes the frame's interrupt first, and the handler
        returns to the same instruction, which stops it again. That second
        stop is the same pass (the instruction has not run yet): it is not
        reported. (tools/zx_frametime.py and zx_keylag.py took it for the next
        frame: from dm4's record 161 on the 48K since #68 they fed every
        record a frame early, 224 hash mismatches.)"""
        if self._tb: return self._turbo_step()
        again, self._again = getattr(self, '_again', None), None
        if again != (self.pc, self.sp): again = None              # moved by the caller: no repeat to come
        self.hit = False
        self._counted_ahead = False
        fc = self.frame_count
        self._Spectrum__run_quantum(fast_forward=True)
        while self._spurious() and self.ticks_since_int < self.FL and self.frame_count == fc:
            self._Spectrum__run_quantum(fast_forward=True)     # (the rest of the quantum)
        self._counted_ahead = self.frame_count != fc and self.ticks_since_int >= self.FL
        if self.esp and self.ticks_since_int >= self.FL and (self.turbo() > 1 or self.tv() != (self.FL, self.FL)):
            self._turbo_enter()
        if self.hit and self.spectranet and self.pc == self.IXCALL:
            self._sn_call()
            return None
        if not self.hit: return None
        if again == (self.pc, self.sp): return None
        if self._counted_ahead and self.iff1: self._again = (self.pc, self.sp)   # DI: no interrupt, no repeat
        stop = (self.pc, self.now())
        if stop == getattr(self, '_last_stop', None): return None     # the same stop, no time gone by
        self._last_stop = stop
        return self.pc

    def _turbo_step(self):
        """step() at turbo: quanta up to the next breakpoint or the TV frame's end"""
        again, self._again = getattr(self, '_again', None), None
        if again != (self.pc, self.sp): again = None
        tv = False
        while True:
            self.hit = False
            if getattr(self, '_tb_int', False):                 # (_tb_frame: a shortened quantum's interrupt)
                self._tb_int = False
                self.on_handle_active_int()
            self._tb_pending = False
            self._Spectrum__run_quantum(fast_forward=True)
            if self._spurious() and self.ticks_since_int < self.FL: continue   # (the rest of the quantum)
            if self.ticks_since_int < self.FL: break            # a breakpoint (or a stop) inside the quantum
            tv = self._turbo_boundary()
            if self.hit or tv: break
        if not self._tb: self._counted_ahead = True             # left turbo at this frame's end, counted
        if not self.hit: return None
        if again == (self.pc, self.sp): return None
        if tv and self.iff1: self._again = (self.pc, self.sp)  # the next TV frame's interrupt, then the same stop
        stop = (self.pc, self.now())
        if stop == getattr(self, '_last_stop', None): return None
        self._last_stop = stop
        return self.pc

    def press(self, *keys):
        for k in keys: self.devices.notify(KeyStroke(KEYS[k].ID, pressed=True))

    def release(self, *keys):
        for k in keys: self.devices.notify(KeyStroke(KEYS[k].ID, pressed=False))

    def screenshot(self, path, scale=2):
        """PNG of the 256 x 192 screen from display memory (not the emulator's frame)."""
        screen_png(self.read(0x4000, 6912), path, scale)


def screen_png(mem, path, scale=2):
    """PNG from the 6912 bytes of a Spectrum's display memory."""
    pal = [(0, 0, 0), (0, 0, 205), (205, 0, 0), (205, 0, 205), (0, 205, 0), (0, 205, 205), (205, 205, 0), (205, 205, 205)]
    bri = [(0, 0, 0), (0, 0, 255), (255, 0, 0), (255, 0, 255), (0, 255, 0), (0, 255, 255), (255, 255, 0), (255, 255, 255)]
    rows = []
    for y in range(192):
        base = ((y & 0xc0) << 5) | ((y & 0x07) << 8) | ((y & 0x38) << 2)
        line = bytearray()
        for cx in range(32):
            b = mem[base + cx]; a = mem[6144 + (y >> 3) * 32 + cx]
            p = bri if a & 0x40 else pal
            ink, paper = p[a & 7], p[(a >> 3) & 7]
            for bit in range(8):
                line += bytes(ink if (b << bit) & 0x80 else paper) * scale
        rows += [bytes(line)] * scale
    w, h = 256 * scale, 192 * scale
    raw = b''.join(b'\x00' + r for r in rows)
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    open(path, 'wb').write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) +
                           chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def run_together(machines, addr, count=1, on_hit=None, max_seconds=60.0):
    """Run several machines side by side, one quantum each in turn, until each
    has passed addr count more times. None of them is ever held: machines that
    wait for each other over the network must all keep running. on_hit(i, z)
    is called at every pass (the machine stands at addr then). addr can be a
    list, one address per machine (different builds)."""
    addrs = list(addr) if isinstance(addr, (list, tuple)) else [addr] * len(machines)
    for z, ad in zip(machines, addrs): z.set_breakpoint(ad)
    left = [count] * len(machines)
    end = [z.now() + int(max_seconds * 3500000) for z in machines]
    while any(n > 0 for n in left):
        for i, z in enumerate(machines):
            if z.step() == addrs[i]:
                if on_hit: on_hit(i, z)
                left[i] -= 1
            if left[i] > 0 and z.now() > end[i]:
                raise TimeoutError(f'{addrs[i]:04x} not reached, pc={z.pc:04x}')
