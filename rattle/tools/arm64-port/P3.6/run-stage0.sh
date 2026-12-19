#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# P3.6: front-end check of the edited crates through stage0's reference front end.
#   run-stage0.sh NAME CRATES BASE
# runs bootstrap/stage0-cache.sh BASE CRATES with WORK=$OUT/NAME.work (BACKEND=backend-a64, JOBS=2,
# unproved), holding the build lock, and writes $OUT/NAME.{out,err,timeline}. OUT defaults to the
# scratch folder /Volumes/StorSSD/rattle/scratch/w3-P3.6/s0. A crate that the front end can't take
# shows up as "skipped <id> <item>: <reason>" lines in NAME.err.
set -uo pipefail
name=$1 crates=$(realpath "$2") base=$3
P=${OUT:-/Volumes/StorSSD/rattle/scratch/w3-P3.6/s0} lock=/Volumes/StorSSD/rattle/.buildlock
mkdir -p "$P"
echo "waiting for lock $(date '+%F %T')" > "$P/$name.timeline"
until mkdir "$lock" 2>/dev/null; do sleep 30; done
trap 'rmdir "$lock"; echo "lock released $(date "+%F %T")" >> "$P/$name.timeline"' EXIT
echo "lock taken $(date '+%F %T')" >> "$P/$name.timeline"
cd /Volumes/StorSSD/rattle/rattle
rm -rf "$P/$name.work" "$P/$name.sums.new"
s=$(date +%s)
JOBS=2 BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-/Volumes/StorSSD/rattle/antt-cache} \
  WORK=$P/$name.work nice -n 10 /usr/bin/time -l /opt/homebrew/opt/coreutils/libexec/gnubin/timeout 14400 \
  /opt/homebrew/bin/bash bootstrap/stage0-cache.sh "$base" "$crates" "$P/$name" > "$P/$name.out" 2> "$P/$name.err"
st=$?
echo "status $st wall $(( $(date +%s) - s )) s, ended $(date '+%F %T')" >> "$P/$name.timeline"
exit $st
