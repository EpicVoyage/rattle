#!/bin/bash
# slot.sh COMMAND...: runs COMMAND under a free wave-7 build slot (.buildlock, .buildlock-g, .buildlock-h),
# nice -n 10, and frees the slot on every exit path (W7.5).
set -uo pipefail
slot=
while [ -z "$slot" ]; do
  for s in /Volumes/StorSSD/rattle/.buildlock /Volumes/StorSSD/rattle/.buildlock-g /Volumes/StorSSD/rattle/.buildlock-h; do
    if mkdir "$s" 2>/dev/null; then slot=$s; break; fi
  done
  [ -n "$slot" ] || sleep 1
done
trap 'rmdir "$slot" 2>/dev/null' EXIT INT TERM HUP
echo "slot.sh: slot $slot, $(date '+%F %T')" >&2
nice -n 10 "$@"
