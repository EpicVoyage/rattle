#!/bin/bash
# slot-a64.sh CRATES OUTPUT: the compiler command for run.sh in W7.6's checks. It takes a free wave-7 build
# slot (.buildlock, .buildlock-g, .buildlock-h), then runs TREE's tools/arm64-ladder/m2/stage0-a64.sh
# (default: W7.6's clone of HEAD) with LOCK=none, JOBS=2, nice -n 10, W7.6's copy of scratch/P0/base-core
# (its sums name the clone's core root; the core's bytes are the same) and its own antt cache.
# stage0 runs in the background so that run.sh's TERM (a build timeout) frees the slot at once.
set -uo pipefail
tree=${TREE:-/Volumes/StorSSD/rattle/scratch/w7-W7.6/tree/rattle}
scratch=/Volumes/StorSSD/rattle/scratch/w7-W7.6
slot=
while [ -z "$slot" ]; do
  for s in /Volumes/StorSSD/rattle/.buildlock /Volumes/StorSSD/rattle/.buildlock-g /Volumes/StorSSD/rattle/.buildlock-h; do
    if mkdir "$s" 2>/dev/null; then slot=$s; break; fi
  done
  [ -n "$slot" ] || sleep 5
done
child=
cleanup() { [ -z "$child" ] || kill -TERM "$child" 2>/dev/null; rmdir "$slot" 2>/dev/null; }
trap cleanup EXIT
trap 'exit 143' TERM INT
echo "slot-a64: slot $slot, tree $tree" >&2
LOCK=none JOBS=2 BASE_CORE=${BASE_CORE:-$scratch/base-core} ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-$scratch/antt-cache} \
  nice -n 10 bash "$tree/tools/arm64-ladder/m2/stage0-a64.sh" "$@" &
child=$!
wait "$child"
status=$?
child=
exit $status
