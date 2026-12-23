#!/bin/bash
# A command with a reference relay of its own, stopped after it:
#   tools/ci/with_relay.sh [NAME=value ...] [uvicorn options ...] -- command ...
# The relay listens on 127.0.0.1, $RELAY_PORT (WebSocket, default 8765) and $RELAY_TCP_PORT (TCP, default
# RELAY_PORT + 1), its environment the NAME=value settings (relay/relay.py: RELAY_COUNTDOWN_S=2, ...), its log
# build/relay_$RELAY_PORT.log (its tail shown when the command fails). tools/ci/par.py gives each task its ports.
cd "$(dirname "$0")/../.." || exit 1
port=${RELAY_PORT:-8765}; tcp=${RELAY_TCP_PORT:-$((port + 1))}
export RELAY_PORT=$port RELAY_TCP_PORT=$tcp
# The emulators run at their own pace, often well under a real machine's (four at once on a CI runner): the
# relay's #118 rule (a member the sole slowest for RELAY_SLOW_S at under a quarter of the pace is lost) would drop
# a slow emulated machine that a real one never is. Off here (a NAME=value given to this script sets it again);
# relay/test_rooms.py t_slow tests the rule with its own relay.
envs=(RELAY_SLOW_S=${RELAY_SLOW_S:-1000000}); opts=()
while [ $# -gt 0 ] && [ "$1" != -- ]; do
  case "$1" in [A-Z]*=*) envs+=("$1") ;; *) opts+=("$1") ;; esac
  shift
done
[ "$1" = -- ] || { echo "with_relay.sh: no -- before the command"; exit 2; }
shift
[ -x build/venv/bin/uvicorn ] || { echo "with_relay.sh: no build/venv/bin/uvicorn (pip install -r relay/requirements.txt)"; exit 2; }
log=build/relay_$port.log
(cd relay && exec env "${envs[@]}" RELAY_TCP_PORT=$tcp ../build/venv/bin/uvicorn relay:app --host 127.0.0.1 --port "$port" "${opts[@]}") > "$log" 2>&1 &
relay=$!
trap 'kill $relay 2>/dev/null; wait $relay 2>/dev/null' EXIT
for i in $(seq 100); do nc -z 127.0.0.1 "$port" && nc -z 127.0.0.1 "$tcp" && break; sleep 0.1; done
nc -z 127.0.0.1 "$port" || { echo "the relay did not start on $port"; tail -20 "$log"; exit 1; }
"$@"
r=$?
[ $r = 0 ] || { echo "== the relay's log (the last 60 lines of $log)"; tail -60 "$log"; }
exit $r
