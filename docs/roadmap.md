# Roadmap

What comes after 0.3.0, in order. Each step lists its tasks and when it is
done; tick tasks off as they land and add the pull request. When a step's
plan changes, change it here first. Started 12 December 2026.

Status: `[ ]` to do, `[~]` under way, `[x]` done.

## 1. Release 0.3.1 and find testers

Main has 18 commits beyond 0.3.0, among them a fix for real hardware:
the MZ-800's joysticks read nothing in 0.3.0 (1df918b).

- [ ] A GitHub issue form for test reports: machine, network device, what
      the NETWORK row shows, how far it got (room, match), any message
- [ ] The relay knows the Next: `zx-spectrum-next` in `PLATFORMS`
      (mz-catalog `workers/site/net.js`); staging, then production
- [ ] The catalog's Next card, with the eLeMeNt's, marked experimental
- [ ] Release 0.3.1: the MZ-800 joysticks, the silence timeout (#21),
      the Next and the eLeMeNt (experimental), the ST on 512 KB, the setup
      guides
- [ ] Calls for testers: the release notes, oldcomp.cz, the Next's forum
      and Discord (Next and eLeMeNt owners)
- [ ] The real-time emulator checks required in CI (29 of the last 30
      nightly runs passed; the failure was Launchpad's outage): a
      branch-protection change, the owner's

Done when 0.3.1 is out and the calls are posted.

## 2. The Spectrum's responsiveness

Reported: the game feels sluggish on a Spectrum. What we know:

- tools/zxemu.py does not emulate contended memory, so its frame times
  (median 13.5 ms, worst 50 ms of the 60 ms frame) are better than a real
  Spectrum's; code and screen below 8000h run slower there, and a frame
  that runs over takes two
- the keys are read once per game frame (60 ms); a press between two
  reads is lost
- the game moves 16.7 steps a second, a whole cell at a time, like the
  MZ-800 original
- in a network match the input delay adds 60 to 180 ms, and the 48K as
  host keeps the lobby's delay

Open question: local or network play, which machine, which device?

- [ ] Measure in FuseX (contended memory): late frames per minute in a
      replay, 48K and 128K
- [ ] Measure the time from a key press to the screen, local and network
- [ ] Key presses held between frame reads (all platforms)
- [ ] Then what the measurements show: hot code above 8000h, a faster
      flush, the delay

Done when the late frames and the key-to-screen time are measured on a
contended Spectrum and the fixes are in.

## 3. Memory headroom

Left below FEA0h: 128 bytes on the 48K, 7 on the 128K. The 48K's 41 KB:
32 KB code (10.5 KB title, menu, lobby and match flow in `bomber.c`;
4.7 KB the network device; about 8 KB players, enemies, bombs, map),
4 KB data, 4.7 KB variables (3 KB screen buffers).

- [ ] zsdcc instead of sccz80 for the Z80 builds: size, speed, and every
      recording replaying with equal hashes
- [ ] 48K: buffers in the printer buffer (5B00h-5BFFh) and the loader's
      area (5CCBh-5DBFh), about 400 bytes
- [ ] 128K and Next: the menu and lobby code in RAM banks 1, 3 and 4, as
      bank 6 holds the network driver (48 KB unused today)
- [ ] The rule from here on: every gameplay feature on every machine;
      extras switched on per platform where memory allows

Done when the 48K and the 128K each have room for step 4's client side.

## 4. Lasting rooms

A match starts from its seed and settings, so another match in the same
room is another start; the relay keeps the members between starts.

Relay:
- [ ] After a match the room goes back to its lobby; scores kept across
      matches
- [ ] Players join and leave between matches
- [ ] The host starts the match when two or more are in: whoever is there
      plays, with their machines' local players
- [ ] A player lost mid-match: the relay fills their slot with a "gone"
      marker from a given frame on; every machine sees it in the same frame,
      the others play on
- [ ] The lobby driven by the relay: it sends the lobby's lines (members,
      scores, who starts), the machine draws them and sends keys; the
      lobby's features change without new builds

Machines:
- [ ] The lobby screen drawing the relay's lines, the keys sent back
- [ ] The "gone" marker: that player dies or stands still
- [ ] Back to the lobby after a match instead of the title

mzpico.com:
- [ ] The open rooms on the BomberNet page: code, host's machine, players,
      state; join in the browser (one registry object beside the rooms'
      Durable Objects, within the free tier)
- [ ] Later: rooms with a fixed name (a meetup's), watching a match in the
      browser

Not planned: joining a match under way (an 8-bit machine would need the
whole game state sent to it).

Done when a room on mzpico.com plays several matches in a row, with
players coming and going, on the 48K, the MZ-800 and the browser.

## 5. Computer players

- [ ] Bots for empty seats, inside the lockstep (every machine computes
      the same moves; a new build id)
- [ ] Small enough for the 48K after step 3

## 6. Run-ahead on the Next and the eLeMeNt

After real-hardware reports (step 1). The plan: an 8 KB page at
2000h-3FFFh (the Next's MMU1; the eLeMeNt's URAM with a RAM copy of the
ROM's lower 8 KB), a separate tape, the CPU at 28 MHz (Next) or 14-20 MHz
(eLeMeNt), the idle time from the raster line. Details:
`port-zx-next.md`, `rollback-plan.md`.

- [ ] zxemu: the Next's MMU and speed, the eLeMeNt's URAM paging
- [ ] The page, the fast tape, the speed, the raster idle
- [ ] Tested in zxemu and on the ZEsarUX bench

## 7. A new platform

- [ ] Apple II with an Uthernet II (40 x 24 text; AppleWin, MAME) or the
      BBC Micro with an ESP8266 board (Mode 7's 40 x 25): whichever has a
      tester
- MSX after these: a large scene, but its network devices are hard to
  emulate and the field needs a 32-column workaround

## 8. Later

- New content (power-ups, deathmatch maps), when players ask: each
  changes the simulation on every platform and costs the 48K bytes
- The Atari XL's network in the background: waiting for FujiNet feedback
