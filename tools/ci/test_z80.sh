#!/bin/bash
# The Spectrum and the CPC in the Python emulators (test.yml's z80 job; locally the same):
#   tools/ci/test_z80.sh build [this] [v031]  the builds it plays (z88dk in Docker, tools/ci/z88dk), side by side: this
#                                             tree's build/zx, build/zx128, build/cpc; v0.3.1's build/v031/build/zx
#   tools/ci/test_z80.sh [par.py options]     every test, side by side (tools/ci/par.py: -j N, --shard I/N, --only REGEX);
#                                             each match with a relay of its own (tools/ci/with_relay.sh)
# Needs build/venv with relay/requirements.txt and the emulators (zx, z80, numpy, pillow; versions: toolchains.env),
# and a C compiler: every run builds the host simulators first (c/build/sim, c/build/sim_ra: the pred_ tasks).
# The list: the longest first (seconds on a CI runner, alone, in the comments). Each task's time limit: 240 s (PAR_TIMEOUT;
# the longest seen 82); with the job's setup (about 120 s) short of test.yml's timeout-minutes (15), its PAR_END beyond.
set -e
cd "$(dirname "$0")/../.."
if [ "$1" = build ]; then                                  # build [this] [v031]: these only (CI: what its cache lacks)
  shift; [ $# -gt 0 ] || set -- this v031
  export PATH="$PWD/tools/ci/z88dk:$PATH"
  t=()
  for w in "$@"; do
    case "$w" in
      this) t+=(zx:build/zx zx128:build/zx128 cpc:build/cpc) ;;
      v031) [ -d build/v031/c ] || git worktree add -f -q build/v031 v0.3.1; t+=(zx:build/v031/build/zx) ;;
    esac
  done
  exec tools/ci/build_z80.sh "${t[@]}"
fi
PY=build/venv/bin/python
R=tools/ci/with_relay.sh                                   # the relay as it ships
RJ="tools/ci/with_relay.sh RELAY_DELAY=2"                  # the joystick runs
RR="tools/ci/with_relay.sh RELAY_COUNTDOWN_S=2"            # the lasting room's runs: a short countdown
# a link gone silent: WebSocket pings 5 minutes apart, as the emulators run slower than real time, and the
# default (a ping every 20 s, 20 s to answer) hangs up on the silent machine before its 10 s (emulated) run out
RC="tools/ci/with_relay.sh --ws-ping-interval 300 --ws-ping-timeout 300"
L="$PY tools/lockstep_zx.py"
N128="A_BUILD=build/zx128 B_BUILD=build/zx128"
P4="PLAYERS=4 LOCAL_A=2 LOCAL_B=2 KEYS=tests/recordings/dm4.bnr"
export PAR_TIMEOUT=${PAR_TIMEOUT:-240}
# the host simulators that redo the prediction's calls (the pred_ tasks, tools/ci/predcheck.sh): a lockstep machine's
# and a run-ahead one's
tools/build_host.sh > /dev/null && tools/build_host.sh -DPLAT_RUNAHEAD -o build/sim_ra > /dev/null || { echo "the host simulators did not build"; exit 1; }
PD=tools/ci/predcheck.sh
exec python3 tools/ci/par.py --port "${Z80_PORT:-21000}" "$@" - <<EOF
# co-op: a stage's end, its bonus count, under the run-ahead (66)
ra_coop: $R -- env MODE=0 CLEAR_AT=60 A_BUILD=build/zx128 B_BUILD=build/zx A_NEXT=1 QUIET=1 LEAD_MIN=2 $L 900
# a link gone silent mid-match, 48K, 128K and Next: A ends with CONNECTION LOST in about 10 s, its players gone
# on the others, who play on (42, 35, 36, 35, 9; the co-op one 21: a stage cleared, its bonus count, marks nobody)
cut_4machines: $RC -- env CUT_AT=200 MACHINES=4 QUIET=1 $L 600
cut_128k_next: $RC -- env CUT_AT=200 $N128 A_NEXT=1 B_NEXT=1 QUIET=1 $L 600
cut_128k: $RC -- env CUT_AT=200 $N128 QUIET=1 $L 600
cut_48k: $RC -- env CUT_AT=200 QUIET=1 $L 600
cut_coop: $RC -- env MODE=0 CLEAR_AT=60 CUT_AT=300 QUIET=1 $L 900
cut_start: $RC -- env CUT_START=1 QUIET=1 $L
# the 128K build on a Next with its ESP (36, 35, 22, 19, 19, 16; at 60 Hz, at 60 Hz at 3.5 MHz)
match_128k_4p: $R -- env $N128 $P4 QUIET=1 STACK_MIN=100 $L 600
next_60hz_4p: $R -- env NEXT_HZ=60 $N128 A_NEXT=1 B_NEXT=1 $P4 QUIET=1 STACK_MIN=100 $L 600
next_4p: $R -- env $N128 A_NEXT=1 B_NEXT=1 $P4 QUIET=1 STACK_MIN=100 $L 600
next_60hz_3mhz: $R -- env NEXT_HZ=60 A_BUILD=build/zx128 B_BUILD=build/zx A_NEXT=1 NEXT_NO_TURBO=1 QUIET=1 LEAD_MAX=0 CAP_MAX=0 $L 200
next_hdmi: $R -- env $N128 A_NEXT=1 B_NEXT=1 NEXT_TIMING=7 QUIET=1 $L 200
next_b: $R -- env $N128 B_NEXT=1 QUIET=1 $L 200
next_vs_48k: $R -- env A_BUILD=build/zx128 B_BUILD=build/zx QUIET=1 A_NEXT=1 $L 200
# the run-ahead on the Next and the eLeMeNt at turbo against 48K lockstep machines, none on a plain 128K (an MB03+'s)
# (28, 27, 20, 12, 10, 10)
ra_element_4p: $R -- env A_BUILD=build/zx128 B_BUILD=build/zx $P4 QUIET=1 LEAD_MIN=2 LATE_MAX=2 $L 600
ra_next_4p: $R -- env A_BUILD=build/zx128 B_BUILD=build/zx A_NEXT=1 $P4 QUIET=1 LEAD_MIN=2 LATE_MAX=2 $L 600
ra_next_vs_mb03: $R -- env $N128 A_NEXT=1 B_MB03=1 QUIET=1 $L 300
ra_mb03: $R -- env A_BUILD=build/zx128 B_BUILD=build/zx A_MB03=1 QUIET=1 LEAD_MAX=0 $L 300
ra_next_no_turbo: $R -- env A_BUILD=build/zx128 B_BUILD=build/zx A_NEXT=1 NEXT_NO_TURBO=1 QUIET=1 LEAD_MAX=0 CAP_MAX=0 $L 200
ra_element_no_speed: $R -- env A_BUILD=build/zx128 B_BUILD=build/zx ELEMENT_NO_SPEED=1 QUIET=1 LEAD_MAX=0 CAP_MAX=0 $L 200
# a Kempston or Fuller joystick in a match with a slower machine, whose wait makes nearly every frame late: every move
# seen, fire held one press, and none from a port without its interface (30, 25, 25, 25, 20, 20); the delay fixed, the
# runner's speed left out of it
joy_next: $RJ -- env $N128 A_NEXT=1 B_MB03=1 B_SLOW=8 JOY=KEMPSTON KEYLAG=20 QUIET=1 $L
joy_48k: $RJ -- env B_SLOW=8 JOY=KEMPSTON KEYLAG=20 QUIET=1 $L
joy_fuller: $RJ -- env B_SLOW=8 JOY=FULLER KEYLAG=20 QUIET=1 $L
joy_fire: $RJ -- env $N128 A_NEXT=1 B_MB03=1 B_SLOW=8 JOY=FIRE QUIET=1 $L 200
joy_float: $RJ -- env B_SLOW=8 JOY=FLOAT QUIET=1 $L 200
joy_float_fuller: $RJ -- env $N128 A_NEXT=1 B_MB03=1 B_SLOW=8 JOY=FLOATFULLER QUIET=1 $L 200
# a key's step on the screen before the wait for a slower machine, not after it (core/netplay.c own_first) (30, 25)
first_next: $RJ -- env $N128 A_NEXT=1 B_MB03=1 B_SLOW=8 KEYLAG=20 READ_MAX=30 QUIET=1 $L
first_48k: $RJ -- env B_SLOW=8 KEYLAG=20 READ_MAX=30 QUIET=1 $L
# our own bomb's drop pose on the screen as its key is read, not when its frame is agreed (core/player.c own_drop), and
# long enough to see: a Next that waits a moment for a 48K showed it for 6 ms (65, 55)
drop_next: $RJ -- env A_BUILD=build/zx128 B_BUILD=build/zx A_NEXT=1 B_STOP=150 FIRELAG=8 READ_MAX=30 POSE_MIN=30 QUIET=1 $L
drop_48k: $RJ -- env B_SLOW=8 FIRELAG=5 READ_MAX=30 POSE_MIN=30 QUIET=1 $L
# the lobby's cursor bar on the screen soon after its key: sent as read, the relay's lines shown as they come
# (core/bomber.c lobby), and the bar moved by the machine itself (MENU, lb_press), over a link 6 ms long each way
# (LINK_MS). 0.4.0: 340 and 212 ms; the keys sent at once: 191 and 121; the bar moved here: 56 and 33, whatever the
# link (its 6 ms are the host's, the times the emulated machine's) (60, 90)
lobby_48k: $RJ -- env LINK_MS=6 LOBBYLAG=24 LOBBY_MAX=120 QUIET=1 $L 60
lobby_next: $RJ -- env LINK_MS=6 $N128 A_NEXT=1 B_MB03=1 LOBBYLAG=16 LOBBY_MAX=80 QUIET=1 $L 60
# the own-player prediction's Z80 assembly against the C, call by call (cpu/z80/loops.c predict_players, core/player.c):
# both players walk and drop bombs, a slower B makes A's frames wait (the step before the wait); every second call
# as on a bonus picked up, two of three with fire forced into the keys sent (PREDFORCE); a 48K at delays 2 and 8, a
# Next with the run-ahead (70, 70, 80, 80)
pred_48k: $RJ -- $PD c/build/sim env BOMBS=1 PREDFORCE=1 B_SLOW=8 WALL_FLUSH_MS=400 QUIET=1 $L 300
pred_48k_d8: tools/ci/with_relay.sh RELAY_DELAY=8 -- $PD c/build/sim env BOMBS=1 PREDFORCE=1 B_SLOW=8 WALL_FLUSH_MS=400 QUIET=1 $L 300
pred_next: $RJ -- $PD c/build/sim_ra env $N128 A_NEXT=1 B_MB03=1 BOMBS=1 PREDFORCE=1 B_SLOW=8 WALL_FLUSH_MS=400 QUIET=1 $L 300
# and a Next that leads a 48K half the time (its guesses shown: fewer frames left to predict, none at times; a
# frame played aloud already, heard_to, is rare in it: 1 call in 275)
pred_next_lead: $RJ -- $PD c/build/sim_ra env A_BUILD=build/zx128 B_BUILD=build/zx A_NEXT=1 BOMBS=1 PREDFORCE=1 WALL_FLUSH_MS=400 QUIET=1 $L 300
# the CPC (36)
cpc_match: $R -- $PY tools/lockstep_cpc.py 300
# the lasting room: matches in a row, a chosen code, the list, sitting out, cancelling, AWAY, a forfeit (27 .. 6)
room_sitout: $RR -- env SITOUT=1 QUIET=1 $L 100
room_matches: $RR -- env MATCHES=3 QUIET=1 $L
room_away: $RR -- env AWAY=1 QUIET=1 $L 100
room_4machines: $RR -- env MACHINES=4 QUIET=1 $L 200
room_forfeit: $RR -- env BREAK_AT=40 QUIET=1 $L 300
room_code: $RR -- env CODE=ANNA PLAYER_NAME=ANNA QUIET=1 $L 100
room_cancel: $RR -- env CANCEL=1 QUIET=1 $L 100
room_list: $RR -- env JOIN=LIST QUIET=1 $L 100
# 48K matches: 4 players with the stack watermark, 2 players (13, 9)
match_48k_4p: $R -- env $P4 QUIET=1 STACK_MIN=150 $L 600
match_48k: $R -- env QUIET=1 $L 300
# replays of every recording (8, 2); the 128K's run-ahead snapshot in bank 4 on its own (parts on the buffer's edges)
replays_zx: for r in tests/recordings/*.bnr; do echo "== \$r"; $PY tools/replay_zx.py "\$r" | tail -1 || exit 1; done
replays_cpc: for r in tests/recordings/*.bnr; do echo "== \$r"; $PY tools/replay_cpc.py "\$r" | tail -1 || exit 1; done
zx128_snap: $PY tools/zx128_snap_test.py build/zx128
# BomberNet 0.3.1: two in a classic room on this relay; against this build both ways, BUILD MISMATCH (4, 4, 0)
v031_classic: $R -- env A_BUILD=build/v031/build/zx B_BUILD=build/v031/build/zx QUIET=1 $L 300
v031_b: $R -- env B_BUILD=build/v031/build/zx QUIET=1 $L
v031_a: $R -- env A_BUILD=build/v031/build/zx QUIET=1 $L
EOF
