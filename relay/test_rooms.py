#!/usr/bin/env python3
"""Lasting rooms through the relay (docs/rooms-design.md, "Test plan"): room
kinds, the lobby lines and their window, the countdown and sitting out, AWAY,
the slot dealing, SETUP and start, the gone marker and its stall rule,
forfeits, ENDING and the scores, rematches, the host leaving, the idle close,
the list room, aliases and the failed-join limit.

Usage:
  test_rooms.py --list                the tests' names (ONLY=t_kinds,t_window test_rooms.py: only those)
  test_rooms.py                       starts relay.py with the short settings
                                      below, tests it, stops it (its ports:
                                      RELAY_PORT when set, with RELAY_TCP_PORT
                                      or the next one; else two free ones)
  test_rooms.py ws://HOST:PORT/net    a relay already running with SETTINGS
                                      (uvicorn believes X-Forwarded-For from 127.0.0.1)
                                      or the production relay (mz-catalog's net.js, under
                                      `wrangler dev` or on staging) with SETTINGS as its
                                      vars, and RELAY_TEST_EVICT=1 (the eviction hook) and
                                      RELAY_TEST_XFF=1 (X-Forwarded-For believed, for
                                      t_join_limit's addresses)
A connection opens with its first message, and its URL names the room as the
production relay needs (create=1 or code=, see test_relay.py); relay.py ignores
the query. Messages go as compact JSON, as the devices write them, so IDLE is
the exact line the production relay answers without waking.
Exit status: the number of failures.
"""
import asyncio, json, math, os, random, socket, subprocess, sys, time, urllib.error, urllib.request
import websockets

GAME, BUILD = 0x424E, 0x0101
# the relay's settings for this test: short, but in the design's proportions
# (the 2 s co-op skew stays under RELAY_GONE_S)
SETTINGS = {"RELAY_GONE_S": "3", "RELAY_END_S": "2", "RELAY_STALL_S": "6", "RELAY_SILENT_S": "3",
            "RELAY_IDLE_S": "16", "RELAY_COUNTDOWN_S": "2", "RELAY_LIST_S": "1", "RELAY_JOIN_FAILS": "5",
            "RELAY_JOIN_WINDOW_S": "8", "RELAY_REMOVED_S": "5", "RELAY_TICK_S": "0.1",
            "RELAY_PERMANENT_BUILD": str(BUILD), "RELAY_PERMANENT_HOST_S": "8", "RELAY_PERMANENT_REMOVE_PENALTY_S": "3",
            "RELAY_PERMANENT_HOLD_S": "3", "RELAY_CREATES": "30", "RELAY_CREATE_WINDOW_S": "8", "RELAY_HELLO_S": "4",
            "RELAY_SLOW_S": "5", "RELAY_MSG_BURST": "1000", "RELAY_FRAME_END": "500"}
GONE_S, END_S, STALL_S, SILENT_S, IDLE_S, COUNTDOWN_S, REMOVED_S = (float(SETTINGS[k]) for k in (
    "RELAY_GONE_S", "RELAY_END_S", "RELAY_STALL_S", "RELAY_SILENT_S", "RELAY_IDLE_S", "RELAY_COUNTDOWN_S",
    "RELAY_REMOVED_S"))
PERMANENT_HOST_S, PENALTY_S, HOLD_S = (float(SETTINGS[k]) for k in (
    "RELAY_PERMANENT_HOST_S", "RELAY_PERMANENT_REMOVE_PENALTY_S", "RELAY_PERMANENT_HOLD_S"))
URL = sys.argv[1] if len(sys.argv) > 1 else None
URL_IS_LOCAL = URL is None                       # relay.py started here: its functions are tested in-process too
TCP = None                      # (host, port) of the relay's JSON-lines port, when we started it

UP, DOWN, RIGHT, LEFT, SPACE, BREAK = 0x01, 0x02, 0x04, 0x08, 0x10, 0x80
NOKEY = 0x20                    # a KEYS bit no relay acts on: it only counts as a key (against the idle close)
MARK = "ffffffff"
PERMANENT = ("PLAY", "CZSK")    # the relay's permanent rooms (RELAY_PERMANENT, its default): listed first, always

fails = 0


def check(cond, what):
    global fails
    print(("ok   " if cond else "FAIL ") + what, flush=True)
    if not cond:
        fails += 1


HELLO_VERSION = 1                # (t_menu: 2, a game that moves the highlight itself)


def hello(local=1, mode=1, code=b"\0\0\0\0", name=None):
    """HELLO; with a name, bytes 8..15 as the game sends them (blank: '-'); without, a 0x0800 build's 8 bytes"""
    b = bytes([0x81, HELLO_VERSION, local, mode]) + code
    return b if name is None else b + (name.encode("latin-1") + b"--------")[:8]


def end_msg(frame=100, h=0x1234, mode=1, stage=1, players=((3, 0), (1, 0), (0, 0), (0, 0))):
    b = bytes([0x83, frame & 0xFF, frame >> 8, h & 0xFF, h >> 8, mode, stage])
    for wins, score in players:
        b += bytes([wins, score & 0xFF, score >> 8])
    return b


class Client:
    """A machine: speaks the protocol, keeps the lobby rows the relay sends,
    acknowledges relay messages with KEYS (unless told not to), says IDLE
    every second in the lobby."""
    def __init__(self, name):
        self.name = name
        self.events = []             # every message, in order: dicts, and ("bin", bytes)
        self.rows = [""] * 8
        self.hl = [False] * 8
        self.relay = []              # relay messages (bytes), in order
        self.lines = []              # (row, text) of every LINE
        self.recv = 0                # relay messages received
        self.keys = 0
        self.auto_ack = True
        self.slow_ack = 0            # > 0: relay messages other than NOP are acknowledged this much later
        self.slow_nop = 0            # > 0: NOPs are acknowledged this much later
        self.hold_nop = False        # a NOP is acknowledged only with the next message
        self.trap = None             # 'lag', 'nop', 'hold': a NOP on its way when a match starts (t_delay)
        self.trapped = 0             # how often a NOP was held through a match start
        self.heartbeat = True
        self.in_match = False
        self.violations = []         # relay messages that came during a match
        self.inputs = []             # (slot, frame, data hex) of input lines
        self.changed = asyncio.Event()
        self.close_code = None       # the relay's close code, once closed

    async def open(self, query="", ip=None, bin=False, game=GAME, ua=None):
        """the connection's settings; it opens with the first message (ua: its User-Agent)"""
        self.url = URL + "?game=%d" % game + query + ("&bin=1" if bin else "")
        self.headers = {"X-Forwarded-For": ip} if ip else None
        self.ua = ua
        self.ws = self.reader = self.beat = None
        return self

    async def connect(self, first):
        """the room in the URL, for the production relay: create=1, or the code joined"""
        url = self.url + ("&code=" + first["code"] if first.get("op") == "join" else "&create=1")
        ua = {"user_agent_header": self.ua} if self.ua else {}
        self.ws = await websockets.connect(url, additional_headers=self.headers, **ua)
        self.reader = asyncio.create_task(self._read())
        self.beat = asyncio.create_task(self._beat())

    async def send(self, obj):
        if self.ws is None:
            await self.connect(obj)
        await self.ws.send(json.dumps(obj, separators=(",", ":")))

    async def up(self, b: bytes):
        await self.send({"op": "msg", "to": 127, "data": b.hex()})

    async def press(self, keys):
        self.keys = keys
        await self.up(bytes([0x82, keys, self.recv & 0xFF]))

    async def tap(self, keys):
        await self.press(keys)
        await asyncio.sleep(0.05)
        await self.press(0)

    async def _read(self):
        try:
            async for m in self.ws:
                if isinstance(m, bytes):
                    self.events.append(("bin", m))
                    self.inputs.append((m[0], m[1] | m[2] << 8, m[3:].hex()))
                else:
                    d = json.loads(m)
                    d["_raw"] = m
                    self.events.append(d)
                    op = d.get("op")
                    if op == "msg" and d.get("from") == 127:
                        b = bytes.fromhex(d["data"])
                        self.recv += 1
                        self.relay.append(b)
                        if self.in_match:
                            self.violations.append(b)
                        if b[0] == 1:
                            self.rows[b[1] & 7] = b[2:].decode()
                            self.hl[b[1] & 7] = bool(b[1] & 0x80)
                            self.lines.append((b[1] & 7, b[2:].decode()))
                        if self.trap and not self.in_match:
                            await self._trap(b)
                        elif self.auto_ack and not self.in_match:
                            if self.hold_nop and b[0] == 0:   # a NOP waits for the next message's KEYS
                                pass
                            elif (self.slow_ack and b[0] != 0) or (self.slow_nop and b[0] == 0):
                                asyncio.create_task(self._ack_later(self.slow_ack if b[0] else self.slow_nop))
                            else:
                                await self.up(bytes([0x82, self.keys, self.recv & 0xFF]))
                    elif op == "start":
                        self.in_match = True
                    elif op == "room":
                        self.in_match = False
                        if self.trap == "hold":
                            self.trap = "lag"
                    elif op == "input":
                        self.inputs.append((d["slot"], d["frame"], d["data"]))
                self.changed.set()
        except websockets.exceptions.ConnectionClosed as e:
            self.close_code = e.rcvd.code if e.rcvd else None
        self.events.append({"op": "_closed"})
        self.changed.set()

    async def _trap(self, b):
        """'lag': every KEYS leaves the newest relay message unacknowledged, so the window is never empty
        and the relay sends no NOP. The countdown's last line: everything acknowledged ('nop'), so the
        relay sends a NOP at once, before FLAGS off and SETUP. That NOP and all after it: no KEYS until
        the match is over ('hold'), as the game, which leaves for the match without a KEYS."""
        if self.trap == "hold":
            return
        if self.trap == "nop" and b[0] == 0:
            self.trap, self.trapped = "hold", self.trapped + 1
            return
        if self.trap == "lag" and not (b[0] == 1 and b"MATCH STARTS IN 1" in b):
            if self.recv > 1:
                await self.up(bytes([0x82, self.keys, (self.recv - 1) & 0xFF]))
            return
        self.trap = "nop"
        await self.up(bytes([0x82, self.keys, self.recv & 0xFF]))

    async def _ack_later(self, seconds):
        await asyncio.sleep(seconds)
        if self.in_match:                        # (no KEYS in a match)
            return
        try:
            await self.up(bytes([0x82, self.keys, self.recv & 0xFF]))
        except websockets.exceptions.ConnectionClosed:
            pass

    async def _beat(self):
        while True:
            await asyncio.sleep(1)
            if self.heartbeat and not self.in_match:
                try:
                    await self.up(b"\x80")
                except websockets.exceptions.ConnectionClosed:
                    return

    async def wait(self, pred, timeout=5.0):
        """until pred() holds; returns its value, or None after the timeout"""
        end = time.monotonic() + timeout
        while True:
            v = pred()
            if v:
                return v
            left = end - time.monotonic()
            if left <= 0:
                return None
            self.changed.clear()
            try:
                await asyncio.wait_for(self.changed.wait(), left)
            except asyncio.TimeoutError:
                pass

    def ops(self, op):
        return [e for e in self.events if isinstance(e, dict) and e.get("op") == op]

    async def wait_op(self, op, n=1, timeout=5.0):
        r = await self.wait(lambda: len(self.ops(op)) >= n and self.ops(op)[n - 1], timeout)
        return r

    def kinds(self, k):
        return [b for b in self.relay if b[0] == k]

    def closed(self):
        return any(isinstance(e, dict) and e.get("op") == "_closed" for e in self.events)

    async def create(self, local=1, mode=1, code=b"\0\0\0\0", build=BUILD, lasting=True, name=None):
        await self.send({"op": "create", "game": GAME, "build": build, "slots": 4, "bytes": 4, "settings": ""})
        r = await self.wait_op("room")
        self.code = r["code"]
        if lasting:
            await self.up(hello(local, mode, code, name))
            if not await self.wait(lambda: self.kinds(1)):          # the room is lasting once lines come
                raise RuntimeError(f"{self.name}: no lobby line after HELLO")
        return r

    async def join(self, code, build=BUILD, local=1, lasting=True, name=None):
        try:
            await self.send({"op": "join", "game": GAME, "build": build, "code": code})
        except websockets.exceptions.ConnectionClosed:
            pass                                 # the production relay refuses an unknown code at connect

        r = await self.wait(lambda: (self.ops("room") or self.ops("error")) and (self.ops("room") + self.ops("error"))[0])
        if r and r["op"] == "room" and lasting:
            await self.up(hello(local, name=name))
        return r

    async def input(self, frame, data="01000000"):
        await self.send({"op": "input", "frame": frame, "data": data})

    async def close(self):
        self.heartbeat = False
        if self.ws is None:
            return
        self.beat.cancel()
        try:
            await self.ws.close()
        except Exception:
            pass
        self.reader.cancel()


def test_ip():
    """an address of its own (198.18.0.0/15, for tests), for a client whose claims must not count against
    the test machine's address: every claim counts towards the failed-join limit"""
    return "198.18.%d.%d" % (random.randint(0, 255), random.randint(1, 254))


async def open_clients(n, **kw):
    return [await Client(chr(65 + i)).open(**kw) for i in range(n)]


async def lasting_room(n, locals_=None, mode=1):
    """n machines in a fresh lasting room, the first the host; their lobbies drawn"""
    cs = await open_clients(n)
    locals_ = locals_ or [1] * n
    await cs[0].create(local=locals_[0], mode=mode)
    for c, l in zip(cs[1:], locals_[1:]):
        await c.join(cs[0].code, local=l)
    for c in cs:
        await c.wait(lambda c=c: c.rows[0].startswith("ROOM") and c.rows[n].strip())
    return cs


async def keep_awake(cs, every=2.0):
    """NOKEY now and then on each machine in cs (a list that may change), on top of what it holds: over
    a real network a long test takes more than RELAY_IDLE_S, and its rooms must not close idle meanwhile"""
    async def nudge(c):
        try:
            await c.press(c.keys | NOKEY)
            await asyncio.sleep(0.05)
            await c.press(c.keys & ~NOKEY)
        except websockets.exceptions.ConnectionClosed:
            pass
    while True:
        await asyncio.sleep(every)
        await asyncio.gather(*(nudge(c) for c in list(cs) if c.ws is not None and not c.closed()))


async def close_all(cs):
    for c in cs:
        await c.close()


def is_host(c):
    """c's lobby is the host's: its start row, or a removal armed, or the countdown's cancel (the host's own row
    is no mark: in the lobby its highlight is the cursor's)"""
    return (any(t in c.rows[7] for t in ("SPACE START", "LEFT RIGHT MODE", "UP DOWN OR SPACE - NO"))
            or "BREAK CANCELS" in c.rows[6])


async def remove_row(h, row, timeout=5.0):
    """the host h removes the machine on lobby row `row` (2 to 4) with its menu: the cursor up to MODE, DOWN
    to the row, LEFT or RIGHT to arm, LEFT or RIGHT again; whether it was armed"""
    for _ in range(4):
        await h.tap(UP)
    for _ in range(row - 1):
        await h.tap(DOWN)
    await h.wait(lambda: h.hl[row], timeout)
    await h.tap(RIGHT)
    armed = await h.wait(lambda: h.rows[row].endswith("REMOVE") and "REMOVE MACHINE" in h.rows[5], timeout)
    await asyncio.sleep(0.3)                     # (a confirm sooner than 250 ms after the arm only arms)
    await h.tap(LEFT)
    return armed


async def start_match(cs, host=None):
    """the host starts; returns each player's start (None for those not playing)"""
    host = host or cs[0]
    n0 = {c: len(c.ops("start")) for c in cs}
    await host.tap(SPACE)
    await host.wait(lambda: len(host.ops("start")) > n0[host], COUNTDOWN_S + 4)
    await asyncio.sleep(0.3)
    return [c.ops("start")[-1] if len(c.ops("start")) > n0[c] else None for c in cs]


async def play(cs, frames, data=None):
    """every client sends these frames (data per client or the default)"""
    for f in frames:
        for i, c in enumerate(cs):
            await c.input(f, data[i] if data else "01000000")


async def finish(cs, end=None):
    n0 = {c: len(c.ops("room")) for c in cs}
    for c in cs:
        await c.up(end or end_msg())
    for c in cs:
        await c.wait(lambda c=c: len(c.ops("room")) > n0[c])


# ---------------------------------------------------------------------------

async def t_kinds():
    print("-- room kinds, old clients")
    a, b = await open_clients(2)
    await a.create(lasting=False)
    r = await b.join(a.code, lasting=False)
    check(r["op"] == "room" and r["slot"] == 1, "no HELLO: a classic room, join as today")
    await a.send({"op": "ready", "ready": 1}); await b.send({"op": "ready", "ready": 1})
    check(await b.wait_op("start") is not None, "classic: ready -> start as today")
    await close_all([a, b])

    a, b = await open_clients(2)
    await a.create(lasting=False)
    await b.join(a.code, lasting=False)
    await b.up(hello())                          # a new client joining a classic room
    await asyncio.sleep(1)
    check(not b.relay and not a.relay, "HELLO from a joiner of a classic room: ignored, no lines (RELAY TOO OLD)")
    await close_all([a, b])

    a, old = await open_clients(2)
    await a.create()
    check(await a.wait(lambda: a.rows[0].startswith("ROOM " + a.code)), "HELLO makes the room lasting: lines")
    r = await old.join(a.code, build=0x0100, lasting=False)
    check(r["op"] == "error" and r["code"] == 6, "an old client meets a lasting room: error 6 (BUILD MISMATCH)")
    t = await Client("T").open()
    await t.send({"op": "join", "game": GAME, "build": 0x0101, "code": a.code})
    await t.send({"op": "ready", "ready": 1})
    await asyncio.sleep(0.5)
    check(not t.ops("start") and not t.ops("error"), "ready in a lasting room: ignored")
    await t.send({"op": "msg", "to": 0, "data": "0401"})
    e = await t.wait_op("error")
    check(e and e["code"] == 10, "a msg between members of a lasting room: error 10")
    await t.up(b"\x80")
    check(await t.wait_op("pong") is not None and t.ops("pong")[0]["_raw"].replace(" ", "") == '{"op":"pong"}',
          "IDLE gets {\"op\":\"pong\"}")
    await close_all([a, old, t])


async def t_window():
    print("-- the window")
    a, b = await open_clients(2)
    await a.create()
    b.auto_ack = False
    await b.join(a.code)
    await b.wait(lambda: b.recv >= 4)
    await asyncio.sleep(0.8)
    check(b.recv == 4, f"never more than 4 unacknowledged ({b.recv})")
    await b.press(0)                             # KEYS with count 4
    await b.wait(lambda: b.recv >= 8)
    await asyncio.sleep(0.5)
    check(b.recv == 8, f"KEYS acknowledges: 4 more ({b.recv})")
    await b.up(bytes([0x82, 0, 200]))            # above what was sent
    await asyncio.sleep(0.5)
    check(b.recv == 8, "an acknowledgement above what was sent is ignored")
    b.auto_ack = True
    await b.press(0)
    check(await b.wait(lambda: b.rows[7].strip() and "MACHINE 1 STARTS" in b.rows[7]), "acknowledged: the screen completes")
    check(await b.wait(lambda: len(b.kinds(0)) == 4, 3), "4 NOPs sample the round trip")
    check(b.rows[2].startswith("2 ") and b.hl[2] and not b.hl[1], "the member's own row is highlighted")
    await close_all([a, b])


async def t_tcp():
    if not TCP:
        return
    print("-- the TCP JSON-lines port")
    a = await Client("A").open()
    await a.create()
    r, w = await asyncio.open_connection(*TCP)
    w.write((json.dumps({"op": "join", "game": GAME, "build": BUILD, "code": a.code}) + "\n").encode())
    room = json.loads(await asyncio.wait_for(r.readline(), 3))
    check(room == {"op": "room", "code": a.code, "slot": 1, "slots": 4, "bytes": 4, "settings": ""},
          "a TCP member joins a lasting room (room with every field)")
    w.write((json.dumps({"op": "msg", "to": 127, "data": hello().hex()}) + "\n").encode())
    got = []
    while len(got) < 4:
        m = json.loads(await asyncio.wait_for(r.readline(), 3))
        if m["op"] == "msg":
            got.append(m)
    check(all(m["from"] == 127 for m in got), "it gets the lines from 127")
    w.close()
    await a.close()


async def t_start():
    print("-- starting")
    a, b = await open_clients(2)
    await a.create(local=1)
    await a.wait(lambda: "WAITING FOR PLAYERS" in a.rows[5])
    await a.tap(SPACE)
    await asyncio.sleep(0.6)
    check(not a.kinds(4), "one player: SPACE does not start")
    await a.close()

    a.__init__("A"); await a.open()
    await a.create(local=2, mode=0)
    check(await a.wait(lambda: "SPACE START" in a.rows[7]), "two local players on one machine: SPACE START")
    s = (await start_match([a]))[0]
    setup = a.kinds(2)[-1]
    check(s is not None and s["mask"] == 1 and s["frame"] == 0, "a one-machine match starts, mask 1")
    check(setup[:7] == bytes([2, 0, 2, 0, 1, 0xFF, 0xFF]) and 1 <= setup[7] <= 8,
          f"SETUP: co-op, 2 players, table 0 1, delay {setup[7]}")
    await play([a], range(5))
    await finish([a], end_msg(frame=5, mode=0, stage=3, players=((0, 1200), (0, 300), (0, 0), (0, 0))))
    check(await a.wait(lambda: "GAME OVER - STAGE 3" in a.rows[5]) and a.rows[1].endswith("1200 300"),
          f"co-op: best scores per local player ({a.rows[1].strip()})")
    await close_all([a, b])


async def t_countdown():
    print("-- countdown, sitting out, slots, SETUP, start, rematch")
    a, b, c = await lasting_room(3)
    await a.wait(lambda: "SPACE START" in a.rows[7])
    await a.tap(SPACE)
    check(await a.wait(lambda: a.kinds(4) and a.kinds(4)[-1] == bytes([4, 1])), "FLAGS on to the host")
    check(await b.wait(lambda: b.kinds(4)) and await c.wait(lambda: c.kinds(4)), "FLAGS on to every member")
    check(await a.wait(lambda: "BREAK CANCELS" in a.rows[6]) and await b.wait(lambda: "PRESS BREAK TO SIT OUT" in b.rows[6]),
          "the host reads BREAK CANCELS, the others PRESS BREAK TO SIT OUT")
    d = await Client("D").open()
    await d.join(a.code)
    await b.tap(BREAK)                           # B sits out
    await c.tap(BREAK); await c.tap(BREAK)       # C undoes it
    check(await b.wait(lambda: "YOU SIT OUT THIS MATCH" in b.rows[5]), "BREAK: YOU SIT OUT THIS MATCH")
    await a.wait(lambda: len(a.ops("start")) == 1, COUNTDOWN_S + 4)
    await asyncio.sleep(0.3)
    counts = [t for r, t in a.lines if r == 5 and "MATCH STARTS IN" in t]
    check(any("IN 2" in t for t in counts) and any("IN 1" in t for t in counts), f"the countdown rows count down ({len(counts)} updates)")
    check(not d.kinds(4), "a joiner during the countdown gets no FLAGS")
    sa, sc = a.ops("start")[0], c.ops("start")
    check(sc and sa["seed"] == sc[0]["seed"] and sa["mask"] == 0b11, f"start to A and C, mask {sa['mask']:#x}")
    check(not b.ops("start") and not d.ops("start"), "no start to the member sitting out or the late joiner")
    croom = [e for e in c.events if isinstance(e, dict) and e.get("op") == "room"]
    check(len(croom) == 2 and croom[-1]["slot"] == 1 and set(croom[-1]) - {"_raw"} == {"op", "code", "slot", "slots", "bytes", "settings"},
          "C is dealt slot 1 (B keeps lobby slot 1): a room with every field")
    order = [e.get("op") if isinstance(e, dict) and e.get("op") != "msg" else ("setup" if bytes.fromhex(e["data"])[0] == 2 else "msg")
             for e in c.events if isinstance(e, dict)]
    i_room = len(order) - 1 - order[::-1].index("room")
    check(i_room < order.index("setup") < order.index("start"), "C: room, then SETUP, then start")
    check(a.kinds(4)[-1] == bytes([4, 0]) and b.kinds(4)[-1] == bytes([4, 0]), "FLAGS off at the end of the countdown")
    check(a.kinds(2)[-1][1:7] == bytes([1, 2, 0, 4, 0xFF, 0xFF]), "SETUP: deathmatch, 2 players, table 0 4")
    await play([a, c], range(10))
    await asyncio.sleep(0.3)
    check([x for x in a.inputs if x[0] == 1][:10] == [(1, f, "01000000") for f in range(10)], "A gets C's inputs as slot 1")
    check(not b.inputs and not d.inputs, "the member sitting out and the joiner get no inputs")
    check(await b.wait(lambda: "YOU SIT OUT THIS MATCH" in b.rows[5]) and await d.wait(lambda: "YOU PLAY NEXT" in d.rows[5]),
          "lines during the match: sitting out, YOU PLAY NEXT")
    check(not a.violations and not c.violations, "no LINE or FLAGS reaches a member in a match")
    await finish([a, c], end_msg(frame=10, players=((3, 0), (1, 0), (0, 0), (0, 0))))
    check(await a.wait(lambda: "PLAYER 1 WINS THE MATCH" in a.rows[5]), "ENDs agree: the score")
    check(await b.wait(lambda: b.rows[1].endswith(" 1") and b.rows[2].endswith(" 0")), "everyone's lobby shows A 1")
    # the rematch: all four play, frames from 0, a new seed
    s2 = await start_match([a, b, c, d])
    check(all(s2) and s2[0]["mask"] == 0b1111 and s2[0]["seed"] != sa["seed"], "rematch: all four, a new seed")
    n = len(b.inputs)
    await a.input(0)
    await b.wait(lambda: len(b.inputs) > n)
    check(b.inputs[-1] == (0, 0, "01000000"), "the second match's frames start from 0")
    await close_all([a, b, c, d])


async def t_cancel():
    print("-- cancelling")
    a, b = await lasting_room(2)
    await a.press(BREAK | SPACE)                 # 0x80 wins over SPACE: no start
    await asyncio.sleep(0.5)
    check(not a.kinds(4), "BREAK+SPACE in the lobby does not start")
    await a.press(0)
    await a.tap(SPACE)
    await a.wait(lambda: a.kinds(4))
    await a.press(BREAK | SPACE)                 # the host's BREAK (CAPS SHIFT + SPACE) cancels
    check(await a.wait(lambda: a.kinds(4)[-1] == bytes([4, 0]) and "START CANCELLED" in a.rows[5]), "the host's BREAK cancels")
    await a.press(SPACE)                         # BREAK released, SPACE still held: no edge
    await asyncio.sleep(COUNTDOWN_S + 0.5)
    check(len(a.kinds(4)) == 2 and not a.ops("start"), "a BREAK held across the cancel does not restart the countdown")
    await a.press(0)
    await a.tap(SPACE)
    check(await a.wait(lambda: len(a.kinds(4)) == 3), "a fresh SPACE starts again")
    await b.tap(BREAK)                           # B sits out: too few players
    check(await a.wait(lambda: "NOT ENOUGH PLAYERS" in a.rows[5], COUNTDOWN_S + 4) and not a.ops("start"),
          "too few players after sitting out: NOT ENOUGH PLAYERS")
    c = await Client("C").open()
    await c.join(a.code)
    await c.wait(lambda: c.rows[3].strip())
    await a.tap(SPACE)
    await b.wait(lambda: len(b.kinds(4)) >= 3)
    await a.close()
    check(await b.wait(lambda: b.kinds(4)[-1] == bytes([4, 0]) and "HOST LEFT" in b.rows[5]), "the host leaving cancels")
    check(await b.wait(lambda: "SPACE START" in b.rows[7] and b.rows[1].startswith("1 ")), "the next in join order becomes host")
    s = await start_match([b, c])
    check(s[0] and s[1] and s[0]["mask"] == 0b11, "the new host starts")
    await close_all([b, c])


async def t_away():
    print("-- AWAY")
    a, b, c = await lasting_room(3, locals_=[2, 2, 1])
    await start_match([a, b, c])
    check(a.kinds(2)[-1][3:7] == bytes([0, 1, 4, 5]), "C has no seat (a watcher)")
    await play([a, b, c], range(5), data=["01000000", "00000085", "00000000"])
    await finish([a, b, c])
    check(await a.wait(lambda: a.rows[2].endswith("AWAY")), "all-zero player bytes through a match: AWAY")
    check(await b.wait(lambda: "AWAY - PRESS ANY KEY" in b.rows[5]), "its own screen: AWAY - PRESS ANY KEY")
    check(not a.rows[3].endswith("AWAY"), "a seatless watcher is never AWAY")
    s = await start_match([a, b, c])
    check(s[0]["mask"] == 0b11 and s[1] is None and s[2], "AWAY sits the next match out")
    await play([a, c], range(5), data=["01000000", "10000000"])
    await finish([a, c])
    await a.wait(lambda: a.rows[5].strip() and "WINS" in a.rows[5])
    await a.tap(SPACE)
    await b.wait(lambda: b.kinds(4) and b.kinds(4)[-1] == bytes([4, 1]))
    await b.tap(UP)                              # a key during the countdown clears AWAY
    await a.wait(lambda: len(a.ops("start")) == 3, COUNTDOWN_S + 4)
    await asyncio.sleep(0.3)
    check(len(b.ops("start")) == 2 and a.ops("start")[-1]["mask"] == 0b111, "a key in the countdown: back in the roster")
    await close_all([a, b, c])



async def t_away_players():
    print("-- AWAY players do not count")
    a, b = await lasting_room(2)
    await start_match([a, b])
    await play([a, b], range(3), data=["01000000", "00000000"])
    await finish([a, b])
    check(await a.wait(lambda: a.rows[2].endswith("AWAY") and "LEFT RIGHT MODE" in a.rows[7]),
          "AWAY members' players do not count for the start: no SPACE START")
    await a.tap(SPACE)
    await asyncio.sleep(0.5)
    check(len(a.kinds(4)) == 2, "so SPACE does not start")
    await b.tap(LEFT)
    check(await a.wait(lambda: "SPACE START" in a.rows[7]), "any key clears AWAY")
    await close_all([a, b])


async def t_membership():
    print("-- membership")
    cs = await lasting_room(4)
    e = await Client("E").open()
    r = await e.join(cs[0].code)
    check(r["op"] == "error" and r["code"] == 7, "a fifth member: error 7")
    await cs[1].close()
    check(await cs[0].wait(lambda: cs[0].ops("members")[-1]["count"] == 3), "a leave: members 3")
    e2 = await Client("E2").open()
    r = await e2.join(cs[0].code)
    check(r["op"] == "room" and r["slot"] == 1, "the freed slot is taken again")
    await cs[0].close()
    check(await cs[2].wait(lambda: "SPACE START" in cs[2].rows[7]), "the host leaving in the lobby passes it on")
    await close_all(cs[2:] + [e, e2])


async def t_gone_close():
    print("-- gone: socket close, a rejoiner, JSON and binary")
    a = await Client("A").open()
    b = await Client("B").open(bin=True)
    c = await Client("C").open()
    await a.create()
    await b.join(a.code); await c.join(a.code)
    for x in (a, b, c):
        await x.wait(lambda x=x: x.rows[3].strip())
    await start_match([a, b, c])
    await play([a, b, c], range(6))
    await play([a, b], range(6, 10))
    await asyncio.sleep(0.2)
    await c.close()
    check(await a.wait(lambda: (2, 9, MARK) in a.inputs), "C's socket closes: markers at once up to the highest frame")
    if (2, 9, MARK) not in a.inputs:
        print("     A's inputs:", a.inputs, "C's events:", [e for e in c.events if not (isinstance(e, dict) and e.get("op") == "msg")])
    ma = [x for x in a.inputs if x[0] == 2]
    check([x[1] for x in ma] == list(range(10)) and all(x[2] == MARK for x in ma[6:]) and all(x[2] != MARK for x in ma[:6]),
          "real keys below F = 6, the marker from F on")
    raw = [e["_raw"] for e in a.events if isinstance(e, dict) and e.get("op") == "input" and e["slot"] == 2 and e["frame"] == 6]
    check([x.replace(" ", "") for x in raw] == ['{"op":"input","frame":6,"slot":2,"data":"ffffffff"}'],
          "the marker's JSON, in the usual field order")
    await b.wait(lambda: (2, 9, MARK) in b.inputs)
    bins = [e[1] for e in b.events if isinstance(e, tuple) and e[1][0] == 2]
    check(bytes([2, 6, 0, 0xFF, 0xFF, 0xFF, 0xFF]) in bins, "binary: [slot, F lo, F hi, ff ff ff ff]")
    check([x for x in a.inputs if x[0] == 2] == [x for x in b.inputs if x[0] == 2], "JSON and binary members see the same frames and data")
    d = await Client("D").open()
    r = await d.join(a.code)
    check(r["slot"] == 2, "a rejoiner is given the gone slot")
    await a.input(10)
    check(await b.wait(lambda: (2, 10, MARK) in b.inputs), "a new frame: its marker as soon as any other member sends it")
    await asyncio.sleep(0.3)
    check(not d.inputs and [x for x in b.inputs if x[0] == 2 and x[2] != MARK and x[1] >= 6] == [],
          "no clash: the rejoiner gets nothing, its slot carries only markers")
    await close_all([a, b, d])

    a, b = await lasting_room(2)
    await start_match([a, b])
    await play([b], range(4))
    await a.close()
    check(await b.wait(lambda: (0, 3, MARK) in b.inputs) and [x[1] for x in b.inputs if x[0] == 0] == [0, 1, 2, 3],
          "a member that sent nothing: F = 0")
    await b.close()


async def t_forfeit():
    print("-- forfeit")
    a, b, c = await lasting_room(3)
    await start_match([a, b, c])
    await play([a, b, c], range(4))
    await b.up(b"\x84")
    r = await b.wait(lambda: len(b.ops("room")) == 2 and b.ops("room")[-1])
    check(r and set(r) - {"_raw"} == {"op", "code", "slot", "slots", "bytes", "settings"}, "FORFEIT: a room at once, every field")
    await play([a, c], range(4, 8))
    check(await a.wait(lambda: (1, 7, MARK) in a.inputs) and await c.wait(lambda: (1, 4, MARK) in c.inputs),
          "markers from F = 4")
    n = len(b.inputs)
    await play([a, c], range(8, 10))
    await asyncio.sleep(SILENT_S + 1)
    check(len(b.inputs) == n, "the forfeiter gets no more input lines")
    check(not b.closed() and not b.ops("dropped"), "its KEYS and IDLE keep it in the room beyond the silence limit")
    check(await b.wait(lambda: "YOU PLAY NEXT" in b.rows[5]), "it is in the lobby, its lines say so")
    await play([a, c], range(10, 12), data=["00000000", "00000000"])
    await a.send({"op": "hash", "frame": 11, "hash": 0x1234}); await c.send({"op": "hash", "frame": 11, "hash": 0x1234})
    await b.send({"op": "hash", "frame": 11, "hash": 0x9999})
    await b.up(end_msg(frame=12, h=0x9999))        # a gone member's hash and END are ignored
    await a.up(end_msg(frame=12))                  # A has ended: ENDING
    await c.input(12)
    check(await a.wait(lambda: (1, 12, MARK) in a.inputs), "markers keep coming in ENDING")
    n0 = len(c.ops("room"))
    await c.up(end_msg(frame=12))
    await c.wait(lambda: len(c.ops("room")) > n0)
    check(not a.ops("desync") and await a.wait(lambda: "PLAYER 1 WINS" in a.rows[5]),
          "a gone member's hash and END are ignored: no desync, the ENDs agree")
    check(await b.wait(lambda: b.rows[5].strip() and "YOU PLAY NEXT" not in b.rows[5]) and not b.rows[2].endswith("AWAY"),
          "a forfeiter is never AWAY")
    await close_all([a, b, c])


async def t_stall_rule():
    print("-- gone: the stall rule")
    a, b, c = await lasting_room(3)
    await start_match([a, b, c])
    await play([a], range(5))                    # A stops at 4 (its socket stays open)
    await play([b], range(10))                   # B at 9
    await play([c], range(9))                    # C at 8: one frame behind a healthy one
    t0 = time.monotonic()
    a.auto_ack = False
    d = await a.wait(lambda: a.ops("dropped"), GONE_S + 3)
    t = time.monotonic() - t0
    check(d and d[0]["slot"] == 0 and GONE_S - 0.2 <= t <= GONE_S + 1, f"A, the lowest, is lost after {t:.1f} s and closed")
    check(await b.wait(lambda: (0, 9, MARK) in b.inputs) and await c.wait(lambda: (0, 9, MARK) in c.inputs)
          and [x for x in c.inputs if x[0] == 0][4:6] == [(0, 4, "01000000"), (0, 5, MARK)],
          "B and C get A's markers from F = 5")
    check(not c.ops("dropped"), "C, one frame behind B, is not marked")
    await b.input(10)
    await asyncio.sleep(1.5)                     # C waits a moment after A's markers
    await c.input(9); await c.input(10)
    await asyncio.sleep(GONE_S + 1)
    check(not c.ops("dropped") and not b.ops("dropped"), "C is not marked after A")
    await close_all([a, b, c])

    print("-- gone: a co-op bonus count with a 2 s skew")
    a, b, c = await lasting_room(3)
    await start_match([a, b, c])
    await play([a, b, c], range(21))
    await asyncio.sleep(GONE_S + 0.5)            # every machine silent through the bonus count
    await play([b], range(21, 24))               # the fastest goes on, D frames ahead
    await asyncio.sleep(1)
    await play([c], range(21, 24))
    await asyncio.sleep(1)                       # the slowest is 2 s late
    await play([a], range(21, 24))
    await play([a, b, c], range(24, 27))
    t_last = time.monotonic()
    await asyncio.sleep(GONE_S + 0.5)
    check(not any(x[2] == MARK for cl in (a, b, c) for x in cl.inputs) and not any(cl.ops("dropped") for cl in (a, b, c)),
          "nobody is marked")
    check(not a.ops("room")[1:], "a stall of everyone marks nobody")
    await asyncio.sleep(STALL_S - 2 * GONE_S)
    # (5 s: the production relay's alarm can come a little late, where relay.py ticks every 0.1 s)
    ok = await a.wait(lambda: len(a.ops("room")) == 2 and "NO INPUT - MATCH VOID" in a.rows[5], 5)
    check(ok, f"no input for RELAY_STALL_S: back to the lobby ({time.monotonic() - t_last:.1f} s after the last input)")
    await close_all([a, b, c])


async def t_ending():
    print("-- ending")
    a, b = await lasting_room(2)
    await start_match([a, b])
    await play([a, b], range(5))
    await a.up(end_msg(frame=5))
    await b.input(5)
    check(await a.wait(lambda: (1, 5, "01000000") in a.inputs), "inputs keep flowing in ENDING")
    await b.up(end_msg(frame=5, h=0x9999))
    check(await a.wait(lambda: "RESULTS DIFFER - NO SCORE" in a.rows[5]) and a.rows[1].endswith(" 0"), "ENDs that disagree: no score")
    await start_match([a, b])
    await play([a, b], range(3))
    await a.up(end_msg(frame=3))
    b.auto_ack = False
    t0 = time.monotonic()
    check(await b.wait(lambda: b.ops("dropped"), END_S + 2) and time.monotonic() - t0 >= END_S - 0.2, "a missing END: closed after the wait")
    check(await a.wait(lambda: len(a.ops("room")) == 3 and "PLAYER 1 WINS" in a.rows[5]), "the others go back to the lobby, scored")
    await close_all([a, b])

    a, b = await lasting_room(2)
    await start_match([a, b])
    await play([a, b], range(4))
    await a.send({"op": "hash", "frame": 9, "hash": 1}); await b.send({"op": "hash", "frame": 9, "hash": 2})
    await a.send({"op": "hash", "frame": 70000, "hash": 1}); await b.send({"op": "hash", "frame": 70000, "hash": 2})
    await asyncio.sleep(0.5)
    check(not a.ops("desync"), "hashes for frames a member has not sent input for are ignored")
    await play([a, b], range(4, 300))
    await a.send({"op": "hash", "frame": 299, "hash": 5}); await b.send({"op": "hash", "frame": 299, "hash": 5})
    await a.send({"op": "hash", "frame": 10, "hash": 1}); await b.send({"op": "hash", "frame": 10, "hash": 2})
    await asyncio.sleep(0.5)
    check(not a.ops("desync"), "a hash older than the kept 256 frames is ignored")
    await a.send({"op": "hash", "frame": 100, "hash": 1}); await b.send({"op": "hash", "frame": 100, "hash": 2})
    check(await a.wait_op("desync") and await a.wait(lambda: len(a.ops("room")) == 2 and "DESYNC - MATCH VOID" in a.rows[5]),
          "desync: back to the lobby")
    await start_match([a, b])
    await a.up(b"\x84"); await b.up(b"\x84")
    check(await a.wait(lambda: "NOBODY LEFT" in a.rows[5]), "nobody left in the match: back to the lobby")
    await close_all([a, b])


async def t_idle():
    print("-- idle")
    a = await Client("A").open()
    await a.create()
    check(await a.wait(lambda: "ROOM CLOSES IN 1 MIN" in a.rows[5], IDLE_S), "the idle warning")
    d = await a.wait(lambda: a.ops("dropped"), IDLE_S)
    check(d and d[0]["slot"] == -1 and await a.wait(a.closed), "the idle close: dropped -1, closed")
    b = await Client("B").open()
    r = await b.join(a.code)
    check(r["op"] == "error" and r["code"] == 7, "the room is gone")
    await close_all([a, b])

    a, b = await lasting_room(2)
    a.heartbeat = a.auto_ack = False
    await asyncio.sleep(SILENT_S + 0.5)
    await b.tap(LEFT)                            # a wake: the production relay checks silence then, relay.py every tick
    d = await a.wait(lambda: a.ops("dropped"), 1.5)
    check(d and d[0]["slot"] == 0, "a silent lobby member is removed")
    await close_all([a, b])

    a = await Client("A").open()                 # the only member goes silent, its socket open
    await a.create()
    await a.wait(lambda: a.rows[0].strip())
    a.heartbeat = a.auto_ack = False
    await asyncio.sleep(SILENT_S + 0.3)
    b = await Client("B").open()
    r = await b.join(a.code)
    check(r and r["op"] == "error" and r["code"] == 7, f"a join into a room whose members are all silent: error 7 ({r})")
    await close_all([a, b])


async def t_list():
    print("-- the list room")
    build = random.randint(0x2000, 0x7000)
    hosts, awake = [], []
    keep = asyncio.create_task(keep_awake(awake))
    try:
        for i in range(7):
            h = await Client("H%d" % i).open(query="&pf=zx-spectrum-48k")
            await h.create(build=build, mode=i & 1)
            hosts.append(h)
            awake.append(h)
        hidden = await Client("X").open()
        await hidden.create(build=build)
        awake.append(hidden)
        await hidden.wait(lambda: "LISTED YES" in hidden.rows[6])
        await hidden.tap(DOWN)                       # (alone: MODE, then LISTED)
        await hidden.wait(lambda: hidden.hl[6])
        await hidden.tap(LEFT)
        await hidden.wait(lambda: "LISTED NO" in hidden.rows[6])
        classic = await Client("K").open()
        await classic.create(build=build, lasting=False)
        other = await Client("O").open()
        await other.create(build=build + 1)
        awake.append(other)
        v = await Client("V").open()
        r = await v.join("LIST", build=build)
        awake.append(v)
        check(r["op"] == "room" and r["code"] == "LIST" and r["slot"] == 0 and r["slots"] == 4, "LIST: room, slot 0")
        check(await v.wait(lambda: "PAGE 1 OF 3" in v.rows[0] and v.rows[6].strip()), "7 rooms, 3 a page: page 1 of 3")
        codes = [h.code for h in hosts]
        check(not any(v.rows[i][:4] in PERMANENT for i in range(1, 7)),
              "the permanent rooms are not listed to another build's viewer (t_permanent lists them)")
        shown = [v.rows[i][:4] for i in (1, 3, 5)]
        check(shown == codes[:3] and v.hl[1] and v.hl[2] and not v.hl[3], "rooms in order, two lines each, the first highlighted")
        check(v.rows[1].split() == [codes[0], "CO", "1P", "WAIT"] and v.rows[2] == "  ZX48",
              f"a room's lines: {v.rows[1]!r} {v.rows[2]!r}")
        check(hidden.code not in str(v.rows) and classic.code not in str(v.rows) and other.code not in str(v.rows),
              "hidden, classic and other builds' rooms are not listed")
        for _ in range(3):
            await v.tap(DOWN)
        check(await v.wait(lambda: "PAGE 2 OF 3" in v.rows[0] and v.rows[1].startswith(codes[3]) and v.hl[1] and v.hl[2]
                           and not v.hl[3]), "DOWN moves by room, past the bottom on to the next page")
        await v.tap(UP)
        check(await v.wait(lambda: "PAGE 1 OF 3" in v.rows[0] and v.hl[5] and v.hl[6] and not v.hl[1]),
              "UP past the top: the last room of the page before")
        await v.tap(RIGHT)
        await v.tap(RIGHT)
        check(await v.wait(lambda: "PAGE 3 OF 3" in v.rows[0] and v.rows[1].startswith(codes[6]) and not v.rows[3].strip()),
              "RIGHT turns pages: the last holds one room")
        await v.tap(LEFT)
        check(await v.wait(lambda: "PAGE 2 OF 3" in v.rows[0] and v.hl[1]), "LEFT turns the page back")
        await v.tap(LEFT)
        await v.wait(lambda: "PAGE 1 OF 3" in v.rows[0] and v.hl[1])
        await asyncio.sleep(1.5)
        n = len(v.lines)
        more = await Client("H7").open()
        await more.create(build=build)
        awake.append(more)
        await asyncio.sleep(1.5)
        check(len(v.lines) == n, "a refresh that changes nothing shown sends nothing")
        await hosts[2].tap(LEFT)                     # room 3's mode changes
        await v.wait(lambda: len(v.lines) > n, 3)
        await asyncio.sleep(0.5)
        check([r for r, _ in v.lines[n:]] == [5], "a refresh sends only the changed row (room 3's first line)")
        # a room that fills up meanwhile
        full = hosts[0]
        joiners = [await Client("J%d" % i).open() for i in range(3)]
        for j in joiners[:2]:
            await j.join(full.code, build=build)
        await asyncio.sleep(2.5)                    # (the production relay writes a change 1 s late)
        check(v.rows[1].startswith(full.code) and "3P" in v.rows[1] and v.rows[2] == "  ZX48  OTHER  OTHER",
              f"a room with 3 machines is still listed, its members on its second line ({v.rows[2]!r})")
        awake.remove(v)                              # (its keys stop: after GO nothing goes to it)
        await asyncio.sleep(0.1)
        await v.tap(SPACE)                           # picked while listed ...
        g = await v.wait(lambda: v.kinds(3))
        await joiners[2].join(full.code, build=build)  # ... and full before the join
        check(g and g[0] == b"\x03" + full.code.encode(), "SPACE sends GO with the room's real code")
        await asyncio.sleep(0.3)
        n = len(v.events)
        await hosts[1].tap(LEFT)
        await v.up(b"\x80")                         # an IDLE: not even a pong comes back
        await asyncio.sleep(1.5)
        check(len(v.events) == n, f"nothing reaches a viewer after GO ({v.events[n:]})")
        await v.close()
        v2 = await Client("V2").open()
        r = await v2.join(full.code, build=build)
        check(r["op"] == "error" and r["code"] == 7, "the room filled up meanwhile: error 7")
        await v2.close()
        v3 = await Client("V3").open()
        await v3.join("LIST", build=build + 1)
        # (each viewer's own offset: the permanent rooms show only to RELAY_PERMANENT_BUILD's viewers)
        p3 = lambda: sum(1 for i in range(1, 7) if v3.rows[i][:4] in PERMANENT)
        check(await v3.wait(lambda: v3.rows[1 + 2 * p3()].startswith(other.code) and "PAGE 1 OF 1" in v3.rows[0]), "LIST accepts any build and filters by it")
        await v3.close()
        v4 = await Client("V4").open()
        await v4.join("LIST", build=0x0FFF)
        p4 = lambda: sum(1 for i in range(1, 7) if v4.rows[i][:4] in PERMANENT)
        check(await v4.wait(lambda: ("NO OPEN ROOMS - HOST ONE" in v4.rows[1]) if not p4() else
                            not v4.rows[1 + 2 * p4()].strip()),
              "no rooms of its build: only the permanent ones (else NO OPEN ROOMS - HOST ONE)")
        check(await v4.wait(lambda: len(v4.kinds(0)) == 4, 3), "a viewer gets its 4 NOPs too")
        await v4.close()
        await close_all(hosts + [hidden, classic, other, more] + joiners)
    finally:
        keep.cancel()


async def t_alias():
    print("-- aliases")
    word = "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(4))
    a, b, c = [await Client(n).open(ip=test_ip()) for n in "ABC"]
    await a.create(code=word.encode())
    check(await a.wait(lambda: a.rows[0].startswith("ROOM " + word)), f"a chosen code is granted: ROOM {word}")
    r = await b.join(word)
    check(r["op"] == "room" and r["code"] == a.code and r["slot"] == 1, "a join by the alias reaches the room, with the real code")
    await c.create(code=word.encode())
    check(await c.wait(lambda: c.rows[0].strip() == f"{word} TAKEN - ROOM {c.code}"), "an alias held by a live alias: TAKEN")
    d = await Client("D").open(ip=test_ip())
    await d.create(code=c.code.encode())
    check(await d.wait(lambda: f"{c.code} TAKEN" in d.rows[0]), "the code of a live room: TAKEN")
    k = await Client("K").open()
    await k.create(lasting=False)
    e = await Client("E").open(ip=test_ip())
    await e.create(code=k.code.encode())
    check(await e.wait(lambda: f"{k.code} TAKEN" in e.rows[0]), "the code of a live classic room: TAKEN")
    f, g = await open_clients(2)
    await f.create(code=b"LIST")
    await g.create(code=b"ABIO")
    check(await f.wait(lambda: "LIST TAKEN" in f.rows[0]) and await g.wait(lambda: "ABIO TAKEN" in g.rows[0]),
          "an alias outside the alphabet (LIST, ABIO) is refused")
    await close_all([a, b])
    await asyncio.sleep(0.3)
    h = await Client("H").open(ip=test_ip())
    await h.create(code=word.encode())
    check(await h.wait(lambda: h.rows[0].startswith("ROOM " + word)), "the alias is released when its room closes")
    await close_all([c, d, e, f, g, h, k])


async def t_join_limit():
    print("-- the failed-join limit")
    host = await Client("H").open()
    word = "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(4))
    await host.create(code=word.encode())
    await host.wait(lambda: host.rows[0].startswith("ROOM " + word))
    keep = asyncio.create_task(keep_awake([host]))   # (the test outlasts RELAY_IDLE_S)

    async def try_join(ip, code):
        """ip: what the proxy appended; the client puts a forged address first"""
        ip = "198.51.100.%d, %s" % (random.randint(1, 250), ip)
        c = await Client("G").open(ip=ip)
        r = await c.join(code)
        await c.close()
        return r

    async def try_claim(ip, want):
        """a create from ip whose HELLO chooses `want`: the host's row 0"""
        c = await Client("C").open(ip="198.51.100.9, " + ip)
        try:
            r = await c.create(code=want.encode())
            await c.wait(lambda: c.rows[0].strip())
            return r, c.rows[0].strip()
        finally:
            await c.close()

    try:
        window, fails = float(SETTINGS["RELAY_JOIN_WINDOW_S"]), int(SETTINGS["RELAY_JOIN_FAILS"])
        ip = "203.0.113.%d" % random.randint(1, 250)
        r = await try_join(ip, "ABIO")
        check(r["code"] == 7 and r["text"] == "reserved code", "a reserved code: error 7")
        unknown = "ZZZZ" if "ZZZZ" not in (host.code, word) else "YYYY"
        t_first = time.monotonic()                   # (the block ends a window after the first failure,
        r = await try_join(ip, unknown)              # between these two times)
        t_first_done = time.monotonic()
        for _ in range(fails - 1):
            r = await try_join(ip, unknown)
        check(r["code"] == 7 and r["text"] == "room unknown", f"{fails} unknown codes (the reserved one did not count)")
        r, row0 = await try_claim(ip, word)
        check(r["op"] == "room" and row0 == f"{word} TAKEN - ROOM {r['code']}", "a create still makes a room, but its chosen code is refused")
        free = "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(4))
        r, row0 = await try_claim(ip, free)
        check(row0.startswith(f"{free} TAKEN"), "even a free one: a claim tells a blocked address nothing")
        r = await try_join(ip, "LIST")
        check(r["op"] == "room" and r["code"] == "LIST", "LIST still opens (it shows only public rooms)")
        # the refusals come half a window after the first failure: counted, they would hold the block
        # until half a window past its end
        await asyncio.sleep(max(0.0, t_first + window / 2 - time.monotonic()))
        t_refused = time.monotonic()
        rs = [await try_join(ip, code) for code in ("ZZZY", host.code, word, "ZZZY", host.code)]   # (as many as the limit)
        check(all(r["op"] == "error" and r["code"] == 7 and r["text"] == "too many unknown codes" for r in rs),
              "past the limit a correct code and a live alias get the same refusal as a wrong one")
        check(time.monotonic() < t_first + window, "(the checks above ran inside the window)")
        # the correct code, from just past the window's end until just before the counted refusals' would
        await asyncio.sleep(max(0.0, t_first_done + window + 0.3 - time.monotonic()))
        while True:
            r = await try_join(ip, host.code)
            if r["op"] == "room" or time.monotonic() > t_refused + window - 0.5:
                break
            await asyncio.sleep(0.3)
        check(r["op"] == "room" and time.monotonic() < t_refused + window,
              "once the window has moved on the correct code joins again (refusals were not counted)")
        r = await try_join(ip, "ZZZY")
        check(r["text"] == "room unknown", "and an unknown code is a plain failure again")
        # every claim of a code within the alphabet counts, granted or not: a free code answers as much as
        # a live one, so claims cannot test codes more often than joins. Twice the limit at once: exactly
        # the limit is granted (the count is atomic)
        ip2 = "203.0.113.%d" % random.choice([x for x in range(1, 251) if "203.0.113.%d" % x != ip])
        frees = set()
        while len(frees) < 2 * fails + 1:
            w = "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(4))
            if w not in (word, host.code):
                frees.add(w)
        frees = list(frees)
        free = frees.pop()
        t0 = time.monotonic()
        got = await asyncio.gather(*(try_claim(ip2, w) for w in frees), return_exceptions=True)
        rows = [g[1] if isinstance(g, tuple) else repr(g) for g in got]
        granted = sum(row0.startswith("ROOM " + w) for w, row0 in zip(frees, rows))
        taken = sum(row0.startswith(w + " TAKEN") for w, row0 in zip(frees, rows))
        check(granted == fails and taken == fails, f"{2 * fails} free chosen codes at once: {fails} granted, the rest TAKEN ({granted}, {taken})")
        r, row0 = await try_claim(ip2, free)
        r2 = await try_join(ip2, host.code)
        check(time.monotonic() < t0 + window, "(the claims ran inside the window)")
        check(row0.startswith(f"{free} TAKEN") and r2["op"] == "error" and r2["text"] == "too many unknown codes",
              f"after {fails} claims even a free code is refused, and so is a join (one count for both)")
        # parallel joins to wrong codes from a fresh address: no more than the limit get past the check
        ip3 = "203.0.113.%d" % random.choice([x for x in range(1, 251) if "203.0.113.%d" % x not in (ip, ip2)])
        got = await asyncio.gather(*(try_join(ip3, "ZZZY") for _ in range(2 * fails)), return_exceptions=True)
        texts = [g.get("text") if isinstance(g, dict) else repr(g) for g in got]
        check(texts.count("room unknown") == fails and texts.count("too many unknown codes") == fails,
              f"{2 * fails} wrong codes at once: {fails} looked up, the rest refused ({texts.count('room unknown')} looked up)")
        r = await try_join("203.0.113.251" if ip != "203.0.113.251" else "203.0.113.252", "ZZZY")
        check(r["text"] == "room unknown", "another address is not limited")
        for i in range(fails):
            await try_join("2001:db8:1:2::%x" % (i + 1), "ZZZY")
        r = await try_join("2001:db8:1:2::ffff", "ZZZY")
        check(r["text"] == "too many unknown codes", "IPv6 addresses in one /64 count together")
        r = await try_join("2001:db8:1:3::1", "ZZZY")
        check(r["text"] == "room unknown", "another /64 does not")
    finally:
        keep.cancel()
    await host.close()


async def t_frame_limits():
    print("-- frames far ahead, the marker catch-up")
    a, b, c = await lasting_room(3)
    await start_match([a, b, c])
    await play([a, b], range(41))
    await b.wait(lambda: (0, 40, "01000000") in b.inputs)   # the relay has had every input (a slower relay too)
    await c.close()                              # C sent nothing: F = 0, 41 frames to catch up
    await b.wait(lambda: (2, 15, MARK) in b.inputs)
    await asyncio.sleep(0.3)
    check([x[1] for x in b.inputs if x[0] == 2] == list(range(16)), "markers at most 16 at a time")
    await a.input(41)
    check(await b.wait(lambda: (2, 31, MARK) in b.inputs) and (2, 32, MARK) not in b.inputs,
          "the next input brings the next 16")
    n = len(b.inputs)
    await a.input(300000)
    e = await a.wait(lambda: a.ops("error"))
    check(e and e[0]["code"] == 10 and e[0]["text"] == "frame too far ahead", "a frame far past the member's highest: error 10")
    await a.input(41 + 17)
    await a.wait(lambda: len(a.ops("error")) == 2)
    check(len(a.ops("error")) == 2, "17 past its highest: refused too")
    p = await Client("P").open()
    t0 = time.monotonic()
    await p.send({"op": "ping", "t": 1})
    check(await p.wait(lambda: p.ops("pong") or p.ops("error"), 2) and time.monotonic() - t0 < 1,
          "the relay still answers another connection at once")
    await a.input(42)
    await b.wait(lambda: len(b.inputs) > n)
    check((0, 300000, "01000000") not in b.inputs and (0, 42, "01000000") in b.inputs, "refused frames go nowhere; the next one does")
    await close_all([a, b, p])


async def synced(c):
    """every line the relay posted to c before c's ping is in (one connection's messages arrive in order)"""
    t = random.randint(1, 1 << 30)
    await c.send({"op": "ping", "t": t})
    return await c.wait(lambda: any(e.get("op") == "pong" and e.get("t") == t for e in c.ops("pong")))


def frames_got(c, slot=None):
    return [x[1] for x in c.inputs if slot is None or x[0] == slot]


async def paced_room(n, host_paced, query="&pf=mz-800", ua=None):
    """n machines, one of them an MZ-800 on a JSON-lines connection (paced): the host or the last joiner"""
    cs = [await Client(chr(65 + i)).open() for i in range(n - 1)]
    mz = await Client("Z").open(query=query, ua=ua)
    cs = [mz] + cs if host_paced else cs + [mz]
    await cs[0].create()
    for x in cs[1:]:
        await x.join(cs[0].code)
    for x in cs:
        await x.wait(lambda x=x: x.rows[0].startswith("ROOM") and x.rows[n].strip())
    await start_match(cs)
    return cs, mz, mz.kinds(2)[-1][7]            # SETUP's delay


async def t_paced():
    print("-- an MZPico's input lines paced (its card keeps 10 lines and drops more)")
    (a, b, c), _, d = await paced_room(3, False)
    k = 9 // 2                                   # the relay's PACE_AHEAD for 3 machines: 2 x k lines under 10
    for f in range(20):                          # A and B far ahead (the host's last byte: the delay)
        await a.input(f, "000000%02x" % d)
        await b.input(f, "00000000")
    await a.wait(lambda: (1, 19, "00000000") in a.inputs)
    await b.wait(lambda: (0, 19, "000000%02x" % d) in b.inputs)   # (the relay has dealt with every line)
    await synced(c)
    check(sorted(frames_got(c)) == sorted(list(range(k)) * 2),
          f"before it sends: the others' frames 0..{k - 1} only ({sorted(frames_got(c))})")
    check(len(frames_got(a, 1)) == 20, "the others get every line at once")
    for f in range(d + 1):                       # its start's frames and frame 0's send: it deals frame 0
        await c.input(f, "00000000")
    await synced(c)
    check(max(frames_got(c)) == k and len(frames_got(c)) == 2 * (k + 1), f"dealing frame 0: up to frame {k} ({max(frames_got(c))})")
    for f in range(d + 1, d + 11):
        await c.input(f, "00000000")
    await synced(c)
    check(max(frames_got(c)) == 10 + k, f"dealing frame 10: up to frame {10 + k} ({max(frames_got(c))})")
    if await evict(c):                           # (the production relay: the held lines survive a reload)
        print("     (evicted)")
    await c.input(d + 11, "00000000")
    await synced(c)
    check(max(frames_got(c)) == 11 + k, f"(after a reload on the production relay) dealing frame 11: up to frame {11 + k}")
    check(frames_got(c, 0) == list(range(12 + k)) and frames_got(c, 1) == list(range(12 + k)),
          "each slot's frames in order, none lost, none twice")

    await b.close()                              # B gone: its slot's markers, from frame 20, paced too
    for f in range(20, 26):
        await a.input(f, "000000%02x" % d)
    await a.wait(lambda: (1, 25, MARK) in a.inputs, 3)   # (the relay has written them)
    await synced(c)
    check(max(frames_got(c, 1)) == 11 + k, f"the markers wait as the lines did ({max(frames_got(c, 1))})")
    for f in range(d + 12, d + 23):              # it deals frame 22
        await c.input(f, "00000000")
    await c.wait(lambda: (1, 25, MARK) in c.inputs and (0, 25, "000000%02x" % d) in c.inputs, 3)
    check(frames_got(c, 1)[20:] == list(range(20, 26)) and all(x[2] == MARK for x in c.inputs if x[0] == 1 and x[1] >= 20),
          "then the markers come, in order")

    h = 40                                       # the estimate gone wrong: the host says delay 8, C keeps its own;
    for f in range(26, h + 1):                   # both at frame 40 (level: the stall rule waits), C dealing 32 by
        await a.input(f, "00000008")             # the estimate, so lines up to its highest are held
    for f in range(d + 23, h + 1):
        await c.input(f, "00000000")
    await a.wait(lambda: (2, h, "00000000") in a.inputs)
    await synced(c)
    held_at = time.monotonic()
    check(max(frames_got(c, 0)) == 32 + k, f"a wrong estimate: frames up to {32 + k} only ({max(frames_got(c, 0))})")
    got = await c.wait(lambda: h in frames_got(c, 0), 6)
    check(got and time.monotonic() - held_at > 2, f"silent 3 s: those up to its own highest go "
          f"({time.monotonic() - held_at:.1f} s)")
    await close_all([a, c])

    print("-- paced: an MZPico host of four, its delay going up")
    (c, a, b, x), _, d = await paced_room(4, True)
    k = 9 // 3
    for f in range(40):
        for y in (a, b, x):
            await y.input(f, "00000000")
    for y in (a, b):
        await y.wait(lambda y=y: (3, 39, "00000000") in y.inputs)
    await x.wait(lambda: (2, 39, "00000000") in x.inputs)
    for f in range(d):                           # its start: frames 0..d-1, no figure yet
        await c.input(f, "00000000")
    await synced(c)
    check(max(frames_got(c)) == k - 1 and len(frames_got(c)) == 3 * k, f"before frame 0: up to frame {k - 1}, {3 * k} lines")
    sent, delay, ok = d - 1, d, True
    for n in range(12):                          # it deals n; at 5 it goes up one: two frames sent
        if n == 5 and delay < 8:                 # (a room at delay 8, the most, has nowhere to go: no change)
            delay += 1
        while sent < n + delay:
            sent += 1
            await c.input(sent, "000000%02x" % delay)
        await synced(c)
        ok = ok and max(frames_got(c)) == n + k
    check(ok, f"dealing n (the delay up at 5{'' if d < 8 else ': not at delay 8'}): the others up to n + {k} exactly, "
              f"3 x {k} lines unread at most")
    await close_all([c, a, b, x])

    print("-- paced: an MZPico joiner of four, the host's delay going down")
    (a, b, x, c), _, d = await paced_room(4, False)
    k = 9 // 3
    if True:
        hi = min(d + 2, 8)                       # the host's bytes: d, up to hi from frame 5, down two from 10
        lo, down = max(1, hi - 2), 10            # (whatever the room's delay: 1..8 throughout)
        byte = lambda f: d if f < 5 else hi if f < down else lo
        for f in range(40):                      # the others far ahead, the host's bytes saying the delay
            await a.input(f, "000000%02x" % byte(f))
            for y in (b, x):
                await y.input(f, "00000000")
        for y in (a, b):
            await y.wait(lambda y=y: (2, 39, "00000000") in y.inputs)
        await x.wait(lambda: (1, 39, "00000000") in x.inputs)
        for f in range(d):                       # its start: frames 0..d-1
            await c.input(f, "00000000")
        sent, ok, exact, worst = d - 1, True, True, -1
        for n in range(20):                      # it deals n as netplay.c does: frames up to n + the host's byte of
            follow = d if n == 0 else byte(n - 1)    # frame n - 1 (after the decrease one step sends nothing)
            new = sent < n + follow
            while sent < n + follow:
                sent += 1
                await c.input(sent, "00000000")
            await synced(c)
            top = max(frames_got(c))
            worst = max(worst, top - n)
            ok = ok and top <= n + k             # never more than k frames past the one it deals: 3 x k unread
            exact = exact and (top == n + k or not new)
        check(ok, f"dealing n (the delay {d}, {hi} from 5, {lo} from {down}): the others never past n + {k} "
                  f"(at most {worst} past; 3 x {k} lines unread at most)")
        check(exact, f"... and exactly n + {k} whenever its step sent a frame")
    await close_all([c, a, b, x])

    print("-- the User-Agent: a card that says netq/1 is not paced, any other MZPico is")
    for ua, paced in (("MZPico", True), ("MZPico/v0.7.0 netq/1", False), ("MZPico netq/1", False),
                      ("MZPico netq/0", True), ("MZPico netq/1x", True), ("MZPico netq/999", False),
                      ("MZPico netq/1000", True), ("MZPico netq/" + "9" * 5000, True)):
        (a, b, c), _, d = await paced_room(3, False, query="", ua=ua)
        k = 9 // 2
        for f in range(20):                      # A and B far ahead; C sends nothing
            await a.input(f, "000000%02x" % d)
            await b.input(f, "00000000")
        await a.wait(lambda: (1, 19, "00000000") in a.inputs)
        await b.wait(lambda: (0, 19, "000000%02x" % d) in b.inputs)
        if not paced:
            await c.wait(lambda: len(frames_got(c)) == 40, 3)
        await synced(c)
        want = sorted(list(range(k)) * 2) if paced else sorted(list(range(20)) * 2)
        check(sorted(frames_got(c)) == want, f"{ua[:24]!r}: " + (f"paced, frames 0..{k - 1} only" if paced else "not paced, all 20 frames at once")
              + f" ({len(frames_got(c))} lines)")
        await close_all([a, b, c])

    print("-- paced: a sender repeating a frame, then running far ahead, while the paced member is silent")
    (a, b, c), _, d = await paced_room(3, False)
    k = 9 // 2
    for f in range(11):                          # frames 0..10: C's of 0..k at once, the rest held
        await a.input(f, "000000%02x" % d)
        await b.input(f, "00000000")
    for _ in range(500):                         # frame 10 again and again: ignored, nothing more held (and
                                                 # not counted as A sending: under RELAY_GONE_S, or C is lost)
        await a.input(10, "000000%02x" % d)
    await a.wait(lambda: (1, 10, "00000000") in a.inputs)
    await synced(a)
    for f in range(d + 11):                      # C deals frame 10: everything up to 10 + k comes
        await c.input(f, "00000000")
    await synced(c)
    check(frames_got(c, 0) == list(range(11)) and frames_got(c, 1) == list(range(11)),
          f"a repeated frame goes nowhere: each frame once ({len(frames_got(c, 0))} lines of slot 0)")
    check(not c.ops("dropped"), "C still plays")
    n = 11 + k + 1 + 400                         # A alone runs on, far past what a match can hold for C
    for f in range(11, n):
        await a.input(f, "000000%02x" % d)
    got = await c.wait(lambda: c.ops("dropped"), 5)
    check(got and got[0]["slot"] == 2, "past 256 held lines (HELD_MAX) the paced member is dropped, not grown without end")
    check(max(frames_got(c, 0)) < n - 1, f"... and the lines past the bound never come ({max(frames_got(c, 0))})")
    await close_all([a, b, c])


async def t_winner_leaves():
    print("-- a deathmatch winner leaving after its END")
    a, b = await lasting_room(2)
    await start_match([a, b])
    await play([a, b], range(5))
    await a.up(end_msg(frame=5))                 # A has 3 rounds
    await asyncio.sleep(0.2)
    await a.close()
    await b.up(end_msg(frame=5))
    check(await b.wait(lambda: "WINS THE MATCH" in b.rows[5]) and "PLAYER 1 WINS THE MATCH" in b.rows[5],
          f"the win stays with the player with 3 rounds ({b.rows[5].strip()})")
    check(b.rows[1].endswith(" 0"), "the survivor gets no win")
    await b.close()

    a, b, c = await lasting_room(3)              # nobody has 3 rounds: the only one not gone wins
    await start_match([a, b, c])
    await play([a, b, c], range(3))
    await a.up(b"\x84"); await c.close()
    await asyncio.sleep(0.2)
    await b.up(end_msg(frame=3, players=((1, 0), (2, 0), (1, 0), (0, 0))))
    check(await b.wait(lambda: "PLAYER 2 WINS THE MATCH" in b.rows[5]), "nobody with 3 rounds: the sole player left wins")
    await close_all([a, b])


async def t_held_keys():
    print("-- a key held from the match")
    a, b = await lasting_room(2)
    await start_match([a, b])
    await a.press(SPACE)                         # fire held at the end of the match
    await play([a, b], range(3), data=["10000000", "01000000"])
    await finish([a, b])
    await a.wait(lambda: "WINS" in a.rows[5])
    await a.press(SPACE)                         # still held: not a press
    await asyncio.sleep(0.6)
    check(len(a.kinds(4)) == 2, "fire held across the end of a match does not start")
    await a.press(0)
    await a.tap(SPACE)
    check(await a.wait(lambda: len(a.kinds(4)) == 3), "a fresh press does")
    await close_all([a, b])


async def t_host_menu():
    print("-- the host's lobby, a menu: SPACE starts on press, the cursor, MODE and LISTED")
    a = await Client("A").open()
    await a.create()
    check(await a.wait(lambda: a.hl[0] and not a.hl[1] and "LISTED YES" == a.rows[6].strip() and not a.rows[4].strip()),
          f"alone: the cursor on MODE (row 0), the host's own row plain, LISTED YES, no hint: {a.rows}")
    await a.tap(SPACE)
    await asyncio.sleep(0.4)
    check(not a.kinds(4) and "LEFT RIGHT MODE" in a.rows[7], "alone, SPACE starts nothing")
    await a.tap(DOWN)
    check(await a.wait(lambda: a.hl[6] and not a.hl[0]), "DOWN (alone): the cursor on LISTED")
    await a.tap(DOWN)
    await asyncio.sleep(0.3)
    check(a.hl[6], "past the bottom it stays")
    await a.tap(RIGHT)
    check(await a.wait(lambda: "LISTED NO" == a.rows[6].strip() and a.hl[6] and "DEATHMATCH" in a.rows[0]),
          "RIGHT on LISTED: LISTED NO, the mode as it was")
    await a.tap(LEFT)
    check(await a.wait(lambda: "LISTED YES" == a.rows[6].strip()), "LEFT: LISTED YES again")
    await a.tap(UP); await a.tap(UP)
    check(await a.wait(lambda: a.hl[0] and not a.hl[6]), "UP: MODE again, and past the top it stays")
    await a.tap(LEFT)
    check(await a.wait(lambda: "CO-OP" in a.rows[0] and a.hl[0]) and "LISTED YES" == a.rows[6].strip(),
          "LEFT on MODE: the mode, LISTED as it was")
    await a.tap(RIGHT)
    await a.wait(lambda: "DEATHMATCH" in a.rows[0])
    b = await Client("B").open()
    await b.join(a.code)
    check(await a.wait(lambda: "SPACE START" in a.rows[7] and "DOWN TO A MACHINE TO REMOVE" in a.rows[4] and a.hl[0])
          and await b.wait(lambda: "MACHINE 1 STARTS" in b.rows[7] and b.hl[2] and not b.hl[0] and not b.rows[4].strip()),
          "two: the host's hint on row 4; the member's own row highlighted, no cursor, no hint")
    await a.press(SPACE)                         # held: it starts on the press, not when let go
    check(await b.wait(lambda: b.kinds(4) and "MATCH STARTS IN" in b.rows[5], 3), "SPACE starts the countdown when pressed")
    check(await a.wait(lambda: "BREAK CANCELS" in a.rows[6] and a.hl[0] and not a.hl[1] and not a.hl[6]),
          "in the countdown the host's highlight stays on its cursor (MODE), not its own row")
    await a.press(SPACE | DOWN)                  # (a stick drifting while fire is held: nothing more)
    await a.press(0)
    await a.tap(BREAK)
    check(await a.wait(lambda: "START CANCELLED" in a.rows[5] and a.hl[0] and not a.hl[2]), "cancelled; the cursor stayed on MODE")
    await a.press(SPACE | DOWN)                  # fire and a drift in the same read: a start, no cursor move
    check(await b.wait(lambda: len(b.kinds(4)) == 3, 3), "fire with DOWN at once starts the countdown")
    await a.press(0)
    await a.tap(BREAK)
    await a.wait(lambda: "START CANCELLED" in a.rows[5])
    await a.press(DOWN)                          # the drift a read before the fire: the cursor moves, fire still starts
    await a.press(DOWN | SPACE)
    check(await b.wait(lambda: len(b.kinds(4)) == 5, 3), "DOWN, then fire with DOWN held: the countdown, nothing armed")
    check(await a.wait(lambda: a.kinds(4)[-1] == bytes([4, 1]) and "BREAK CANCELS" in a.rows[6])
          and not any(r.endswith("REMOVE") for r in a.rows[1:4]), "(no removal armed)")
    await a.press(0)
    await a.tap(BREAK)
    await a.wait(lambda: "START CANCELLED" in a.rows[5])
    check(await a.wait(lambda: a.hl[2] and "LEFT OR RIGHT TO REMOVE" in a.rows[4]),
          "the cursor where the drift took it: on machine 2, row 4's hint says LEFT OR RIGHT")
    s = await start_match([a, b])
    check(all(s), "a match")
    await play([a, b], range(3))
    await finish([a, b])
    check(await a.wait(lambda: "SPACE START" in a.rows[7] and a.hl[0] and not a.hl[2]), "after the match the cursor is on MODE")
    # the only other machine leaves with the cursor on it: the cursor goes to MODE, and a LEFT already on its way
    # (sent before the host saw MODE highlighted) does not toggle the mode
    await a.tap(DOWN)
    await a.wait(lambda: a.hl[2])
    await asyncio.sleep(0.3)
    a.auto_ack = False
    n = a.recv
    await b.close()
    await a.wait(lambda: a.recv > n)
    await a.up(bytes([0x82, LEFT, n & 0xFF])); await a.up(bytes([0x82, 0, n & 0xFF]))
    await asyncio.sleep(0.5)
    a.auto_ack = True
    await a.press(0)
    ok = await a.wait(lambda: a.hl[0] and "LEFT RIGHT MODE" in a.rows[7])
    await asyncio.sleep(0.3)                     # (a mode change would be drawn by now)
    check(ok and "DEATHMATCH" in a.rows[0],
          "B leaves with the cursor on it: the cursor on MODE, and a LEFT sent before that was seen changes nothing")
    await asyncio.sleep(0.4)
    await a.tap(LEFT)
    check(await a.wait(lambda: "CO-OP" in a.rows[0]), "once it was seen, LEFT changes the mode")
    await close_all([a, b])


async def t_remove():
    print("-- the host removes a machine")
    a = await Client("A").open()
    b, c = [await Client(n).open(ip=test_ip()) for n in "BC"]
    await a.create()
    await b.join(a.code); await c.join(a.code)
    for x in (a, b, c):
        await x.wait(lambda x=x: x.rows[3].strip())
    check(await a.wait(lambda: "DOWN TO A MACHINE TO REMOVE" in a.rows[4]) and not b.rows[4].strip(),
          "the host's lobby has the hint; the others' do not")
    listed, mode = a.rows[6], a.rows[0]
    await a.tap(DOWN)
    check(await a.wait(lambda: a.hl[2] and not a.hl[0] and "LEFT OR RIGHT TO REMOVE" in a.rows[4]), "DOWN: the cursor on machine 2")
    await a.tap(DOWN)
    check(await a.wait(lambda: a.hl[3] and not a.hl[2]), "DOWN: machine 3")
    await a.tap(DOWN)
    check(await a.wait(lambda: a.hl[6] and not a.hl[3] and "DOWN TO A MACHINE" in a.rows[4]), "DOWN: LISTED, past the machines")
    await a.tap(UP); await a.tap(UP)
    await a.wait(lambda: a.hl[2])
    await a.tap(RIGHT)                           # armed
    check(await a.wait(lambda: a.rows[2].endswith("REMOVE") and a.hl[2] and "REMOVE MACHINE 2" in a.rows[5]
                       and "LEFT OR RIGHT AGAIN - YES" in a.rows[6] and "UP DOWN OR SPACE - NO" in a.rows[7]
                       and not a.rows[4].strip()), f"RIGHT on machine 2 arms its removal: {a.rows}")
    check(await a.wait(lambda: a.kinds(4) and a.kinds(4)[-1] == bytes([4, 1])), "... and BREAK goes to the relay meanwhile (FLAGS)")
    check(b.ops("members")[-1]["count"] == 3 and not b.closed() and not b.kinds(4), "nobody removed yet, no countdown")
    await a.tap(DOWN)
    check(await a.wait(lambda: a.hl[3] and not a.rows[2].endswith("REMOVE") and "SPACE START" in a.rows[7]
                       and a.kinds(4)[-1] == bytes([4, 0])), "moving the cursor disarms it (FLAGS off)")
    await a.tap(LEFT)
    await a.wait(lambda: a.rows[3].endswith("REMOVE"))
    await a.tap(SPACE)
    check(await a.wait(lambda: not a.rows[3].endswith("REMOVE") and a.hl[3] and a.kinds(4)[-1] == bytes([4, 0])),
          "SPACE while armed only disarms it")
    await asyncio.sleep(0.4)
    check(not b.kinds(4), "... it starts nothing")
    await a.tap(RIGHT)
    await a.wait(lambda: a.rows[3].endswith("REMOVE"))
    await a.tap(BREAK)                           # (the game sends it, FLAGS on, instead of leaving)
    check(await a.wait(lambda: not a.rows[3].endswith("REMOVE") and a.kinds(4)[-1] == bytes([4, 0])),
          "BREAK while armed only disarms it")
    await asyncio.sleep(0.3)
    check(a.rows[6] == listed and a.rows[0] == mode and b.ops("members")[-1]["count"] == 3 and not b.kinds(4),
          "nobody removed, LISTED and the mode as they were, no countdown")
    # a confirm too soon only arms: a double tap, and a press before the host has acknowledged the arm
    await a.tap(UP)
    await a.tap(RIGHT); await a.tap(RIGHT)       # a double tap (a bouncing stick, two presses meant for MODE)
    await a.wait(lambda: a.rows[2].endswith("REMOVE"))
    await asyncio.sleep(0.5)
    check(a.rows[2].endswith("REMOVE") and a.ops("members")[-1]["count"] == 3 and not b.ops("dropped")
          and "REMOVE MACHINE 2" in a.rows[5], "a double tap only arms")
    await a.tap(SPACE)
    await a.wait(lambda: not a.rows[2].endswith("REMOVE"))
    a.auto_ack = False                           # the arm on its way: the host has not acknowledged it
    n = a.recv
    await a.up(bytes([0x82, RIGHT, n & 0xFF])); await a.up(bytes([0x82, 0, n & 0xFF]))
    await a.wait(lambda: a.kinds(4)[-1] == bytes([4, 1]) and a.recv > n)
    await asyncio.sleep(0.5)                     # (past the 250 ms, still unacknowledged)
    await a.up(bytes([0x82, LEFT, n & 0xFF])); await a.up(bytes([0x82, 0, n & 0xFF]))
    await asyncio.sleep(0.5)
    check(a.ops("members")[-1]["count"] == 3 and not b.ops("dropped") and "THE HOST REMOVED" not in b.rows[5],
          "a confirm before the host acknowledged the arm only arms")
    i = max(k for k, x in enumerate(a.relay) if x == bytes([4, 1]))   # the arm's FLAGS: more lines than the window
    await a.up(bytes([0x82, 0, (i + 1) & 0xFF]))  # takes came after it; only it acknowledged
    await asyncio.sleep(0.4)
    await a.up(bytes([0x82, LEFT, (i + 1) & 0xFF])); await a.up(bytes([0x82, 0, (i + 1) & 0xFF]))
    await asyncio.sleep(0.5)
    check(a.ops("members")[-1]["count"] == 3 and not b.ops("dropped") and "THE HOST REMOVED" not in b.rows[5],
          "a confirm with only the arm's FLAGS acknowledged, not its lines, only arms")
    a.auto_ack = True
    await a.press(0)                             # (acknowledges what came)
    check(await a.wait(lambda: a.rows[2].endswith("REMOVE") and "REMOVE MACHINE 2" in a.rows[5]
                       and "UP DOWN OR SPACE - NO" in a.rows[7]), "(still armed)")
    await asyncio.sleep(0.2)                     # (its last lines acknowledged)
    nb = len(b.lines)
    await a.tap(LEFT)                            # LEFT or RIGHT again, the arm seen: yes
    check(await b.wait(lambda: "THE HOST REMOVED THIS MACHINE" in b.rows[5]), "the removed machine reads why")
    check(all(r in (5, 6, 7) for r, _ in b.lines[nb:]), "only rows 5 to 7 go to it (nothing fills its window first)")
    check(not b.ops("dropped"), "... before it is dropped")
    d = await b.wait_op("dropped", timeout=5)
    check(d and d["slot"] == b.ops("room")[0]["slot"] and await b.wait(lambda: b.closed()), "then dropped with its slot, and closed")
    check(await a.wait(lambda: a.ops("members")[-1]["count"] == 2 and a.rows[2].startswith("2 ") and not a.rows[3].strip()),
          "its row is gone from the host's lobby; C moves up")
    check(await a.wait(lambda: a.hl[2] and not a.rows[2].endswith("REMOVE") and a.kinds(4)[-1] == bytes([4, 0])
                       and "SPACE START" in a.rows[7]),
          "the cursor on the next machine (C), not armed: a third press would only arm it")
    check(await c.wait(lambda: c.ops("members")[-1]["count"] == 2 and c.hl[2]), "and from C's")
    await asyncio.sleep(0.3)
    check(not c.kinds(4), "no start")
    b2 = await Client("B2").open(ip=b.headers["X-Forwarded-For"])
    r = await b2.join(a.code)
    check(r and r["op"] == "error" and r["code"] == 7, "the removed machine's address cannot join again: error 7")
    e = await Client("E").open(ip=test_ip())
    r = await e.join(a.code)
    check(r and r["op"] == "room", "another address can")
    await e.wait(lambda: e.rows[3].strip())
    # C leaves while the host has its removal armed: disarmed
    await a.tap(UP); await a.tap(DOWN); await a.tap(DOWN)
    await a.wait(lambda: a.hl[3])
    await a.tap(RIGHT)
    await a.wait(lambda: a.rows[3].endswith("REMOVE") and "REMOVE MACHINE 3" in a.rows[5])
    f = await Client("F").open(ip=test_ip())
    await f.join(a.code)
    check(await a.wait(lambda: a.rows[4].strip() and "REMOVE MACHINE 3" in a.rows[5] and a.rows[3].endswith("REMOVE")),
          "a join meanwhile changes nothing armed")
    await e.close()
    check(await a.wait(lambda: "SPACE START" in a.rows[7] and not any(r.endswith("REMOVE") for r in a.rows[1:4])
                       and a.kinds(4)[-1] == bytes([4, 0])), "the armed machine leaves by itself: disarmed")
    check(await a.wait(lambda: a.hl[3] and not a.hl[0] and a.rows[3].startswith("3 ")),
          "the cursor stays at its place, now F's row, not MODE (a confirm on its way does not toggle the mode)")
    await a.tap(LEFT)                            # (that confirm, right away: nothing until the host saw the move)
    await asyncio.sleep(0.5)
    check(a.ops("members")[-1]["count"] == 3 and not f.closed() and "DEATHMATCH" in a.rows[0]
          and not a.rows[3].endswith("REMOVE"), "F, now on row 3, is not removed; a LEFT right then does nothing")
    # in a match (the host forfeited, C and F play): no removal
    s = await start_match([a, c, f])
    check(all(s), "a match of three")
    await a.up(b"\x84")
    await a.wait(lambda: len(a.ops("room")) == 2 and "YOU PLAY NEXT" in a.rows[5])
    for k in (DOWN, RIGHT, RIGHT, DOWN, LEFT, LEFT):
        await a.tap(k)
    await asyncio.sleep(0.5)
    check(not any(r.endswith("REMOVE") for r in a.rows[1:4]) and not c.closed() and not f.closed()
          and c.ops("members")[-1]["count"] == 3, "during a match the host removes nobody")
    await play([c, f], range(3))
    await finish([c, f])
    await asyncio.sleep(0.3)
    # the host leaves: C, next in join order, is the host and may remove
    await a.close()
    check(await c.wait(lambda: "SPACE START" in c.rows[7] and "DOWN TO A MACHINE TO REMOVE" in c.rows[4] and c.hl[0]),
          "the new host gets the hint, and the cursor on MODE")
    check(await remove_row(c, 2), "and arms a removal")
    check(await f.wait_op("dropped", timeout=5) and await c.wait(lambda: c.ops("members")[-1]["count"] == 1),
          "the new host removes F")
    check(await c.wait(lambda: "LEFT RIGHT MODE" in c.rows[7] and not c.rows[4].strip() and c.hl[0]),
          "F's players are gone with it: no SPACE START, no hint (no one to remove), the cursor on MODE")
    await asyncio.sleep(REMOVED_S)
    b3 = await Client("B3").open(ip=b.headers["X-Forwarded-For"])
    r = await b3.join(a.code)
    check(r and r["op"] == "room", "after RELAY_REMOVED_S the removed address may join again")
    await close_all([b, b2, b3, c, e, f])


async def t_remove_reload():
    print("-- a removal across a reload (eviction): the drop and the block survive")
    a = await Client("A").open()
    b, c = [await Client(n).open(ip=test_ip()) for n in "BC"]
    await a.create()
    await b.join(a.code); await c.join(a.code)
    for x in (a, b, c):
        await x.wait(lambda x=x: x.rows[3].strip())
    if not await evict(a):
        print("     (no eviction hook: skipped)")
        await close_all([a, b, c])
        return
    await remove_row(a, 2)
    await b.wait(lambda: "THE HOST REMOVED THIS MACHINE" in b.rows[5])
    await evict(a)                               # while B reads why
    check(await b.wait_op("dropped", timeout=6) and await b.wait(lambda: b.closed()), "after a reload the removed machine is still dropped")
    await evict(a)
    b2 = await Client("B2").open(ip=b.headers["X-Forwarded-For"])
    r = await b2.join(a.code)
    check(r and r["op"] == "error" and r["code"] == 7, "after a reload its address is still refused")
    check(await a.wait(lambda: a.ops("members")[-1]["count"] == 2) and not c.closed(), "the others stay")
    await close_all([a, b, b2, c])


async def t_permanent():
    print("-- the permanent rooms (PLAY, CZSK)")
    awake = []
    keep = asyncio.create_task(keep_awake(awake))
    try:
        v = await Client("V").open()
        await v.join("LIST")
        awake.append(v)
        check(await v.wait(lambda: v.rows[1:5] == ["PLAY  EMPTY", "  JOIN TO HOST", "CZSK  EMPTY", "  JOIN TO HOST"]),
              f"empty, listed first, two lines each: {v.rows[1:5]}")
        w = await Client("W").open()
        r = await w.join("PLAY", build=BUILD + 7)
        check(r and r["op"] == "error" and r["code"] == 6, f"another build cannot make it: BUILD MISMATCH ({r})")
        await w.close()
        w2 = await Client("W2").open()
        await w2.join("LIST", build=BUILD + 7)
        check(await w2.wait(lambda: w2.rows[1].strip()) and "PLAY" not in str(w2.rows), "nor does its list show it")
        await w2.close()
        a = await Client("A").open(query="&pf=c64")
        r = await a.join("PLAY")
        awake.append(a)
        check(r and r["op"] == "room" and r["code"] == "PLAY" and r["slot"] == 0, "the first join makes it, slot 0")
        check(await a.wait(lambda: a.rows[0].startswith("ROOM PLAY") and "DEATHMATCH" in a.rows[0] and is_host(a)
                           and "LEFT RIGHT MODE" in a.rows[7] and "ALWAYS LISTED" in a.rows[6]),
              f"its joiner is the host, the mode from its HELLO, always listed: {a.rows}")
        for k in (DOWN, LEFT, DOWN, RIGHT, UP, LEFT, RIGHT):
            await a.tap(k)
        await asyncio.sleep(0.5)
        check("ALWAYS LISTED" in a.rows[6] and not a.hl[6] and a.hl[0] and "DEATHMATCH" in a.rows[0],
              "its LISTED row is no stop for the cursor: DOWN stays on MODE (alone), LISTED stays")
        check(await v.wait(lambda: v.rows[1].split() == ["PLAY", "DM", "1P", "WAIT"] and v.rows[2] == "  C64", 3),
              f"the list shows it with its player: {v.rows[1:3]}")
        await asyncio.sleep(PERMANENT_HOST_S + 1.5)
        check(is_host(a) and "LEFT RIGHT MODE" in a.rows[7], "a host alone keeps the role past the time (alone, it does not run)")
        w = await Client("W").open()
        b = await Client("B").open(ip=test_ip())
        r = await b.join("PLAY", name="BOB")
        awake.append(b)
        t_join = time.monotonic()
        check(r and r["op"] == "room" and r["slot"] == 1, "a second join: slot 1")
        r = await w.join("PLAY", build=BUILD + 7)
        check(r and r["op"] == "error" and r["code"] == 6, "another build cannot join it in use either")
        await w.close()
        await asyncio.sleep(max(0, t_join + 2 - time.monotonic()))
        await evict(a)                               # (production relay: the time so far survives a reload)
        await asyncio.sleep(max(0, t_join + PERMANENT_HOST_S - 2 - time.monotonic()))
        check(is_host(a), "a host that waited alone keeps its whole time once a player is in")
        check(await b.wait(lambda: is_host(b) and "SPACE START" in b.rows[7] and "BOB IS HOST NOW" in b.rows[5], 5)
              and await a.wait(lambda: "MACHINE 1 STARTS" in a.rows[7] and "BOB IS HOST NOW" in a.rows[5]
                               and a.rows[1].startswith("1 BOB ") and a.rows[2].startswith("2 ") and a.hl[2]),
              f"no start in its time: the next is host, the old host a member, and all are told ({b.rows[5]!r}, {a.rows[1:3]})")
        check(a.ops("members")[-1]["count"] == 2 and not a.closed(), "the old host stays")
        await b.tap(LEFT)
        check(await b.wait(lambda: "CO-OP" in b.rows[0]), "the new host changes the mode")
        s = await start_match([b, a])
        check(s[0] and s[1] and s[0]["mask"] == 0b11, "and starts in time: a match")
        await play([a, b], range(3))
        await finish([a, b], end_msg(mode=0))
        check(await b.wait(lambda: is_host(b) and "SPACE START" in b.rows[7]), "a host who started in time keeps the role")
        await asyncio.sleep(PERMANENT_HOST_S - 2.5)
        check(is_host(b), "its time runs from the match's end")
        n0 = None
        await b.send({"op": "test-alarms"})
        if await b.wait(lambda: b.ops("test-alarms"), 2):
            n0 = b.ops("test-alarms")[-1]["n"]
        await b.tap(DOWN)                            # a removal armed defers the pass, HOLD_S at most
        await b.tap(RIGHT)
        check(await b.wait(lambda: "REMOVE MACHINE 2" in b.rows[5] and b.kinds(4)[-1] == bytes([4, 1])),
              "the host arms a removal (FLAGS: its BREAK comes to the relay)")
        t_arm = time.monotonic()
        check(await a.wait(lambda: is_host(a) and "SPACE START" in a.rows[7], 2.5 + HOLD_S + 3)
              and time.monotonic() - t_arm >= HOLD_S - 0.5,
              f"a host with a removal armed past its time loses the role after the hold limit ({time.monotonic() - t_arm:.1f} s)")
        check(await b.wait(lambda: b.kinds(4)[-1] == bytes([4, 0]) and "MACHINE 1 STARTS" in b.rows[7]
                           and not any(r.endswith("REMOVE") for r in b.rows[1:4]), 3),
              "its removal is disarmed (FLAGS off), nobody removed")
        if n0 is not None:
            await b.send({"op": "test-alarms"})
            await b.wait(lambda: len(b.ops("test-alarms")) >= 2, 2)
            n1 = b.ops("test-alarms")[-1]["n"]
            check(n1 - n0 <= 6, f"alarms while a removal was armed: {n1 - n0} (bounded)")
        # A is host again, its time afresh. It removes B (a spoiler): the removal costs PENALTY_S, and alone its
        # time stands still; the next joiner waits for the rest of it
        await remove_row(a, 2)
        check(await a.wait(lambda: a.ops("members")[-1]["count"] == 1, 5), "the host removes the spoiler")
        await asyncio.sleep(PERMANENT_HOST_S)
        e = await Client("E").open(ip=test_ip())
        await e.join("PLAY")
        awake.append(e)
        t_join = time.monotonic()
        rest = PERMANENT_HOST_S - PENALTY_S
        await asyncio.sleep(max(0, t_join + rest - 2 - time.monotonic()))
        check(is_host(a) and not is_host(e), "a host that removed one spoiler keeps the role for the rest of its time")
        check(await e.wait(lambda: is_host(e) and "SPACE START" in e.rows[7], 5) and await a.wait(lambda: not is_host(a), 2),
              "and loses it when its time less the penalty has run with 2 machines")
        # E removes everyone who joins, at once: each removal costs it PENALTY_S; once that has used its
        # time, the next joiner is host as soon as it is in (the pass comes with the join)
        await remove_row(e, 2)
        await e.wait(lambda: e.ops("members")[-1]["count"] == 1, 5)
        js = []
        for k in range(10):
            jx = await Client("J%d" % k).open(ip=test_ip())
            await jx.join("PLAY")
            js.append(jx)
            if await jx.wait(lambda: is_host(jx) and "SPACE START" in jx.rows[7], 1.5):
                break
            await remove_row(e, 2, 3)
            await e.wait(lambda: e.ops("members")[-1]["count"] == 1, 3)
        check(is_host(js[-1]) and await e.wait(lambda: not is_host(e), 2) and len(js) <= math.ceil(PERMANENT_HOST_S / PENALTY_S) + 1,
              f"a host removing every joiner at once loses the role to a joiner ({len(js)} joins)")
        a = e                                        # (E stays, a member now)
        b = js[-1]
        awake.append(b)
        await close_all(js[:-1])
        # the new host starts and cancels, again and again: the countdown is host time too, so it loses the
        # role within its time and one countdown more (FLAGS' wait and the count)
        t0 = time.monotonic()
        cycles = 0
        while is_host(b) and time.monotonic() - t0 < PERMANENT_HOST_S + 2 + COUNTDOWN_S + 6:
            await b.tap(SPACE)
            if await b.wait(lambda: "BREAK CANCELS" in b.rows[6], 3):
                await b.tap(BREAK)
                await b.wait(lambda: "START CANCELLED" in b.rows[5] or not is_host(b), 3)
                cycles += 1
            await asyncio.sleep(0.2)
        took = time.monotonic() - t0
        check(not is_host(b) and await a.wait(lambda: is_host(a) and "SPACE START" in a.rows[7], 3)
              and took <= PERMANENT_HOST_S + 2 + COUNTDOWN_S + 3,
              f"a host that starts and cancels again and again loses the role in its time ({cycles} cancels, {took:.1f} s)")
        check(not b.ops("start"), "(no match started meanwhile)")
        # the new host (A) starts and gives each match up at once (FORFEIT): a match it forfeited restarts
        # nothing and costs it PENALTY_S, so it loses the role within its time and a few rounds
        cycles = 0
        while is_host(a) and cycles < math.ceil(PERMANENT_HOST_S / PENALTY_S) + 2:
            st = await start_match([a, b])
            if not (st[0] and st[1]):
                break
            await play([a, b], range(2))
            n0 = len(b.ops("room"))
            await a.up(b"\x84")                  # A forfeits
            await a.wait(lambda: not a.in_match, 3)
            await b.up(end_msg(frame=2, players=((0, 0), (3, 0), (0, 0), (0, 0))))
            await b.wait(lambda: len(b.ops("room")) > n0, 5)
            await a.wait(lambda: "SPACE START" in a.rows[7] or not is_host(a), 5)
            cycles += 1
            await asyncio.sleep(0.3)
        check(await b.wait(lambda: is_host(b) and "SPACE START" in b.rows[7], 4) and not is_host(a)
              and cycles <= math.ceil(PERMANENT_HOST_S / PENALTY_S) + 1,
              f"a host that starts and forfeits again and again loses the role ({cycles} matches)")
        # B's time runs out in a countdown that ends by itself (A, its only other player, sits out: NOT ENOUGH
        # PLAYERS): the pass comes with that end, before the old host can start again
        await asyncio.sleep(PERMANENT_HOST_S - 2.5)
        await b.tap(SPACE)
        if await a.wait(lambda: "PRESS BREAK TO SIT OUT" in a.rows[6], 4):
            await a.tap(BREAK)
        check(await a.wait(lambda: is_host(a) and "SPACE START" in a.rows[7], 2 + COUNTDOWN_S + 4)
              and await b.wait(lambda: not is_host(b), 2) and not b.ops("start")[cycles:], "time out in a countdown that cancels itself: the pass comes with it")
        cd = [await Client(n).open(ip=test_ip()) for n in "CD"]   # (A's address is blocked a while: E removed it)
        for x in cd:
            await x.join("PLAY")
        # (the production relay writes a room's registry row 6 times at once, then once in 15 s)
        check(await v.wait(lambda: v.rows[1].split()[2:4] == ["4P", "FULL"] and len(v.rows[2].split("  ")) == 5, 35),
              f"full, it is still listed, as FULL, its members below: {v.rows[1:3]}")
        await close_all(cd)
        await a.wait(lambda: a.ops("members")[-1]["count"] == 2)
        await asyncio.sleep(0.5)
        host, other = (b, a) if is_host(b) else (a, b)
        awake.remove(host)
        await host.close()
        check(await other.wait(lambda: "LEFT RIGHT MODE" in other.rows[7] and is_host(other)), "the host leaves: the next one is host")
        awake.remove(other)
        await other.close()
        check(await v.wait(lambda: v.rows[1:3] == ["PLAY  EMPTY", "  JOIN TO HOST"], 5), "everybody gone: empty and still listed")
        c = await Client("C").open()
        r = await c.join("PLAY", local=2)
        check(r and r["op"] == "room" and r["slot"] == 0, "joined again: made afresh")
        check(await c.wait(lambda: "DEATHMATCH" in c.rows[0] and c.rows[1].endswith("0 0") and "SPACE START" in c.rows[7]),
              f"with its new host's mode, no old scores: {c.rows[:2]}")
        await c.close()
        # a deploy drops the sockets without their close handlers: the room's stored record stays. The next
        # join must find PLAY empty, not that record (production relay only)
        o = await Client("O").open()
        await o.join("PLAY")
        await o.wait(lambda: o.rows[0].startswith("ROOM PLAY"))
        await o.tap(LEFT)                            # (a record that differs from a fresh room: the mode)
        await o.wait(lambda: "CO-OP" in o.rows[0])
        await o.send({"op": "test-orphan"})
        if await o.wait(lambda: o.ops("test-orphaned"), 3):
            await o.close()
            await asyncio.sleep(1)
            n = await Client("N").open()
            r = await n.join("PLAY")
            check(r and r["op"] == "room" and r["slot"] == 0, f"after a deploy-like loss PLAY is made afresh ({r})")
            check(await n.wait(lambda: n.rows[0].startswith("ROOM PLAY") and "DEATHMATCH" in n.rows[0] and is_host(n)
                               and n.rows[1].endswith(" 0")), "its joiner the host, nothing of the old room")
            await n.close()
        else:
            print("     (no orphan hook: the deploy case skipped)")
            await o.close()
        h = await Client("H").open(ip=test_ip())
        await h.create(code=b"CZSK")
        check(await h.wait(lambda: "CZSK TAKEN" in h.rows[0]), "a chosen code cannot be a permanent room's (TAKEN)")
        await h.close()
        await v.close()
    finally:
        keep.cancel()


async def t_flags_wait():
    print("-- a member that stops acknowledging: the FLAGS wait, SETUP lost at frame 0")
    a, b = await lasting_room(2)
    await b.wait(lambda: len(b.kinds(0)) == 4)
    await asyncio.sleep(0.3)
    b.auto_ack = False
    t0 = time.monotonic()
    await a.tap(SPACE)
    await a.wait(lambda: a.ops("start"), 10)
    t = time.monotonic() - t0
    check(a.ops("start") and 2 + COUNTDOWN_S + 2 - 0.3 <= t <= 2 + COUNTDOWN_S + 2 + 1,
          f"the count waits 2 s for FLAGS, the start 2 s for SETUP ({t:.1f} s)")
    d = await b.wait(lambda: b.ops("dropped"))
    check(d and d[0]["slot"] == 1 and not b.ops("start"), "the member whose window stayed full is lost before frame 0")
    await a.input(0)
    check(await a.wait(lambda: (1, 0, MARK) in a.inputs), "its slot carries the marker from F = 0")
    await close_all([a, b])


async def t_two_marked():
    print("-- gone: two members lost in one check")
    a, b, c, d = await lasting_room(4)
    await start_match([a, b, c, d])
    await play([a, b], range(10))
    await play([c, d], range(5))
    c.auto_ack = d.auto_ack = False
    t0 = time.monotonic()
    await c.wait(lambda: c.ops("dropped"), GONE_S + 3)
    await d.wait(lambda: d.ops("dropped"), 1)
    check(c.ops("dropped") and d.ops("dropped") and time.monotonic() - t0 <= GONE_S + 1.2, "C and D are marked together")
    check(await a.wait(lambda: (2, 9, MARK) in a.inputs and (3, 9, MARK) in a.inputs)
          and (2, 5, MARK) in a.inputs and (3, 5, MARK) in a.inputs and not b.ops("dropped"), "markers for both from F = 5")
    await close_all([a, b, c, d])


async def t_unit():
    """in-process: what a black-box test cannot see"""
    print("-- in-process: the list rooms are freed")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import relay

    random.seed(1)
    got = {relay.new_code(GAME) for _ in range(20000)}
    relay.random.seed()
    check(len(got) > 10000 and not got & set(PERMANENT) and relay.permanent(GAME, "PLAY")
          and not relay.permanent(GAME + 1, "PLAY"),
          "random codes are never a permanent room's (20000 drawn); permanent rooms are BomberNet's only")

    class Fake:
        binary, closed, platform, ip = False, False, "browser", ""
        def post(self, data): pass
    now = time.monotonic()
    for game in range(100, 110):
        lr = relay.list_rooms.setdefault(game, relay.ListRoom(game))
        v = lr.add(Fake(), 1, now)
        lr.remove(v, now)
    check(not relay.list_rooms, "a list room goes with its last viewer")


async def t_review2():
    print("-- the creator alone converts; a watcher's END; a short END")
    a, b, c = await open_clients(3)
    await a.create(lasting=False)
    await b.join(a.code, lasting=False)
    await a.close()                              # the creator goes; B stays in the classic room
    await c.join(a.code, lasting=False)          # C gets slot 0 ...
    await b.close()
    await asyncio.sleep(0.3)
    await c.up(hello())                          # ... and, alone, is not the creator
    await asyncio.sleep(1)
    check(c.ops("room")[0]["slot"] == 0 and not c.relay, "only the room's creator makes it lasting")
    await c.close()

    a, b, w = await lasting_room(3, locals_=[3, 1, 1])
    await start_match([a, b, w])
    check(a.kinds(2)[-1][3:7] == bytes([0, 1, 2, 4]), "W is a seatless watcher")
    await play([a, b, w], range(3))
    a.auto_ack = b.auto_ack = False
    await w.up(end_msg(frame=3))                 # only the watcher ends; the seated never do
    ok = await w.wait(lambda: "NOBODY LEFT - MATCH VOID" in w.rows[5], END_S + 3)
    check(ok, f"only a watcher's END: the match is void ({w.rows[5].strip()!r}, {w.rows[1].strip()!r})")
    await close_all([a, b, w])

    a, b = await lasting_room(2)
    await start_match([a, b])
    await play([a, b], range(3))
    await a.up(end_msg(frame=3)[:5])             # too short for BomberNet: not an END
    await a.up(end_msg(frame=3))
    await b.up(end_msg(frame=3))
    check(await a.wait(lambda: "PLAYER 1 WINS" in a.rows[5]) and a.rows[1].endswith(" 1"),
          "a short END does not count; the complete one does")
    await close_all([a, b])


async def t_unit2():
    """in-process: a stuck peer, a late END, a removed room"""
    print("-- in-process: stuck sends, a late END, the reaper's room")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import relay

    class Transport:
        aborted = False
        def abort(self): self.aborted = True

    class Writer:
        def __init__(self): self.transport = Transport()
        def get_extra_info(self, k): return ("127.0.0.1", 1)
        def write(self, b): pass
        async def drain(self): await asyncio.sleep(3600)
        def close(self): pass
    relay.SEND_TIMEOUT_S = 0.3
    c = relay.Conn(writer=Writer())
    c.post({"op": "pong"})
    await asyncio.sleep(0.6)
    check(c.writer.transport.aborted and c.closed, "a send stuck in drain: cut off after the timeout")
    relay.SEND_TIMEOUT_S = 100
    c = relay.Conn(writer=Writer())
    for _ in range(relay.POST_MAX + 2):
        c.post({"op": "pong"})
    await asyncio.sleep(0.1)
    check(c.writer.transport.aborted and c.closed, "past the queue's limit: cut off at once")

    class Fake:
        binary, closed, platform, ip = False, False, "browser", ""
        def __init__(self): self.out = []
        def post(self, data): self.out.append(data)
    now = time.monotonic()
    r = relay.LastingRoom(GAME, 1, "QQQQ", 4, now)
    relay.rooms[(GAME, "QQQQ")] = r
    ma, mb = r.add(Fake(), now), r.add(Fake(), now)
    for m in (ma, mb):
        m.hello, m.local, m.scores, m.eligible = True, 1, [0], True
    r.state = relay.COUNTDOWN
    r.end_countdown(now)
    r.refresh(now)                               # SETUP goes out ...
    r.refresh(now)                               # ... then start
    check(r.state == relay.RUNNING, "(a match running in-process)")
    r.on_end(ma, end_msg(frame=9), now)
    r.on_end(mb, end_msg(frame=9, h=0x9999), r.end_by + 0.01)    # after the wait, before the tick
    check(r.note == "PLAYER 1 WINS THE MATCH" and ma.scores == [1], f"a late END does not count ({r.note})")
    r.delete()

    room = relay.Room(GAME, 1, 4, 4, "", "RRRR")
    me = relay.Member(Fake(), 0)
    room.members[0] = me
    room.creator = me
    check(relay.to_lasting(room, me, me.ws, hello(), now) is None, "a room no longer registered (reaped) is not converted")
    relay.rooms[(GAME, "RRRR")] = room
    got = relay.to_lasting(room, me, me.ws, hello(), now)
    check(got is not None, "(the same room, registered, is)")
    got[0].delete()


class DeadPeer:
    """A machine whose link died: it joins, says HELLO, and from then on reads nothing and answers
    nothing, not even the relay's Close (a raw socket, so no library answers for it)."""
    async def join(self, code, build=BUILD):
        import ssl, base64, urllib.parse
        u = urllib.parse.urlparse(URL + "?game=%d&code=%s" % (GAME, code))
        tls = u.scheme == "wss"
        self.r, self.w = await asyncio.open_connection(u.hostname, u.port or (443 if tls else 80),
                                                       ssl=ssl.create_default_context() if tls else None,
                                                       server_hostname=u.hostname if tls else None)
        key = base64.b64encode(os.urandom(16)).decode()
        self.w.write((f"GET {u.path}?{u.query} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\n"
                      f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        await self.r.readuntil(b"\r\n\r\n")
        for obj in ({"op": "join", "game": GAME, "build": build, "code": code},
                    {"op": "msg", "to": 127, "data": hello().hex()}):
            data, mask = json.dumps(obj, separators=(",", ":")).encode(), os.urandom(4)
            self.w.write(bytes([0x81, 0x80 | len(data)]) + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(data)))
        await self.w.drain()

    def close(self):
        self.w.transport.abort()


async def evict(c):
    """the production relay under wrangler dev with RELAY_TEST_EVICT=1: forget its memory, as an
    eviction does. False when the relay has no such hook (relay.py, staging)."""
    n = len(c.events)
    await c.send({"op": "test-evict"})
    return bool(await c.wait(lambda: any(isinstance(e, dict) and e.get("op") in ("test-evicted", "error")
                                         for e in c.events[n:]), 3)) and \
        any(isinstance(e, dict) and e.get("op") == "test-evicted" for e in c.events[n:])


async def t_dead_member():
    print("-- a dead member: silent, closed without an answer, and never back after a reload")
    a, b, c = await lasting_room(3)
    d = DeadPeer()
    await d.join(a.code)
    await a.wait(lambda: a.ops("members")[-1]["count"] == 4)
    await asyncio.sleep(SILENT_S + 0.3)
    e = await Client("E").open()                 # 3 live members (IDLE answered) and the dead one
    r = await e.join(a.code)
    check(r and r["op"] == "room" and r["slot"] == 3, f"a join after the dead member's silence is not refused ({r})")
    await e.wait(lambda: e.rows[4].strip())
    s = await start_match([a, b, c, e])
    check(s[0] and s[0]["mask"] == 0b1111, "the start counts the live members only")
    await play([a, b, c, e], range(3))
    await finish([a, b, c, e], end_msg(frame=3))
    if await evict(a):                           # the dead peer still holds its socket
        n = len(a.ops("members"))
        await e.close()
        check(await a.wait(lambda: len(a.ops("members")) > n) and a.ops("members")[-1]["count"] == 3,
              "after a reload the dead member is no member: E leaves, 3 left")
        f = await Client("F").open()
        r = await f.join(a.code)
        check(r and r["op"] == "room", "and a fourth machine joins")
        await f.close()
    else:
        print("     (no eviction hook: the reload part is skipped)")
        await e.close()
    d.close()
    await close_all([a, b, c])


async def t_silent_lobby():
    print("-- a silent lobby member leaves the others' lines on its own, with no event to wake the relay")
    build = random.randint(0x2000, 0x7000)       # a build of its own: the list shows this room only
    a, v = await Client("A").open(), await Client("V").open()
    await a.create(build=build)
    await v.join("LIST", build=build)
    # a machine switched off: no Close, no IDLE, no KEYS. Two machines only: few registry writes, so none
    # waits for its turn (that would be an alarm of the production relay's, a wake)
    d = DeadPeer()
    await d.join(a.code, build=build)
    t0 = time.monotonic()                        # its HELLO: its silence counts from here
    check(await a.wait(lambda: a.ops("members") and a.ops("members")[-1]["count"] == 2 and a.rows[2].strip()),
          "the dead machine joined: 2 machines, row 2 drawn")
    listed = lambda n: any(r.startswith(a.code) and ("%dP" % n) in r.split() for r in v.rows)
    check(await v.wait(lambda: listed(2), 5), f"the list shows the room with 2 players ({v.rows})")
    # from here on A sends only IDLE, which the production relay answers without waking. Its silence alarm
    # finds the dead machine within 1.5 RELAY_SILENT_S (the alarm's spacing); its other alarm (never moved
    # back) is the idle check from the room's making, RELAY_IDLE_S / 2 later: about 2 s after that bound
    # (RELAY_IDLE_S is 16 for this). A relay that waits for a wake removes it there
    bound = SILENT_S * 1.5 + 1
    gone = lambda: a.ops("members")[-1]["count"] == 1 and not a.rows[2].strip()
    warned = lambda: any("CLOSES" in x for x in a.rows)
    r = await a.wait(lambda: gone() or warned(), t0 + bound - time.monotonic())   # (from t0)
    t = time.monotonic() - t0
    check(r and gone() and not warned() and t <= bound,
          f"the host's lines drop the dead machine after {t:.1f} s (RELAY_SILENT_S {SILENT_S:g}), with no other "
          f"wake: {a.rows}")
    check(await v.wait(lambda: listed(1), 5), f"and the list shows 1 player ({v.rows})")
    d.close()
    await close_all([a, v])


async def t_reload():
    print("-- a reload (eviction): windows, the idle time, markers")
    a, b, c = await lasting_room(3)
    if not await evict(a):
        print("     (no eviction hook: skipped)")
        await close_all([a, b, c])
        return
    n = len(a.lines)
    await a.tap(LEFT)
    check(await a.wait(lambda: len(a.lines) > n and "CO-OP" in a.rows[0]), "after a reload the window and the lines go on")
    await asyncio.sleep(IDLE_S - min(60, IDLE_S / 2) - 1)
    await b.tap(DOWN)                            # a key that changes nothing: the idle time stays unwritten
    await evict(a)
    await asyncio.sleep(1.5)                     # past the warning the written idle time would give
    check("ROOM CLOSES" not in a.rows[5], "after a reload the idle time is the last key's")
    await start_match([a, b, c])
    await play([a, b, c], range(10))
    await c.close()
    await a.wait(lambda: (2, 9, MARK) in a.inputs)
    for f in range(10, 41):                      # 31 frames on: the markers keep up
        await play([a, b], [f])
    await b.wait(lambda: (2, 40, MARK) in b.inputs)
    await evict(a)
    await a.input(41)                            # one input: its markers must reach frame 41
    check(await b.wait(lambda: (2, 41, MARK) in b.inputs, 3), "after a reload the markers go on from near the frames played, not from F")
    await b.input(41)
    await play([a], range(42, 46))               # B stops: lost by the stall rule, from attachments' frames
    d = await b.wait(lambda: b.ops("dropped"), GONE_S + 3)
    check(d and d[0]["slot"] == 1 and await a.wait(lambda: (1, 42, MARK) in a.inputs), "after a reload the stall rule uses the frames sent")
    await close_all([a, b])


async def t_outbox():
    print("-- a member that does not acknowledge: its queue stays small")
    a, b = await lasting_room(2)
    await b.wait(lambda: len(b.kinds(0)) == 4)
    await asyncio.sleep(0.3)
    b.auto_ack = False
    await a.tap(SPACE)                           # its window fills with FLAGS and lines
    await asyncio.sleep(0.3)
    for _ in range(12):                          # start and cancel, again and again
        await a.press(BREAK | SPACE); await asyncio.sleep(0.05)
        await a.press(0); await a.tap(SPACE); await asyncio.sleep(0.05)
    await a.press(BREAK | SPACE); await asyncio.sleep(0.05); await a.press(0)
    n = len(b.kinds(4))
    b.auto_ack = True
    await b.press(0)
    await b.wait(lambda: "MACHINE 1 STARTS" in b.rows[7] and "CANCELLED" in b.rows[5], 5)
    await asyncio.sleep(0.5)
    got = b.kinds(4)[n:]
    check(len(got) <= 2 and (not got or got[-1] == bytes([4, 0])), f"queued FLAGS give way to the latest ({len(got)} after the window opened)")
    await close_all([a, b])


async def t_delay():
    print("-- the match delay comes from NOP round trips, not from line bursts")
    a = await Client("A").open()
    await a.create()
    b = await Client("B").open()
    b.slow_ack = 0.6                             # its lines' acknowledgements come 0.6 s late, NOPs' at once
    await b.join(a.code)
    await b.wait(lambda: len(b.kinds(0)) == 4 and "MACHINE 1 STARTS" in b.rows[7], 8)
    await a.wait(lambda: "SPACE START" in a.rows[7])
    await asyncio.sleep(0.8)
    s = await start_match([a, b])
    delay = a.kinds(2)[-1][7] if a.kinds(2) else None
    check(s[0] and delay is not None and delay <= 2, f"SETUP's delay stays low ({delay}; line bursts alone would give 5 or more)")
    await close_all([a, b])

    a = await Client("A").open()                 # the other way round: NOPs slow, lines at once
    await a.create()
    b = await Client("B").open()
    b.slow_nop = 0.4
    await b.join(a.code)
    await b.wait(lambda: len(b.kinds(0)) == 4 and "MACHINE 1 STARTS" in b.rows[7], 8)
    await asyncio.sleep(0.8)
    await start_match([a, b])
    delay = a.kinds(2)[-1][7] if a.kinds(2) else None
    check(delay is not None and delay >= 3, f"slow NOPs: the delay follows them ({delay})")
    await close_all([a, b])

    a = await Client("A").open()                 # each NOP acknowledged together with a line after it
    await a.create()
    b = await Client("B").open()
    b.hold_nop = True
    await b.join(a.code)
    for k in range(1, 5):
        if not await b.wait(lambda: len(b.kinds(0)) >= k, 5):
            break
        await asyncio.sleep(0.4)
        await a.tap(LEFT)                        # the mode changes: a line, and B's KEYS for both
    await asyncio.sleep(0.5)
    await start_match([a, b])
    delay = a.kinds(2)[-1][7] if a.kinds(2) else None
    check(len(b.kinds(0)) == 4 and delay is not None and delay >= 3,
          f"a NOP acknowledged with a line is still sampled ({len(b.kinds(0))} NOPs, delay {delay})")
    await close_all([a, b])

    # a NOP on its way when a match starts is no round trip after it (the game's first KEYS after the
    # match acknowledges it): B traps one (Client._trap) at each match start, its other NOPs answered at once
    a = await Client("A").open()
    await a.create()
    b = await Client("B").open()
    b.trap = "lag"                               # from the join: its 4 NOPs must not all go before the start
    await b.join(a.code)
    for c in (a, b):
        await c.wait(lambda c=c: c.rows[0].startswith("ROOM") and c.rows[2].strip())
    await a.wait(lambda: "SPACE START" in a.rows[7])
    s1 = await start_match([a, b])
    await play([a, b], range(3))
    # (no pause: the held NOP must stay under 2 s old, where the relay clamps a sample, so that only
    # forgetting it at the start keeps it out)
    n = len(a.lines)
    await finish([a, b])
    # the host's SPACE must follow a KEYS of its own after the match (keys 0xFF until then: a key held
    # from the match is not a press): its lobby redrawn, which it acknowledges
    await a.wait(lambda: len(a.lines) >= n + 8, 5)
    s2 = await start_match([a, b])
    delay = a.kinds(2)[-1][7] if a.kinds(2) else None
    # (the match's time would give 8; up to 5 leaves room for a real network's round trips, staging gives 3)
    check(all(s1) and all(s2) and b.trapped == 2 and delay is not None and delay <= 5,
          f"a NOP held through a match is not sampled (delay {delay}; NOPs held through a start: {b.trapped}, "
          f"started: {bool(all(s1))} {bool(all(s2))})")
    await close_all([a, b])

    a, b = await lasting_room(2)                 # after a match: fresh NOPs
    await start_match([a, b])
    n = len(b.kinds(0))
    await play([a, b], range(3))
    await finish([a, b])
    check(await b.wait(lambda: len(b.kinds(0)) == n + 4, 5), "back in the lobby: 4 NOPs again")
    await close_all([a, b])


NAMES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "names.json")


async def t_names():
    print("-- names")
    pf = "&pf=zx-spectrum-48k"
    a, b, c, d = [await Client(n).open(query=pf) for n in "ABCD"]
    await a.create(name="ANNA")
    await b.join(a.code, name="--------")                # a name left blank
    await c.join(a.code)                                  # an 8-byte HELLO (a 0x0800 build): no name
    await d.join(a.code, name="5H1T")                     # blocked, in leetspeak
    want = [f"{left:<29}0" for left in ("1 ANNA     ZX48", "2 ZX SPECTRUM 48K", "3 ZX SPECTRUM 48K", "4 ZX SPECTRUM 48K")]
    ok = await a.wait(lambda: a.rows[1:5] == want)
    check(ok, f"a name in its row, next to the machine; blank, none and blocked show the machine {a.rows[1:5]}")
    check(await b.wait(lambda: b.rows[1:5] == want), "every member sees the same rows")
    await close_all([a, b, c, d])

    tries = [("ANNA", "ANNA"), ("anna", ""), ("AN A", ""), ("AN-A", "ANA"), ("-ANNA", "ANNA"), ("A#", ""),
             ("FUUUCK", ""), ("KURV4", ""), ("CHUJ", ""), ("FICKEN", ""), ("FASZ", ""), ("KOKOT", ""),
             ("KURVENA", ""), ("SHITASS", ""), ("COCKERS", ""), ("FVCK", ""), ("1488", ""), ("HH88", ""),
             ("CLASSIC", "CLASSIC"), ("SCUNTHOR", "SCUNTHOR"), ("ANALOG", "ANALOG"), ("PEACOCK", "PEACOCK"),
             ("SZARKA", "SZARKA"), ("MESZAROS", "MESZAROS"), ("KOLBASZ", "KOLBASZ"), ("SPEEDO", "SPEEDO"),
             ("MZPICO", "MZPICO"), ("R2D2", "R2D2"), ("ABCDEFGH", "ABCDEFGH")]
    tries += [(w, "") for w in "EPICUNT TOPICUNT TYPICUNT EPICOCK MZPICOCK EPICLIT FUKUNDA FUKURV GECIKURV SWANKURV RAPEKURV GRAPEDO TRAPENIS TOPICA TYPICA EPICSA FUUCK FUCCK SHIIT KURRVA KOKKOT PICCA CHUUJ HUUJ PIZZDA SUUKA FAASZ SKURVENY NAZIMAN".split()]       # blocked: a stem no allowed word covers
    tries += [(w, w) for w in "SPEEDO PICCOLO BUZZI ANNALENA RAPPER FUKA FUKSA FUKAL FUKAN HUJER HUJBER HUJSA PICEK PICENO SRACEK NIGAR RYSZARD SZARAS CIGANIK TROPICAL TYPICAL TOPICAL HUSZAR CSASZAR VASZARY".split()]       # real names and words: covered
    for i in range(0, len(tries), 3):                     # three joiners a room: the host has no name
        cs = [await Client(n).open(query=pf) for n in "HJKL"[:1 + len(tries[i:i + 3])]]
        await cs[0].create()
        for c, (name, _) in zip(cs[1:], tries[i:i + 3]):
            await c.join(cs[0].code, name=name)
        h = cs[0]
        await h.wait(lambda: all(h.rows[2 + k].strip() for k in range(len(cs) - 1)))
        await asyncio.sleep(0.3)
        for k, (name, shown) in enumerate(tries[i:i + 3]):
            row = h.rows[2 + k]
            got = row[2:10].rstrip() if row[2:].startswith(shown + " ") and shown else ""
            check(got == shown and (shown or "ZX SPECTRUM 48K" in row), f"name {name!r}: {shown or 'no name'} ({row!r})")
        await close_all(cs)
    long = await Client("N").open(query=pf)
    await long.create(name="ABCDEFGH")
    await long.wait(lambda: long.rows[1].startswith("1 ABCDEFGH ZX48"))
    check(long.rows[1].startswith("1 ABCDEFGH ZX48"), f"8 characters fit: {long.rows[1]!r}")
    await long.close()

    # results: a winner's name; a winner with no name is its seat; two players at one machine
    a, b = [await Client(n).open(query=pf) for n in "AB"]
    await a.create(name="ANNA")
    await b.join(a.code)
    await a.wait(lambda: "SPACE START" in a.rows[7])
    for winner, want in ((a, "ANNA WINS THE MATCH"), (b, None)):
        await start_match([a, b])
        table, slot = a.kinds(2)[-1][3:7], winner.ops("room")[-1]["slot"]
        seat = next(i for i, t in enumerate(table) if t != 0xFF and t >> 2 == slot)
        ps = [(3 if i == seat else 1, 0) for i in range(4)]
        await play([a, b], range(3))
        await finish([a, b], end_msg(frame=3, players=ps))
        want = want or f"PLAYER {seat + 1} WINS THE MATCH"
        check(await a.wait(lambda: want in a.rows[5]), f"the result: {want} ({a.rows[5].strip()!r})")
    check(a.rows[1].startswith("1 ANNA") and a.rows[1].endswith(" 1") and a.rows[2].endswith(" 1"),
          f"the scores beside the name ({a.rows[1]!r}, {a.rows[2]!r})")
    await close_all([a, b])
    a = await Client("A").open(query=pf)
    await a.create(local=2, name="ANNA")
    await a.wait(lambda: "SPACE START" in a.rows[7])
    await start_match([a])
    table = a.kinds(2)[-1][3:7]
    seat = next(i for i, t in enumerate(table) if t != 0xFF and t & 3 == 1)
    await play([a], range(3))
    await finish([a], end_msg(frame=3, players=[(3 if i == seat else 0, 0) for i in range(4)]))
    check(await a.wait(lambda: "ANNA 2 WINS THE MATCH" in a.rows[5]), f"two players at one machine: ANNA 2 ({a.rows[5].strip()!r})")
    await a.close()

    # the list room: names instead of the machines' abbreviations
    build = random.randint(0x2000, 0x7000)
    h, j = [await Client(n).open(query=pf) for n in "HJ"]
    await h.create(build=build, name="ANNA")
    await j.join(h.code, build=build)
    v = await Client("V").open()
    await v.join("LIST", build=build)
    mine = lambda: next((v.rows[i + 1] for i in range(1, 7) if v.rows[i].startswith(h.code + " ")), "")   # (a relay may list rooms of its own first)
    check(await v.wait(lambda: mine() == "  ANNA ZX48  ZX48"), f"the list's second line: names and machines ({mine()!r})")
    # long names: as many whole members as fit, then how many more
    build2 = random.randint(0x2000, 0x7000)
    ls = [await Client(n).open(query=pf) for n in "XYZ"]
    await ls[0].create(build=build2, name="ABCDEFGH")
    for c, nm in zip(ls[1:], ("IJKLMNOP", "QRSTUVWX")):
        await c.join(ls[0].code, build=build2, name=nm)
    other = await Client("O").open(query=pf)
    await other.create(build=build2)
    v2 = await Client("V2").open()
    await v2.join("LIST", build=build2)
    two = lambda: next((v2.rows[i + 1] for i in range(1, 7) if v2.rows[i].startswith(ls[0].code + " ")), "")
    check(await v2.wait(lambda: two() == "  ABCDEFGH ZX48  2 MORE"), f"a full second line: whole members, then N MORE ({two()!r})")
    if await evict(v2):                       # the production relay: the viewer keeps only codes, the lines are read again
        await v2.tap(DOWN)                    # (from the first room listed on: on staging PLAY and CZSK come first)
        ok = lambda: any(v2.hl[i] and v2.rows[i].startswith(other.code + " ") and v2.rows[i + 1] == "  ZX48" for i in range(1, 7))
        for _ in range(4):
            if await v2.wait(ok, 1.5):
                break
            await v2.tap(DOWN)
        check(ok(), f"after an eviction the list room keeps its place and draws whole lines ({v2.rows})")
    await close_all(ls + [other, v2])
    # GET /net/rooms (the production relay's, cached for 10 s; relay.py has none): "names" in member order
    page = URL.replace("ws", "http", 1).split("?")[0] + "/rooms?game=%d" % GAME
    room = None
    for _ in range(14):
        try:
            req = urllib.request.Request(page, headers={"User-Agent": "BomberNet test_rooms"})   # (robots get [])
            got = await asyncio.to_thread(lambda: json.loads(urllib.request.urlopen(req, timeout=5).read()))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                print("skip GET /net/rooms: this relay has none")
                break
            raise
        room = next((r for r in got["rooms"] if r["code"] == h.code), None)
        if room:
            break
        await asyncio.sleep(1)
    else:
        check(False, "GET /net/rooms lists the room")
    if room:
        check(room.get("names") == ["ANNA", ""] and room["machines"] == ["zx-spectrum-48k"] * 2,
              f"GET /net/rooms: names in member order, '' for none ({room})")
    await close_all([h, j, v])


async def t_names_file():
    """mz-catalog's copy of the filter is this one (MZ_CATALOG: its checkout)"""
    other = os.path.join(os.environ.get("MZ_CATALOG", ""), "workers", "site", "net-names.json")
    if not os.environ.get("MZ_CATALOG"):
        print("skip names file: MZ_CATALOG not set")
        return
    check(os.path.exists(other) and open(other, "rb").read() == open(NAMES_FILE, "rb").read(),
          f"{other} is relay/names.json")


async def t_desync():
    print("-- desync: the others' hashes awaited, so the report names the odd machine")
    a, b, c = await lasting_room(3)
    await start_match([a, b, c])
    await play([a, b, c], range(20))
    for x, h in ((a, 0x1111), (c, 0x2222)):
        await x.send({"op": "hash", "frame": 16, "hash": h})
    await asyncio.sleep(0.3)
    check(not a.ops("desync") and not c.ops("desync"), "two hashes of three disagree: the third is awaited")
    await b.send({"op": "hash", "frame": 16, "hash": 0x1111})
    ok = all([await x.wait_op("desync") for x in (a, b, c)])
    check(ok and all(x.ops("desync")[0]["frame"] == 16 for x in (a, b, c)), "the third hash in: desync on every machine")
    check(await a.wait(lambda: len(a.ops("room")) == 2 and "DESYNC - MATCH VOID" in a.rows[5]), "desync: back to the lobby")
    await start_match([a, b, c])
    await play([a, b, c], range(20))
    await a.send({"op": "hash", "frame": 16, "hash": 1}); await b.send({"op": "hash", "frame": 16, "hash": 2})
    t0 = time.monotonic()
    await asyncio.sleep(0.3)
    check(not a.ops("desync")[1:], "C's hash awaited")
    for f in range(20, 40):                      # (the production relay looks again at the next message)
        await play([a, b, c], [f])
        await asyncio.sleep(0.1)
        if len(a.ops("desync")) > 1:
            break
    ok = await a.wait(lambda: len(a.ops("desync")) > 1, 5)
    check(ok and time.monotonic() - t0 >= 0.9, f"C silent: the desync after the wait ({time.monotonic() - t0:.1f} s)")
    check(await c.wait(lambda: len(c.ops("desync")) > 1), "C told too")
    await start_match([a, b, c])
    await play([a, b, c], range(20))
    await a.send({"op": "hash", "frame": 16, "hash": 1}); await b.send({"op": "hash", "frame": 16, "hash": 2})
    await a.up(end_msg(frame=18))
    check(await a.wait(lambda: len(a.ops("desync")) > 2) and await a.wait(lambda: "DESYNC - MATCH VOID" in a.rows[5]),
          "an END while a desync waits: the desync, not a result")
    await start_match([a, b, c])
    await play([a, b, c], range(20))
    n0 = len(a.ops("room"))
    await a.up(end_msg(frame=18))                # ENDING: its deadline falls inside the desync's wait
    await asyncio.sleep(END_S - 0.5)
    await a.send({"op": "hash", "frame": 16, "hash": 1}); await b.send({"op": "hash", "frame": 16, "hash": 2})
    ok = await a.wait(lambda: len(a.ops("desync")) > 3 and "DESYNC - MATCH VOID" in a.rows[5], END_S + 4)
    check(ok and len(a.ops("room")) > n0 and "WINS" not in a.rows[5],
          f"the END's deadline while a desync waits: the desync, not a result ({a.rows[5].strip()})")
    await close_all([a, b, c])
    if URL_IS_LOCAL:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import relay
        check(relay.desync_odd({0: 1, 1: 2, 2: 1}) == 1 and relay.desync_odd({0: 1, 1: 2}) is None
              and relay.desync_odd({0: 1, 1: 2, 2: 3}) is None and relay.desync_odd({0: 1, 1: 1, 2: 2, 3: 2}) is None
              and relay.desync_odd({0: 5, 1: 5, 2: 5, 3: 6}) == 3, "the odd slot: the only one of its hash, the others agreeing")
        check(relay.ua_family("MZPico/v0.7.0 netq/1") == "MZPico netq/1" and relay.ua_family("BomberNet") == "BomberNet"
              and relay.ua_family("Mozilla/5.0 (X11; Linux x86_64)") == "Mozilla" and relay.ua_family("") == "-",
              "the User-Agent families")
        # the replay record: every slot's input as passed on, a slot missing as "-", frames up to the desync's
        room = relay.LastingRoom(0x424E, 0x0800, "TEST", 4, 0.0)

        class E:                                 # (a roster entry as desync_replay reads it)
            def __init__(self, slot): self.slot, self.gone = slot, False
        room.roster = [E(0), E(1)]
        room.seed, room.setup_hex = 0x4F48, "0200040004080c05"
        room.roster, saved = [], room.roster     # (send_input passes the lines to nobody here)
        for f in range(20):
            room.send_input(0, f, "00000005" if f >= 5 else "00000000")
            if f != 7:
                room.send_input(1, f, "00000000")
        room.roster = saved
        room.gone_events.append((1, 7, "stall"))
        room.hashes = {16: {0: 0x5C7D, 1: 0xC97F}}
        rec = room.desync_replay(16)
        check(len(rec["inputs"]) == 17 and rec["inputs"][5] == "0000000500000000" and rec["inputs"][7] == "00000005--------"
              and rec["gone"] == [[1, 7, "stall"]] and rec["hashes"] == {"16": {"0": 0x5C7D, "1": 0xC97F}}
              and not rec["truncated"], "the desync's replay record: the inputs as passed on, the gone events, the hashes")
        check(len(room.desync_replay(400)["inputs"]) == 20 and room.desync_replay(400)["truncated"],
              "a desync past the frames kept: the record says so")
        # a stall's report: per slot its machine, mode, frame, silences, held lines; the lost one marked
        from types import SimpleNamespace as NS

        def entry(slot, platform, ua, highest, seen, inp, paced=False, held=()):
            return NS(slot=slot, highest=highest, input_at=inp, gone=False, ended=False, paced=paced, held=list(held),
                      overflow=False, member=NS(conn=NS(platform=platform, ua=ua), last_seen=seen))
        room.state, room.matches, room.host_delay, room.delay = relay.RUNNING, 2, 4, 6
        x, y = entry(0, "mz-800", "MZPico", 48, 9.88, 9.87, True, [(45, ""), (46, ""), (47, "")]), entry(1, "zx-spectrum-128k", "-", 41, 3.0, None)
        room.roster = [x, y]
        check(room.stall_report(y, 10.0, "stall") == 'room TEST: STALL stall match 2 frame 48 (low 48) slot 1 zx-spectrum-128k at 41 '
              'delay 4 (lobby 6) | slot 0 mz-800 "MZPico" paced frame 48 msg 120 ms input 130 ms held 3 | '
              'slot 1 zx-spectrum-128k "-" lockstep frame 41 msg 7000 ms input - lost', "a stall's report line")


async def t_diag():
    """the diagnostics (docs/net-protocol.md, "Diagnostics"): BYE, well formed or not, an unknown kind, and the
    FORFEIT with the BYE's layout change nothing in a room (any relay: an older one ignores them); in-process,
    their checks and their log lines"""
    print("-- diagnostics: BYE, a FORFEIT with a reason")
    a, b, c = await lasting_room(3)
    await start_match([a, b, c])
    await play([a, b, c], range(6))
    for m in (bytes([0x85]), bytes([0x85, 9, 1]), bytes([0x85, 0xEE, 0xFF, 0xFF, 0xFF]), bytes([0x85, 9, 5, 0, 0]) + bytes(27),
              bytes([0x86, 1]) + bytes(17), bytes([0x8F])):
        await c.up(m)                            # (malformed, unknown why, too long, unknown kinds: logged or not, nothing else)
    await b.up(bytes([0x84, 7, 6, 0, 0]))        # FORFEIT, 0.4.0's: why 7, at frame 6, err 0
    r = await b.wait(lambda: len(b.ops("room")) == 2 and b.ops("room")[-1])
    check(r is not None, "a FORFEIT with the BYE's layout forfeits")
    await play([a, c], range(6, 10))
    check(await a.wait(lambda: (1, 9, MARK) in a.inputs) and await c.wait(lambda: (1, 6, MARK) in c.inputs),
          "its markers from F = 6; the match goes on")
    check(not any(x.ops("error") for x in (a, b, c)) and not any(x.ops("dropped") for x in (a, b, c)),
          "no error, nobody dropped for any BYE or unknown kind")
    await close_all([a, b, c])
    if not URL_IS_LOCAL:
        return
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import relay
    check(relay.bye_of(b"\x85\x09\x01") is None and relay.bye_of(bytes([0x84])) is None
          and relay.bye_of(bytes([0x85, 9, 0x34, 0x12, 7])) == {"why": 9, "at": 0x1234, "err": 7}, "bye_of: the layout, short ones refused")
    check(relay.bye_text({"why": 0x15, "at": 170, "err": 0}) == "lobby-lost (21) heard 170 frames ago err 0"
          and relay.bye_text({"why": 99, "at": 5, "err": 1}) == "unknown (99) at frame 5 err 1", "bye_text: lobby, unknown")


async def t_limits():
    print("-- #117/#121: a connection's message budget, creates per address, the HELLO deadline")
    burst, creates, hello_s = (float(SETTINGS[k]) for k in ("RELAY_MSG_BURST", "RELAY_CREATES", "RELAY_HELLO_S"))
    a, b = await lasting_room(2)
    t_flood = time.monotonic()
    for _ in range(3 * int(burst)):             # far past the bucket, at once (a slow relay refills it meanwhile)
        try:
            await b.send({"op": "ping", "t": 1})
        except websockets.exceptions.ConnectionClosed:
            break
    check(await b.wait(b.closed, 30) and b.close_code == 1008, f"past its message budget: closed with 1008 ({b.close_code})")
    check(await a.wait(lambda: not a.rows[2].strip(), 5), f"and out of the room ({a.rows[2]!r})")
    pongs = len(b.ops("pong"))
    most = burst + float(SETTINGS.get("RELAY_MSG_RATE", 60)) * (time.monotonic() - t_flood) + 50
    check(pongs <= most, f"no more than the bucket and its refill answered ({pongs}, at most {most:.0f}; a closing relay may drop its queue)")
    await close_all([a, b])
    ip = test_ip()                               # creates: RELAY_CREATES per address in the window (at once:
                                                 # within the window on a slow relay too)
    async def make(i):
        c = await Client("K%d" % i).open(ip=ip)
        try:
            await c.send({"op": "create", "game": GAME, "build": BUILD, "slots": 4, "bytes": 4, "settings": ""})
        except websockets.exceptions.ConnectionClosed:
            pass
        r = await c.wait(lambda: (c.ops("room") + c.ops("error") + ([{"op": "_closed"}] if c.closed() else []))[:1], 10)
        await c.close()
        return r[0] if r else None
    got = await asyncio.gather(*(make(i) for i in range(int(creates) + 1)))
    made = sum(1 for r in got if r and r["op"] == "room")
    refused = [r for r in got if not (r and r["op"] == "room")]
    check(made == int(creates) and len(refused) == 1 and refused[0] and refused[0].get("code") == 7,
          f"{int(creates)} creates from one address, the next refused (error 7): {made}, {refused}")
    d = await Client("D").open()                 # another address still creates
    await d.create()
    check(bool(d.code), "another address creates")
    raw = await websockets.connect(URL + "?game=%d&create=1" % GAME)   # nothing sent: no create
    t0 = time.monotonic()
    try:
        await asyncio.wait_for(raw.recv(), hello_s + 15)   # (the closing handshake can take a while)
    except (websockets.exceptions.ConnectionClosed, asyncio.TimeoutError):
        pass
    check(raw.close_code == 1008 and time.monotonic() - t0 >= hello_s - 0.5,
          f"no create or join: closed with 1008 after RELAY_HELLO_S ({raw.close_code}, {time.monotonic() - t0:.1f} s)")
    e = await Client("E").open()
    r = await e.join(d.code, lasting=False)      # in a lasting room, without HELLO
    check(r and r["op"] == "room", "a join without HELLO")
    check(await e.wait(e.closed, hello_s + 15) and e.close_code == 1008, f"no HELLO: closed with 1008 ({e.close_code})")
    check(await d.wait(lambda: not d.rows[2].strip(), 3), "and out of the room")
    await close_all([d, e])


async def t_permanent_idle():
    print("-- #121: a member of a permanent room with no key for RELAY_IDLE_S leaves, warned a minute before")
    warn = min(60.0, IDLE_S / 2)
    a, b = await Client("A").open(ip=test_ip()), await Client("B").open(ip=test_ip())
    awake = [a]
    keep = asyncio.create_task(keep_awake(awake))
    try:
        await a.join(PERMANENT[0])
        await b.join(PERMANENT[0])
        t0 = time.monotonic()
        check(await b.wait(lambda: b.rows[2].strip() and "MACHINE 1 STARTS" in b.rows[7]), "B in the lobby")
        check(await b.wait(lambda: "ROOM CLOSES IN 1 MIN" in b.rows[5], IDLE_S - warn + 3)
              and time.monotonic() - t0 >= IDLE_S - warn - 1, f"B, no key: the warning ({time.monotonic() - t0:.1f} s)")
        check("ROOM CLOSES" not in a.rows[5], "A, pressing keys: none")
        check(await b.wait(b.closed, warn + 3) and time.monotonic() - t0 >= IDLE_S - 1,
              f"B dropped after RELAY_IDLE_S ({time.monotonic() - t0:.1f} s)")
        d = b.ops("dropped")
        check(d and d[-1].get("reason") == "idle", f"reason idle ({d})")
        check(await a.wait(lambda: not a.rows[2].strip(), 3) and not a.closed(), "A stays, alone")
    finally:
        keep.cancel()
        await close_all([a, b])


async def t_frame_end():
    print("-- #119: a match whose highest frame reaches the frame limit is void")
    end = int(SETTINGS["RELAY_FRAME_END"])
    a, b = await lasting_room(2)
    await start_match([a, b])
    for f in range(0, end + 1, 50):              # (in steps: within the message budget)
        await play([a, b], range(f, min(f + 50, end + 1)))
        await asyncio.sleep(0.05)
    check(await a.wait(lambda: "TIME LIMIT - MATCH VOID" in a.rows[5], 5) and len(a.ops("room")) >= 2,
          f"at frame {end}: back to the lobby, TIME LIMIT - MATCH VOID ({a.rows[5].strip()})")
    check(not a.closed() and not b.closed(), "both stay in the room")
    await close_all([a, b])


async def t_slot_adapt():
    print("-- #127: slot 0 (the delay's) to a machine that adapts, the seats as before")
    for pfs, want_slots, table in ((("zx-spectrum-48k", "c64"), [1, 0], "0400ffff"),
                                   (("zx-spectrum-next", "element-zx-128k", "pc-dos"), [1, 2, 0], "040800ff"),
                                   (("element-zx-128k", "amiga"), [1, 0], "0400ffff"),
                                   (("c64", "zx-spectrum-48k"), [0, 1], "0004ffff"),
                                   (("zx-spectrum-48k", "zx-spectrum-48k"), [0, 1], "0004ffff")):
        cs = [await Client(chr(65 + i)).open(query="&pf=" + pf) for i, pf in enumerate(pfs)]
        await cs[0].create()
        for c in cs[1:]:
            await c.join(cs[0].code)
        for c in cs:
            await c.wait(lambda c=c: c.rows[len(cs)].strip())
        await start_match(cs)
        slots = [c.ops("room")[-1]["slot"] for c in cs]
        setup = [b for b in cs[0].relay if b[0] == 2]
        got = setup[-1][3:7].hex() if setup else None
        check(slots == want_slots and got == table, f"{' '.join(pfs)}: slots {slots} (want {want_slots}), seats {got} (want {table})")
        await close_all(cs)


async def t_slow():
    print("-- #118: the sole slowest member, the match below a quarter of its pace, is lost as a stall")
    slow_s = float(SETTINGS["RELAY_SLOW_S"])
    a, b = await lasting_room(2)
    await start_match([a, b])
    await play([a, b], range(3))
    await play([a], range(3, 5), ["01000002"])
    t0, f = time.monotonic(), 3
    while not (b.closed() or b.ops("dropped")) and time.monotonic() - t0 < slow_s + 6:
        try:
            await b.input(f)                     # B: a frame a second; A (the host, delay 2): at once, at its
        except websockets.exceptions.ConnectionClosed:   # window's limit, 2 ahead (never silent)
            break
        await a.input(f + 2, "01000002")
        f += 1
        await asyncio.sleep(1.0)
    took = time.monotonic() - t0
    check(b.ops("dropped") and slow_s - 1 <= took <= slow_s + 4, f"B lost after RELAY_SLOW_S ({took:.1f} s)")
    check(await b.wait(b.closed, 15), "and closed")
    check(await a.wait(lambda: any(x[0] == 1 and x[2] == MARK for x in a.inputs), 3), "A gets B's marker")
    await close_all([a, b])
    # the whole room slow (both machines slower than real time, the emulators in CI): the one behind is not at
    # fault while the other is not at its window's limit (delay 4, only a frame ahead): nobody is lost
    a, b = await lasting_room(2)
    await start_match([a, b])
    await play([a, b], range(3), ["01000004", "01000000"])
    t0, f = time.monotonic(), 3
    while time.monotonic() - t0 < slow_s + 4:
        await a.input(f, "01000004")             # A a frame ahead of B, both a frame a second
        await b.input(f - 1)
        f += 1
        await asyncio.sleep(1.0)
    check(not b.ops("dropped") and not a.ops("dropped") and not b.closed(),
          f"the whole room slow, the one behind not holding the others up: nobody lost ({time.monotonic() - t0:.0f} s)")
    await close_all([a, b])


async def t_menu():
    print("-- MENU: the rows the highlight moves over, for a game of lobby version 2")
    global HELLO_VERSION
    old = await Client("O").open()
    await old.create()
    await old.wait(lambda: "LISTED YES" in old.rows[6])
    HELLO_VERSION = 2
    try:
        a = await Client("A").open()
        await a.create()
        menu = lambda c: tuple(c.kinds(5)[-1][1:4]) if c.kinds(5) else (None, None, None)
        check(await a.wait(lambda: menu(a)[:2] == (0x41, 0x41)), f"a host alone: MODE and LISTED, a row each ({menu(a)})")
        b = await Client("B").open()
        await b.join(a.code)
        check(await a.wait(lambda: menu(a)[:2] == (0x45, 0x45)), f"with a second machine: its row too ({menu(a)})")
        await b.wait(lambda: "MACHINE 1 STARTS" in b.rows[7])
        await asyncio.sleep(0.3)
        check(menu(b)[0] is None, f"a member that is not the host: none ({menu(b)})")
        await a.up(bytes([0x82, DOWN, a.recv & 0xFF, 7]))   # KEYS with its number (version 2): DOWN, KEYS 7
        check(await a.wait(lambda: menu(a) == (0x45, 0x45, 7)) and a.hl[2] and not a.hl[0],
              f"a press: MENU with that KEYS' number, after its lines ({menu(a)}, the highlight {a.hl})")
        await a.up(bytes([0x82, 0, a.recv & 0xFF, 8]))      # let go: nothing pressed, no MENU for it
        await asyncio.sleep(0.3)
        check(menu(a) == (0x45, 0x45, 7), f"a KEYS with no key pressed: no new MENU ({menu(a)})")
        a.keys = 0
        await a.tap(SPACE)
        check(await a.wait(lambda: menu(a)[:2] == (0, 0)), f"the countdown: no row ({menu(a)})")
        await a.press(BREAK); await a.press(0)
        check(await a.wait(lambda: menu(a)[:2] == (0x45, 0x45)), f"cancelled: the menu's rows again ({menu(a)})")
        await b.close()
        check(await a.wait(lambda: menu(a)[:2] == (0x41, 0x41)), f"the other machine gone: MODE and LISTED ({menu(a)})")
        v = await Client("V").open()
        await v.join("LIST")
        check(await v.wait(lambda: menu(v)[0] is not None and menu(v)[0] & 2 and not menu(v)[0] & 0x81 and menu(v)[1] == menu(v)[0] * 3),
              f"the list: its rooms' first rows (1, 3, 5), and both rows of each ({menu(v)})")
    finally:
        HELLO_VERSION = 1
    await asyncio.sleep(0.3)
    check(not old.kinds(5), "a game of version 1: no MENU")


def all_tests():
    return [t_menu, t_kinds, t_window, t_tcp, t_start, t_countdown, t_cancel, t_away, t_away_players, t_membership,
             t_gone_close, t_forfeit, t_stall_rule, t_ending, t_idle, t_list, t_alias, t_join_limit,
             t_frame_limits, t_paced, t_winner_leaves, t_held_keys, t_host_menu, t_remove, t_remove_reload, t_permanent, t_flags_wait, t_two_marked, t_unit,
             t_review2, t_unit2, t_dead_member, t_silent_lobby, t_reload, t_outbox, t_delay, t_names, t_names_file, t_desync, t_diag,
             t_limits, t_permanent_idle, t_frame_end, t_slot_adapt, t_slow]


async def main():
    tests = all_tests()
    only = os.environ.get("ONLY")
    unknown = set(only.split(",")) - {t.__name__ for t in tests} if only else set()
    if unknown:
        check(False, f"ONLY names no such test: {sorted(unknown)}")
        return
    for t in tests:
        if only and t.__name__ not in only.split(","):
            continue
        t0 = time.monotonic()
        try:
            await asyncio.wait_for(t(), 90)
        except Exception as e:
            import traceback; traceback.print_exc()
            check(False, f"{t.__name__} raised {e!r}")
        print(f"   ({t.__name__}: {time.monotonic() - t0:.0f} s)", flush=True)   # (tools/ci/test_relay.sh balances its shards by these)


def free_ports():
    """two ports free now, and not the same one (both held until both are known: one closed before the other is
    asked for can be handed out again, 1 pair in 14,000 here)"""
    with socket.socket() as a, socket.socket() as b:
        a.bind(("127.0.0.1", 0)); b.bind(("127.0.0.1", 0))
        return a.getsockname()[1], b.getsockname()[1]


def listening(port):
    try:
        socket.create_connection(("127.0.0.1", port), 0.2).close()
        return True
    except OSError:
        return False


if __name__ == "__main__":
    if sys.argv[1:] == ["--list"]:               # every test's name, for ONLY= (tools/ci/test_relay.sh runs them side by side)
        print("\n".join(t.__name__ for t in all_tests()))
        sys.exit(0)
    proc = None
    if URL is None:
        # A relay of our own. Its ports: RELAY_PORT and RELAY_TCP_PORT when set (tools/ci/par.py gives every task its
        # own, under the range the system hands out), else two that are free now. Free now is not free a moment
        # later: two results of bind(0) can be the same port, another run's of this script beside us or, as it was
        # written, this run's own two; the relay then could not bind one, and every test failed with "connection
        # refused" (#182; rooms_3's log in CI: "address already in use"). So the relay is watched coming up, and
        # one that did not gets another pair. A pair that answers before our relay is started is somebody else's
        # (a relay of the developer's at RELAY_PORT, one left behind): never tested in ours' place.
        here = os.path.dirname(os.path.abspath(__file__))
        given = os.environ.get("RELAY_PORT")
        pairs = ([(int(given), int(os.environ.get("RELAY_TCP_PORT", int(given) + 1)))] if given else []) + [None] * 3
        log_path = os.environ.get("RELAY_LOG", os.devnull)
        log = open(log_path, "w")                    # (every try's lines: why one did not start)
        for n, pair in enumerate(pairs):
            port, tcp = pair or free_ports()
            more = ": other ports" if n + 1 < len(pairs) else ""
            if listening(port) or listening(tcp):
                print(f"-- ports {port} and {tcp} are taken{more}", flush=True)
                continue
            env = dict(os.environ, **SETTINGS, RELAY_TCP_PORT=str(tcp))
            proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "relay:app", "--host", "127.0.0.1", "--port", str(port)],
                                    cwd=here, env=env, stdout=log, stderr=subprocess.STDOUT)
            up = False
            for _ in range(100):
                if proc.poll() is not None: break    # (it could not bind: the port taken meanwhile)
                if listening(port) and listening(tcp):
                    time.sleep(0.2)                  # (it binds the TCP port first: gone again if the other failed)
                    up = proc.poll() is None
                    break
                time.sleep(0.1)
            if up: break
            proc.terminate(); proc.wait(); proc = None
            print(f"-- the relay did not start on ports {port} and {tcp}{more}", flush=True)
        if proc is None: sys.exit(f"the relay did not start (its log: {log_path})")
        URL, TCP = f"ws://127.0.0.1:{port}/net", ("127.0.0.1", tcp)
    try:
        asyncio.run(main())
    finally:
        if proc:
            proc.terminate()
            proc.wait()
    print("FAILURES:", fails)
    sys.exit(min(fails, 125))
