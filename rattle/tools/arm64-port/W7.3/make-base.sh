#!/bin/bash
# make-base.sh BASE: makes a base WORK for core with the front end of W7.3's fix clone (TREE, default
# scratch/w7-W7.3/fix/rattle) and backend-a64, under a free wave-7 build slot. The app is variants/disc_one.
set -uo pipefail
base=$1
tree=${TREE:-/Volumes/StorSSD/rattle/scratch/w7-W7.3/fix/rattle}
here=$(cd "$(dirname "$0")" && pwd)
slot=
while [ -z "$slot" ]; do
  for s in /Volumes/StorSSD/rattle/.buildlock /Volumes/StorSSD/rattle/.buildlock-g /Volumes/StorSSD/rattle/.buildlock-h; do
    if mkdir "$s" 2>/dev/null; then slot=$s; break; fi
  done
  [ -n "$slot" ] || sleep 5
done
trap 'rmdir "$slot" 2>/dev/null' EXIT INT TERM
echo "make-base: slot $slot, started $(date '+%F %T')" >&2
out=$(dirname "$base")/$(basename "$base").program
printf 'core /Volumes/StorSSD/rattle/rattle/library/core/src/lib.rt\ndisc_one %s/variants/disc_one/src/main.rt core\n' "$here" > "$base.crates"
cd "$tree" && JOBS=2 BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=/Volumes/StorSSD/rattle/scratch/w7-W7.3/antt-cache \
  nice -n 10 /usr/bin/time -l bash bootstrap/stage0-cache.sh "$base" "$base.crates" "$out"
status=$?
echo "make-base: status $status, ended $(date '+%F %T')" >&2
exit $status
