#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# build.sh TREE CRATES OUTPUT: builds one program with stage0 and BACKEND=backend-a64 (unproved) in the
# repository TREE (W5.C's APFS clone, whose backend-a64 is the one under test), through
# bootstrap/stage0-cache.sh on BASE (default scratch/base-std). It waits for a free build slot
# (.buildlock-b, -d or -e), holds it only while stage0 runs, and lets it go
# on every exit. JOBS (default 2), ANTT_CACHE_DIR (default scratch/w5-W5.C/antt-cache). The WORK is
# OUTPUT.work.
set -uo pipefail
[ $# = 3 ] || { echo "usage: build.sh TREE CRATES OUTPUT" >&2; exit 2; }
tree=$1 crates=$2 output=$3
scratch=/Volumes/StorSSD/rattle/scratch
base=${BASE:-$scratch/base-std}
lock=
while :; do
  for s in .buildlock-b .buildlock-d .buildlock-e; do
    if mkdir "/Volumes/StorSSD/rattle/$s" 2>/dev/null; then lock=/Volumes/StorSSD/rattle/$s; break 2; fi
  done
  sleep 15
done
trap 'rmdir "$lock" 2>/dev/null' EXIT
start=$(date +%s)
echo "build.sh: lock $lock at $(date '+%F %T')" >&2
rm -rf "$output.work"
(cd "$tree" && JOBS=${JOBS:-2} BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 \
  ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-$scratch/w5-W5.C/antt-cache} WORK=$output.work \
  nice -n 10 /usr/bin/time -l bash bootstrap/stage0-cache.sh "$base" "$crates" "$output")
status=$?
rmdir "$lock"; trap - EXIT
echo "build.sh: status $status, stage0 took $(($(date +%s) - start)) s" >&2
exit $status
