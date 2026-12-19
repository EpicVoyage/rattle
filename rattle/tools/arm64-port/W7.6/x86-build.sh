#!/bin/bash
# x86-build.sh CRATES OUTPUT: one stage0 build with the default (x86-64) backend in W7.6's clone, under a free
# wave-7 slot, to check that assemble.sh's survey limits leave the x86 path as it was. The output can't run here.
set -uo pipefail
tree=/Volumes/StorSSD/rattle/scratch/w7-W7.6/tree/rattle scratch=/Volumes/StorSSD/rattle/scratch/w7-W7.6
crates=$(cd "$(dirname "$1")" && pwd)/$(basename "$1") output=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
slot=
while [ -z "$slot" ]; do
  for s in /Volumes/StorSSD/rattle/.buildlock /Volumes/StorSSD/rattle/.buildlock-g /Volumes/StorSSD/rattle/.buildlock-h; do
    if mkdir "$s" 2>/dev/null; then slot=$s; break; fi
  done
  [ -n "$slot" ] || sleep 5
done
trap 'rmdir "$slot" 2>/dev/null' EXIT
echo "x86-build: slot $slot" >&2
cd "$tree" && rm -rf "$output.work" &&
  env -u BACKEND JOBS=2 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=$scratch/antt-cache WORK=$output.work \
    nice -n 10 bash bootstrap/stage0-cache.sh "$scratch/base-core" "$crates" "$output"
