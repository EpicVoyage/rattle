#!/bin/bash
# stage0-a64.sh CRATES OUTPUT: run.sh's compiler for W7.5. It runs W7.5's clone's tools/arm64-ladder/m2/stage0-a64.sh
# (so its reference/ front end) under a free wave-7 build slot, on W7.5's own base WORK for core and antt cache.
# The base is made by the first build after a change to the front end (stage0-cache.sh keeps nothing then).
clone=/Volumes/StorSSD/rattle/scratch/w7-W7.5/tree/rattle
exec /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W7.5/slot.sh env LOCK=none JOBS=2 \
  BASE_CORE=${BASE_CORE:-/Volumes/StorSSD/rattle/scratch/w7-W7.5/base-core} \
  ANTT_CACHE_DIR=/Volumes/StorSSD/rattle/scratch/w7-W7.5/antt-cache \
  "$clone/tools/arm64-ladder/m2/stage0-a64.sh" "$@"
