#!/bin/bash
# The MZ-800 in mz800emu (emulators.yml's mz entries; locally the same), one entry of its matrix:
#   tools/ci/test_mz.sh build ENTRY             the builds it plays (z88dk on PATH; CI: tools/ci/z88dk), side by side
#   tools/ci/test_mz.sh ENTRY [par.py options]  its tests side by side (tools/ci/par.py: -j N, --only REGEX), each match
#                                               with a relay of its own (tools/ci/with_relay.sh), the emulators' own
#                                               config naming its port; a real-time one gets a second chance (retry.sh)
# ENTRY: 'replays and a match' (the MZ-800 alone), or the machines of a cross-play match, the host first: 'mz zx',
# 'zx mz', 'mz cpc', 'cpc zx'. NIGHTLY=1: also the nightly run's long one (zx mz: two matches, leaving and joining).
# Needs MZ800EMU (and a display: DISPLAY), build/venv with relay/requirements.txt; for cross-play the Python emulators.
# The times: seconds on a CI runner, alone.
set -e
cd "$(dirname "$0")/../.."
if [ "$1" = build ]; then
  case "$2" in
    'mz cpc') T='mz:build/c cpc:build/cpc' ;;
    'cpc zx') T='cpc:build/cpc zx:build/zx' ;;
    'mz zx'|'zx mz') T='mz:build/c zx:build/zx' ;;
    *) T='mz:build/c' ;;
  esac
  exec tools/ci/build_z80.sh $T
fi
entry=$1; shift
PY=build/venv/bin/python
R="tools/ci/with_relay.sh --"

CFG=tools/ci/mz_cfg.sh                      # each task's emulators: a config of their own, naming its relay's port
{
  case "$entry" in
    'replays and a match')
      # a lasting room: matches in a row, a chosen code, the list, sitting out (308, 145, 74); a match (103)
      echo "room_matches: $R $CFG tools/ci/retry.sh env MATCHES=2 CODE=ANNA PLAYER_NAME=BOB $PY tools/lockstep_test.py"
      echo "room_sitout: $R $CFG tools/ci/retry.sh env LOCAL_A=2 SITOUT=1 $PY tools/lockstep_test.py 200"
      echo "match: $R $CFG tools/ci/retry.sh $PY tools/lockstep_test.py 300"
      echo "room_list: $R $CFG tools/ci/retry.sh env JOIN=LIST $PY tools/lockstep_test.py 200"
      # every recording replayed (42 .. 69)
      for r in coop4 dm2 dm4 coop2-score coop2s dm2s coop1 $(cd tests/recordings && ls *.bnr | sed 's/\.bnr$//' | grep -vxE 'coop4|dm2|dm4|coop2-score|coop2s|dm2s|coop1'); do
        echo "replay_$r: $CFG $PY tools/replay.py tests/recordings/$r.bnr"
      done ;;
    'zx mz')
      [ "${NIGHTLY:-}" != 1 ] || echo "two_matches: $R $CFG tools/ci/retry.sh env MATCHES=2 LEAVE=1 LIST=mz $PY tools/crossplay.py 300 zx mz"   # (721)
      echo "cross: $R $CFG tools/ci/retry.sh $PY tools/crossplay.py 300 zx mz"                        # (243)
      echo "mz_lost: $R $CFG tools/ci/retry.sh env CUT_AT=150 $PY tools/crossplay.py 300 zx mz"       # the MZ-800 lost in the match: its players gone on the Spectrum, which plays it out (194)
      echo "mz_from_list: $R $CFG tools/ci/retry.sh env LIST=mz $PY tools/crossplay.py 150 zx mz" ;;  # the MZ-800 joining from the list of open rooms (145)
    'mz zx'|'mz cpc'|'cpc zx')
      echo "cross: $R $CFG tools/ci/retry.sh $PY tools/crossplay.py 300 $entry" ;;
    *) echo "test_mz.sh: no entry '$entry'" >&2; exit 2 ;;
  esac
} > build/mz_tasks.txt
[ "$entry" != 'zx mz' ] || export PAR_TIMEOUT=${PAR_TIMEOUT:-1800}   # (the nightly's two matches: 721 s, and again under retry.sh)
exec python3 tools/ci/par.py --port "${MZ_PORT:-12000}" "$@" build/mz_tasks.txt
