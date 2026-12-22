#!/bin/sh
# A test that runs emulators, given one more chance: tools/ci/retry.sh command args...
# (a busy CI machine can starve an emulator for a moment, an emulator can hang once; a real failure fails twice)
# Each try has a time limit: RETRY_TIMEOUT seconds, or else half of TASK_TIMEOUT (a task of par.py, the long lists': both tries
# within its limit); neither set, none. A try that needed its second chance says so in a warning, its task named.
t=${RETRY_TIMEOUT:-}
[ -n "$t" ] || [ -z "${TASK_TIMEOUT:-}" ] || t=$(( (TASK_TIMEOUT - 15) / 2 ))
[ -z "$t" ] || [ "$t" -ge 30 ] || { echo "retry.sh: $t s a try is too short (at least 30: TASK_TIMEOUT 75, RETRY_TIMEOUT 30)" >&2; exit 2; }
who=${TASK:+$TASK: }
try() {
  if [ -n "$t" ]; then
    timeout --foreground -k 10 "$t" "$@"; rc=$?   # (--foreground: it stays in par.py's process group, stopped with it)
    [ $rc -ne 124 ] && [ $rc -ne 137 ] || echo "${who}stopped after its $t s (hung?)"
    return $rc
  fi
  "$@"
}
try "$@" && exit 0
echo "::warning::${who}failed once, retrying: $*"
sleep 5
try "$@"; rc=$?
[ $rc -ne 0 ] || echo "::warning::${who}passed on its second try (retry.sh): $*"
exit $rc
