#!/bin/bash
# ladder-a64.sh CRATES OUTPUT: the compiler command for tools/arm64-ladder/run.sh in W7.2's clone. It takes a
# free wave-7 build slot (.buildlock, .buildlock-g, .buildlock-h; never -b..-f), holds it only while the clone's
# tools/arm64-ladder/m2/stage0-a64.sh runs (LOCK=none inside, JOBS=2, nice -n 10), and frees it on every exit.
#     cd $TREE && tools/arm64-ladder/run.sh -r m1.2,m1.1 -m 'maybe_nan|refined|language/items' -- \
#         /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W7.2/ladder-a64.sh
# The base WORK (scratch/P0/base-core) has core at the shared tree's path, and stage0-cache.sh keeps a crate's
# steps only for the same root path; so when the clone's library/core is the same as the shared tree's (checked
# with diff -rq on every build), CRATES' core line is rewritten to that path (as W7.0 did) and core is reused.
set -uo pipefail
tree=${TREE:-/Volumes/StorSSD/rattle/scratch/w7-W7.2/tree/rattle}
shared=/Volumes/StorSSD/rattle/rattle
manifest=$1
if [ "$(sed -n '1s/ .*//p' "$manifest")" = core ] && diff -rq "$tree/library/core" "$shared/library/core" >/dev/null; then
  folder=${LADDER_DIR:-$(dirname "$2")}
  sed "1s|^core $tree/library/core/src/lib.rt|core $shared/library/core/src/lib.rt|" "$manifest" > "$folder/crates.core"
  manifest=$folder/crates.core
  echo "ladder-a64: core from $shared/library/core (the same files)" >&2
fi
slot=
while [ -z "$slot" ]; do
  for s in /Volumes/StorSSD/rattle/.buildlock /Volumes/StorSSD/rattle/.buildlock-g /Volumes/StorSSD/rattle/.buildlock-h; do
    if mkdir "$s" 2>/dev/null; then slot=$s; break; fi
  done
  [ -n "$slot" ] || sleep 5
done
trap 'rmdir "$slot" 2>/dev/null' EXIT INT TERM
echo "ladder-a64: slot $slot, tree $tree" >&2
LOCK=none JOBS=2 ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-/Volumes/StorSSD/rattle/scratch/w7-W7.2/antt-cache} \
  bash "$tree/tools/arm64-ladder/m2/stage0-a64.sh" "$manifest" "$2"
