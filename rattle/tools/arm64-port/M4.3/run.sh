#!/bin/bash
# M4.3: one run of tests.sh on Modal, under the profile `rattle` (as M4.1's run.sh). It refuses to start once
# ledger.tsv's sum reaches STOP_AT dollars (default 1.80, of a 2-dollar budget), and afterwards stops the app.
#   run.sh --tests "same refusals library recorded" --tag x1 [--size s|m|l] [--timeout-s N]
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
modal=${MODAL:-/Volumes/StorSSD/modal-venv/bin/modal}
export MODAL_PROFILE=rattle LC_ALL=C
stop_at=${STOP_AT:-1.80}
spent=$(awk -F'\t' 'NR > 1 { s += $NF } END { printf "%.4f", s }' "$here/ledger.tsv" 2> /dev/null || echo 0)
if awk -v s="$spent" -v m="$stop_at" 'BEGIN { exit !(s >= m) }'; then
  echo "error: the ledger has \$$spent, at or over STOP_AT=$stop_at" >&2
  exit 1
fi
echo "spent so far: \$$spent"
tag=run
for ((i = 1; i < $#; i++)); do [ "${!i}" != --tag ] || { j=$((i + 1)); tag=${!j}; }; done
export M43_APP=rattle-m43-$tag
status=0
(cd "$here" && nice -n 10 "$modal" run m43_modal.py "$@") || status=$?
MODAL_PROFILE=rattle "$modal" app stop "$M43_APP" > /dev/null 2>&1 || true
exit $status
