#!/bin/sh
# A command whose mz800emu instances have a config of their own, naming the relay's TCP port ($RELAY_TCP_PORT,
# default 8766): build/emucfg_$TASK (tools/ci/par.py's task; build/emucfg_net_PORT without one), as MZ800EMU_CFG
#   tools/ci/mz_cfg.sh command ...
cd "$(dirname "$0")/../.." || exit 1
tcp=${RELAY_TCP_PORT:-8766}
d=build/emucfg_${TASK:-net_$tcp}
mkdir -p "$d" && sed "s/127.0.0.1:8766/127.0.0.1:$tcp/" tools/ci/emucfg_net/mz800emu.ini > "$d/mz800emu.ini" || exit 1
MZ800EMU_CFG=$d exec "$@"
