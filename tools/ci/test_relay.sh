#!/bin/bash
# The relay and the software network device (test.yml's relay job; locally the same):
#   tools/ci/test_relay.sh build               the networked machines on the PC (tools/build_netsim.sh): c/build/netsim,
#                                              its run-ahead build netsim_ra and an old BUILD_ID's netsim_old
#   tools/ci/test_relay.sh [par.py options]    every test, side by side (tools/ci/par.py: -j N, --shard I/N, --only REGEX):
#                                              the relay's protocol (relay/test_relay.py), its lasting rooms (relay/test_rooms.py,
#                                              in groups, a relay of each group's own), the software network device (binary
#                                              input lines), and each scenario of the lobby (tools/lobby_test.py, its own relays)
# Needs build/venv with relay/requirements.txt, and the v0.3.1 tag (lobby_test.py old_relay: its relay).
# Every test of test_rooms.py and every scenario of lobby_test.py runs (their --list): a new one with no time below
# counts as 20 s. The times: seconds on a CI runner, alone. Each task's time limit: 200 s (PAR_TIMEOUT; the longest
# seen 100, rooms_1); with the job's setup (about 15 s) short of test.yml's timeout-minutes (10), its PAR_END beyond.
set -e
cd "$(dirname "$0")/../.."
if [ "$1" = build ]; then
  tools/build_netsim.sh &
  a=$!; tools/build_netsim.sh -DPLAT_RUNAHEAD -o build/netsim_ra &
  b=$!; tools/build_netsim.sh -DBUILD_ID=0x0604 -o build/netsim_old &
  c=$!; wait $a && wait $b && wait $c
  exit
fi
PY=build/venv/bin/python
export NETSIM_RA=$PWD/c/build/netsim_ra OLD_NETSIM=$PWD/c/build/netsim_old   # built above: never again by a scenario
ROOMS="t_permanent=73 t_paced=32 t_stall_rule=25 t_idle=23 t_delay=21 t_remove=18 t_names=16 t_desync=13 t_ending=12
  t_cancel=8 t_list=8 t_join_limit=8 t_review2=8 t_away=7 t_forfeit=6 t_flags_wait=6 t_dead_member=6 t_countdown=5
  t_gone_close=5 t_winner_leaves=5 t_host_menu=5 t_two_marked=5 t_start=3 t_away_players=3 t_frame_limits=3 t_held_keys=3
  t_silent_lobby=3 t_outbox=3 t_kinds=2 t_window=2 t_unit2=1 t_diag=5 t_menu=4"
LOBBY="aftermatch=50 stepsound=46 members=41 away=40 basic=39 guess_ra=36 names=33 four=32 tonelen=29 sitout=29
  shorttap=26 linetap=20 localbar=40 listbar=25 stepsound8=55 owndrop=40 gone_coop=25 gone_stall=24 permanent=23 decided_break=23 tones=22 gone_last=22 coop_switch_ra=21
  coop_switch=21 hostforfeit=19 forfeit=19 enter=18 permhost=17 heldaway=17 gone_ra=17 gone_cut=17 delay8=17
  ra_roundend=16 host=16 gone_p1=16 chosen=16 cancel=16 drift=15 list=12 forfeithash_ra=11 pages=10 idle=10 rename=9
  forfeithash=9 deaf=8 lost=12 lost_match=14 mismatch=7 full=7 breakhold=7 spacecaps=5 heldspace=5 caps=5"
tasks() {
  python3 - "$ROOMS" "$LOBBY" <<'EOF'
import subprocess, sys
PY = 'build/venv/bin/python'
known = lambda s: {k: int(v) for k, v in (x.split('=') for x in s.split())}
rooms_t, lobby_t = known(sys.argv[1]), known(sys.argv[2])
listed = lambda *cmd: subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.split()
rooms = sorted(listed(PY, 'relay/test_rooms.py', '--list'), key=lambda t: -rooms_t.get(t, 20))
lobby = sorted(listed(PY, 'tools/lobby_test.py', '--list'), key=lambda t: -lobby_t.get(t, 20))
groups = [[] for _ in range(5)]                      # test_rooms.py in 5 groups, the longest first into the shortest
for t in rooms: min(groups, key=lambda g: sum(rooms_t.get(x, 20) for x in g)).append(t)
out = []                                             # (seconds, line)
for i, g in enumerate(groups):
    out.append((sum(rooms_t.get(x, 20) for x in g), f'rooms_{i + 1}: ONLY={",".join(g)} RELAY_LOG=build/par/rooms_{i + 1}.relay.log {PY} relay/test_rooms.py'))
for t in lobby:
    out.append((lobby_t.get(t, 20), f'lobby_{t}: {PY} tools/lobby_test.py {t}'))
out.append((2, f'protocol: tools/ci/with_relay.sh -- sh -c \'{PY} relay/test_relay.py ws://127.0.0.1:$RELAY_PORT/net\''))
out.append((4, 'softnet: tools/ci/with_relay.sh -- sh tools/ci/softnet.sh'))
for s, line in sorted(out, key=lambda x: -x[0]): print(line)
EOF
}
tasks > build/relay_tasks.txt
export PAR_TIMEOUT=${PAR_TIMEOUT:-200}
exec python3 tools/ci/par.py --port "${RELAY_TASK_PORT:-10000}" "$@" build/relay_tasks.txt
