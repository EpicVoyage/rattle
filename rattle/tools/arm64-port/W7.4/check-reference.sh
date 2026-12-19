#!/bin/bash
# check-reference.sh FILE...: antt check of reference modules in W7.4's clone, under a free wave-7 slot.
set -uo pipefail
clone=${W74_CLONE:-/Volumes/StorSSD/rattle/scratch/w7-W7.4/tree/rattle}
slot=
while [ -z "$slot" ]; do
  for s in /Volumes/StorSSD/rattle/.buildlock /Volumes/StorSSD/rattle/.buildlock-g /Volumes/StorSSD/rattle/.buildlock-h; do
    if mkdir "$s" 2>/dev/null; then slot=$s; break; fi
  done
  [ -n "$slot" ] || sleep 5
done
trap 'rmdir "$slot" 2>/dev/null' EXIT INT TERM HUP
cd "$clone/reference" || exit 2
source ../bootstrap/mac-env.sh
export ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-/Volumes/StorSSD/rattle/scratch/w7-W7.4/antt-cache}
for f in "$@"; do nice -n 10 "$ANTT" check "$f"; done
