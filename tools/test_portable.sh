#!/bin/sh
# The core's portability check: the PC simulator built natively and for a
# big-endian CPU (32-bit PowerPC, as a stand-in for the 68000 of the Atari ST
# and the Amiga), both replaying every recording in tests/recordings with
# identical state hashes. The big-endian build needs PLAT_HASH_PORTABLE (see
# hash_records in core/game.c); built without it, it fails at the first hash
# after a score changes (tests/recordings/coop2-score.bnr), which shows that
# the check would notice.
#
# Then the native build replays them with the own-player prediction at delays 1, 3 and 8.
#
# Needs: cc, qemu-ppc-static (qemu-user-static), and Zig as a cross compiler:
#   build/venv/bin/pip install ziglang
set -e
cd "$(dirname "$0")/.."
SRC="platform/host/sim.c platform/host/nettest.c platform/mz/tables.c common/netdev_card.c core/video.c
     core/data.c core/game.c core/map.c core/enemy.c core/bomb.c core/player.c core/bomber.c core/input.c core/netplay.c"
INC="-DHOST -Icore -Icommon -Iplatform/host -Iplatform/mz"
mkdir -p build/portable
(cd c && cc -O1 $INC $SRC -o ../build/portable/sim_native)
(cd c && ../build/venv/bin/python -m ziglang cc -target powerpc-linux-musleabi -O1 -static $INC -DPLAT_HASH_PORTABLE \
     $SRC -o ../build/portable/sim_ppc)
# without the prediction (-DPLAT_NO_PREDICT, -O0: nothing left out for being unused): the simulator, and the
# network one plain and with the run-ahead, still build and link (the host's own counters too)
NETSRC="platform/host/netsim.c common/netdev_soft.c common/ws.c platform/host/tcp_posix.c core/video.c core/data.c
        core/game.c core/map.c core/enemy.c core/bomb.c core/player.c core/bomber.c core/input.c core/netplay.c"
(cd c && cc -O0 $INC -DPLAT_NO_PREDICT $SRC -o ../build/portable/sim_nopredict)
(cd c && cc -O0 $INC -DPLAT_NO_PREDICT -DNET_PLATFORM='"pc-dos"' $NETSRC -o ../build/portable/netsim_nopredict)
(cd c && cc -O0 $INC -DPLAT_NO_PREDICT -DPLAT_RUNAHEAD -DNET_PLATFORM='"pc-dos"' $NETSRC -o ../build/portable/netsim_ra_nopredict)
fail=0
out=$(SIM_REPLAY=tests/recordings/dm4.bnr build/portable/sim_nopredict 2>&1 | grep -E "replay: end" | tail -1)
case "$out" in *" 0 mismatches"*) ;; *) fail=1 ;; esac
printf '%-36s %-6s %s\n' "tests/recordings/dm4.bnr" "nopred" "${out:-no result}"
for r in tests/recordings/*.bnr; do
  for b in native ppc; do
    run=""; [ $b = ppc ] && run=qemu-ppc-static
    out=$(SIM_REPLAY=$r $run build/portable/sim_$b 2>&1 | grep -E "replay: end" | tail -1)
    case "$out" in *" 0 mismatches"*) ;; *) fail=1 ;; esac
    printf '%-36s %-6s %s\n' "$r" "$b" "${out:-no result}"
  done
done
# the own-player prediction (core/player.c), every player taken as local: the hashes unchanged with the
# figures drawn ahead, and every figure shown where the agreed game has it the delay later, but for
# deaths, round ends and the map opened; the local steps' sounds come with the prediction, d frames early
# (c/platform/host/sim.c, SIM_PREDICT)
for r in tests/recordings/*.bnr; do
  for d in 1 3 8; do
    out=$(SIM_REPLAY=$r SIM_PREDICT=$d build/portable/sim_native 2>&1 | grep -E "replay: end|predict: delay|steps:" | tr '\n' ' ')
    case "$out" in *" 0 shown frames checked"*|*WRONG*) fail=1 ;; *" 0 mismatches"*" 0 unexplained"*) ;; *) fail=1 ;; esac
    printf '%-36s d=%u   %s\n' "$r" $d "${out:-no result}"
  done
done
for r in tests/recordings/*.bnr; do                             # the own figures' blink and status-line bars (sim.c SIM_OWN):
  for o in 1 6 15; do                                             # player 1; 2 and 3; all four as this machine's (the prediction on)
    out=$(SIM_REPLAY=$r SIM_OWN=$o SIM_PREDICT=3 build/portable/sim_native 2>&1)
    st=$?; out=$(echo "$out" | grep -E "replay: end|^own:" | tr '\n' ' ')
    case "$st $out" in "0 "*" 0 mismatches"*" 0 wrong"*) ;; *) fail=1 ;; esac
    printf '%-36s own=%u  %s\n' "$r" $o "${out:-no result}"
  done
done
for o in 1 15; do                                               # a blink that never ends (SIM_OWN_LONG): figures meet in it
  out=$(SIM_REPLAY=tests/recordings/coop2-score.bnr SIM_OWN=$o SIM_OWN_LONG=1 SIM_PREDICT=3 build/portable/sim_native 2>&1)
  st=$?; out=$(echo "$out" | grep -E "replay: end|^own:" | tr '\n' ' ')
  case "$st $out" in "0 "*" 0 mismatches"*" 0 wrong"*) ;; *) fail=1 ;; esac
  printf '%-36s own=%u long %s\n' tests/recordings/coop2-score.bnr $o "${out:-no result}"
done
out=$(SIM_PREDSPAN=1 build/portable/sim_native)                 # the prediction's span at its edges (core/netplay.c)
case "$out" in *" 0 wrong"*) ;; *) fail=1 ;; esac
echo "$out"
# a local game left by BREAK with a figure dying: the title and its menu get no figure's colour (sim.c
# SIM_BREAK_DYING; core/player.c players_colours, #122); local games in a row: a seed each (SIM_SEEDS, #123)
for p in 1 2; do
  st=0; out=$(SIM_PLAYERS=$p SIM_BREAK_DYING=1 build/portable/sim_native 40000 2>&1) || st=$?
  out=$(echo "$out" | grep -E "^break_dying:")
  case "$st $out" in "0 break_dying:"*" 0 cells"*) ;; *) fail=1 ;; esac
  printf '%-36s %s\n' "BREAK while dying, $p players" "${out:-no result}"
done
out=$(SIM_SEEDS=1 build/portable/sim_native 20000 2>&1 | grep "^game seed")
n=$(echo "$out" | grep -c .); u=$(echo "$out" | sort -u | grep -c .)
[ "$n" -ge 3 ] && [ "$n" = "$u" ] || fail=1
printf '%-36s %s games, %s seeds\n' "local games in a row" "$n" "$u"
[ $fail = 0 ] && echo "all recordings replay alike, little- and big-endian, with the prediction and with own figures" || { echo "FAILED"; exit 1; }
