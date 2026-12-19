#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# slot.sh LOG CMD...: waits for one of the two build slots (/Volumes/StorSSD/rattle/.buildlock or
# .buildlock-b), runs CMD under nice -n 10 with JOBS=2, and gives the slot back on every exit path.
# LOG gets a line when the slot is taken and when it is given back.
set -uo pipefail
[ $# -ge 2 ] || { echo "usage: slot.sh LOG CMD..." >&2; exit 2; }
log=$1
shift
note() { echo "$(date '+%F %T') $*" >> "$log"; }
slot=
while :; do
  for s in .buildlock .buildlock-b; do
    if mkdir "/Volumes/StorSSD/rattle/$s" 2>/dev/null; then slot=/Volumes/StorSSD/rattle/$s; break; fi
  done
  [ -n "$slot" ] && break
  sleep 30
done
trap 'rmdir "$slot"; note "slot $slot given back"' EXIT
trap 'exit 130' INT TERM HUP
note "slot $slot taken: $*"
JOBS=2 nice -n 10 "$@"
status=$?
note "status $status: $*"
exit $status
