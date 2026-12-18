#!/opt/homebrew/bin/bash
# Calibration run: stage0.sh --unproved on core + T1 with the x86 backend, holding the build lock.
# Usage: run-t1.sh WORKDIR OUTPUT [extra env assignments are taken from the caller]
set -uo pipefail
work=$1 out=$2 tag=${3:-t1}
log=/Volumes/StorSSD/rattle/scratch/P0/$tag
lock=/Volumes/StorSSD/rattle/.buildlock
until mkdir "$lock" 2>/dev/null; do sleep 20; done
trap 'kill $sampler 2>/dev/null; rmdir "$lock"' EXIT
echo "lock taken $(date '+%F %T')" > "$log.timeline"

# Every 5 s: the sum of RSS (KiB) of all antt processes, and the largest one.
( while :; do
    ps -axo rss=,comm= | awk -v t="$(date +%s)" '/antt$/ { s += $1; if ($1 > m) m = $1; n++ } END { print t, n + 0, s + 0, m + 0 }'
    sleep 5
  done ) > "$log.mem" &
sampler=$!

cd /Volumes/StorSSD/rattle/rattle
start=$(date +%s)
JOBS=${JOBS:-4} WORK=$work TIME="/usr/bin/time -l" SKIP_BACKEND_PROOF=${SKIP_BACKEND_PROOF:-1} \
  /usr/bin/time -l /opt/homebrew/bin/bash reference/stage0/stage0.sh --unproved /Volumes/StorSSD/rattle/scratch/P0/t1/crates "$out" \
  > "$log.out" 2> "$log.err"
status=$?
end=$(date +%s)
echo "status $status wall $((end - start)) s, ended $(date '+%F %T')" >> "$log.timeline"
exit $status
