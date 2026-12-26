#!/usr/bin/env python3
"""A WiFi modem for Hatari's serial port: what an ESP8266 with Hayes
firmware (Zimodem, WiFi232) does for an Atari ST, emulated on a pty.

  tools/st_modem.py LINK [--log file] [--baud 19200] [--trace]
  tools/st_modem.py --listen [HOST:]PORT [--log file] [--baud 19200] [--trace]

LINK becomes a symlink to the pty's slave side: Hatari opens it as the ST's
RS-232 port (--rs232-in LINK --rs232-out LINK). --listen: a TCP listener
instead of the pty, for an emulator whose serial port is a TCP client (MAME's
bitbanger, -bitb socket.127.0.0.1:PORT: tools/bbc_match.py); one connection,
the modem ends when it closes. Command mode: AT..., the
answers OK / ERROR; ATDT host:port (or ATDhost:port, with or without
quotes) opens a TCP connection, CONNECT 19200, and the line is a plain byte
stream; a second's quiet, "+++", a second's quiet: back to command mode
(OK), the call still up: ATH hangs up, ATO goes back online. The far end closing: NO CARRIER. Echo is on until ATE0,
as on a real modem. Bytes to the ST are paced at the line's speed (8N1:
baud / 10 bytes a second), as a real modem's serial side would; the log
has every command and call, and the bytes counted each way (--trace: the
bytes themselves). SIGUSR1 cuts the link silently, as a Wi-Fi gone dead: from then on
nothing goes either way, the call left open (no NO CARRIER: the network tests' cut link).
ST_MODEM_DEAF=n (the environment): the first n "+++" missed, passed on as data (tools/modem_test.py);
ST_MODEM_DIAL_HOLD=file: the first dial connects only when the file is there.
ST_MODEM_FW: the hang-up's answers of other firmwares (default: Zimodem's, ATH always OK; "+++ATH" ignored); all
three answer ERROR to a line that is no AT command:
  stardot   "+++" ends the call itself, NO CARRIER; no ATH command, ERROR (stardot's and jsalin's esp8266_modem)
  oldnet    ATH: always NO CARRIER (00:00:07) (TheOldNet)
  retro     ATH: NO CARRIER (00:00:07) in a call, ERROR outside one; the far end closing: with the time too (RetroWiFi)
"""
import os, select, signal, socket, sys, termios, time, tty

listen = sys.argv[sys.argv.index('--listen') + 1] if '--listen' in sys.argv else None
link = None if listen else sys.argv[1]
logf = open(sys.argv[sys.argv.index('--log') + 1], 'a') if '--log' in sys.argv else None
baud = int(sys.argv[sys.argv.index('--baud') + 1]) if '--baud' in sys.argv else 19200
GUARD = 1.0
TRACE = '--trace' in sys.argv
DIAL_HOLD = os.environ.get('ST_MODEM_DIAL_HOLD', '')
FW = os.environ.get('ST_MODEM_FW', '')
TIMED = ' (00:00:07)' if FW in ('oldnet', 'retro') else ''    # after NO CARRIER
DEAF = int(os.environ.get('ST_MODEM_DEAF', 0))
BURST = float(os.environ.get('ST_MODEM_BURST', 64))   # bytes written to the pty at once, at most


def log(msg):
    if logf: logf.write(f'{time.time():.3f} {msg}\n'); logf.flush()


if listen:                                # the emulator's serial port connects here: its socket is the line
    lhost, _, lport = listen.rpartition(':')
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((lhost or '127.0.0.1', int(lport)))
    srv.listen(1)
    log(f'listening on {lhost or "127.0.0.1"}:{lport}, {baud} bps')
    line_sock, peer = srv.accept()
    srv.close()
    line_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    master = line_sock.fileno()
    log(f'the line connected from {peer[0]}:{peer[1]}')
else:
    master, slave = os.openpty()
    tty.setraw(slave)
    attrs = termios.tcgetattr(slave)
    attrs[3] &= ~termios.ECHO
    termios.tcsetattr(slave, termios.TCSANOW, attrs)
    if os.path.lexists(link): os.remove(link)
    os.symlink(os.ttyname(slave), link)   # the slave kept open here: Hatari's closing and reopening it never hangs up the pty
    log(f'pty {os.ttyname(slave)} as {link}, {baud} bps')

dead = False                              # SIGUSR1: the link cut, silently


def cut(*_):
    global dead
    dead = True
    log('the link cut (SIGUSR1): nothing goes either way from now on')


signal.signal(signal.SIGUSR1, cut)
sock, online, echo, cmd = None, False, True, b''
to_st = bytearray()                       # waiting to go to the ST, paced
budget, last_pace = 0.0, time.time()
plus, plus_since, last_from_st = 0, 0.0, 0.0
tx_count = rx_count = 0


def say(text):                            # a result code to the ST
    to_st.extend(b'\r\n' + text.encode() + b'\r\n')


def hang_up(why):
    global sock, online
    online = False
    if sock:
        sock.close(); sock = None
        log(f'hung up ({why}); to the ST {rx_count} bytes, from it {tx_count}')


def dial(arg):
    global sock, online, rx_count, tx_count, DIAL_HOLD
    arg = arg.strip().strip('"')
    host, _, port = arg.rpartition(':')
    if not host: host, port = arg, '23'
    while DIAL_HOLD and not os.path.exists(DIAL_HOLD): time.sleep(0.02)
    DIAL_HOLD = ''
    try:
        s = socket.create_connection((host, int(port)), timeout=10)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        s.setblocking(False)
    except (OSError, ValueError) as e:
        log(f'dial {arg}: {e}'); say('NO CARRIER'); return
    hang_up('a new call')
    sock, online, rx_count, tx_count = s, True, 0, 0
    log(f'dial {arg}: connected')
    say(f'CONNECT {baud}')


def command(line):
    global echo, online
    log(f'command {line!r}')
    u = line.upper()
    if not u.startswith('AT'):
        if FW: say('ERROR')
        return
    body = line[2:]
    if body.upper().startswith('DT') or body.upper().startswith('DP'): dial(body[2:]); return
    if body.upper().startswith('D') and len(body) > 1: dial(body[1:]); return
    if u.startswith('ATH') and FW == 'stardot': say('ERROR'); return
    if u.startswith('ATH'):
        had = sock is not None; hang_up('ATH')
        say('ERROR' if FW == 'retro' and not had else 'NO CARRIER' + TIMED if FW else 'OK'); return
    if u.startswith('ATO'):
        if sock: online = True; log('back online'); say(f'CONNECT {baud}')
        else: say('NO CARRIER')
        return
    if u.startswith('ATE0'): echo = False
    if u.startswith('ATE1'): echo = True
    say('OK')                             # ATZ, AT&F, ATNET0, ATV1 ... all accepted


while True:
    now = time.time()
    if online and plus == 3 and now - last_from_st >= GUARD:   # the guard after "+++": command mode, the call kept
        if DEAF:
            DEAF -= 1; plus = 0; log('escape missed (ST_MODEM_DEAF): passed on')
            try: sock.sendall(b'+++'); tx_count += 3
            except OSError: hang_up('the far end reset'); say('NO CARRIER' + TIMED)
        else:
            log('escape: command mode'); plus, online, cmd = 0, False, b''
            if FW == 'stardot': hang_up('+++'); say('NO CARRIER')
            else: say('OK')
    budget = min(budget + (now - last_pace) * baud / 10, BURST); last_pace = now
    n = int(min(budget, len(to_st)))
    if n:
        os.write(master, bytes(to_st[:n])); del to_st[:n]; budget -= n
    rl = [master] + ([sock] if sock and len(to_st) < 4096 else [])   # the far end read while the ST keeps up
    r, _, _ = select.select(rl, [], [], 0.002 if to_st else 0.05)
    if dead:                              # the link cut: what comes from either side is dropped
        if master in r:
            try: gone = not os.read(master, 4096)
            except OSError: gone = True
            if gone and listen: sys.exit(0)
        if sock and sock in r:            # (the far end closing meanwhile: closed here too, unsaid)
            try: closed = sock.recv(4096) == b''
            except BlockingIOError: closed = False
            except OSError: closed = True
            if closed: sock.close(); sock = None
        to_st.clear()
        continue
    if master in r:
        try: data = os.read(master, 4096)
        except OSError: data = b''
        if listen and not data:           # the emulator went away: so does the modem
            hang_up('the line closed'); log('the line closed'); sys.exit(0)
        if TRACE and data: log(f'ST> {data!r}')
        for b in data:
            c = bytes([b])
            if online:                    # online: to the far end, "+++" after a quiet second held back
                if c == b'+' and (plus or time.time() - last_from_st >= GUARD) and plus < 3:
                    plus += 1; last_from_st = time.time(); continue
                try:
                    if plus:
                        sock.sendall(b'+' * plus); tx_count += plus; plus = 0
                    sock.sendall(c); tx_count += 1
                except OSError:           # the far end gone (reset): the call ends, as a modem says
                    plus = 0; hang_up('the far end reset'); say('NO CARRIER' + TIMED); continue
                last_from_st = time.time()
            else:
                last_from_st = time.time()
                if echo: to_st.extend(c)
                if c == b'\r':
                    line, cmd = cmd.decode('latin-1').strip(), b''
                    if line: command(line)
                elif c in (b'\x08', b'\x7f'): cmd = cmd[:-1]
                elif c != b'\n': cmd += c
    if sock and sock in r:
        try: data = sock.recv(4096)
        except BlockingIOError: data = None
        except OSError: data = b''
        if data == b'':
            hang_up('the far end closed'); say('NO CARRIER' + TIMED)
        elif data and online:
            if TRACE: log(f'<ST {data!r}')
            to_st.extend(data); rx_count += len(data)
        elif data: log(f'{len(data)} bytes from the far end in command mode, dropped')
