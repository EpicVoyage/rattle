#!/opt/homebrew/bin/bash
set -uo pipefail
P=/Volumes/StorSSD/rattle/scratch/P0 lock=/Volumes/StorSSD/rattle/.buildlock
until mkdir "$lock" 2>/dev/null; do sleep 20; done
trap 'rmdir "$lock"' EXIT
cd /Volumes/StorSSD/rattle/rattle
export JOBS=4 SKIP_BACKEND_PROOF=1
run() { local tag=$1; shift; local s=$(date +%s); /usr/bin/time -l "$@" > "$P/$tag.out" 2> "$P/$tag.err"; local st=$?; echo "$tag status $st wall $(( $(date +%s) - s )) s" >> "$P/cache.timeline"; return $st; }
: > "$P/cache.timeline"
# 1: make the base (core + T1) with a warm antt cache.
run c1-base bootstrap/stage0-cache.sh $P/base-core $P/t1/crates $P/c1.elf || exit 1
# 2: a second app on the base: only its own steps and the program's.
WORK=$P/c2.work run c2-t1b bootstrap/stage0-cache.sh $P/base-core $P/t1b/crates $P/c2.elf || exit 1
# 3: the same manifest as the base again: nothing changes.
WORK=$P/c3.work run c3-same bootstrap/stage0-cache.sh $P/base-core $P/t1/crates $P/c3.elf || exit 1
