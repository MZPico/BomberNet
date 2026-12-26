#!/bin/bash
# The Picopad's tests (test.yml's picopad job; locally the same):
#   tools/ci/test_picopad.sh [par.py options]   the desktop build and the Cortex-M0+ replay build made once, then every
#                                               test side by side (tools/ci/par.py: -j N, --only REGEX); each match with
#                                               a relay of its own (tools/ci/with_relay.sh)
# Needs SDL2's development files, mtools (the SD card images), qemu-arm-static, arm-none-eabi-gcc ($ARM_GNU or the PATH),
# build/venv with relay/requirements.txt and what tools/crossplay.py imports (zx, z80, numpy, websockets, pillow).
# The list: the longest first (seconds on a CI runner, alone, in the comments); the matches run in real time. Each
# task's time limit: 300 s (PAR_TIMEOUT); with the job's setup short of test.yml's timeout-minutes (20), its PAR_END beyond.
set -e
cd "$(dirname "$0")/../.."
python3 tools/build_picopad.py > /dev/null
python3 tools/build_picopad.py --semi > /dev/null
export PICOPAD_PREBUILT=1
PY=build/venv/bin/python
R=tools/ci/with_relay.sh
RR="tools/ci/with_relay.sh RELAY_COUNTDOWN_S=2"            # matches in a row: a short countdown
X="$PY tools/crossplay.py"
export PAR_TIMEOUT=${PAR_TIMEOUT:-300}
exec python3 tools/ci/par.py --port "${PICOPAD_PORT:-23000}" "$@" - <<LIST
# matches in a lasting room, played to their ends, the last joiner leaving and joining again (about 150)
matches_leave: $RR -- env MATCHES=2 LEAVE=1 $X 0 picopad picopad picopad
# a link gone silent: the last joiner stopped mid-match, its players gone on the others, the match played out (100)
cut: $R -- env CUT_AT=150 $X 0 picopad picopad picopad
# a forfeit: BREAK mid-match (#118), the same (90)
forfeit: $R -- env FORFEIT_AT=150 $X 0 picopad picopad picopad
# four Picopads, two local players each is no Picopad's: one each (60)
match_4: $R -- $X 300 picopad picopad picopad picopad
# the room taken from the list of open rooms (50)
list: $R -- env LIST=picopad $X 300 picopad picopad
# co-op (45), deathmatch (45)
coop: $R -- env MODE=0 $X 300 picopad picopad
match_2: $R -- $X 300 picopad picopad
# every recording replayed: the desktop build, the Cortex-M0+ code in qemu-arm (5, 5); the Wi-Fi file (15)
replays: python3 tools/picopad_test.py
replays_arm: python3 tools/picopad_test.py --arm
wifi_file: python3 tools/picopad_test.py --unit
LIST
