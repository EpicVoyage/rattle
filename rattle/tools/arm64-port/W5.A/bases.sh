#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# bases.sh [core|std|both]: makes W5.A's base WORKs with this tree's front end (reference/src), which has a new
# front hash: base-core (core and a tiny app), then base-std on it (core, os, access, global, alloc, heap,
# std and a tiny app), in OUT (default /Volumes/StorSSD/rattle/scratch/w5-W5.A). Each takes a build slot for
# its own run only. The crates' roots are this tree's, so ladder runs from this tree match the bases' sums.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tree=$(cd "$here/../../.." && pwd)
out=${OUT:-/Volumes/StorSSD/rattle/scratch/w5-W5.A}
lib=$tree/library
source "$here/slot.sh"
mkdir -p "$out/apps/zero" "$out/apps/zero-std" "$out/logs"
[ -f "$out/apps/zero/main.rt" ] || echo 'fn main() -> u8 { 0 }' > "$out/apps/zero/main.rt"
[ -f "$out/apps/zero-std/main.rt" ] || printf 'fn main() -> u8 {\n    println!("hello std");\n    0\n}\n' > "$out/apps/zero-std/main.rt"
cat > "$out/apps/core.crates" <<EOT
core $lib/core/src/lib.rt
app $out/apps/zero/main.rt
EOT
cat > "$out/apps/std.crates" <<EOT
core $lib/core/src/lib.rt
os $lib/os/src/lib.rt core
access $lib/access/src/lib.rt core os
global $lib/global/src/lib.rt core
alloc $lib/alloc/src/lib.rt core global
heap $lib/heap/src/lib.rt core access os
std $lib/std/src/lib.rt core access alloc global heap os
app $out/apps/zero-std/main.rt core std
EOT

run() { # NAME BASE CRATES WORK
  take_slot
  local start=$(date +%s) status
  ( cd "$tree" && JOBS=2 BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=$out/antt-cache WORK=$4 \
      nice -n 10 /usr/bin/time -l bash bootstrap/stage0-cache.sh "$2" "$3" "$out/apps/$1.bin" ) \
      > "$out/logs/$1.out" 2> "$out/logs/$1.err"
  status=$?
  release_slot
  echo "$(date '+%F %T') $1: status $status, $(( $(date +%s) - start )) s" | tee -a "$out/logs/bases.timeline" >&2
  return $status
}

what=${1:-both}
if [ "$what" != std ]; then
  [ ! -e "$out/base-core" ] || { echo "error: $out/base-core exists" >&2; exit 2; }
  # No BASE: stage0-cache.sh makes it, in WORK=BASE.
  run core "$out/base-core" "$out/apps/core.crates" "$out/base-core" || exit 1
  "$out/apps/core.bin"; echo "base-core app: exit $? (want 0)" | tee -a "$out/logs/bases.timeline"
fi
if [ "$what" != core ]; then
  [ ! -e "$out/base-std" ] || { echo "error: $out/base-std exists" >&2; exit 2; }
  run std "$out/base-core" "$out/apps/std.crates" "$out/base-std" || exit 1
  "$out/apps/std.bin"; echo "base-std app: exit $? (want 0)" | tee -a "$out/logs/bases.timeline"
fi
