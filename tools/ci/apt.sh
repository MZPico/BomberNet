#!/bin/bash
# Ubuntu packages for a CI job, with retries: tools/ci/apt.sh [--ppa ppa:NAME/ppa ...] [apt-get install options] PACKAGE ...
# The runner image's Microsoft and Azure CLI sources go first: no job needs them, and packages.microsoft.com
# answering 403 failed whole runs (apt's own Acquire::Retries does not retry that). A PPA (the ST's
# ppa:vriviere/ppa) and the update and install are each tried 5 times, a while apart.
set -u
sudo rm -f /etc/apt/sources.list.d/microsoft-prod* /etc/apt/sources.list.d/azure-cli* /etc/apt/sources.list.d/microsoft-edge*
try() {                                          # the command, up to 5 times
  local i
  for i in 1 2 3 4 5; do
    "$@" && return 0
    [ $i = 5 ] && break
    echo "::warning::apt.sh: failed ($i of 5), again in $((i * 15)) s: $*"
    sleep $((i * 15))
  done
  echo "::error::apt.sh: failed 5 times: $*"; return 1
}
while [ "${1:-}" = --ppa ]; do
  try timeout 120 sudo add-apt-repository -y -n "$2" || exit 1
  shift 2
done
export DEBIAN_FRONTEND=noninteractive
try timeout 300 sudo apt-get -o Acquire::Retries=3 update -q || exit 1
# (an attempt stopped after 10 min: a mirror at 200 kB/s took 8.5 min for 100 MB, a stuck one never ends)
try timeout 600 sudo -E apt-get -o Acquire::Retries=3 install -y -q "$@" || exit 1
