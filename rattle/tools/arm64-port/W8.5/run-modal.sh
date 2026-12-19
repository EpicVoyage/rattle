#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run-modal.sh TAG [ddc_modal.py options]: W8.5's copy of W8.4's. One run of ddc_modal.py under the Modal
# profile `rattle`. Refuses to start once W8.5's ledger.tsv reaches STOP_AT (2 dollars, W8.5's budget), and afterwards
# stops this run's app if it is still running. Never reads ~/.modal.toml or switches the active profile.
set -euo pipefail
export LC_ALL=C MODAL_PROFILE=rattle
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
modal=${MODAL:-/Volumes/StorSSD/modal-venv/bin/modal}
stop_at=${STOP_AT:-2}
tag=$1; shift
spent=$(awk -F'\t' 'NR > 1 { s += $NF } END { printf "%.4f", s + 0 }' "$here/ledger.tsv")
echo "run-modal.sh: estimated spend so far \$$spent (stop at \$$stop_at)"
awk -v s="$spent" -v m="$stop_at" 'BEGIN { exit !(s + 0.5 < m) }' || { echo "run-modal.sh: budget reached" >&2; exit 3; }
console=$(mktemp)
cleanup() {
  local id
  id=$(grep -oE 'ap-[A-Za-z0-9]+' "$console" | head -n 1 || :)
  if [ -n "$id" ] && "$modal" app list --json 2>/dev/null | grep -A3 "\"$id\"" | grep -qE '"state": "(running|ephemeral|initializing)'; then
    echo "run-modal.sh: stopping $id"; "$modal" app stop --yes "$id" || true
  fi
  rm -f "$console"
}
trap cleanup EXIT
cd "$here"
"$modal" run "ddc_modal.py${ENTRY:+::$ENTRY}" --tag "$tag" "$@" 2>&1 | tee "$console"
