#!/bin/bash
# stage0-slot.sh CRATES OUTPUT: the ladder's compiler command for W7.4. It runs W7.4's clone's
# tools/arm64-ladder/m2/stage0-a64.sh (LOCK=none) under a free wave-7 build slot (.buildlock, .buildlock-g,
# .buildlock-h), released on every exit path. BASE_CORE defaults to W7.4's own base (built with its front end);
# ANTT_CACHE_DIR to W7.4's antt cache. BACKEND=x86 is not handled here (the ladder is A64 only).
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
echo "stage0-slot: slot $slot, base ${BASE_CORE:-default}" >&2
LOCK=none JOBS=2 ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-/Volumes/StorSSD/rattle/scratch/w7-W7.4/antt-cache} \
  bash "$clone/tools/arm64-ladder/m2/stage0-a64.sh" "$@"
