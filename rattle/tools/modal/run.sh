#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run.sh [--jobs N] [--crates core|addresses|std|stage1] [--then SET] [--tag TAG] [--timeout S]:
# one stage0 run on Modal (stage0_modal.py), under the Modal profile `rattle`. It refuses to start when
# ledger.tsv's estimated spend has reached STOP_AT dollars (12), and afterwards stops its own app if it
# is still running (an interrupted `modal run`). Results: results/TAG/; the cost: a line in ledger.tsv.
set -euo pipefail
export LC_ALL=C   # awk reads and prints the ledger's decimals with a point
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
export MODAL_PROFILE=${MODAL_PROFILE:-rattle}
modal=${MODAL:-/Volumes/StorSSD/modal-venv/bin/modal}
stop_at=${STOP_AT:-12}

spent=$(awk -F'\t' 'NR > 1 { s += $NF } END { printf "%.4f", s + 0 }' "$here/ledger.tsv" 2>/dev/null || echo 0)
echo "run.sh: estimated spend so far \$$spent (stop at \$$stop_at)"
awk -v s="$spent" -v m="$stop_at" 'BEGIN { exit !(s < m) }' || { echo "run.sh: budget reached; not starting" >&2; exit 3; }

console=$(mktemp)
cleanup() {
  # Only this run's app, whose id `modal run` prints; other runs may be going on at the same time.
  local id
  id=$(grep -oE 'ap-[A-Za-z0-9]+' "$console" | head -n 1 || :)
  if [ -n "$id" ] && "$modal" app list --json 2>/dev/null | grep -A3 "\"$id\"" | grep -qE '"state": "(running|ephemeral|initializing)'; then
    echo "run.sh: stopping $id"; "$modal" app stop --yes "$id" || true
  fi
  rm -f "$console"
}
trap cleanup EXIT
cd "$here"
nice -n 10 "$modal" run stage0_modal.py "$@" 2>&1 | tee "$console"
