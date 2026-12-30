#!/bin/sh
# pip install into the tests' Python environment, with more than one try:
#   tools/ci/pip.sh [pip install's arguments ...]
# build/venv (VENV to name another) is made when it is not there. A download gets 30 s where pip gives 15 (and pip's
# own 5 tries), and the whole install twice more: one timed out on #187 and failed the Spectrum and
# CPC job before any test ran (#182).
v=${VENV:-build/venv}
[ -x "$v/bin/pip" ] || python3 -m venv "$v" || exit 1
[ $# -gt 0 ] || exit 0
for i in 1 2 3; do
  "$v/bin/pip" install -q --retries 5 --timeout 30 "$@" && exit 0
  echo "::warning::pip install failed (try $i of 3): $*"
  [ $i = 3 ] || sleep $((i * 10))
done
exit 1
