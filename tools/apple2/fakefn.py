#!/usr/bin/env python3
"""A fake FujiNet for the Apple II tests (docs/port-apple2.md, step 2): one
SmartPort unit, NETWORK, its N1 a TCP connection, spoken to by the "SP over
SLIP" card of FujiNetWIFI/AppleWin's fork (tools/ci/applewin_fn.sh) over its
TCP listener, as FujiNet-PC's Apple build does it (fujinet-firmware
lib/bus/iwm/iwm_slip.cpp, lib/devrelay; the requests: the firmware wiki's
"Apple II SP over SLIP").

  from fakefn import FakeFujiNet
  fn = FakeFujiNet(port)     # connects to the card's listener (APPLEWIN_SP_PORT), answers in a thread
  ...
  fn.close()

  tools/apple2/fakefn.py PORT     the same, on its own, until interrupted (-v: each request)

What it answers (each request: sequence, command, parameter count, unit, ...;
each response: sequence, status, data):
  INIT ($05)                 unit 1: the last (status $28), so the card counts one unit
  STATUS ($00) code 3        the device information block: "NETWORK", type $11
  STATUS ($00) code 'S'      bytes waiting (16 bits), connected, error (1: none, 136: closed)
  CONTROL ($04) 'O'          open: [length 2][mode][translation]["N:TCP://host:port/"] -> a TCP connect
  CONTROL ($04) 'C'          close
  READ ($08), WRITE ($09)    the connection's bytes (at most the count asked)
  others                     status 0
The card's call returns only when this answers: in the emulator a SmartPort
call costs no CPU time (a real FujiNet's does: unmeasured)."""
import os, re, select, socket, sys, threading

END, ESC, ESC_END, ESC_ESC = 0xC0, 0xDB, 0xDC, 0xDD


def slip(data):
    out = bytearray([END])
    for b in data:
        out += bytes([ESC, ESC_END]) if b == END else bytes([ESC, ESC_ESC]) if b == ESC else bytes([b])
    return bytes(out + bytes([END]))


class FakeFujiNet:
    def __init__(self, port, host='127.0.0.1', verbose=False):
        self.verbose = verbose
        self.card = socket.create_connection((host, port), timeout=10)
        self.card.settimeout(None)
        self.net = None                                     # N1's TCP connection
        self.inq = bytearray()                              # what came from it, not read yet
        self.closed = True
        self.requests = 0
        self.alive = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def close(self):
        self.alive = False
        for s in (self.card, self.net):
            try: s and s.close()
            except OSError: pass

    def _log(self, *a):
        if self.verbose: print('fakefn:', *a, file=sys.stderr, flush=True)

    def _pump(self):                                        # the connection's bytes, as they come
        if not self.net: return
        while True:
            r, _, _ = select.select([self.net], [], [], 0)
            if not r: return
            try: d = self.net.recv(4096)
            except OSError: d = b''
            if not d:
                self.net.close(); self.net = None; self.closed = True
                return
            self.inq += d

    def _answer(self, req):
        seq, cmd, unit = req[0], req[1], req[3]
        self.requests += 1
        if cmd == 0x05:                                     # INIT: one unit, the last
            return bytes([seq, 0x28 if unit >= 1 else 0])
        if cmd == 0x00:                                     # STATUS
            code = req[6]
            if code == 3:                                   # the device information block
                name = b'NETWORK'
                return bytes([seq, 0, 0xF8, 0, 0, 0, len(name)]) + name.ljust(16, b' ') + bytes([0x11, 0x00, 0x00, 0x01])
            if code == ord('S'):
                self._pump()
                n = min(len(self.inq), 0xFFFF)
                return bytes([seq, 0, n & 0xFF, n >> 8, 0 if self.closed and not n else 1, 136 if self.closed else 1])
            return bytes([seq, 0, 0, 0, 0, 0])
        if cmd == 0x04:                                     # CONTROL
            code, payload = req[6], req[11:]
            data = payload[2:2 + (payload[0] | payload[1] << 8)] if len(payload) >= 2 else b''
            if code == ord('O'):
                spec = data[2:].split(b'\0')[0].decode('latin-1')
                m = re.match(r'N\d?:TCP://([^:/]+):(\d+)', spec)
                self._log('open', spec)
                if self.net: self.net.close()
                self.net, self.inq, self.closed = None, bytearray(), True
                if not m: return bytes([seq, 0x21])
                try:
                    self.net = socket.create_connection((m.group(1), int(m.group(2))), timeout=5)
                    self.net.settimeout(None)
                    self.closed = False
                except OSError as e:
                    self._log('connect failed', e)
                    return bytes([seq, 0x27])
                return bytes([seq, 0])
            if code == ord('C'):
                self._log('close')
                if self.net: self.net.close()
                self.net, self.inq, self.closed = None, bytearray(), True
            return bytes([seq, 0])
        if cmd == 0x08:                                     # READ
            want = req[6] | req[7] << 8
            self._pump()
            d = bytes(self.inq[:want]); del self.inq[:len(d)]
            return bytes([seq, 0]) + d if d else bytes([seq, 0x27])
        if cmd == 0x09:                                     # WRITE
            n = req[6] | req[7] << 8
            if not self.net: return bytes([seq, 0x27])
            try: self.net.sendall(bytes(req[11:11 + n]))
            except OSError: return bytes([seq, 0x27])
            return bytes([seq, 0])
        return bytes([seq, 0])

    def _run(self):
        buf, frame, esc = bytearray(), None, False
        while self.alive:
            try: d = self.card.recv(4096)
            except OSError: return
            if not d: return
            for b in d:                                     # SLIP frames: END ... END
                if b == END:
                    if frame:
                        resp = self._answer(bytes(frame))
                        self._log(f'req {frame[1]:02x} unit {frame[3]} -> {resp[1]:02x} {len(resp) - 2} bytes')
                        try: self.card.sendall(slip(resp))
                        except OSError: return
                    frame = bytearray()
                elif frame is None: continue
                elif esc:
                    frame.append(END if b == ESC_END else ESC if b == ESC_ESC else b); esc = False
                elif b == ESC: esc = True
                else: frame.append(b)


if __name__ == '__main__':
    fn = FakeFujiNet(int(sys.argv[1]), verbose='-v' in sys.argv)
    try: fn.thread.join()
    except KeyboardInterrupt: fn.close()
