#!/bin/sh
# The Z80 assembly of the own-player prediction against the C version, call by call, in a match:
#   tools/ci/predcheck.sh SIM command ...
# The command (tools/lockstep_zx.py in a match whose players move and drop bombs) writes machine A's calls of
# predict_players, the state each one took and the picture it left (PREDDUMP); SIM, the host simulator
# (c/build/sim: tools/build_host.sh; a run-ahead machine's with -DPLAT_RUNAHEAD: c/build/sim_ra), runs the C
# predict_players on every one (SIM_PREDCHECK) and fails on a difference, or on none compared.
sim=$1; shift
f=build/par/${TASK:-predcheck}.pd.bin
mkdir -p build/par
rm -f "$f"
PREDDUMP=$f "$@" || exit $?
SIM_PREDCHECK=$f "$sim"
