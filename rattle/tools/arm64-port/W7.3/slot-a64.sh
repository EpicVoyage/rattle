#!/bin/bash
# slot-a64.sh CRATES OUTPUT: the ladder's compiler command for W7.3. It takes a free wave-7 build slot
# (.buildlock, .buildlock-g, .buildlock-h), then runs tools/arm64-ladder/m2/stage0-a64.sh of the clone TREE
# (default scratch/w7-W7.3/tree/rattle, git HEAD; scratch/w7-W7.3/fix/rattle has the fix) with LOCK=none (the
# slot is the lock) and W7.3's ANTT cache, and frees the slot on every exit path. BASE_CORE passes through.
#
# The base WORKs name core by the shared tree's path, and stage0-cache.sh's sums cover the root's path, so
# when the clone's core has the same .rt files (the same hash as the sums take), core's line in CRATES is
# rewritten to that path; then the base's core steps are kept.
set -uo pipefail
tree=${TREE:-/Volumes/StorSSD/rattle/scratch/w7-W7.3/tree/rattle}
shared_core=/Volumes/StorSSD/rattle/rattle/library/core/src
core_sum() { (cd "$1" && LC_ALL=C find . -name '*.rt' -print0 | LC_ALL=C sort -z | xargs -0 shasum -a 256 | shasum -a 256); }
manifest=$1
if [ "$(sed -n '1s/ .*//p' "$manifest")" = core ]; then
  root=$(sed -n '1s/^core \([^ ]*\).*/\1/p' "$manifest")
  if [ "$root" != "$shared_core/lib.rt" ] && [ "$(core_sum "${root%/*}")" = "$(core_sum "$shared_core")" ]; then
    sed "1s|^core [^ ]*|core $shared_core/lib.rt|" "$manifest" > "$manifest.shared" && mv "$manifest.shared" "$manifest"
    echo "slot-a64: core named by $shared_core/lib.rt (same files as $root)" >&2
  fi
fi
slot=
while [ -z "$slot" ]; do
  for s in /Volumes/StorSSD/rattle/.buildlock /Volumes/StorSSD/rattle/.buildlock-g /Volumes/StorSSD/rattle/.buildlock-h; do
    if mkdir "$s" 2>/dev/null; then slot=$s; break; fi
  done
  [ -n "$slot" ] || sleep 5
done
trap 'rmdir "$slot" 2>/dev/null' EXIT INT TERM
echo "slot-a64: slot $slot, tree $tree, $(date '+%F %T')" >&2
export ANTT_CACHE_DIR=/Volumes/StorSSD/rattle/scratch/w7-W7.3/antt-cache
if [ "${BACKEND_X86:-0}" = 1 ]; then
  output=$2
  work=${LADDER_DIR:-$(dirname "$output")}/work-x86
  [ -n "${LADDER_DIR:-}" ] || work=$output.work-x86
  rm -rf "$work"
  cd "$tree" && JOBS=2 SKIP_BACKEND_PROOF=1 WORK=$work nice -n 10 \
    bash bootstrap/stage0-cache.sh "${BASE_CORE:-/Volumes/StorSSD/rattle/scratch/P0/base-core}" "$manifest" "$output"
  exit $?
fi
LOCK=none JOBS=2 bash "$tree/tools/arm64-ladder/m2/stage0-a64.sh" "$@"
