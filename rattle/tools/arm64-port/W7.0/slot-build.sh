#!/bin/bash
# slot-build.sh CRATES OUTPUT [BACKEND]: one stage0 build in W7.0's clone under a free wave-7 build slot
# (.buildlock, .buildlock-g, .buildlock-h), on a copy of scratch/P0/base-core, nice -n 10, JOBS=2.
# The slot is held only while stage0 runs and released on every exit path.
set -uo pipefail
crates=$(cd "$(dirname "$1")" && pwd)/$(basename "$1") output=$(cd "$(dirname "$2")" && pwd)/$(basename "$2") backend=${3:-backend-a64}
tree=/Volumes/StorSSD/rattle/scratch/w7-W7.0/tree/rattle
slot=
while [ -z "$slot" ]; do
  for s in /Volumes/StorSSD/rattle/.buildlock /Volumes/StorSSD/rattle/.buildlock-g /Volumes/StorSSD/rattle/.buildlock-h; do
    if mkdir "$s" 2>/dev/null; then slot=$s; break; fi
  done
  [ -n "$slot" ] || sleep 5
done
trap 'rmdir "$slot" 2>/dev/null' EXIT INT TERM
echo "slot-build: slot $slot, backend $backend" >&2
cd "$tree" || exit 2
extra=()
[ "$backend" = x86 ] || extra=(BACKEND=$backend)
env "${extra[@]}" JOBS=2 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=/Volumes/StorSSD/rattle/scratch/w7-W7.0/antt-cache \
  WORK=$output.work nice -n 10 bash bootstrap/stage0-cache.sh /Volumes/StorSSD/rattle/scratch/P0/base-core "$crates" "$output"
