#!/opt/homebrew/bin/bash
# Front-end check of arm64_encode and its test app through stage0 (x86 output, not runnable here), on P0's
# core base. Holds the build lock.
set -uo pipefail
P=/Volumes/StorSSD/rattle/scratch/P3.2 lock=/Volumes/StorSSD/rattle/.buildlock
until mkdir "$lock" 2>/dev/null; do sleep 20; done
trap 'rmdir "$lock"' EXIT
echo "lock taken $(date '+%F %T')" > "$P/s0.timeline"
cd /Volumes/StorSSD/rattle/rattle
export JOBS=4 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=/Volumes/StorSSD/rattle/antt-cache
rm -rf "$P/s0.work"
s=$(date +%s)
WORK=$P/s0.work /opt/homebrew/opt/coreutils/libexec/gnubin/timeout 5400 /usr/bin/time -l \
  bootstrap/stage0-cache.sh /Volumes/StorSSD/rattle/scratch/P0/base-core \
  compiler/backend/arm64/encode/tests/stage0/crates "$P/s0.elf" > "$P/s0.out" 2> "$P/s0.err"
st=$?
echo "status $st wall $(( $(date +%s) - s )) s, ended $(date '+%F %T')" >> "$P/s0.timeline"
