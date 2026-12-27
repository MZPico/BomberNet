# BomberNet in the browser: WebAssembly

The game itself compiled to WebAssembly, with no emulated MZ-800 under it.
The play page on mzpico.com runs the MZ-800 build in an emulator
(mz800emu in WebAssembly); that emulator is paced by the browser's audio
callback and runs on the main thread, so it moves in bursts and stalls with
the page (docs/net-timing.md: the play page answered 300 to 700 ms late
while a browser warmed up). Compiled directly, the game runs its 60 ms
frames from the browser's clock and talks to the relay over the page's own
WebSocket.

## Steps

0. **Toolchain and replay**: Emscripten; the core and a platform layer;
   every recording replayed in Node.js with every state hash checked.
   Done, see below.
1. **The page**: the canvas, keys, gamepads, sound; the title, the menu,
   a local game. Done, see below.
2. **The network**: `ws.h` over the browser's WebSocket; two browsers in a
   match; cross-play with the other machines. Done, see below.
3. **On the site**: a page on staging.mzpico.com next to the emulated one,
   touch controls for phones. Done on staging, see below; production when
   it is reviewed.
4. Optional: rollback (local prediction) in the browser, where the CPU has
   room for it.

## Design

**Toolchain.** Emscripten 6.0.8 from `~/src/emsdk` (`tools/build_web.py`;
`EMSDK` to use another). `-O2`, 32-bit int, little-endian; the state hash
field by field (`PLAT_HASH_PORTABLE`), as on every port that is not a Z80.
The output: `build/web/bombernet.html`, `.js` (14 KB), `.wasm` (74 KB).

**The main loop.** The core's main never returns and waits in loops:
`plat_frame_sync`, `plat_delay`, and the network's own polling. A browser
must get its turn, or nothing is drawn and no message arrives. Emscripten's
Asyncify turns each wait into a yield (`emscripten_sleep`): the frame sync
sleeps until the next 60 ms mark of `emscripten_get_now()`, and `ws_poll`
yields whenever no message waits (the core's lockstep wait polls in a loop).
The core's `main` is compiled as `bomber_main` (it returns `void`); the
platform's `main` calls it.

**Screen.** The 40 x 25 cells of 8 x 8 with the Amiga's tables
(`c/platform/amiga/tables.c`: the MZ's glyphs and its 16 colours), as on the
ST and the PC; changed cells are written into a 320 x 200 RGBA buffer, and
the page puts it on its canvas once a frame (`Module.bombernetPresent`),
scaled with `image-rendering: pixelated`.

**Keys.** The page maps `KeyboardEvent.code` to small numbers
(`Module._web_key`): the cursor keys, SPACE, RETURN, ESC, BACKSPACE,
DELETE, the letters. Key set A is the cursor keys and SPACE (RETURN when
another player has key set B), key set B W A S D and E, as on the PC.
**Gamepads**: the Gamepad API, polled once a frame (`Module._web_pad`): the
d-pad or the left stick, any face button fires; the first one seen makes
the JOYSTICK row offer GAMEPAD.

**Sound.** A square wave of 1108400 / ratio Hz (the MZ's 8253) through Web
Audio, for len * 0.93 ms; the audio context starts with the first key press
(browsers allow sound only after a user gesture). The SOUND button next
to FULL mutes it; the choice is kept in the browser (localStorage).

**Run-ahead** (docs/rollback-plan.md): in a match the page shows its own
player ahead of the agreed frame, by a lead that grows with the frame's
spare time up to the input delay: at the full lead the player's keys act
at once, with a smaller lead after the delay's remainder. The other
players are guessed standing until their keys arrive: they are shown as
late as in lockstep, never ahead and stepped back. `?runahead=0` keeps it
in plain lockstep.

**The network.** `c/platform/web/ws_web.c` is `ws.h` over the page's
WebSocket; `common/netdev_soft.c` runs on it unchanged, with binary input
lines. The relay: `?relay=ws://host:port` on the page,
else on an https page its own origin (`wss://<host>/net`: mzpico.com and
staging serve the relay there), else the game's built-in address.

**For the tests**, the page exports `web_state()` (the state as the other
machines' test logs give it) and `web_poke()` (the menu, the room code), and
with `?trace=1` keeps every 16th frame's hash and map.

## Step 0: the replays

`tools/web_test.py` builds each recording into a Node.js build
(`tools/build_web.py --test`: the recording compiled in, the keys fed from
it, every frame's hash checked) and runs it:

| Recording | Frames | Mismatches |
|---|---|---|
| coop1 | 299 | 0 |
| coop2-score | 2996 | 0 |
| coop2s | 319 | 0 |
| coop4 | 499 | 0 |
| dm2 | 499 | 0 |
| dm2s | 319 | 0 |
| dm4 | 499 | 0 |

## Step 1: the page

In Chromium (`tools/webpage.py`, the DevTools protocol, on the invisible X
display): the title, the menu by the keys (PLAYERS 2: key sets A and B),
a 2-player co-op game drawn and moving.

## Step 2: the network

`tools/web_match.py`: two tabs through the local relay; the joiner types
the room code as a player would. `tools/crossplay.py` has a `web` machine
(the tab driven through the same hooks).

Results (0 mismatches in all; the local relay unless said):

| Match | Delay | Result |
|---|---|---|
| browser - browser (two tabs) | 1 / 1 | 665 frames, 16.5 frames a second |
| browser host - Spectrum | 2 / 1 | fields identical |
| MZ-800 host - browser | 1 / 1 | fields identical |
| browser host - PC | 2 / 2 | fields identical |
| ST host - browser | 1 / 1 | fields identical |
| browser host - C64 | 4 / 4 (stock VICE's slow WiC64) | fields identical |
| Amiga host - browser | 1 / 1 | fields identical |
| browser - browser on staging (its own relay, wss, from the test machine) | 1 / 1 | 639 frames, 16.0 frames a second |

The emulated play page got 2 on the same path to the relay (docs/net-timing.md).

## Step 3: on the site

In mz-catalog `site/public/bombernet/` (`index.html`, `bombernet.js`,
`bombernet.wasm`; `_headers`: five minutes' caching, no cross-origin
isolation needed), at https://staging.mzpico.com/bombernet/ for now. On an
https page the game uses the site's own relay (`wss://<host>/net`), so it
meets everybody on that site's relay: the emulated play page there and any
machine set to that relay.

**Joining from the site** (#47): `?join=ABCD` shows "Join room ABCD?" over
the game (in `?lang=cs|de|ja` if given, else English); only a person's click
on its Join (a trusted event with user activation) goes on, so a crawler or a
link preview that runs the page reaches no relay. Then the page goes into
that room as a player would get there: the page sets NETWORK to JOIN
(`web_poke`), presses SPACE, types the code and presses SPACE (`web_key`).
The game is unchanged. The parameter leaves the address once the join has
started, so a reload or the back button does not join again; a game not on
its title within 90 s says on the page that the join was not made. The page
carries its `BUILD_ID` (`<meta name="bombernet-build">`, written by
`tools/build_web.py`), which mz-catalog's validate compares with the title's
`rooms.build`. mzpico.com's BomberNet
page lists the open rooms (GET `/net/rooms`) with a Join button for each,
and Copy link: the same address, for a friend.

**Inviting** (#170): while a room's lobby is on the screen the page shows
INVITE (top left; `web_state`'s `room`, the code as the lobby's row 0 names
it). It gives the page's own address with `?join=`, and its `&lang=` and
`&relay=` if it has them: in the share sheet on a touch screen whose browser
has one, else on the clipboard, else in a box to copy by hand. It works for
a private room (LISTED NO) too, so the button says that anyone with the link
can join. Not in a match: a page left for a chat would forfeit it after 5 s.
Not on a page opened from a file, which has no address to give.
A host leaves the tab to send the link, and a browser slows a hidden tab's
timers to one a second, later one a minute; the relay drops a machine silent
for 30 s. So in a room the game's waits go through a Web Worker's timers
while the tab is hidden (`setTimeout` in shell.html). A phone may suspend
the whole page: nothing on the page can help there.
The code is the chosen one (ANNA) where there is one: once that room is
closed, an old link leads to whoever hosts ANNA next.
A room gone or full by the time the link is used: the game says ROOM NOT
FOUND OR FULL, and the page offers PLAY, the room that is always open
(`web_state`'s `gone`). The link's preview in a chat (the `og:` tags) names
no room and no player; it is in English, as the page is one file for all
languages. `tools/web_invite.py` tests all this.

**Touch controls** (on a touch screen, or `?touch=1`): a d-pad, BOMB (SPACE,
and RETURN too: key set A fires with RETURN when two players share the
keyboard), BREAK (ESC: the game's prompts say BREAK, the MZ's key; small, in
the top corner above BOMB with a gap: beside it, it was hit by mistake) and ABC,
which opens the phone's keyboard for a room code (each letter a key tap;
RETURN fires). Pointer events: one button per finger, held while pressed.
The canvas leaves room below it for them; under 440 px wide they are
smaller (all four fit at 360). Tested in Chromium at 360, 375 and 414 px
with touch emulation: the game started, the d-pad moving player 1 each way
(read from `web_state`), BOMB dropping one.

**Sideways and fullscreen.** On a touch screen held sideways the game is as
large as the screen allows and the controls lie over it, see-through: the
d-pad bottom left, BOMB bottom right, BREAK top right, ABC top left, clear
of the notch (`env(safe-area-inset-*)`, `viewport-fit=cover`). FULL (top
right): the browser's fullscreen where a page may have it, landscape then
locked where the browser allows (Android); an iPhone's Safari gives pages
none, so there the page fills the viewport instead. Tested in Chromium at
844 x 390 with touch: the game started, the d-pad moving player 1, FULL on
and EXIT shown.

**The press that starts a game** dropped a bomb at once: the title reads
the keys itself and the game's input only from its first frame, and here
the switch is instant, so the key is still down (on the MZ the map takes
long enough). A fire key down when a game starts is ignored until it is
released (`fire_held` in plat_web.c).

The emulated play page's own touch layout for BomberNet (mz-catalog
`titles/bombernet/meta.yaml`) had BOMB and E (key set B's fire, useless
there) and no BREAK: now BOMB (Space), and BREAK (Escape, which mz800emu
maps to the MZ's BREAK) as an extra button, which that page puts in the
top-left corner, away from BOMB.

**Not done**: the game does not show the delay it settles on. In a network match a
tab hidden for 5 s gives up as BREAK does (`plat_break`, #118): a forfeit, the
others play on (not in the lobby or a local game; `tools/web_match.py` with
`HIDE=1` tests it).
