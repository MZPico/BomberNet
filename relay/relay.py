"""MZPico NET relay: rooms, per-frame input broadcast, hashes, messages.

Protocol: docs/net-protocol.md (sections "Relay" and "Lasting rooms"). One
WebSocket per device. Runs beside the mzpico.com cloud repository service:

    uvicorn relay:app --host 0.0.0.0 --port 8765

The JSON-lines TCP port (8766, native mz800emu and the Unicard firmware)
listens on 127.0.0.1; set RELAY_TCP_HOST=0.0.0.0 to reach it from the LAN.

Two kinds of room. A **classic** room is today's: everyone readies up, the
relay starts the match, a member leaving ends it. It dies 600 s after its last
message. A room becomes **lasting** when its creator sends HELLO to address
127 (the relay itself): the relay then drives the lobby with lines, starts the
matches with a countdown, deals the slots and marks lost members gone with a
marker (docs/rooms-design.md). The code LIST is the list room. Room codes are
4 letters from a 24-letter alphabet (no I/O) and are namespaced per (game id):
the same code can exist for two different games. Codes with I or O are
reserved for the relay.

Settings (environment variables, for the tests mostly): RELAY_GONE_S,
RELAY_END_S, RELAY_STALL_S, RELAY_SILENT_S, RELAY_IDLE_S, RELAY_COUNTDOWN_S,
RELAY_LIST_S, RELAY_JOIN_FAILS, RELAY_JOIN_WINDOW_S, RELAY_REMOVED_S, RELAY_PERMANENT, RELAY_PERMANENT_BUILD, RELAY_PERMANENT_HOST_S,
RELAY_TICK_S and RELAY_DELAY (see
SETTINGS below and the protocol document). Behind a proxy, give uvicorn
--forwarded-allow-ips with the proxy's address (127.0.0.1 is its default):
the failed-join limit counts the client's address from X-Forwarded-For then.
"""
import asyncio, ipaddress, json, math, os, random, re, time, traceback
from collections import deque
TRACE = os.environ.get("RELAY_TRACE") == "1"
# RELAY_TIMING=<file>: one JSON line per message received (monotonic time in
# seconds, room, slot, op, frame, data), for tools/netbench.py. Messages are
# forwarded as soon as they arrive, so this is also when they go out.
TIMING = open(os.environ["RELAY_TIMING"], "a", buffering=1) if os.environ.get("RELAY_TIMING") else None
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI(title="MZPico NET relay")


def _setting(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


# The lasting rooms' time limits (docs/rooms-design.md, "Settings"), in seconds
GONE_S = _setting("RELAY_GONE_S", 6)            # the stall that makes the lowest member gone (docs/rooms-design.md:
                                                # a pause up to ~6 s is waited out, the machines' own 10 s stays ahead)
END_S = _setting("RELAY_END_S", 10)             # ENDING's wait for every END
STALL_S = _setting("RELAY_STALL_S", 60)         # RUNNING without input: back to the lobby
SILENT_S = _setting("RELAY_SILENT_S", 30)       # a silent lobby member or list viewer is removed
IDLE_S = _setting("RELAY_IDLE_S", 600)          # a lobby without a key, join, leave or match closes
COUNTDOWN_S = _setting("RELAY_COUNTDOWN_S", 4)  # the start countdown
LIST_S = _setting("RELAY_LIST_S", 10)           # the list room's refresh
JOIN_FAILS = int(_setting("RELAY_JOIN_FAILS", 30))        # failed joins per address (IPv6: per /64) ...
JOIN_WINDOW_S = _setting("RELAY_JOIN_WINDOW_S", 600)      # ... in this window
REMOVED_S = _setting("RELAY_REMOVED_S", 60)     # a machine the host removed may not join that room again for this long
PERMANENT_HOST_S = _setting("RELAY_PERMANENT_HOST_S", 120)   # a permanent room's host that starts nothing this long passes it on
PERMANENT_BUILD = int(os.environ.get("RELAY_PERMANENT_BUILD") or "0x0801", 0)   # the only build a permanent room takes:
                                                # BomberNet's current BUILD_ID (bump it at each release, see docs)
REMOVE_PENALTY_S = _setting("RELAY_PERMANENT_REMOVE_PENALTY_S", 30)   # ... and each machine it removes costs it this much
PASS_HOLD_S = _setting("RELAY_PERMANENT_HOLD_S", 10)     # ... nor while a removal is armed, for this long at most
TICK_S = _setting("RELAY_TICK_S", 1)            # the reference relay's clock: timers are checked this often
# #117: a connection's messages, MSG_RATE a second sustained with bursts of MSG_BURST (a real match sends about
# 17.5 a second per machine, 21 at most in any second, 175 in any 10 s: 4 netsim machines at 60 ms, 2026-12-23);
# creates per address, CREATES in CREATE_WINDOW_S; a connection's create or join, and a lasting room member's
# HELLO, within HELLO_S of its connecting. Past any: closed with 1008 (as the production relay)
MSG_RATE = _setting("RELAY_MSG_RATE", 60)
IDLE_LINE = '{"op":"msg","to":127,"data":"80"}'   # the heartbeat as the devices write it: outside the budget
MSG_BURST = _setting("RELAY_MSG_BURST", 600)
CREATES = int(_setting("RELAY_CREATES", 30))
CREATE_WINDOW_S = _setting("RELAY_CREATE_WINDOW_S", 600)
HELLO_S = _setting("RELAY_HELLO_S", 10)
SLOW_S = _setting("RELAY_SLOW_S", 20)           # #118: the sole slowest this long, the match below SLOW_PACE: lost
SLOW_PACE = 0.25
NO_ADAPT = {"zx-spectrum-48k", "element-zx-128k", "zx-spectrum-next"}   # #127: the Spectrum builds (PLAT_NET_NO_ADAPT)
FRAME_S = 0.060                                 # a step's time on the real machines (the pace)
FRAME_END = int(_setting("RELAY_FRAME_END", 65400))   # #119: a match reaching this frame is ended, void (net_frame
                                                # is 16 bits; the setting only for tests)
FIXED_DELAY = int(_setting("RELAY_DELAY", 0))   # a test's: every lasting-room match at this input delay (1..8), not the measured one
SEND_TIMEOUT_S = 10.0                           # a send that takes longer: the peer does not read, it is cut off
WARN_S = min(60.0, IDLE_S / 2)                  # the idle warning comes this long before the close
AHEAD_MAX = 16                                  # an input at most this far past the member's own highest frame (a
                                                # machine sends its frames in order: a jump is a fault). Not the
                                                # receivers' window (WIN in netdev_soft.c): a peer's inputs reach
                                                # up to twice the delay + 1 past the frame a machine deals next
# The MZPico card (its firmware's src/net_relay.hpp) buffers 10 relay lines and drops any more. It empties
# that buffer only when the MZ-800 gives it a command, and the MZ gives none while it draws a stage. The
# other machines may send inputs up to twice the delay + 1 frames past the frame the MZ deals. With two of
# them that filled the buffer at a match's start: the card lost a frame for good, everybody froze, and the MZ
# said CONNECTION LOST. So the relay paces the input lines to such a machine (LastingRoom.release): it gets
# the others' lines for frame F only once it deals frame F - PACE_AHEAD or later. Once it has dealt frame N
# and goes quiet, only frames N + 1 .. N + PACE_AHEAD can be unread: (machines - 1) x PACE_AHEAD lines, under
# 10 (PACE_AHEAD 9, 4, 3 for 2, 3, 4 machines). The frame it deals: a joiner deals N when its own highest
# frame is N + the delay it follows (the host's delay byte of frame N - 1); the host when its highest is N +
# its own delay byte there. The cost: a round trip over PACE_AHEAD frames (176 ms in a room of four) makes
# the MZ wait. A card whose User-Agent carries the token netq/1 (MZPico firmware with the 4 KB inbound ring:
# "MZPico/v0.7.0 netq/1") keeps up by itself and is not paced; anything else, a bare "MZPico" included, is
PACED = ("mz-800", "mz-800-emulator")           # the platforms paced so (on a JSON-lines connection)
PACE_LINES = 9                                  # input lines it may have unread at most
HELD_MAX = 256                                  # lines held for one paced member at most (as HISTORY): a real
                                                # match holds ~14 a peer (its lines reach at most 2 x delay + 1
                                                # past the frame the MZ deals). Past it, the member is lost
                                                # (dropped, closed) as one that does not read; never grown on
PACE_SILENT_S = 3.0                             # a paced member silent this long with lines held for frames up to
                                                # its own highest (an estimate gone wrong): those go (it needs none
                                                # past its highest). Longer than the MZ's quiet stage draw
POST_MAX = 2000                                 # messages queued for one connection: past it, it is closed
RTT_MAX_S = 2.0                                 # a longer round trip sample counts as this
DEFAULT_RTT_S = 0.180                           # a member without a round-trip sample: the default delay 3
OUTBOX_MAX = 8                                  # queued relay messages per member at most
FLAGS_WAIT_S = 2.0                              # the countdown waits at most this long for FLAGS to be acknowledged
REMOVED_SHOW_S = 2.0                            # a removed machine reads why for this long, then it is dropped
BYE_WAIT_S = _setting("RELAY_BYE_WAIT_S", 2)    # a machine lost to the stall rule (or a full hold) is told so and
                                                # closed this long after: its BYE can still come in
ARM_S = 0.25                                    # a removal armed is confirmed no sooner than this, and only once
                                                # the host has acknowledged the arm's drawing (LMember.drawing)
SETTINGS = {"RELAY_PERMANENT": os.environ.get("RELAY_PERMANENT", "PLAY,CZSK"), "RELAY_PERMANENT_BUILD": PERMANENT_BUILD,
            "RELAY_PERMANENT_HOST_S": PERMANENT_HOST_S, "RELAY_PERMANENT_REMOVE_PENALTY_S": REMOVE_PENALTY_S,
            "RELAY_PERMANENT_HOLD_S": PASS_HOLD_S, "RELAY_GONE_S": GONE_S, "RELAY_END_S": END_S, "RELAY_STALL_S": STALL_S, "RELAY_SILENT_S": SILENT_S,
            "RELAY_IDLE_S": IDLE_S, "RELAY_COUNTDOWN_S": COUNTDOWN_S, "RELAY_LIST_S": LIST_S,
            "RELAY_JOIN_FAILS": JOIN_FAILS, "RELAY_JOIN_WINDOW_S": JOIN_WINDOW_S, "RELAY_REMOVED_S": REMOVED_S,
            "RELAY_TICK_S": TICK_S, "RELAY_DELAY": FIXED_DELAY}

# The machine behind a connection (as mz-catalog's net.js platformOf): its lobby
# name and its abbreviation in the list room
MACHINES = {
    "mz-800": ("MZ-800", "MZ800"), "mz-800-emulator": ("MZ-800", "MZ800"),
    "zx-spectrum-48k": ("ZX SPECTRUM 48K", "ZX48"), "element-zx-128k": ("ZX SPECTRUM 128K", "ZX128"),
    "zx-spectrum-next": ("ZX SPECTRUM NEXT", "NEXT"), "amstrad-cpc": ("AMSTRAD CPC", "CPC"),
    "atari-xl": ("ATARI XL", "ATARI"), "c64": ("C64", "C64"), "amiga": ("AMIGA", "AMIGA"),
    "atari-st": ("ATARI ST", "ST"), "pc-dos": ("PC", "PC"), "browser": ("BROWSER", "WEB"),
    "picopad": ("PICOPAD", "PPAD"), "bbc-master": ("BBC MASTER", "BBC"), "apple2": ("APPLE II", "APPLE"), "msx": ("MSX", "MSX"),
}
PLATFORMS = {"browser", "mz-800", "zx-spectrum-48k", "element-zx-128k", "zx-spectrum-next", "amstrad-cpc",
             "atari-xl", "c64", "amiga", "atari-st", "pc-dos", "picopad", "bbc-master", "apple2", "msx"}


# the platforms whose builds run a frame ahead (docs/rollback-plan.md); a desync report says so. (The 128K
# build on a Next or an eLeMeNt at turbo runs ahead too, which the relay cannot see: listed as lockstep)
RUNAHEAD = {"browser", "pc-dos", "amiga", "atari-st", "picopad"}
DESYNC_WAIT_S = 1.0                             # a desync: the other machines' hashes of that frame awaited this
                                                # long at most, so that the report can name the odd one out (a
                                                # silent machine's wait ends at the next event or tick: up to
                                                # DESYNC_WAIT_S + RELAY_TICK_S, about 1-2 s here)


def ua_family(ua: str) -> str:
    """a User-Agent in short for the reports: its first product's name, and a netq/<n> token
    ("MZPico netq/1", "MZPico", "BomberNet", "Mozilla"); "-" for none"""
    t = ua.split()
    if not t:
        return "-"
    return " ".join([t[0].split("/")[0][:16]] + [x for x in t if re.fullmatch(r"netq/[0-9]{1,3}", x)][:1])


def desync_odd(hs: dict) -> int | None:
    """the slot whose hash is the only one of its value, all the others agreeing (three hashes or more)"""
    vals = list(hs.values())
    if len(vals) < 3 or len(set(vals)) != 2:
        return None
    odd = [s for s, h in hs.items() if vals.count(h) == 1]
    return odd[0] if len(odd) == 1 else None


# BYE's and FORFEIT's why (docs/net-protocol.md, "Diagnostics"): the game's net_abort in a match, 10h and up
# in the lobby
BYE_WHY = {2: "relay-ended", 4: "desync", 5: "dropped", 7: "forfeit", 9: "silence", 10: "net-error",
           0x11: "relay-too-old", 0x12: "deaf-break", 0x15: "lobby-lost"}


def bye_of(b: bytes) -> dict | None:
    """BYE or FORFEIT [code, why, at lo, at hi, err], checked: None when it is not one (an older FORFEIT: 1 byte)"""
    if len(b) < 5:
        return None
    return {"why": b[1], "at": b[2] | b[3] << 8, "err": b[4]}


def bye_text(y: dict) -> str:
    why = y["why"]
    name = BYE_WHY.get(why, "unknown")
    at = f"heard {y['at']} frames ago" if 0x10 <= why < 0x20 else f"at frame {y['at']}"   # (the lobby's: 10h..1Fh)
    return f"{name} ({why}) {at} err {y['err']}"


def keeps_up(ua: str) -> bool:
    """an MZPico card that stores what arrives without its Z80: a User-Agent token netq/<n>, n 1..999"""
    return ua.startswith("MZPico") and any(re.fullmatch(r"netq/[0-9]{1,3}", t) and int(t[5:]) >= 1 for t in ua.split())


class Conn:
    """One device connection: a WebSocket or a TCP JSON-lines stream (the
    native mz800emu transport, port TCP_PORT), same protocol on both."""
    def __init__(self, ws: WebSocket | None = None, reader=None, writer=None):
        self.ws, self.reader, self.writer = ws, reader, writer
        # bin=1 in the WebSocket URL: input lines as binary messages, both ways
        # (for the serial-bus machines): ours [frame lo, frame hi, data...],
        # from the relay [slot, frame lo, frame hi, data...]
        self.binary = bool(ws) and ws.query_params.get("bin") == "1"
        self.queue: asyncio.Queue | None = None      # lasting rooms: posted messages, sent in order by a task
        self.closed = False
        self.platform, self.ip = "mz-800", ""        # TCP: the native mz800emu or the Unicard, an MZ-800
        self.keeps_up = False                        # an MZPico card that needs no pacing (keeps_up)
        self.ua = "tcp"                              # its User-Agent in short (ua_family: a desync report)
        self.tokens, self.tokens_at = MSG_BURST, time.monotonic()   # its message budget (within_budget)
        self.close_code = 1000                       # the code it is closed with (1008: past a limit)
        if ws:
            said, ua = ws.query_params.get("pf"), ws.headers.get("user-agent", "")
            if said in PLATFORMS: self.platform = said
            elif ua.startswith("MZPico"): self.platform = "mz-800"
            elif ua.startswith("Mozilla"): self.platform = "browser" if self.binary else "mz-800-emulator"
            else: self.platform = "other"
            self.keeps_up = keeps_up(ua)
            self.ua = ua_family(ua)
            # behind a proxy, uvicorn has put the client's address here already: it believes
            # X-Forwarded-For only from --forwarded-allow-ips (default 127.0.0.1), and takes
            # the header's rightmost address that is not such a proxy
            self.ip = ws.client.host if ws.client else ""
        elif writer:
            peer = writer.get_extra_info("peername")
            self.ip = peer[0] if peer else ""

    def within_budget(self, now: float) -> bool:
        """#117: a bucket of MSG_BURST messages refilled at MSG_RATE a second"""
        self.tokens = min(MSG_BURST, self.tokens + (now - self.tokens_at) * MSG_RATE)
        self.tokens_at = now
        if self.tokens < 1:
            return False
        self.tokens -= 1
        return True

    async def send_bytes(self, data: bytes):
        await self.ws.send_bytes(data)

    async def send(self, text: str):
        if self.ws:
            await self.ws.send_text(text)
        else:
            self.writer.write((text + "\n").encode())
            await self.writer.drain()

    def post(self, data: "str | bytes | dict | None"):
        """Queue a message (a dict goes as JSON, bytes as a binary message,
        None closes the connection once the queue is sent). The lasting rooms
        send only this way: their state changes never wait on a socket."""
        if self.closed:
            return
        if isinstance(data, dict):
            data = json.dumps(data)
        if self.queue is None:
            self.queue = asyncio.Queue()
            asyncio.get_running_loop().create_task(self._sender())
        if data is not None and self.queue.qsize() >= POST_MAX:
            self.closed = True                       # it does not read: cut it off now, not behind the queue
            asyncio.get_running_loop().create_task(self.abort())
            return
        self.queue.put_nowait(data)
        if data is None:
            self.closed = True

    async def _sender(self):
        while True:
            data = await self.queue.get()
            if data is None:
                await self.close()
                return
            try:
                send = self.send_bytes(data) if isinstance(data, bytes) else self.send(data)
                await asyncio.wait_for(send, SEND_TIMEOUT_S)
            except asyncio.TimeoutError:
                self.closed = True                   # a send stuck (TCP: drain): the peer does not read
                await self.abort()
                return
            except Exception:
                pass

    async def recv(self) -> str:
        if self.ws:
            m = await self.ws.receive()
            if m["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(m.get("code", 1000))
            if m.get("bytes") is not None:          # a binary input line: as its JSON
                b = m["bytes"]
                if len(b) < 2:
                    return "{}"
                return json.dumps({"op": "input", "frame": b[0] | b[1] << 8, "data": b[2:].hex()})
            return m.get("text") or ""
        line = await self.reader.readline()
        if not line:
            raise ConnectionError("eof")
        return line.decode(errors="replace").strip()

    async def abort(self):
        """cut the connection off without waiting for the peer"""
        try:
            if self.ws:
                await asyncio.wait_for(self.ws.close(), 2)
            else:
                self.writer.transport.abort()
        except Exception:
            pass

    async def close(self):
        try:
            if self.ws:
                await self.ws.close(self.close_code)
            else:
                self.writer.close()
        except Exception:
            pass


TCP_PORT = int(os.environ.get("RELAY_TCP_PORT", "8766"))
TCP_HOST = os.environ.get("RELAY_TCP_HOST", "127.0.0.1")

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ"
ROOM_TTL = 600.0     # idle rooms only; a room whose members all leave is removed at once
HISTORY = 256
# A desync's replay record (desync_replay): every slot's input bytes as the relay passed them on (markers
# included) for the match's first REPLAY_FRAMES frames, with the seed, the SETUP and the gone events, so that
# tools/desync_replay.py can run the match offline and say which machine's hash is the right one.
REPLAY_FRAMES = 128

E_BUILD, E_ROOM, E_NOROOM, E_NOLINK, E_PARAM, E_FULL = 6, 7, 8, 9, 10, 11


class Member:
    def __init__(self, ws: Conn, slot: int):
        self.ws, self.slot, self.ready = ws, slot, False


class Room:
    kind = "classic"

    def __init__(self, game: int, build: int, slots: int, nbytes: int, settings: str, code: str):
        self.game, self.build, self.slots, self.nbytes, self.settings, self.code = game, build, slots, nbytes, settings, code
        self.members: dict[int, Member] = {}
        self.spectators: list[Conn] = []
        self.running = False
        self.seed = 0
        self.inputs: dict[int, dict[int, str]] = {}   # frame -> slot -> hex
        self.hashes: dict[int, dict[int, int]] = {}
        self.last = time.monotonic()
        self.creator: Member | None = None        # only it may make the room lasting

    def touch(self):
        self.last = time.monotonic()

    def ready_mask(self):
        return sum(1 << m.slot for m in self.members.values() if m.ready)

    async def broadcast(self, msg: dict, exclude: Conn | None = None):
        data = json.dumps(msg)
        blob = None                                   # the input line for binary connections
        if msg.get("op") == "input":
            f = msg["frame"]
            blob = bytes([msg["slot"], f & 0xFF, (f >> 8) & 0xFF]) + bytes.fromhex(msg["data"])
        for m in list(self.members.values()) + [Member(s, -1) for s in self.spectators]:
            if m.ws is exclude:
                continue
            try:
                if blob is not None and m.ws.binary:
                    await m.ws.send_bytes(blob)
                else:
                    await m.ws.send(data)
            except Exception:
                pass

    def trim(self):
        for d in (self.inputs, self.hashes):
            for f in [f for f in d if f < max(d) - HISTORY]:
                del d[f]


rooms: "dict[tuple[int, str], Room | LastingRoom]" = {}


def new_code(game: int) -> str:
    while True:
        code = "".join(random.choice(ALPHABET) for _ in range(4))
        if (game, code) not in rooms and alias_room(game, code) is None and not permanent(game, code):
            return code


async def reaper():
    while True:
        await asyncio.sleep(10)
        now = time.monotonic()
        for key, room in list(rooms.items()):
            if room.kind == "classic" and now - room.last > ROOM_TTL:
                await room.broadcast({"op": "dropped", "slot": -1, "reason": "timeout"})
                if rooms.get(key) is room:
                    del rooms[key]


async def tcp_client(reader, writer):
    await session(Conn(reader=reader, writer=writer))


@app.on_event("startup")
async def _start():
    asyncio.create_task(reaper())
    asyncio.create_task(ticker())
    await asyncio.start_server(tcp_client, TCP_HOST, TCP_PORT)


async def err(ws: Conn, code: int, text: str):
    await ws.send(json.dumps({"op": "error", "code": code, "text": text}))


@app.websocket("/net")
async def net(websocket: WebSocket):
    await websocket.accept()
    await session(Conn(ws=websocket))


def trace(text: str):
    if TRACE:
        print(f"[{time.strftime('%H:%M:%S')}] {text}", flush=True)


# ---------------------------------------------------------------------------
# Lasting rooms (docs/rooms-design.md). The generic layer: address 127, the
# window, LINE/KEYS/IDLE/GO/FLAGS, the countdown and sitting out, the gone
# marker, the list room, the aliases and the failed-join limit. The game
# modules (GameModule, BomberNet) say what the lines say and what END means.
# ---------------------------------------------------------------------------

RELAY_ADDR = 127            # the relay itself, as a msg's "to" and "from"
WINDOW = 4                  # relay messages unacknowledged per member at most (the card's MSG_QUEUE)
ROWS, COLS = 8, 30          # the lobby box
LOBBY_VERSION = int(os.environ.get("RELAY_LOBBY_VERSION", "2"))   # the lobby protocol (HELLO's version byte): 2 has MENU
                            # (RELAY_LOBBY_VERSION=1: a relay of before it, for a test)
LIST_CODE = "LIST"
SLOTS = 4                   # machines in a lasting room

# up (machine to relay), byte 0
UP_IDLE, UP_HELLO, UP_KEYS, UP_END, UP_FORFEIT = 0x80, 0x81, 0x82, 0x83, 0x84
UP_BYE = 0x85               # the diagnostics (docs/net-protocol.md, "Diagnostics"): logged, never acted on
# down (relay to machine), byte 0
DN_NOP, DN_LINE, DN_SETUP, DN_GO, DN_FLAGS, DN_MENU = 0x00, 0x01, 0x02, 0x03, 0x04, 0x05
FLAG_BREAK = 0x01           # FLAGS bit 0: BREAK goes to the relay as a KEYS bit
CUR_MODE, CUR_LISTED = -1, -2   # the host's lobby cursor (LMember.cursor) on row 0 or row 6; else a member's order
# KEYS bits (the game's KEY_* and BREAK)
K_UP, K_DOWN, K_RIGHT, K_LEFT, K_SPACE, K_BREAK = 0x01, 0x02, 0x04, 0x08, 0x10, 0x80

LOBBY, COUNTDOWN, STARTING, RUNNING, ENDING, CLOSED = "lobby", "countdown", "starting", "running", "ending", "closed"
PLAYING = (STARTING, RUNNING, ENDING)

_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -")


def clean(s: str) -> str:
    """the characters every port draws; anything else becomes a space"""
    return "".join(c if c in _CHARS else " " for c in str(s).upper())[:COLS]


def centre(s: str) -> str:
    s = clean(s).strip()
    return (" " * ((COLS - len(s)) // 2) + s).rstrip()


def left_right(a: str, b: str) -> str:
    a, b = clean(a).rstrip(), clean(b).strip()
    a = a[:max(0, COLS - len(b) - 1)]
    return (a + " " * (COLS - len(a) - len(b)) + b).rstrip() if b else a


# ---- the players' names (docs/rooms-design.md, "Names") ----
# HELLO's bytes 8..15: up to 8 characters, A-Z and 0-9; the blanks ('-' as the game types them, or 0) are
# dropped (AN-A is ANA). Anything else in them, or a name the filter blocks (names.json, best effort), is
# no name: the row shows the machine.
NAME_LEN = 8
_NAME_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "names.json")) as _f:
    _NAMES = json.load(_f)
_LEET = str.maketrans(_NAMES["leet"])


def _runs(s: str, n: int) -> str:
    """every run of n or more of a character cut to one"""
    return re.sub(r"(.)\1{%d,}" % (n - 1), r"\1", s)


_FORMS = (lambda s: s, lambda s: s.translate(_LEET), lambda s: _runs(s.translate(_LEET), 2),
          lambda s: _runs(s.translate(_LEET), 3))


def _at(s: str, w: str):
    i = s.find(w)
    while i >= 0:
        yield i
        i = s.find(w, i + 1)


def name_blocked(name: str) -> bool:
    """the filter: a raw code as typed is blocked. Then in each form of the name (as typed, the digits read
    as letters, and that with runs of 2+ and of 3+ of a letter cut to one) every blocked stem found must lie
    wholly inside an allowed word found there (the allowed words put in the same form), or it blocks"""
    n = name.upper()
    if any(r in n for r in _NAMES["raw"]):
        return True
    for form in _FORMS:
        f = form(n)
        spans = [(i, i + len(a)) for a in {form(w) for w in _NAMES["allow"]} for i in _at(f, a)]
        for b in _NAMES["block"]:
            for i in _at(f, b):
                if not any(s <= i and i + len(b) <= e for s, e in spans):
                    return True
    return False


def hello_name(b: bytes) -> str:
    name = bytes(c for c in b[8:8 + NAME_LEN] if c not in (0, 0x2D)).decode("latin-1")
    if not name or any(c not in _NAME_CHARS for c in name) or name_blocked(name):
        return ""
    return name


def reserved(code: str) -> bool:
    """codes with I or O never name a real room: they are the relay's (LIST, ...)"""
    return "I" in code or "O" in code


def is_code(code: str) -> bool:
    return len(code) == 4 and all(c in ALPHABET for c in code)


# The permanent rooms (docs/rooms-design.md, "Permanent rooms"): codes from RELAY_PERMANENT, BomberNet's only.
# Never a random code or an alias; listed always, empty or not; a join to an empty one makes it a lasting
# room with the joiner as its host; when it empties it is gone again, and the list shows it empty.
PERMANENT_GAMES = {0x424E}
PERMANENT = [c for c in dict.fromkeys(x.strip().upper() for x in os.environ.get("RELAY_PERMANENT", "PLAY,CZSK").split(","))
             if is_code(c) and c != "LIST"]


def permanent_codes(game: int) -> list:
    return PERMANENT if game in PERMANENT_GAMES else []


def permanent(game: int, code: str) -> bool:
    return code in permanent_codes(game)


# ---- aliases (host-chosen codes) and the failed-join limit, in memory ----

aliases: "dict[tuple[int, str], LastingRoom]" = {}


def alias_room(game: int, alias: str) -> "LastingRoom | None":
    """the live room an alias names, or None (a dead room's alias is dropped)"""
    r = aliases.get((game, alias))
    if r is None:
        return None
    if r.state == CLOSED or rooms.get((r.game, r.code)) is not r:
        del aliases[(game, alias)]
        return None
    return r


def find_room(game: int, code: str):
    """a join's room: the room with that code, else the room with that alias"""
    return rooms.get((game, code)) or alias_room(game, code)


class JoinLimit:
    """Failed joins (a code that is neither a live room nor a live alias) per
    address, IPv6 per /64, in the last JOIN_WINDOW_S, and claims of a chosen code
    (LastingRoom.claim), which could test codes as well. Past the limit every
    join from the address is refused, a good code or a live alias too, so a
    guesser cannot tell them from wrong ones; a refused join is not counted,
    so the block ends when the window has moved on. Creates and LIST are no
    joins to a room and stay allowed."""
    def __init__(self):
        self.fails: dict[str, deque] = {}

    @staticmethod
    def key(ip: str) -> str:
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            return ip
        if a.version == 6:
            if a.ipv4_mapped:
                return str(a.ipv4_mapped)
            return str(ipaddress.ip_network(f"{a}/64", strict=False))
        return str(a)

    def _recent(self, ip: str, now: float) -> deque:
        q = self.fails.setdefault(self.key(ip), deque())
        while q and q[0] <= now - JOIN_WINDOW_S:
            q.popleft()
        return q

    def blocked(self, ip: str, now: float) -> bool:
        q = self.fails.get(self.key(ip))          # (no entry made: a good join leaves nothing behind)
        return q is not None and sum(1 for t in q if t > now - JOIN_WINDOW_S) >= JOIN_FAILS

    def fail(self, ip: str, now: float):
        self._recent(ip, now).append(now)
        if len(self.fails) > 1000:                # (the sweep only when many addresses have counts)
            for k in [k for k, q in self.fails.items() if not q or q[-1] <= now - JOIN_WINDOW_S]:
                del self.fails[k]


join_limit = JoinLimit()


class CreateLimit:
    """#117: rooms created per address (IPv6 per /64), CREATES in CREATE_WINDOW_S; past it a create is refused"""
    def __init__(self):
        self.made: dict[str, deque] = {}

    def over(self, ip: str, now: float) -> bool:
        """whether this create is past the limit; counted when it is not"""
        q = self.made.setdefault(JoinLimit.key(ip), deque())
        while q and q[0] <= now - CREATE_WINDOW_S:
            q.popleft()
        if len(q) >= CREATES:
            return True
        q.append(now)
        if len(self.made) > 1000:
            for k in [k for k, q in self.made.items() if not q or q[-1] <= now - CREATE_WINDOW_S]:
                del self.made[k]
        return False


create_limit = CreateLimit()


# ---- a connection the relay talks to at address 127 ----

class Peer:
    """The relay's side of one machine's lobby: the window of 4, the lines it
    shows, the round-trip samples, the keys."""
    def __init__(self, conn: Conn, now: float):
        self.conn = conn
        self.hello, self.version, self.local = False, 0, 1
        self.name = ""                             # HELLO's name, checked: "" for none
        self.sent = self.acked = 0                   # relay messages sent and acknowledged (not mod 256)
        self.sent_at: dict[int, float] = {}          # NOP's message number -> when it went
        self.outbox: deque = deque()                 # (payload, tag): FLAGS, SETUP, GO, before any line
        self.rows: list = [None] * ROWS              # what the machine shows
        self.want: list = [("", False)] * ROWS       # what it should show
        self.menu = self.want_menu = (0, 0, 0)       # MENU as sent, and as it should be: the rows UP and DOWN move the
                                                     # highlight to (a bit each: an entry's first), every row of the
                                                     # entries, and the KEYS count below
        self.kseq = self.kack = 0                    # the last KEYS' number (its fourth byte, lobby version 2), and that
                                                     # of the last with a key pressed: MENU tells the machine its press
                                                     # is in the lines it has (it showed the highlight where it expected
                                                     # it meanwhile)
        self.samples: deque = deque(maxlen=4)        # round trips, s
        self.nops = 4                                # NOPs still to send, one at a time, for the round trip
        self.keys = 0
        self.last_seen = now
        self.last_key = now
        self.quiet = False                           # after GO: nothing more goes to it
        self.in_match = False                        # playing (or about to): no LINE or FLAGS
        self.bye: dict | None = None                 # the last BYE (docs/net-protocol.md, "Diagnostics"), with
                                                     # "match", the room's match number

    def post(self, msg):
        self.conn.post(msg)

    def queue(self, payload: bytes, tag: str | None = None):
        """a relay message for the window. A member that does not acknowledge must not grow it without
        end: a queued FLAGS gives way to the next one (only the latest state matters), and it is capped"""
        if payload[0] == DN_FLAGS:
            self.outbox = deque(x for x in self.outbox if x[0][0] != DN_FLAGS)
        self.outbox.append((payload, tag))
        while len(self.outbox) > OUTBOX_MAX:
            self.outbox.popleft()

    def ack(self, count: int, now: float):
        """KEYS' received count: acknowledges up to it, unless it is above what was sent"""
        delta = (count - self.acked) & 0xFF
        if delta == 0 or delta > self.sent - self.acked:
            return
        self.acked += delta
        nops = [n for n in self.sent_at if n < self.acked]   # (only NOPs are timed)
        if nops:                                 # the newest NOP acknowledged, even with a line after it
            self.samples.append(min(now - self.sent_at[max(nops)], RTT_MAX_S))   # (a very slow link: delay 8)
        for n in nops:
            del self.sent_at[n]

    def rtt(self) -> float | None:
        return max(self.samples) if self.samples else None

    def sent_tag(self, tag: str, number: int):
        pass

    def flush(self, now: float):
        """send what the window allows: the queued messages first, then the rows that changed, then NOPs"""
        if self.quiet or self.conn.closed or not self.hello:
            return
        while self.sent - self.acked < WINDOW:
            if self.outbox:
                payload, tag = self.outbox.popleft()
            elif self.in_match:
                break
            else:
                i = next((i for i in range(ROWS) if self.want[i] != self.rows[i]), None)
                if i is not None:
                    self.rows[i] = self.want[i]
                    text, hl = self.want[i]
                    payload, tag = bytes([DN_LINE, i | (0x80 if hl else 0)]) + text.encode(), None
                elif self.menu != self.want_menu and self.version >= 2:   # after the lines: the machine, which
                    self.menu = self.want_menu                            # moved the highlight itself at its press,
                    payload, tag = bytes([DN_MENU, *self.menu]), None     # now has the relay's (docs/net-protocol.md)
                elif self.nops and self.sent == self.acked:
                    self.nops -= 1
                    payload, tag = bytes([DN_NOP]), None
                else:
                    break
            number = self.sent
            self.post({"op": "msg", "from": RELAY_ADDR, "data": payload.hex()})
            if payload[0] == DN_NOP:                 # the round trip is sampled with NOPs only: a burst of
                self.sent_at[number] = now           # 32-byte lines takes longer on a slow link than a match's lines
            self.sent += 1
            if tag:
                self.sent_tag(tag, number)
            if self.quiet:
                break


class LMember(Peer):
    """A member of a lasting room, keyed by its connection: the slot is an attribute."""
    def __init__(self, conn: Conn, slot: int, order: int, now: float):
        super().__init__(conn, now)
        self.slot, self.order = slot, order
        self.scores: list[int] = [0]
        self.away = False
        self.eligible = False                    # present when the host started the countdown
        self.sitting_out = False
        self.flags_number: int | None = None     # the FLAGS-on message's number
        self.setup_sent = False
        self.entry: "Entry | None" = None        # its place in the match's roster
        # the host's lobby is a menu (LastingRoom.host_keys): its cursor is on MODE, LISTED or a member (its
        # order); armed: that member's removal waits for a second LEFT or RIGHT
        self.cursor = CUR_MODE
        self.armed = False
        # a change of the host's menu that a LEFT or RIGHT must not act on before the host saw it (an arm, or
        # the cursor moved by a machine leaving): 1 marked, 2 its rows computed, 0 all of them sent; then
        # drawn_number is the last message that drew it, and the host's KEYS acknowledging it means it saw it
        self.drawing = 0
        self.drawn_at = 0.0
        self.drawn_number: int | None = None
        self.lr_hold = False                     # LEFT and RIGHT wait for the drawing (the cursor moved)
        self.parting = False                     # lost to the stall rule, out of the room: closed in a moment

    def sent_tag(self, tag: str, number: int):
        if tag == "flags":
            self.flags_number = number
        elif tag == "setup":
            self.setup_sent = True

    def flush(self, now: float):
        super().flush(now)
        if (self.drawing == 2 and not self.outbox and self.hello and not self.in_match
                and all(w == r for w, r in zip(self.want, self.rows)) and (self.menu == self.want_menu or self.version < 2)):
            self.drawing, self.drawn_number = 0, self.sent - 1   # (the change's last line, or its FLAGS, is in)

    def draw_mark(self, now: float):
        """a menu change the host must see before a LEFT or RIGHT acts on it"""
        self.drawing, self.drawn_at, self.drawn_number = 1, now, None

    def drawn(self, now: float) -> bool:
        """the last draw_mark's change is on the host's screen: all of its messages acknowledged, ARM_S after it"""
        return (self.drawing == 0 and self.drawn_number is not None and self.acked > self.drawn_number
                and now - self.drawn_at >= ARM_S)

    def flags_acked(self) -> bool:
        return self.flags_number is not None and self.acked > self.flags_number


class Entry:
    """A member's place in a match's roster"""
    def __init__(self, member: LMember, slot: int, now: float):
        self.member, self.slot = member, slot
        self.highest = -1            # the highest frame forwarded for it
        self.last_seen = now         # its last input (reset at start and after each gone decision)
        self.input_at: float | None = None   # its last input, never reset (a stall's report)
        self.ended = False
        self.end: bytes | None = None
        self.gone = False
        self.first_marker = 0        # F
        self.next_marker = 0
        self.forfeited = False
        self.seated = False
        self.paced = not member.conn.binary and member.conn.platform in PACED and not member.conn.keeps_up
        self.held: list = []         # paced: (frame, line) not sent yet, in arrival order
        self.held_low = 0            # paced: the lowest frame in held (when held is not empty)
        self.overflow = False        # paced: held reached HELD_MAX; on_input then loses it
        self.dealing = -1            # paced: the frame it deals, as estimated from its highest (-1: before frame 0)
        self.reach: int | None = None  # paced joiner: the highest frame of the step it deals (None: not yet known)
        self.nonzero = False         # a player byte other than 0 seen in this match (AWAY)
        self.why: str | None = None  # gone: why (the match's record)
        # the relay's timing of its inputs from their arrival (time_input; the match's record): their number, the
        # last one's time, the intervals' sum and longest, its frames that came after another member's of the
        # same frame (how many, by how much: sum, most)
        self.t_n, self.t_last, self.t_sum, self.t_max = 0, now, 0.0, 0.0
        self.t_late, self.t_late_sum, self.t_late_max = 0, 0.0, 0.0
        self.close: dict | None = None   # gone with its connection: its close code and reason


# ---- the game modules ----

class GameModule:
    """What the lines say, for any game: the generic lobby."""
    watches_away = False
    END_LEN = 5                      # END: 83, frame lo, hi, hash lo, hi

    def mode_name(self, mode: int) -> str:
        return f"MODE {mode}"

    def mode_short(self, mode: int) -> str:
        return f"M{mode}"

    def score_text(self, m: LMember) -> str:
        return ""

    def score(self, room: "LastingRoom", end: bytes) -> str:
        return "MATCH OVER"

    def players_nonzero(self, data: bytes) -> bool:
        return any(data)

    def result(self, room: "LastingRoom", end: bytes) -> dict | None:
        return None

    def delay_of(self, data: bytes) -> int | None:
        """the delay the host's input says (the machines follow it), None: it says none"""
        return None

    def setup(self, room: "LastingRoom") -> bytes:
        return bytes([DN_SETUP, room.mode & 0xFF, room.total]) + bytes(room.table) + bytes([room.delay])

    def rows(self, room: "LastingRoom", m: LMember, now: float) -> list:
        R = [("", False)] * ROWS
        host = room.host
        R[0] = (left_right(f"ROOM {room.alias or room.code}", self.mode_name(room.mode)), False)
        if m is host and room.taken:
            R[0] = (centre(f"{room.taken} TAKEN - ROOM {room.code}"), False)
        menu = m is host and room.state == LOBBY     # the host's lobby is a menu: its cursor is highlighted
        cur = room.cursor_of(m) if m is host else None   # (host_keys), not its own row; in the countdown and a
        aim = room.aimed(m) if m is host else None       # match too, where the keys do nothing (no jump)
        mark = aim if menu and aim is not None and m.armed else None
        R[0] = (R[0][0], cur == CUR_MODE)
        for i, x in enumerate(room.members[:SLOTS]):
            R[1 + i] = (self.member_row(room, i, x, "REMOVE" if x is mark else None), x is aim if m is host else x is m)
        if menu and mark is None and 2 <= len(room.members) < SLOTS:   # (a full room has no row for it)
            R[4] = (centre("LEFT OR RIGHT TO REMOVE" if aim is not None else "DOWN TO A MACHINE TO REMOVE"), False)
        players = room.players()
        if room.state == COUNTDOWN:
            if m.eligible and m.sitting_out:
                s5, s6, s7 = "YOU SIT OUT THIS MATCH", "PRESS BREAK TO PLAY", ""
            elif m.eligible:
                s5 = f"MATCH STARTS IN {room.countdown_left(now)}"
                s6, s7 = ("BREAK CANCELS" if m is host else "PRESS BREAK TO SIT OUT"), ""
            else:
                s5, s6, s7 = "MATCH STARTING - YOU PLAY NEXT", "", "BREAK LEAVE"
        elif room.state in PLAYING:
            s5 = ("AWAY - PRESS ANY KEY" if m.away else "YOU SIT OUT THIS MATCH" if m.sitting_out
                  else "MATCH RUNNING - YOU PLAY NEXT")
            s6, s7 = "", "BREAK LEAVE"
        elif mark is not None:
            s5, s6, s7 = f"REMOVE MACHINE {room.members.index(mark) + 1}", "LEFT OR RIGHT AGAIN - YES", "UP DOWN OR SPACE - NO"
        else:
            if room.warned or room.idle_warned(m, now): s5 = "ROOM CLOSES IN 1 MIN"   # (permanent: the member's own)
            elif m.away: s5 = "AWAY - PRESS ANY KEY"
            elif room.note: s5 = room.note
            elif players < 2: s5 = "WAITING FOR PLAYERS"
            else: s5 = f"DELAY {room.lobby_delay() * 60}MS"
            if m is host:
                s6 = "OPEN TO ALL - ALWAYS LISTED" if room.permanent else f"LISTED {'YES' if room.listed else 'NO'}"
                s7 = "SPACE START  BREAK LEAVE" if players >= 2 else "LEFT RIGHT MODE  BREAK LEAVE"
            else:
                s6, s7 = "", "MACHINE 1 STARTS  BREAK LEAVE"
        R[5], R[6], R[7] = (centre(s5), False), (centre(s6), menu and cur == CUR_LISTED and mark is None), (centre(s7), False)
        return R

    def menu(self, room: "LastingRoom", m: LMember) -> tuple:
        """MENU for m: the rows its UP and DOWN move the highlight to, and every row of those entries (host_keys:
        the host's in the lobby: MODE, the other machines, LISTED, a row each); nobody else's keys move one"""
        if m is not room.host or room.state != LOBBY:
            return (0, 0)
        mask = 1 | sum(2 << i for i, x in enumerate(room.members[:SLOTS]) if x is not m) | (0 if room.permanent else 0x40)
        return (mask, mask)

    def member_row(self, room: "LastingRoom", i: int, x: LMember, right: str | None = None) -> str:
        """`1 MZ-800`, or with a name `1 ANNA     MZ800`; then the score or the state on the right (or `right`)"""
        name = MACHINES.get(x.conn.platform, ("MACHINE", ""))[0]
        if x.name:
            name = x.name.ljust(NAME_LEN) + " " + MACHINES.get(x.conn.platform, ("", "OTHER"))[1]
        if right is not None: pass
        elif x.away: right = "AWAY"
        elif room.state in PLAYING and x.in_match: right = "PLAYING"
        elif room.state in PLAYING and x.entry is not None and x.entry.gone: right = "OUT"
        elif room.state in PLAYING: right = "NEXT"
        elif room.state == COUNTDOWN and x.sitting_out: right = "SITS OUT"
        else: right = self.score_text(x)
        return left_right(f"{i + 1} {name}", right)


class BomberNet(GameModule):
    """Game id 0x424E: its modes, its seat table, END and the scores, AWAY."""
    GAME = 0x424E
    DM_ROUNDS_TO_WIN = 3             # c/core/game.h
    watches_away = True
    END_LEN = 19                     # + mode, stage, 4 x (wins, score lo, score hi)

    def mode_name(self, mode: int) -> str:
        return "DEATHMATCH" if mode == 1 else "CO-OP"

    def mode_short(self, mode: int) -> str:
        return "DM" if mode == 1 else "CO"

    def score_text(self, m: LMember) -> str:
        return " ".join(str(s) for s in m.scores)

    def players_nonzero(self, data: bytes) -> bool:
        return any(data[:3])         # the player bytes; byte 3 is the figures or the delay

    def delay_of(self, data: bytes) -> int | None:
        return data[3] if len(data) > 3 and 1 <= data[3] <= 8 else None   # (c/core/netplay.c: the host's ADAPT_BYTE)

    @staticmethod
    def seats(room: "LastingRoom", end: bytes) -> list:
        """END's seats: (seat, entry, local index, wins, score) per seated player"""
        seats = []
        for i in range(SLOTS):
            t = room.table[i]
            e = next((e for e in room.roster if t != 0xFF and e.slot == t >> 2), None)
            if e is not None:
                seats.append((i, e, t & 3, end[7 + 3 * i], end[8 + 3 * i] | end[9 + 3 * i] << 8))
        return seats

    def dm_winner(self, seats: list):
        """first the rounds: the player with 3; only when nobody has them, the sole player not gone (an
        opponent leaving is a win; one that left after its END is not gone); else None"""
        top = [s for s in seats if s[3] >= self.DM_ROUNDS_TO_WIN]
        alive = [s for s in seats if not s[1].gone]
        return top[0] if len(top) == 1 else alive[0] if not top and len(alive) == 1 else None

    def result(self, room: "LastingRoom", end: bytes) -> dict | None:
        """a match's end for its record: the mode, the stage, per seat its wins and score, the winner's seat"""
        if len(end) < 19:
            return None
        seats = self.seats(room, end)
        w = self.dm_winner(seats) if end[5] == 1 else None
        return {"mode": end[5], "stage": end[6], "seats": [{"seat": i, "wins": wi, "score": sc} for i, _, _, wi, sc in seats],
                "winner": w[0] if w else None}

    def score(self, room: "LastingRoom", end: bytes) -> str:
        """END: 83, frame lo, hi, hash lo, hi, mode, stage, 4 x (wins, score lo, score hi)"""
        if len(end) < 19:
            return "MATCH OVER"
        mode, stage = end[5], end[6]
        seats = self.seats(room, end)   # (seat, entry, local index, wins, score) per seated player
        if mode == 1:
            winner = self.dm_winner(seats)
            if winner is None:
                return "MATCH OVER"
            i, e, local, _, _ = winner
            m = e.member if e.member in room.members else None
            if m and local < len(m.scores):
                m.scores[local] += 1
            who = f"PLAYER {i + 1}"                # its name when it has one (and still is here); a machine of
            if m and m.name:                        # two or three players: the name and the player at it
                who = m.name if m.local == 1 else f"{m.name} {local + 1}"
            return f"{who} WINS THE MATCH"
        for i, e, local, _, score in seats:
            if e.member in room.members and local < len(e.member.scores):
                e.member.scores[local] = max(e.member.scores[local], score)
        return f"GAME OVER - STAGE {stage}"


def module_for(game: int) -> GameModule:
    return BomberNet() if game == BomberNet.GAME else GameModule()


# ---- a lasting room ----

class LastingRoom:
    kind = "lasting"
    created = 0

    def __init__(self, game: int, build: int, code: str, nbytes: int, now: float):
        self.game, self.build, self.code, self.nbytes = game, build, code, nbytes
        self.module = module_for(game)
        LastingRoom.created += 1
        self.number = LastingRoom.created            # the list's order
        self.members: list[LMember] = []             # in join order: the first is the host
        self.next_order = 0
        self.state = LOBBY
        self.mode = 0
        self.alias: str | None = None
        self.taken: str | None = None                # a chosen code that was refused
        self.listed = True
        self.note: str | None = None                 # the lobby's last word: why a match ended, a cancel
        self.idle_from, self.warned = now, False
        self.cd_begin = 0.0
        self.cd_deadline: float | None = None
        self.start_by = 0.0
        self.seed = 0
        self.roster: list[Entry] = []
        self.table, self.total, self.delay = [0xFF] * 4, 0, 3
        self.delays: dict[int, int] = {}         # the match's host delay byte per frame (paced members, Entry.release)
        self.host_delay, self.pace_ahead = 3, 9
        self.hashes: dict[int, dict[int, int]] = {}   # frame -> slot -> hash, the last HISTORY frames
        self.hash_high = -1
        self.matches = 0                             # matches started in this room (a desync report's number)
        self.desync: tuple[int, float] | None = None   # a desync seen: (its frame, when); the others' hashes awaited
        self.replay: list[dict[int, str]] = []       # frames 0 .. REPLAY_FRAMES - 1: slot -> input hex (desync_replay)
        self.gone_events: list[tuple[int, int, str]] = []   # (slot, first marker frame, why), in order
        self.setup_hex = ""                          # the match's SETUP, as sent
        self.last_input = now
        self.end_by = 0.0
        self.blocks: dict[str, float] = {}           # a removed machine's address (JoinLimit.key) -> until when
        self.permanent = permanent(game, code)       # always listed; its first member's HELLO sets the mode
        self.fresh = self.permanent
        # a permanent room's host time (pass_host): what it has used, counted only while 2 or more machines
        # are in the lobby (counting), from acc_at on; and when the pass came due while the host held SPACE
        self.host_used, self.acc_at, self.counting = 0.0, now, False
        self.pass_due: float | None = None
        self.started_at = 0.0                        # the running match's start (0: none; its summary, its record)
        self.end_result: dict | None = None          # what the match's END said (module.result), for its record
        self.slow: tuple | None = None               # #118: (the sole slowest entry, since, the top frame then)
        self.frame_first: dict[int, float] = {}      # frame -> when its first input came (time_input), the last ones

    # -- who is here --
    @property
    def host(self) -> LMember | None:
        return self.members[0] if self.members else None

    def players(self) -> int:
        """the players that count for a start: AWAY members' do not"""
        return sum(m.local for m in self.members if m.hello and not m.away)

    def all_players(self) -> int:
        return sum(m.local for m in self.members if m.hello)

    def host_targets(self, m: LMember) -> list:
        """the rows the host m's cursor goes over, top to bottom: MODE, the other machines (by their order),
        LISTED (not in a permanent room: it is listed always)"""
        return [CUR_MODE] + [x.order for x in self.members if x is not m] + ([] if self.permanent else [CUR_LISTED])

    def cursor_of(self, m: LMember) -> int:
        """the host m's cursor; MODE when its row is gone (the machine left)"""
        return m.cursor if m.cursor in self.host_targets(m) else CUR_MODE

    def aimed(self, m: LMember) -> LMember | None:
        """the other machine the host m's cursor is on, if any"""
        c = self.cursor_of(m)
        return next((x for x in self.members if c >= 0 and x.order == c and x is not m), None)

    def arm_removal(self, m: LMember, now: float):
        """the host m arms a removal; meanwhile its BREAK comes here (FLAGS) and only disarms it"""
        m.armed = True
        m.queue(bytes([DN_FLAGS, FLAG_BREAK]))
        m.draw_mark(now)

    def arm_seen(self, m: LMember, now: float) -> bool:
        """the host m's armed removal may be confirmed: ARM_S after the arm, and every message that drew it
        (its FLAGS, then the lines of REMOVE and REMOVE MACHINE n) acknowledged, so that it was on the host's
        screen: a double tap, a bouncing stick, a second press meant for MODE or one while the host's window
        was full only arms"""
        return m.drawn(now)

    def disarm_removal(self, m: LMember):
        if m.armed:
            m.armed = False
            m.queue(bytes([DN_FLAGS, 0]))

    def blocked(self, ip: str, now: float) -> bool:
        """a join from a machine the host removed, within RELAY_REMOVED_S (per address, IPv6 per /64)"""
        return self.blocks.get(JoinLimit.key(ip), 0) > now

    def room_msg(self, m: LMember) -> dict:
        return {"op": "room", "code": self.code, "slot": m.slot, "slots": SLOTS, "bytes": self.nbytes, "settings": ""}

    def post_members(self):
        for m in self.members:
            m.post({"op": "members", "count": len(self.members), "ready": 0})

    def add(self, conn: Conn, now: float, reply: bool = True) -> LMember:
        held = {m.slot for m in self.members}
        slot = min(s for s in range(SLOTS) if s not in held)
        m = LMember(conn, slot, self.next_order, now)
        self.next_order += 1
        self.members.append(m)
        if reply:
            m.post(self.room_msg(m))
        self.post_members()
        self.idle_from, self.warned = now, False
        trace(f"room {self.code}: join slot {slot} ({conn.platform}), {len(self.members)} present")
        return m

    def remove(self, m: LMember, now: float, close: dict | None = None):
        """m leaves; close: how its connection closed ({code, reason}, code None: lost without a code), None when
        the relay removed it or it said leave"""
        if m not in self.members:
            return
        was_host = m is self.host
        host = self.host
        keep = None                              # the host's cursor on m: it stays at that place (the next one),
        if host is not None and host is not m and host.cursor == m.order:   # not MODE: a confirm on its way
            keep = [x for x in self.members if x is not host].index(m)      # would toggle the mode
        self.members.remove(m)
        trace(f"room {self.code}: slot {m.slot} left, {len(self.members)} present")
        e = m.entry
        if e is not None and e in self.roster and not e.gone and not e.ended and self.state in PLAYING:
            # (one that sent END has finished: its END still counts). As the production relay's: closed <code>
            # (1000 on purpose, 1006 the link dropped without a Close), link lost (no code), closed (the relay's own)
            why = "closed" if close is None else f"closed {close['code']}" if close.get("code") else "link lost"
            self.lose(e, now, "closed", why, close)
        if not self.members:
            self.delete()
            return
        if self.state == COUNTDOWN and was_host:
            self.cancel(now, "HOST LEFT")
        host = self.host
        if keep is not None:                     # (removed by the host, or left by itself: disarmed)
            self.disarm_removal(host)
            others = [x.order for x in self.members if x is not host]
            host.cursor = others[min(keep, len(others) - 1)] if others else CUR_MODE
            host.draw_mark(now)                  # a LEFT or RIGHT on its way must not act on the new row
            host.lr_hold = True                  # (MODE: the mode) before the host saw it
        if was_host:                             # a host change: the new host's time starts
            self.host_reset(now)
        self.post_members()
        self.idle_from, self.warned = now, False
        self.refresh(now)

    def delete(self):
        if self.roster and self.state in PLAYING:   # (the last one left in a match: its summary all the same)
            try:
                print(self.match_summary(time.monotonic(), "EVERYBODY LEFT"), flush=True)
            except Exception as err:
                print(f"room {self.code}: MATCH summary failed: {err!r}", flush=True)
        if self.state in PLAYING and self.started_at:   # the last member left during a match: its record
            self.match_report(time.monotonic(), "nobody left", None)
        self.state = CLOSED
        if rooms.get((self.game, self.code)) is self:
            del rooms[(self.game, self.code)]
        if self.alias and aliases.get((self.game, self.alias)) is self:
            del aliases[(self.game, self.alias)]
        trace(f"room {self.code}: deleted")

    def close(self, now: float):
        """idle: every member gets dropped -1 and the room goes"""
        for m in list(self.members):
            m.post({"op": "dropped", "slot": -1, "reason": "idle"})
            m.post(None)
        self.members.clear()
        self.delete()

    def claim(self, code: bytes, ip: str, now: float):
        """HELLO's chosen code: the alias, when it is free. Its answer (granted or TAKEN) tells whether
        the code is a live room or alias, so a claim is an attempt as a failed join is: from an address
        past the limit every claim is refused before any lookup, and every other claim of a code within
        the alphabet, granted or not, counts against it (a host chooses one code per room)"""
        if not any(code):
            return
        want = code.decode("latin-1")
        if join_limit.blocked(ip, now):
            self.taken = clean(want)
            trace(f"room {self.code}: alias {want!r} refused (the address is past the limit)")
            return
        if is_code(want):
            join_limit.fail(ip, now)
        if (is_code(want) and (self.game, want) not in rooms and alias_room(self.game, want) is None
                and not permanent(self.game, want)):
            aliases[(self.game, want)] = self
            self.alias = want
            trace(f"room {self.code}: alias {want}")
        else:
            self.taken = clean(want)
            trace(f"room {self.code}: alias {want!r} refused")

    def evict(self, x: LMember, now: float):
        """the host removes a machine, in the lobby: its screen says so for REMOVED_SHOW_S, then it is
        dropped (the game shows ROOM CLOSED OR CONNECTION LOST); its address may not join again for
        RELAY_REMOVED_S. Its players leave the roster with it."""
        if x not in self.members or x is self.host or self.state != LOBBY:
            return
        for k in [k for k, t in self.blocks.items() if t <= now]:
            del self.blocks[k]
        self.blocks[JoinLimit.key(x.conn.ip)] = now + REMOVED_S
        self.host_used += REMOVE_PENALTY_S       # (a permanent room's host: each removal costs it time)
        trace(f"room {self.code}: the host removed slot {x.slot} ({x.conn.platform})")
        if x.hello and not x.in_match:           # (best effort: what the window takes; it is closed anyway)
            # only rows 5 to 7 go: rows never sent stay so (else they would fill the window first)
            x.rows = [r if r is not None else ("", False) for r in x.rows]
            x.want = list(x.rows)
            x.want[5:8] = [(centre("THE HOST REMOVED THIS MACHINE"), False), ("", False), ("", False)]
            x.flush(now)
        x.quiet = True
        self.remove(x, now)

        def drop():
            x.post({"op": "dropped", "slot": x.slot, "reason": "removed"})
            x.post(None)
        try:
            asyncio.get_running_loop().call_later(REMOVED_SHOW_S, drop)
        except RuntimeError:
            drop()

    # -- messages --
    def on_message(self, m: LMember, msg: dict, now: float):
        if m not in self.members:                    # removed by the host: dropped in a moment; lost to the stall
            if m.parting and msg.get("op") == "msg" and int(msg.get("to", -1)) == RELAY_ADDR:   # rule: its BYE
                try:                                 # may still come (close_later)
                    b = bytes.fromhex(str(msg.get("data", ""))[:64])
                except ValueError:
                    return
                if b and b[0] == UP_BYE:
                    self.up(m, b, now)
            return
        m.last_seen = now
        op = msg.get("op")
        if op == "msg":
            to, data = int(msg.get("to", -1)), str(msg.get("data", ""))
            if len(data) > 64:
                m.post({"op": "error", "code": E_PARAM, "text": "msg too long"})
                return
            if to != RELAY_ADDR:
                m.post({"op": "error", "code": E_PARAM, "text": "no messages between members in a lasting room"})
                return
            try:
                b = bytes.fromhex(data)
            except ValueError:
                m.post({"op": "error", "code": E_PARAM, "text": "bad data"})
                return
            if b:
                self.up(m, b, now)
        elif op == "input":
            self.on_input(m, msg, now)
        elif op == "hash":
            self.on_hash(m, msg, now)
        elif op == "ping":
            m.post({"op": "pong", "t": msg.get("t")})
        elif op == "ready":
            pass                                     # the host starts with a key
        else:
            m.post({"op": "error", "code": E_PARAM, "text": "unknown op"})
        self.refresh(now)

    def up(self, m: LMember, b: bytes, now: float):
        k = b[0]
        if k == UP_IDLE:
            m.post({"op": "pong"})
        elif k == UP_HELLO and len(b) >= 3:
            if not m.hello:
                m.hello, m.version = True, min(b[1], LOBBY_VERSION)
                m.local = min(max(b[2], 1), 3)
                m.scores = [0] * m.local
                m.name = hello_name(b)
                if self.fresh and len(b) >= 4 and m is self.host:   # a permanent room's first member: as a creator
                    self.mode, self.fresh = b[3] & 1, False
        elif k == UP_KEYS and len(b) >= 3:
            m.kseq = b[3] if len(b) > 3 else 0
            self.on_keys(m, b[1], b[2], now)
        elif k == UP_END:
            self.on_end(m, b, now)
        elif k == UP_BYE:
            self.on_bye(m, b, now)
        elif k == UP_FORFEIT:
            self.on_bye(m, b, now)                   # (0.4.0's has the BYE's layout, why 7; an older one: 1 byte)
            e = m.entry
            if e is not None and e in self.roster and m.in_match and not e.gone and self.state in (RUNNING, ENDING):
                e.forfeited = True
                self.lose(e, now, "forfeit")

    # -- the diagnostics (docs/net-protocol.md, "Diagnostics"): logged, attached to the match's records, never
    # acted on --
    def who(self, m: Peer) -> str:
        return f'slot {getattr(m, "slot", "-")} {m.conn.platform} "{ua_family(m.conn.ua)}"'

    def in_this_match(self, m: LMember) -> bool:
        """m's figures belong to the match that is on (its summary prints them), not to one that is over"""
        return m.entry is not None and m.entry in self.roster and self.state in PLAYING

    def on_bye(self, m: LMember, b: bytes, now: float):
        y = bye_of(b)
        if y is None:
            return
        y["match"] = self.matches
        m.bye = y
        where = "in the lobby" if 0x10 <= y["why"] < 0x20 else f"match {self.matches}" + ("" if self.in_this_match(m) else " (over)")
        print(f"room {self.code}: BYE {where} {self.who(m)} {bye_text(y)}", flush=True)

    def match_summary(self, now: float, note: str) -> str:
        """`room ABCD: MATCH 2 PLAYER 1 WINS THE MATCH after 81.3 s delay 4 (lobby 6) | slot 0 mz-800 "MZPico netq/1"
        lockstep end highest 2650 | slot 1 ... gone stall from frame 1200 highest 1199, bye dropped (5) ...`: each
        roster member's machine, how it left the match, and its BYE if one came"""
        parts = []
        gone = {s: w for s, _, w in self.gone_events}
        for e in self.roster:
            m, c = e.member, e.member.conn
            mode = " paced" if e.paced else ""     # (run-ahead or not: the relay cannot tell, see RUNAHEAD)
            how = (f"gone {gone.get(e.slot, '?')} from frame {e.first_marker}" if e.gone else "end" if e.ended
                   else "no end")
            t = f"{self.who(m)}{mode}{'' if e.seated else ' watching'} {how} highest {e.highest}"
            if m.bye and m.bye["match"] == self.matches:
                t += ", bye " + bye_text(m.bye)
            parts.append(t)
        return (f"room {self.code}: MATCH {self.matches} {note} after {now - self.started_at if self.started_at else 0:.1f} s delay {self.host_delay}"
                f" (lobby {self.delay}) | " + " | ".join(parts))

    def close_later(self, m: LMember):
        """a machine lost to the stall rule, told so (dropped): out of the room now, its connection closed
        BYE_WAIT_S later, so that its BYE can still come (on_message: only that)"""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            m.post(None)
            return
        m.parting = True
        loop.call_soon(lambda: self.remove(m, time.monotonic()))
        loop.call_later(BYE_WAIT_S, lambda: m.post(None))

    def on_keys(self, m: LMember, keys: int, count: int, now: float):
        m.ack(count, now)
        prev, m.keys = m.keys, keys
        edge = keys & ~prev
        if edge:
            m.kack = m.kseq
        if keys & K_BREAK:
            edge &= ~K_SPACE                     # on the Spectrum BREAK is CAPS SHIFT + SPACE
        if keys:
            m.last_key = now
            self.idle_from, self.warned = now, False
            if m.away:
                m.away = False
        if m.in_match:
            return
        if self.state == LOBBY and m is self.host:
            self.host_keys(m, keys, prev, edge, now)
        elif self.state == COUNTDOWN and edge & K_BREAK:
            if m is self.host:
                self.cancel(now, "START CANCELLED")
            elif m.eligible:
                m.sitting_out = not m.sitting_out

    def host_keys(self, m: LMember, keys: int, prev: int, edge: int, now: float):
        """The host's keys in the lobby, a menu as the title's (docs/rooms-design.md, "Keys and rates").
        SPACE starts the countdown when pressed (2 or more players). UP and DOWN move a cursor over MODE, the
        other machines' rows and LISTED (host_targets); LEFT or RIGHT change the cursor's row: the mode,
        LISTED, or on a machine arm its removal, which a second LEFT or RIGHT carries out. While a removal is
        armed, SPACE, UP, DOWN and BREAK (FLAGS sends it here meanwhile) only disarm it, UP and DOWN moving
        on as well. Only a key pressed in this lobby counts (one held from a match, or across a BREAK, does not)."""
        if keys & K_BREAK:                       # (BREAK leaves on the machine, unless a removal is armed)
            if edge & K_BREAK:
                self.disarm_removal(m)
            return
        targets = self.host_targets(m)
        cur = self.cursor_of(m)
        if edge & K_SPACE:
            if m.armed:
                self.disarm_removal(m)
            elif self.players() >= 2:
                self.start_countdown(now)
            return
        if edge & (K_UP | K_DOWN):
            self.disarm_removal(m)
            i = targets.index(cur) + (1 if edge & K_DOWN else -1)
            m.cursor = targets[min(max(i, 0), len(targets) - 1)]
            return
        if not edge & (K_LEFT | K_RIGHT):
            return
        if m.lr_hold:                            # the cursor moved by a machine leaving, not seen yet: nothing
            if not m.drawn(now):
                return
            m.lr_hold = False
        x = self.aimed(m)
        if cur == CUR_MODE:
            self.mode ^= 1
        elif cur == CUR_LISTED:
            self.listed = not self.listed
        elif x is not None and not m.armed:
            self.arm_removal(m, now)
        elif x is not None and self.arm_seen(m, now):   # (too soon: nothing, it stays armed)
            self.disarm_removal(m)
            self.evict(x, now)                   # (the cursor stays at that place, the next machine, unarmed:
                                                 # a third press arms it, it does not remove it; remove)

    # -- the countdown --
    def start_countdown(self, now: float):
        self.state, self.note = COUNTDOWN, None
        self.cd_begin, self.cd_deadline = now, None
        for m in self.members:
            m.armed = False                      # (the host's SPACE starts only unarmed: nothing to undo)
            m.sitting_out = False
            if m.hello and not m.in_match:
                m.eligible = True
                m.flags_number = None
                m.queue(bytes([DN_FLAGS, FLAG_BREAK]), "flags")
        trace(f"room {self.code}: countdown")

    def countdown_left(self, now: float) -> int:
        if self.cd_deadline is None:
            return max(1, math.ceil(COUNTDOWN_S))
        return max(1, math.ceil(self.cd_deadline - now - 1e-9))

    def flags_off(self):
        for m in self.members:
            if m.eligible:
                m.queue(bytes([DN_FLAGS, 0]))
                m.eligible = False

    def cancel(self, now: float, note: str):
        self.flags_off()
        for m in self.members:
            m.sitting_out = False
        self.state, self.note = LOBBY, note
        self.idle_from, self.warned = now, False
        trace(f"room {self.code}: countdown cancelled ({note})")

    def lobby_delay(self) -> int:
        return self.match_delay([m for m in self.members if m.hello and not m.away])

    @staticmethod
    def match_delay(ms: list) -> int:
        """ceil((r1 + r2) / 2 / 60 ms) for the two slowest machines; one machine: ceil(r1 / 60 ms)"""
        # a machine not sampled yet counts with the default delay's round trip, not left out
        r = sorted((x.rtt() if x.rtt() is not None else DEFAULT_RTT_S for x in ms), reverse=True)
        if FIXED_DELAY:
            return min(max(FIXED_DELAY, 1), 8)
        if not r:
            return 3
        d = r[0] if len(ms) == 1 else (r[0] + r[1]) / 2
        return min(max(math.ceil(d / 0.060 - 1e-9), 1), 8)

    def end_countdown(self, now: float):
        play = [m for m in self.members if m.eligible and not m.sitting_out and not m.away and not m.in_match]
        if sum(m.local for m in play) < 2:
            self.cancel(now, "NOT ENOUGH PLAYERS")
            return
        self.flags_off()
        host = self.host
        play.sort(key=lambda m: (m is not host, m.order))  # seat order: the host first, the others in join order
        # #127: slot 0 decides the input delay in the match (netplay.c adapt_window; the others follow its delay
        # byte) and nothing else: the seats, colours and PLAYER n follow the seat table, which keeps this order.
        # A Spectrum (PLAT_NET_NO_ADAPT: as the deciding machine it keeps the lobby's delay) gets slot 0 only when
        # no machine can adapt: the first seated one that can gets it; the others 1 and up in seat order
        seated, p = set(), 0
        for m in play:
            if p >= 4:
                break
            seated.add(m)
            p += m.local
        adapts = [m for m in play if m.conn.platform not in NO_ADAPT]
        lead = next((m for m in adapts if m in seated), adapts[0] if adapts else play[0])
        order = [lead] + [m for m in play if m is not lead]
        self.roster = []
        for m in play:
            i = order.index(m)
            if m.slot != i:
                m.slot = i
                m.post(self.room_msg(m))
            m.entry = Entry(m, i, now)
            self.roster.append(m.entry)
        self.table, p = [0xFF] * 4, 0
        for e in self.roster:                    # seat the players in seat order (the roster's), up to 4
            for local in range(e.member.local):
                if p < 4:
                    self.table[p] = e.slot * 4 + local
                    p += 1
                    e.seated = True
        self.total = p
        self.delay = self.match_delay(play)
        for e in self.roster:
            e.member.in_match, e.member.setup_sent = True, False
            e.member.sent_at.clear()             # a NOP still on its way is no round trip after the match
            e.member.queue(self.module.setup(self), "setup")
        # the replay record starts with the deal: a member lost before frame 0 (its window full) is in it
        self.replay, self.gone_events = [], []
        self.setup_hex = self.module.setup(self).hex()
        self.state, self.start_by = STARTING, now + FLAGS_WAIT_S
        trace(f"room {self.code}: deal {[(e.slot, e.member.conn.platform) for e in self.roster]}, "
              f"table {self.table}, delay {self.delay}")

    def send_start(self, now: float):
        seed = self.seed
        while seed == self.seed:
            seed = random.randint(1, 0xFFFF)
        self.seed = seed
        mask = sum(1 << e.slot for e in self.roster)
        self.delays, self.host_delay = {}, self.delay
        self.pace_ahead = max(1, PACE_LINES // max(1, len(self.roster) - 1))   # 2 machines: 9, 3: 4, 4: 3
        self.hashes.clear()
        self.hash_high = -1
        self.matches += 1
        self.desync = None
        self.end_result = None
        self.started_at = now
        self.frame_first = {}
        for e in self.roster:                    # (the first interval from the start)
            e.t_last = now
        self.last_input = now
        for e in self.roster:
            e.last_seen = now
            if not e.gone:
                e.member.post({"op": "start", "seed": seed, "frame": 0, "mask": mask})
        self.state = RUNNING
        trace(f"room {self.code}: start seed {seed:04x} mask {mask}")
        self.advance_markers()

    # -- the match --
    def entry_of(self, m: LMember) -> Entry | None:
        e = m.entry
        if e is None or e not in self.roster or e.gone or not m.in_match or self.state not in (RUNNING, ENDING):
            return None
        return e

    def send_input(self, slot: int, frame: int, data: str, exclude: Entry | None = None):
        text = json.dumps({"op": "input", "frame": frame, "slot": slot, "data": data})
        if frame < REPLAY_FRAMES:                # (each frame once per slot: a repeat never gets here)
            while len(self.replay) <= frame:
                self.replay.append({})
            self.replay[frame][slot] = data
        blob = bytes([slot, frame & 0xFF, (frame >> 8) & 0xFF]) + bytes.fromhex(data)
        for e in self.roster:
            if e is exclude or e.gone or not e.member.in_match:
                continue
            if e.paced and (e.held or frame > e.dealing + self.pace_ahead):
                if e.overflow:
                    continue
                if len(e.held) >= HELD_MAX:      # never dropped silently: the member goes (on_input)
                    e.held, e.overflow = [], True
                    continue
                e.held_low = min(e.held_low, frame) if e.held else frame
                e.held.append((frame, text))
                self.release(e)
            else:
                e.member.post(blob if e.member.conn.binary else text)

    def delay_at(self, frame: int) -> int | None:
        """the delay a machine follows after dealing frame (the room's before frame 0); None: not known yet"""
        if frame < 0:
            return self.delay
        if frame in self.delays:
            return self.delays[frame]
        host = next((e for e in self.roster if e.slot == 0), None)
        if host is None or host.gone or frame <= host.highest:
            return self.host_delay                # (the host gone: everybody keeps the delay it had)
        return None

    def release(self, e: Entry, force: bool = False):
        """a paced member's held lines up to the frame it deals + PACE_AHEAD (force: up to its own highest)"""
        if e.slot == 0:                          # the host: its own delay byte of its highest frame
            e.dealing = max(e.dealing, e.highest - self.host_delay)
        else:
            # A joiner at step M (dealing frame M) sends its frames up to M + the delay it follows there, the
            # host's byte of frame M - 1 (netplay.c: one frame, two going up, none going down). So it deals M
            # for certain only once its highest reaches that and that frame is new at step M: after a delay
            # decrease steps send nothing and tell nothing, and the estimate stays at the last step that sent
            # (a frame behind at most, never ahead). reach: the highest the step it deals sends
            reach = e.reach if e.reach is not None else e.dealing + (self.delay_at(e.dealing - 1) or self.host_delay)
            m = e.dealing
            while True:
                d = self.delay_at(m)
                if d is None:
                    break
                m += 1
                if m + d <= reach:               # step m sends nothing: no evidence of it (yet)
                    continue
                if m + d > e.highest:
                    break
                e.dealing, reach = m, m + d
            e.reach = reach
        upto = max(e.highest if force else -1, e.dealing + self.pace_ahead)
        if e.held and e.held_low <= upto:        # (no scan of held on every input)
            out = [x for x in e.held if x[0] <= upto]
            e.held = [x for x in e.held if x[0] > upto]
            e.held_low = min((f for f, _ in e.held), default=0)
            for _, text in out:
                e.member.post(text)

    def on_input(self, m: LMember, msg: dict, now: float):
        e = self.entry_of(m)
        if e is None:
            return                                # not playing: a late line after a forfeit, a waiting member
        frame, data = int(msg.get("frame", -1)), str(msg.get("data", ""))
        try:
            raw = bytes.fromhex(data)
        except ValueError:
            raw = b""
        if frame < 0 or len(raw) != self.nbytes:
            m.post({"op": "error", "code": E_PARAM, "text": "bad input"})
            return
        if frame > e.highest + AHEAD_MAX or frame > 0xFFFF:
            m.post({"op": "error", "code": E_PARAM, "text": "frame too far ahead"})
            return
        if frame <= e.highest:                   # sent before: a machine sends each frame once, in order
            return                               # (netplay.c, run-ahead too), so a repeat is a fault: ignored
        data = raw.hex()
        e.highest = max(e.highest, frame)
        e.last_seen = self.last_input = e.input_at = now
        self.time_input(e, frame, now)
        if frame >= FRAME_END and self.state == RUNNING:   # #119: before frame 65535, which no machine gets past
            if self.desync is not None:
                self.desync_check(now, force=True)
                return
            print(f"room {self.code}: match {self.matches} at frame {frame}, the frame limit: void", flush=True)
            self.back_to_lobby(now, "TIME LIMIT - MATCH VOID", "frame limit")
            return
        if e.slot == 0 and frame not in self.delays:  # the host's delay byte (the game's module reads it)
            d = self.module.delay_of(raw)
            if d is not None:
                self.host_delay = d
            self.delays[frame] = self.host_delay
            low = min((x.dealing for x in self.roster if x.paced and not x.gone), default=frame) - 2
            for f in [f for f in self.delays if f < low]:
                del self.delays[f]
        if not e.nonzero and self.module.players_nonzero(raw):
            e.nonzero = True
        self.send_input(e.slot, frame, data, exclude=e)
        self.advance_markers()
        for x in self.roster:
            if x.paced and not x.gone:
                self.release(x)
        for x in self.roster:
            if x.overflow and not x.gone:
                self.lose(x, now, "overflow")

    def time_input(self, e: Entry, frame: int, now: float):
        """the relay's own timing of e's inputs (as the production relay's timeInput): a few operations per input"""
        gap = now - e.t_last
        e.t_n, e.t_sum, e.t_last = e.t_n + 1, e.t_sum + gap, now
        e.t_max = max(e.t_max, gap)
        first = self.frame_first.get(frame)
        if first is None:
            self.frame_first[frame] = now
            if len(self.frame_first) > 256:
                for f in sorted(self.frame_first)[:128]:
                    del self.frame_first[f]
        elif now > first:
            by = now - first
            e.t_late, e.t_late_sum, e.t_late_max = e.t_late + 1, e.t_late_sum + by, max(e.t_late_max, by)

    @staticmethod
    def timing_of(e: Entry, now: float) -> dict:
        ms = lambda v: round(v * 1000)
        return {"inputs": e.t_n, "avgMs": ms(e.t_sum / e.t_n) if e.t_n else None, "maxMs": ms(e.t_max),
                "silentMs": ms(now - e.t_last), "late": e.t_late,
                "lateAvgMs": ms(e.t_late_sum / e.t_late) if e.t_late else None, "lateMaxMs": ms(e.t_late_max)}

    def on_hash(self, m: LMember, msg: dict, now: float):
        e = self.entry_of(m)
        if e is None:
            return
        frame, h = int(msg.get("frame", -1)), int(msg.get("hash", 0)) & 0xFFFF
        # a frame the member has run (its input went first), within the kept history
        if frame < 0 or frame > e.highest or frame < self.hash_high - HISTORY:
            return
        hs = self.hashes.setdefault(frame, {})
        hs[e.slot] = h
        if frame > self.hash_high:
            self.hash_high = frame
            for f in [f for f in self.hashes if f < frame - HISTORY]:
                del self.hashes[f]
        if self.desync is None and len(set(hs.values())) > 1:
            self.desync = (frame, now)
        if self.desync is not None:
            self.desync_check(now)

    def desync_check(self, now: float, force: bool = False):
        """a desync: once every machine still playing has sent its hash of the frame (or after DESYNC_WAIT_S,
        or force: an END), the report (desync_report), then the match is void"""
        frame, at = self.desync
        hs = self.hashes.get(frame, {})
        live = [e for e in self.roster if not e.gone and e.member.in_match]
        if not force and now - at < DESYNC_WAIT_S and not all(e.slot in hs for e in live):
            return
        print(self.desync_report(frame), flush=True)   # (always, not only with RELAY_TRACE: which machine, when)
        try:                                     # (never in the void's way)
            print(f"room {self.code}: DESYNC replay {json.dumps(self.desync_replay(frame), separators=(',', ':'))}", flush=True)
        except Exception as err:
            print(f"room {self.code}: DESYNC replay failed: {err!r}", flush=True)
        for x in live:
            x.member.post({"op": "desync", "frame": frame})
        self.back_to_lobby(now, "DESYNC - MATCH VOID", "desync")

    def desync_report(self, frame: int) -> str:
        """`room ABCD: DESYNC match 2 frame 48 delay 4 (lobby 6) | slot 0 mz-800 "MZPico netq/1" lockstep 1a2b (prev 32:
        0c0d) | ... | odd slot 1 zx-spectrum-48k`: per slot its machine, User-Agent family, paced, run-ahead or
        lockstep, and its hashes of the frame and of the last hashed frame before it; the odd one out: the only
        slot whose hash differs from all the others, which agree (none with two hashes, or two groups)"""
        hs = self.hashes.get(frame, {})
        prev = max((f for f in self.hashes if f < frame), default=None)
        ph = self.hashes.get(prev, {}) if prev is not None else {}
        parts = []
        for e in self.roster:
            c = e.member.conn
            mode = "paced" if e.paced else "run-ahead" if c.platform in RUNAHEAD else "lockstep"
            h = f"{hs[e.slot]:04x}" if e.slot in hs else "----"
            p = f" (prev {prev}: {ph[e.slot]:04x})" if e.slot in ph else ""
            parts.append(f'slot {e.slot} {c.platform} "{c.ua}" {mode}{" gone" if e.gone else ""} {h}{p}')
        live = [e for e in self.roster if not e.gone and e.member.in_match]
        missing = sum(e.slot not in hs for e in live)
        odd = desync_odd(hs) if not missing else None    # (named only with every machine's hash in)
        oe = next((e for e in self.roster if e.slot == odd), None)
        tail = (f"odd slot {odd} {oe.member.conn.platform}" if oe
                else f"odd slot none ({missing} missing)" if missing else "odd slot none")
        return (f"room {self.code}: DESYNC match {self.matches} frame {frame} delay {self.host_delay} (lobby {self.delay}) | "
                + " | ".join(parts) + f" | {tail}")

    def stall_report(self, lost: Entry, now: float, why: str) -> str:
        """`room ABCD: STALL stall match 2 frame 48 (low 45) slot 1 zx-spectrum-128k at 41 delay 4 (lobby 6) | slot 0
        mz-800 "MZPico" paced frame 48 msg 120 ms input 130 ms held 3 | slot 1 ... lost`: a member about to be lost
        as a stall (why: stall, the plain rule; overflow, start, no end), the frame the others reached (their
        highest, and lowest), and per slot its machine, User-Agent family, paced, run-ahead or lockstep, its highest
        frame, the ms since its last message and since its last input ("-": none in this match), gone, ended, and
        for a paced one its held lines. As the production relay's report (a row of its net_stalls)"""
        parts = []
        for e in self.roster:
            c, m = e.member.conn, e.member
            mode = "paced" if e.paced else "run-ahead" if c.platform in RUNAHEAD else "lockstep"
            inp = f"{(now - e.input_at) * 1000:.0f} ms" if e.input_at is not None else "-"
            held = f" held {HELD_MAX if e.overflow else len(e.held)}" if e.paced else ""
            flags = (" gone" if e.gone else "") + (" ended" if e.ended else "") + (" lost" if e is lost else "")
            parts.append(f'slot {e.slot} {c.platform} "{getattr(c, "ua", "-")}" {mode} frame {e.highest} msg {(now - m.last_seen) * 1000:.0f} ms'
                         f" input {inp}{held}{flags}")
        others = [e.highest for e in self.roster if e is not lost and not e.gone] or [lost.highest]
        starting = self.state == STARTING        # (the match counted and its delay taken at the start, after this)
        return (f"room {self.code}: STALL {why} match {self.matches + starting} frame {max(others)} (low {min(others)}) "
                f"slot {lost.slot} {lost.member.conn.platform} at {lost.highest} "
                f"delay {self.delay if starting else self.host_delay} (lobby {self.delay}) | " + " | ".join(parts))

    def match_report(self, now: float, how: str, note: str | None):
        """A match's record at its end, one line "room ABCD: MATCH RECORD {...}": the production relay's net_matches row
        (net-rooms.js matchReport), the same fields: the match number, its length and frames, how it ended
        (result: finished, forfeit, lost, results differ, desync, nobody left, timed out, frame limit), the
        delays, the winner, the END's result, and per member in seat order its platform, User-Agent family,
        mode, name, seats, highest frame, how it left (with its connection's close code)"""
        if not self.roster:
            return
        def seats_of(e):
            return [i for i, t in enumerate(self.table) if t != 0xFF and t >> 2 == e.slot]
        members = []
        for e in sorted(self.roster, key=lambda e: ((seats_of(e) or [9])[0], e.slot)):
            c = e.member.conn
            x = {"slot": e.slot, "seats": seats_of(e), "platform": c.platform, "ua": getattr(c, "ua", "-"),
                 "mode": "paced" if e.paced else "run-ahead" if c.platform in RUNAHEAD else "lockstep",
                 "name": e.member.name, "highest": e.highest,
                 "out": "forfeit" if e.forfeited else f"lost: {e.why}" if e.gone else "ended" if e.ended else "played"}
            if e.close:
                x["close"] = e.close
            if e.member.bye and e.member.bye.get("match") == self.matches:   # (its BYE of this match, as the Worker's)
                x["bye"] = {**e.member.bye, "name": BYE_WHY.get(e.member.bye["why"], "unknown")}
            x["timing"] = self.timing_of(e, now)
            members.append(x)
        res = self.end_result if how == "finished" else None
        result = how if how != "finished" else "forfeit" if any(e.forfeited for e in self.roster) else \
            "lost" if any(e.gone for e in self.roster) else "finished"
        winner = None
        if res and res.get("winner") is not None:
            t = self.table[res["winner"]]
            e = next((e for e in self.roster if e.slot == t >> 2), None)
            winner = (e.member.name if e else "") or f"PLAYER {res['winner'] + 1}"
        report = {"code": self.code, "match": self.matches, "seconds": round(now - self.started_at),
                  "frames": max([e.highest for e in self.roster] + [-1]) + 1, "mode": self.mode, "result": result,
                  "note": note, "delay": self.delay, "settled": self.host_delay, "build": self.build, "players": self.total,
                  "winner": winner, "end": res, "members": members}
        print(f"room {self.code}: MATCH RECORD {json.dumps(report, separators=(',', ':'))}", flush=True)

    def desync_replay(self, frame: int) -> dict:
        """what replays the match up to the desync offline (tools/desync_replay.py): the seed, the SETUP (hex),
        the slots in the match, each frame's input as one hex string, the slots in order (a slot not passed on
        for that frame: "-" for each hex digit), for frames 0 .. min(frame, REPLAY_FRAMES - 1), the gone events
        [slot, first marker frame, why] and every machine's hash per hashed frame up to the desync's"""
        w = 2 * self.nbytes
        slots = sorted(e.slot for e in self.roster)
        n = min(frame + 1, REPLAY_FRAMES, len(self.replay))
        inputs = ["".join(self.replay[f].get(s, "-" * w) for s in slots) for f in range(n)]
        hashes = {str(f): {str(s): h for s, h in sorted(hs.items())} for f, hs in sorted(self.hashes.items()) if f <= frame}
        return {"game": self.game, "build": self.build, "seed": self.seed, "setup": self.setup_hex, "bytes": self.nbytes,
                "slots": slots, "frame": frame, "inputs": inputs, "truncated": frame + 1 > n,
                "gone": [list(g) for g in self.gone_events], "hashes": hashes}

    def on_end(self, m: LMember, b: bytes, now: float):
        if self.desync is not None:              # (a desync waits for the hashes: it ends the match, no END counts)
            self.desync_check(now, force=True)
            return
        if self.state == ENDING and now >= self.end_by:
            self.step(now)                       # the wait is over: a late END does not count
            return
        e = self.entry_of(m)
        if e is None or e.ended or len(b) < self.module.END_LEN:
            return
        e.ended, e.end = True, bytes(b)
        if self.state == RUNNING:
            self.state, self.end_by = ENDING, now + END_S
            trace(f"room {self.code}: ending")

    def advance_markers(self):
        """the gone slots' markers, up to the highest frame any other roster member sent"""
        live = [e for e in self.roster if not e.gone]
        if not live or self.state not in (RUNNING, ENDING):
            return
        upto = max(e.highest for e in live)
        marker = "ff" * self.nbytes
        for g in self.roster:
            if g.gone:
                last = min(upto, g.next_marker + AHEAD_MAX - 1)     # the rest with the next inputs
                while g.next_marker <= last:
                    self.send_input(g.slot, g.next_marker, marker)
                    g.next_marker += 1

    def lose(self, e: Entry, now: float, how: str, why: str | None = None, close: dict | None = None):
        """a roster member is lost (its socket closed, a forfeit, the others stalled waiting for it):
        from F = its highest frame + 1 its slot carries the marker. why: the reason traced (as the production
        relay's tally, net-problem "player lost: <why>"), how when not given; a stall's report printed first"""
        if how in ("stall", "overflow"):         # (always, as a desync's: which machine, when; never in the loss's way)
            try:
                print(self.stall_report(e, now, why or how), flush=True)
            except Exception as err:
                print(f"room {self.code}: stall report: {err!r}", flush=True)
        e.gone = True
        e.why = why or how
        if close:
            e.close = {"code": close.get("code"), "reason": str(close.get("reason") or "")[:40]}
        e.first_marker = e.next_marker = e.highest + 1
        self.gone_events.append((e.slot, e.first_marker, why or how))
        for x in self.roster:
            x.last_seen = now
        m = e.member
        bye = f", bye {bye_text(m.bye)}" if m.bye and m.bye["match"] == self.matches else ""
        trace(f"room {self.code}: slot {e.slot} gone ({why or how}, {m.conn.platform}{bye}) from frame {e.first_marker}")
        if how == "forfeit":
            m.in_match = False
            m.last_seen = now                    # back in the lobby: its silence counts from here
            m.post(self.room_msg(m))
            m.rows, m.menu = [None] * ROWS, (0, 0, 0)        # (the machine forgets MENU at a match's start)
            m.keys = 0xFF                        # a key held from the match is not a press
            m.nops = 4                           # back in the lobby: the round trip sampled afresh
            m.sent_at.clear()
        elif how in ("stall", "overflow"):       # closed: its session's end removes it
            m.in_match = False
            m.post({"op": "dropped", "slot": m.slot})
            self.close_later(m)
        self.advance_markers()

    def gone_check(self, now: float):
        """the stall rule, once per check on one snapshot: the lowest active member, strictly behind
        the highest, is lost when every active member ahead of it has sent nothing for GONE_S"""
        active = [e for e in self.roster if not e.gone and not e.ended]
        if len(active) < 2:
            return
        low, top = min(e.highest for e in active), max(e.highest for e in active)
        if low >= top:
            return
        ahead = [e for e in active if e.highest > low]
        if all(now - e.last_seen >= GONE_S for e in ahead):
            for e in [e for e in active if e.highest == low]:
                self.lose(e, now, "stall")

    def finish(self, now: float):
        if self.desync is not None:              # (never scored while a desync waits: it ends as the desync)
            self.desync_check(now, force=True)
            return
        if not any(e.seated and not e.gone for e in self.roster):
            self.back_to_lobby(now, "NOBODY LEFT - MATCH VOID", "nobody left")   # a watcher's END alone scores nothing
            return
        ends = [e.end for e in self.roster if not e.gone and e.end]
        how = "finished"
        if ends and all(x[1:5] == ends[0][1:5] for x in ends):
            self.end_result = self.module.result(self, ends[0])   # (the record; before score changes anything)
            note = self.module.score(self, ends[0])
            if self.module.watches_away:
                for e in self.roster:
                    if e.seated and not e.gone and not e.nonzero and e.member in self.members:
                        e.member.away = True
        else:
            note, how = "RESULTS DIFFER - NO SCORE", "results differ"
        self.back_to_lobby(now, note, how)

    def back_to_lobby(self, now: float, note: str, how: str = "finished"):
        if self.roster:
            try:                                 # (never in the way of the match's end)
                print(self.match_summary(now, note), flush=True)
            except Exception as err:
                print(f"room {self.code}: MATCH summary failed: {err!r}", flush=True)
        if self.started_at:
            try:
                self.match_report(now, how, note)
            except Exception as err:
                print(f"room {self.code}: match report: {err!r}", flush=True)
        self.started_at, self.slow = 0.0, None
        self.desync = None
        self.delays.clear()                      # (the next match's start begins them afresh)
        for e in self.roster:
            m = e.member
            if m.in_match and m in self.members:
                m.in_match = False
                m.last_seen = now                # back in the lobby: its silence counts from here
                m.post(self.room_msg(m))
                m.rows, m.menu = [None] * ROWS, (0, 0, 0)        # (the machine forgets MENU at a match's start)
                m.keys = 0xFF                    # a key held from the match is not a press
                m.nops = 4                       # back in the lobby: the round trip sampled afresh
                m.sent_at.clear()
            m.entry = None
        for m in self.members:
            m.sitting_out = False
            m.cursor, m.armed = CUR_MODE, False  # the host's cursor back on MODE after each match
        if self.permanent:
            # a permanent room's host time starts afresh at a match's end, but not for a match the host gave up
            # (it keeps the time used, as if the match had been a pause, and pays as for a removal), nor for one
            # in which no other machine had a seat (the host alone, the others sitting out)
            host = self.host
            forfeit = any(e.forfeited and e.member is host for e in self.roster)
            others = any(e.seated and e.member is not host for e in self.roster)
            if forfeit:
                self.host_used += REMOVE_PENALTY_S
            elif others:
                self.host_reset(now)
            self.acc_at = now
        self.roster = []
        self.state, self.note = LOBBY, note
        self.idle_from, self.warned = now, False
        for m in self.members:                   # (#121: the lobby's idle time starts afresh)
            m.last_key = max(m.last_key, now)
        self.post_members()
        trace(f"room {self.code}: back to the lobby ({note})")

    # -- time --
    def step(self, now: float):
        """the state machine's moves that depend on the time or on acknowledgements"""
        if self.state == COUNTDOWN:
            if self.cd_deadline is None:
                el = [m for m in self.members if m.eligible]
                if all(m.flags_acked() for m in el) or now - self.cd_begin >= FLAGS_WAIT_S:
                    self.cd_deadline = now + COUNTDOWN_S
            elif now >= self.cd_deadline:
                self.end_countdown(now)
        if self.state == STARTING:
            pending = [e for e in self.roster if not e.member.setup_sent and not e.gone]
            if pending and now < self.start_by:
                return
            for e in pending:                    # its window stayed full: lost before frame 0
                self.lose(e, now, "stall", "start")
            self.send_start(now)
        if self.state in (RUNNING, ENDING) and self.desync is not None:
            # a desync waits for its hashes: nothing else ends the match meanwhile (an END's deadline, which
            # would lose the silent machines and score it, ends it as the desync now)
            self.desync_check(now, force=self.state == ENDING and now >= self.end_by)
            if self.desync is not None:
                return
        if self.state in (RUNNING, ENDING):
            if not any(e.seated and not e.gone for e in self.roster):
                self.back_to_lobby(now, "NOBODY LEFT - MATCH VOID", "nobody left")
            elif self.state == ENDING and all(e.ended for e in self.roster if not e.gone):
                self.finish(now)
            elif self.state == ENDING and now >= self.end_by:
                for e in [e for e in self.roster if not e.gone and not e.ended]:
                    self.lose(e, now, "stall", "no end")
                self.finish(now)
            elif self.state == RUNNING and now - self.last_input >= STALL_S:
                self.back_to_lobby(now, "NO INPUT - MATCH VOID", "timed out")

    def idle_members(self, now: float):
        """#121: in a permanent room's lobby a member with no key for IDLE_S leaves (dropped, 'idle'), the last
        minute with the idle warning on its row 5 (idle_warned); its time counts from its join, its last key and
        the last match's end. As the production relay's idleMembers"""
        if not self.permanent or self.state != LOBBY:
            return
        for m in list(self.members):
            if not m.in_match and now - m.last_key >= IDLE_S:
                trace(f"room {self.code}: slot {m.slot} idle, dropped")
                m.post({"op": "dropped", "slot": m.slot, "reason": "idle"})
                m.post(None)
                self.remove(m, now)
                if self.state == CLOSED:
                    return

    def idle_warned(self, m: LMember, now: float) -> bool:
        return self.permanent and self.state == LOBBY and not m.in_match and now - m.last_key >= IDLE_S - WARN_S

    def slow_check(self, now: float):
        """#118: a member that holds the match hostage is lost, as a stall ('slow'): for SLOW_S it was the sole
        lowest while every other member was blocked by it, at its window's limit (its highest at least the delay
        - 1 past the low member's, 1 at least: a machine sends frame f + delay only once it has run frame f), and
        the low member moved under SLOW_PACE of the pace. A browser tab in the background sends a frame a second
        or so and is never silent long enough for the stall rule. A room slow as a whole (slow machines,
        emulators slower than real time: the others not at their limit) loses nobody: the window starts again
        whenever another member is lowest, a tie, a member ahead that is not blocked, or the pace was fine over
        it. As the production relay's slowCheck"""
        active = [e for e in self.roster if not e.gone and not e.ended]
        if len(active) < 2:
            self.slow = None
            return
        low, top = min(e.highest for e in active), max(e.highest for e in active)
        lows = [e for e in active if e.highest == low]
        limit = max(1, self.host_delay - 1)      # (- 1: the others' answer to its last input on its way)
        blocked = all(x in lows or x.highest - low >= limit for x in active)
        if low >= top or len(lows) != 1 or not blocked:
            self.slow = None
            return
        e = lows[0]
        if self.slow is None or self.slow[0] is not e:
            self.slow = (e, now, low)
            return
        if now - self.slow[1] < SLOW_S:
            return
        if (low - self.slow[2]) * FRAME_S < SLOW_PACE * (now - self.slow[1]):
            self.slow = None
            self.lose(e, now, "stall", "slow")
        else:
            self.slow = (e, now, low)

    def tick(self, now: float):
        for m in list(self.members):            # silence: lobby members only
            if not m.in_match and now - m.last_seen >= SILENT_S:
                m.post({"op": "dropped", "slot": m.slot})
                m.post(None)
                self.remove(m, now)
        if self.state == CLOSED:
            return
        self.idle_members(now)
        if self.state == CLOSED:
            return
        for k in [k for k, t in self.blocks.items() if t <= now]:
            del self.blocks[k]                   # a removal's block is kept no longer than it runs
        if self.state in (RUNNING, ENDING):
            for e in self.roster:
                if e.paced and not e.gone and now - e.last_seen >= PACE_SILENT_S and any(f <= e.highest for f, _ in e.held):
                    self.release(e, force=True)
            self.gone_check(now)
            if self.state == RUNNING:
                self.slow_check(now)
        if self.state == LOBBY:
            if now - self.idle_from >= IDLE_S:
                trace(f"room {self.code}: idle, closed")
                self.close(now)
                return
            self.warned = now - self.idle_from >= IDLE_S - WARN_S
        self.refresh(now)

    def host_reset(self, now: float):
        """a permanent room's host time starts afresh: at the room's making, a host change, a match's end"""
        self.host_used, self.acc_at, self.pass_due = 0.0, now, None

    def host_count(self, now: float):
        """the host time runs only while 2 or more machines are in, in the lobby or a countdown (a cancelled
        start must not stop it), not in a match: fold in what ran, and go on counting or not from now (called
        at each event's refresh: the room changes only at events)"""
        want = self.permanent and self.state in (LOBBY, COUNTDOWN) and len(self.members) >= 2
        if self.counting:
            self.host_used += now - self.acc_at
        self.acc_at, self.counting = now, want

    def pass_host(self, now: float):
        """A permanent room's host passes the role on to the next in join order (and goes last itself, still a
        member) when its time, PERMANENT_HOST_S, is used up: counted only while 2 or more machines are in, in
        the lobby or a countdown (not while it is alone, nor in a match), from the room's making, its own becoming
        host or the last match's end; each machine it removes costs REMOVE_PENALTY_S of it. Not while a removal
        is armed, for PASS_HOLD_S at most from when the pass came due."""
        if not self.permanent or self.state != LOBBY:   # (never in a countdown: at its cancel, or its match resets)
            return
        host = self.host
        if len(self.members) < 2 or host is None or self.host_used < PERMANENT_HOST_S:
            return
        if self.pass_due is None:
            self.pass_due = now
        if host.armed and now - self.pass_due < PASS_HOLD_S:
            return
        self.members.remove(host)
        self.members.append(host)
        host.order, self.next_order = self.next_order, self.next_order + 1
        self.disarm_removal(host)
        host.cursor = CUR_MODE
        self.host_reset(now)
        self.note = f"{self.host.name} IS HOST NOW" if self.host.name else "MACHINE 1 IS HOST NOW"   # (its row is 1)
        trace(f"room {self.code}: its host's time is used up, slot {self.host.slot} is host now")

    def refresh(self, now: float):
        """the state's next moves, then each member's rows, then what the windows allow"""
        if self.state == CLOSED:
            return
        if self.permanent:                       # the host time: what ran since the last event, then a pass
            self.host_count(now)                 # (also right after a join: a host that removes each joiner at
            self.pass_host(now)                  # once still meets them here)
        self.step(now)
        if self.state == CLOSED:
            return
        if self.permanent:                       # (the state may have moved: a countdown cancelled by itself,
            self.host_count(now)                 # NOT ENOUGH PLAYERS, passes now, before the lobby is drawn)
            self.pass_host(now)
        for m in self.members:
            if m.hello and not m.in_match:
                m.want = self.module.rows(self, m, now)
                m.want_menu = self.module.menu(self, m)
                m.want_menu = (*m.want_menu, m.kack if m.want_menu[0] else 0)
                if m.drawing == 1:
                    m.drawing = 2                # (the change is in want: flush may complete it)
            m.flush(now)

    def list_rows(self) -> tuple:
        """its two lines in the list room: `ANNA  DM  2P  WAIT` (FULL: a permanent room), then its members, each
        by its name and machine, or the machine alone (`  ANNA ZX48  BOB MZ800  CPC`, see members_line)"""
        state = "FULL" if len(self.members) >= SLOTS else "PLAY" if self.state in PLAYING else "WAIT"
        line1 = clean(f"{self.alias or self.code}  {self.module.mode_short(self.mode)}  {self.all_players()}P  {state}").rstrip()
        return line1, members_line([(f"{m.name} " if m.name else "") + MACHINES.get(m.conn.platform, ("", "OTHER"))[1]
                                    for m in self.members])


def members_line(members: list) -> str:
    """the list room's second line: the members two spaces apart, as many whole ones as fit in 30 columns,
    and `n MORE` for the rest (`  ABCDEFGH MZ800  2 MORE`; the ports draw no `+`)"""
    members = [clean(x).strip() for x in members]
    for k in range(len(members), -1, -1):
        line = "  " + "  ".join(members[:k] + ([f"{len(members) - k} MORE"] if k < len(members) else []))
        if len(line) <= COLS:
            return line.rstrip()
    return ""


def to_lasting(room: Room, me: Member | None, ws: Conn, b: bytes, now: float):
    """the creator's HELLO, alone in a fresh classic room, makes it lasting"""
    if (b[0] != UP_HELLO or len(b) < 4 or me is None or me is not room.creator or room.running
            or room.spectators or list(room.members.values()) != [me]
            or rooms.get((room.game, room.code)) is not room):      # (a room the reaper removed stays gone)
        return None
    r = LastingRoom(room.game, room.build, room.code, room.nbytes, now)
    rooms[(room.game, room.code)] = r
    m = r.add(ws, now, reply=False)
    r.up(m, b, now)
    r.mode = b[3] & 1
    if len(b) >= 8:
        r.claim(b[4:8], ws.ip, now)
    trace(f"room {r.code}: lasting, mode {r.mode}, {m.local} local")
    r.refresh(now)
    return r, m


# ---- the list room ----

class Viewer(Peer):
    def __init__(self, conn: Conn, build: int, now: float):
        super().__init__(conn, now)
        self.build = build
        self.slot = 0
        self.snap: list[tuple[str, tuple]] = []      # (real code, its two lines) as last read
        self.snap_at = -1e9
        self.sel = 0                                  # the highlighted room's index
        self.go = False

    def sent_tag(self, tag: str, number: int):
        if tag == "go":
            self.quiet = True


class ListRoom:
    """LIST: the open lasting rooms of the viewer's game and build, 3 to a page, two lines each."""
    kind = "list"
    code = LIST_CODE
    PER_PAGE = 3

    def __init__(self, game: int):
        self.game = game
        self.viewers: list[Viewer] = []

    def add(self, conn: Conn, build: int, now: float) -> Viewer:
        v = Viewer(conn, build, now)
        self.viewers.append(v)
        v.post({"op": "room", "code": LIST_CODE, "slot": 0, "slots": SLOTS, "bytes": 4, "settings": ""})
        return v

    def remove(self, v: Viewer, now: float):
        if v in self.viewers:
            self.viewers.remove(v)
        if not self.viewers and list_rooms.get(self.game) is self:
            del list_rooms[self.game]

    def read(self, v: Viewer, now: float):
        """what the list shows: listed lasting rooms of the game and build, not full"""
        keep = v.snap[v.sel][0] if v.snap and v.sel < len(v.snap) else None
        perm = []                                # the permanent rooms first: empty (any build may make it), or its own build's
        for c in permanent_codes(self.game) if v.build == PERMANENT_BUILD else []:   # (the current version's only)
            r = rooms.get((self.game, c))
            if r is None or r.kind != "lasting" or r.state == CLOSED:
                perm.append((c, (clean(f"{c}  EMPTY").rstrip(), "  JOIN TO HOST")))
            elif r.build == v.build:
                perm.append((c, r.list_rows()))
        rs = sorted((r for r in rooms.values() if r.kind == "lasting" and r.state != CLOSED and r.game == self.game
                     and not r.permanent and r.build == v.build and r.listed and len(r.members) < SLOTS
                     and r.all_players() < 4), key=lambda r: r.number)
        v.snap = perm + [(r.code, r.list_rows()) for r in rs]
        v.snap_at = now
        codes = [c for c, _ in v.snap]
        if keep in codes:
            v.sel = codes.index(keep)
        v.sel = min(v.sel, max(0, len(v.snap) - 1))

    def rows(self, v: Viewer) -> list:
        n = len(v.snap)
        pages = max(1, math.ceil(n / self.PER_PAGE))
        page = v.sel // self.PER_PAGE
        R = [("", False)] * ROWS
        R[0] = (left_right("OPEN ROOMS", f"PAGE {page + 1} OF {pages}"), False)
        if not n:
            R[1] = (centre("NO OPEN ROOMS - HOST ONE"), False)
        for i in range(self.PER_PAGE):                   # two lines a room, both highlighted when it is chosen
            k = page * self.PER_PAGE + i
            if k < n:
                R[1 + 2 * i] = (v.snap[k][1][0], k == v.sel)
                R[2 + 2 * i] = (v.snap[k][1][1], k == v.sel)
        R[7] = (centre("SPACE JOIN  BREAK LEAVE"), False)
        return R

    def on_message(self, v: Viewer, msg: dict, now: float):
        v.last_seen = now
        if v.go:
            return                               # after GO nothing goes to it, not even a pong
        op = msg.get("op")
        if op == "msg":
            to, data = int(msg.get("to", -1)), str(msg.get("data", ""))
            if len(data) > 64:
                v.post({"op": "error", "code": E_PARAM, "text": "msg too long"})
                return
            if to != RELAY_ADDR:
                v.post({"op": "error", "code": E_PARAM, "text": "no messages in the list room"})
                return
            try:
                b = bytes.fromhex(data)
            except ValueError:
                return
            if not b:
                return
            if b[0] == UP_IDLE:
                v.post({"op": "pong"})
            elif b[0] == UP_HELLO and len(b) >= 3 and not v.hello:
                v.hello, v.version, v.local = True, min(b[1], LOBBY_VERSION), min(max(b[2], 1), 3)
                self.read(v, now)
            elif b[0] == UP_KEYS and len(b) >= 3:
                v.kseq = b[3] if len(b) > 3 else 0
                self.on_keys(v, b[1], b[2], now)
            elif b[0] == UP_BYE and bye_of(b):  # (logged only: docs/net-protocol.md, "Diagnostics")
                print(f'room {LIST_CODE}: BYE in the list room {v.conn.platform} "{ua_family(v.conn.ua)}" {bye_text(bye_of(b))}', flush=True)
        elif op == "ping":
            v.post({"op": "pong", "t": msg.get("t")})
        elif op in ("input", "hash", "ready"):
            pass
        else:
            v.post({"op": "error", "code": E_PARAM, "text": "unknown op"})
        self.refresh(v, now)

    def on_keys(self, v: Viewer, keys: int, count: int, now: float):
        v.ack(count, now)
        prev, v.keys = v.keys, keys
        edge = keys & ~prev
        if edge:
            v.kack = v.kseq
        if keys & K_BREAK:
            edge &= ~K_SPACE
        if keys:
            v.last_key = now
        if v.go or not edge:
            return
        n, per = len(v.snap), self.PER_PAGE
        if edge & K_UP and v.sel > 0:
            v.sel -= 1
        if edge & K_DOWN and v.sel < n - 1:
            v.sel += 1
        if edge & K_LEFT and v.sel >= per:
            v.sel = (v.sel // per - 1) * per
        if edge & K_RIGHT and (v.sel // per + 1) * per < n:
            v.sel = (v.sel // per + 1) * per
        if edge & K_SPACE and n:
            code = v.snap[v.sel][0]
            v.go = True
            v.queue(bytes([DN_GO]) + code.encode(), "go")
            trace(f"list {self.game:#x}: GO {code}")

    def refresh(self, v: Viewer, now: float):
        if v.hello and not v.go:
            v.want = self.rows(v)
            page = v.sel // self.PER_PAGE            # MENU: the page's rooms, two rows each
            first = sum(2 << 2 * i for i in range(self.PER_PAGE) if page * self.PER_PAGE + i < len(v.snap))
            v.want_menu = (first, first | first << 1, v.kack if first else 0)
        v.flush(now)

    def tick(self, now: float):
        for v in list(self.viewers):
            if now - v.last_seen >= SILENT_S:
                v.post({"op": "dropped", "slot": 0})
            elif now - v.last_key >= IDLE_S:
                v.post({"op": "dropped", "slot": -1, "reason": "idle"})
            else:
                if v.hello and not v.go and now - v.snap_at >= LIST_S:
                    self.read(v, now)
                self.refresh(v, now)
                continue
            v.post(None)
            self.remove(v, now)


list_rooms: dict[int, ListRoom] = {}


async def ticker():
    """the reference relay's clock: every TICK_S the lasting rooms' and the list rooms' timers"""
    while True:
        await asyncio.sleep(TICK_S)
        now = time.monotonic()
        for r in list(rooms.values()):
            if r.kind == "lasting":
                try:
                    r.tick(now)
                except Exception:
                    traceback.print_exc()
        for lr in list(list_rooms.values()):
            try:
                lr.tick(now)
            except Exception:
                traceback.print_exc()


async def session(ws: Conn):
    room: Room | LastingRoom | ListRoom | None = None
    me = None
    close: dict | None = None                    # how the connection ended ({code, reason}); None: a leave, TCP's
                                                 # end, or the relay's own close

    def hello_due():
        """#117/#121: no create or join, or a lasting room's member without HELLO, HELLO_S after it connected:
        closed with 1008"""
        if ws.closed:
            return
        if room is None:
            trace("a connection without create or join in time: closed")
            ws.close_code = 1008
            asyncio.get_running_loop().create_task(ws.close())
        elif isinstance(room, LastingRoom) and isinstance(me, LMember) and not me.hello and me in room.members:
            trace(f"room {room.code}: slot {me.slot} without HELLO in time: closed")
            me.post({"op": "dropped", "slot": me.slot, "reason": "no hello"})
            room.remove(me, time.monotonic(), {"code": 1008, "reason": "no hello"})
            ws.close_code = 1008
            ws.post(None)
    timer = asyncio.get_running_loop().call_later(HELLO_S, hello_due)
    try:
        while True:
            text = await ws.recv()
            # #117: every message counts against the budget, a bad one too, but the heartbeat IDLE (the production
            # relay's runtime answers that exact line itself, outside the budget)
            if text != IDLE_LINE and not ws.within_budget(time.monotonic()):   # past it: closed with 1008
                print(f"a connection past its message budget ({ws.platform}, room {room.code if room else '-'}): closed", flush=True)
                close, ws.close_code = {"code": 1008, "reason": "too many messages"}, 1008
                if isinstance(me, LMember):
                    me.post({"op": "dropped", "slot": me.slot, "reason": "too many messages"})
                break
            try:
                msg = json.loads(text)
            except json.JSONDecodeError:
                await err(ws, E_PARAM, "bad json")
                continue
            op = msg.get("op")
            if TIMING:
                TIMING.write(json.dumps({"t": round(time.monotonic(), 6), "room": room.code if room else None,
                                         "slot": me.slot if me else None, "op": op, "frame": msg.get("frame"),
                                         "data": msg.get("data") if op == "msg" else None}) + "\n")
            if TRACE and op not in ("input", "hash"): print(f"[{time.strftime('%H:%M:%S')}] slot={me.slot if me else None} {msg}", flush=True)
            elif TRACE and op == "input" and int(msg.get("frame", -1)) < 12: print(f"[{time.strftime('%H:%M:%S')}] slot={me.slot if me else None} {msg}", flush=True)

            if room is not None and room.kind != "classic":       # a lasting room or the list room
                if op == "leave":
                    break
                if op in ("create", "join"):
                    ws.post({"op": "error", "code": E_PARAM, "text": "already in a room"})
                    continue
                try:
                    room.on_message(me, msg, time.monotonic())
                except Exception:
                    traceback.print_exc()
                continue

            if op == "create":
                if room:
                    await err(ws, E_PARAM, "already in a room")
                    continue
                game, build = int(msg.get("game", 0)), int(msg.get("build", 0))
                slots, nbytes = int(msg.get("slots", 4)), int(msg.get("bytes", 1))
                if not (1 <= slots <= 4 and 1 <= nbytes <= 4):
                    await err(ws, E_PARAM, "slots 1..4, bytes 1..4")
                    continue
                if create_limit.over(ws.ip, time.monotonic()):   # #117: creates per address
                    await err(ws, E_ROOM, "too many rooms")
                    break
                code = new_code(game)
                room = Room(game, build, slots, nbytes, str(msg.get("settings", "")), code)
                rooms[(game, code)] = room
                me = Member(ws, 0)
                room.members[0] = me
                room.creator = me
                await ws.send(json.dumps({"op": "room", "code": code, "slot": 0, "slots": slots, "bytes": nbytes, "settings": room.settings}))
                await room.broadcast({"op": "members", "count": 1, "ready": 0})

            elif op == "join":
                if room:
                    await err(ws, E_PARAM, "already in a room")
                    continue
                game, build, code = int(msg.get("game", 0)), int(msg.get("build", 0)), str(msg.get("code", "")).upper()
                now = time.monotonic()
                if code == LIST_CODE:                              # the list room: any build, filtered by it
                    room = list_rooms.setdefault(game, ListRoom(game))
                    me = room.add(ws, build, now)
                    continue
                if reserved(code):                                 # never a room; not a failed join
                    await err(ws, E_ROOM, "reserved code")
                    continue
                if join_limit.blocked(ws.ip, now):                 # before any lookup: the same answer for any
                    await err(ws, E_ROOM, "too many unknown codes")  # code, real or not (not counted)
                    continue
                r = find_room(game, code)
                if permanent(game, code) and build != PERMANENT_BUILD:   # the current version only, empty or not
                    await err(ws, E_BUILD, "build mismatch")
                    continue
                if not r and permanent(game, code):               # an empty permanent room: the joiner makes it
                    r = LastingRoom(game, build, code, 4, now)
                    rooms[(game, code)] = r
                    trace(f"room {code}: permanent, made by a join")
                if not r:
                    join_limit.fail(ws.ip, now)
                    print(f"join refused: game={game:#x} build={build:#x} code={code!r} known={[k for k in rooms]}", flush=True)
                    await err(ws, E_ROOM, "room unknown")
                    continue
                if r.build != build:
                    await err(ws, E_BUILD, "build mismatch")
                    continue
                if r.kind == "lasting":
                    if r.blocked(ws.ip, now):                      # removed by its host lately: as full
                        await err(ws, E_ROOM, "removed by the host")
                        continue
                    if len(r.members) >= SLOTS:
                        await err(ws, E_ROOM, "room full")
                        continue
                    room, me = r, r.add(ws, now)
                    r.refresh(now)
                    continue
                if len(r.members) >= r.slots or r.running:
                    r.spectators.append(ws)
                    room = r
                    await ws.send(json.dumps({"op": "room", "code": code, "slot": -1, "slots": r.slots, "bytes": r.nbytes, "settings": r.settings, "spectator": True}))
                    continue
                slot = min(s for s in range(r.slots) if s not in r.members)
                me = Member(ws, slot)
                r.members[slot] = me
                room = r
                room.touch()
                await ws.send(json.dumps({"op": "room", "code": code, "slot": slot, "slots": r.slots, "bytes": r.nbytes, "settings": r.settings}))
                await room.broadcast({"op": "members", "count": len(room.members), "ready": room.ready_mask()})

            elif room is None:
                await err(ws, E_NOROOM, "not in a room")

            elif op == "ready":
                if me is None:
                    await err(ws, E_PARAM, "spectator")
                    continue
                me.ready = bool(msg.get("ready", 1))
                room.touch()
                await room.broadcast({"op": "members", "count": len(room.members), "ready": room.ready_mask()})
                # every member present is ready (the game decides when the room is
                # full: BomberNet's host readies last, once every seat is taken)
                if not room.running and all(m.ready for m in room.members.values()):
                    room.running = True
                    room.seed = random.randint(1, 0xFFFF)
                    room.inputs.clear(); room.hashes.clear()
                    # mask: the slots taking part (a frame is complete when they all sent input)
                    await room.broadcast({"op": "start", "seed": room.seed, "frame": 0, "mask": sum(1 << s for s in room.members)})

            elif op == "input":
                if me is None or not room.running:
                    await err(ws, E_NOROOM, "not running")
                    continue
                frame, data = int(msg.get("frame", -1)), str(msg.get("data", ""))
                if frame < 0 or len(data) != 2 * room.nbytes:
                    await err(ws, E_PARAM, "bad input")
                    continue
                room.touch()
                room.inputs.setdefault(frame, {})[me.slot] = data
                room.trim()
                await room.broadcast({"op": "input", "frame": frame, "slot": me.slot, "data": data}, exclude=ws)

            elif op == "hash":
                if me is None:
                    continue
                frame, h = int(msg.get("frame", -1)), int(msg.get("hash", 0)) & 0xFFFF
                room.touch()
                hs = room.hashes.setdefault(frame, {})
                hs[me.slot] = h
                if len(set(hs.values())) > 1:
                    await room.broadcast({"op": "desync", "frame": frame})

            elif op == "msg":
                to, data = int(msg.get("to", -1)), str(msg.get("data", ""))
                if len(data) > 64:
                    await err(ws, E_PARAM, "msg too long")
                    continue
                room.touch()
                if to == RELAY_ADDR:                               # to the relay: HELLO makes the room lasting
                    try:
                        b = bytes.fromhex(data)
                    except ValueError:
                        b = b""
                    got = to_lasting(room, me, ws, b, time.monotonic()) if b else None
                    if got:
                        room, me = got
                    continue
                out = {"op": "msg", "from": me.slot if me else -1, "data": data}
                if to < 0:
                    await room.broadcast(out, exclude=ws)
                elif to in room.members:
                    await room.members[to].ws.send(json.dumps(out))

            elif op == "leave":
                break

            elif op == "ping":
                await ws.send(json.dumps({"op": "pong", "t": msg.get("t")}))

            else:
                await err(ws, E_PARAM, "unknown op")
    except WebSocketDisconnect as d:
        close = {"code": d.code, "reason": getattr(d, "reason", "") or ""}
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    finally:
        timer.cancel()
        if room is not None and room.kind != "classic":
            try:
                room.remove(me, time.monotonic(), close) if isinstance(room, LastingRoom) else room.remove(me, time.monotonic())
            except Exception:
                traceback.print_exc()
            if ws.queue is None:
                ws.closed = True
            else:
                ws.post(None)                    # the queued messages still go, then it closes
        elif room:
            if me is not None and room.members.get(me.slot) is me:
                if TRACE: print(f"[{time.strftime('%H:%M:%S')}] slot={me.slot} session ended -> dropped", flush=True)
                del room.members[me.slot]
                await room.broadcast({"op": "dropped", "slot": me.slot})
                if room.running:
                    room.running = False
            elif ws in room.spectators:
                room.spectators.remove(ws)
            if not room.members and not room.spectators:
                rooms.pop((room.game, room.code), None)
        if ws.close_code != 1000:                # (past a limit: closed with its code now, what is queued dropped)
            ws.closed = True
            await ws.close()
