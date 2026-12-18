#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run-e2e.sh OUT: P3.9's end-to-end test of the macOS link path, with no compiler.
#
# 1. stage0 with BACKEND=backend-a64 builds app/main.rt with the link crate and those below it
#    (crates.in, `@` is the repo) on a std base WORK, into OUT/app: a native arm64 program.
# 2. OUT/app writes t42.o and thello.o through link::link_macho_object, the code that a macOS
#    `Program` runs on each link, and checks that two links fail as they must.
# 3. link.sh makes t42 and thello (cc X.o shim.o -o X, codesign -v), which run: exit 42, and
#    "hello from P3.9" and exit 42.
#
# BASE: the std base WORK (default scratch/base-std). CACHE: the antt cache, best a private clone
# for backend-a64 (default OUT/antt-cache, cloned from scratch/w3-std/antt-cache if missing).
# It takes the side slot /Volumes/StorSSD/rattle/.buildlock-b with JOBS=1 when at least 18e9 bytes
# are free, or else, after MAIN_AFTER seconds of waiting (default 2700), the main slot .buildlock
# with JOBS=2, whichever comes first (LOCK=side or LOCK=main allows only one), and logs free memory every minute (OUT/mem). PARSE: unless SKIP_PARSE
# is set, parse.sh runs first in the same slot, and again with BREAK=1 as a negative control.
# SKIP_BUILD=1 reuses OUT/app.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../../.." && pwd)
scratch=/Volumes/StorSSD/rattle/scratch
[ $# = 1 ] || { echo "usage: run-e2e.sh OUT" >&2; exit 2; }
out=$(mkdir -p "$1" && cd "$1" && pwd)
base=${BASE:-$scratch/base-std}
cache=${CACHE:-$out/antt-cache}
log=$out/timeline
note() { echo "$(date '+%F %T') $*" | tee -a "$log" >&2; }
free_bytes() {
  vm_stat | awk '/Pages free|Pages inactive|Pages speculative/ { gsub(/\./, "", $NF); s += $NF }
    END { printf "%.0f\n", s * 16384 }'
}

build() {
  local lock jobs sampler= status
  local side=/Volumes/StorSSD/rattle/.buildlock-b main=/Volumes/StorSSD/rattle/.buildlock
  note "waiting for a lock slot (LOCK=${LOCK:-any})"
  local since=$(date +%s)
  while :; do
    if [ "${LOCK:-any}" != main ] && [ "$(free_bytes)" -ge 18000000000 ] && mkdir "$side" 2>/dev/null; then
      lock=$side jobs=1; break
    fi
    if [ "${LOCK:-any}" != side ] && (( $(date +%s) - since >= ${MAIN_AFTER:-2700} )) &&
      mkdir "$main" 2>/dev/null; then
      lock=$main jobs=2; break
    fi
    sleep 30
  done
  note "lock $lock taken, JOBS=$jobs, free $(free_bytes)"
  # Every minute: time, free bytes, number of antt processes, sum and largest of their RSS (KiB).
  ( while :; do
      ps -axo rss=,comm= | awk -v t="$(date +%s)" -v f="$(free_bytes)" \
        '/antt$/ { s += $1; if ($1 > m) m = $1; n++ } END { printf "%s %s %d %d %d\n", t, f, n, s, m }'
      sleep 60
    done ) >> "$out/mem" &
  sampler=$!
  trap "kill $sampler 2>/dev/null; rmdir '$lock'; echo \"\$(date '+%F %T') lock $lock released\" >> '$log'" EXIT

  [ -d "$cache" ] || cp -cR "$scratch/w3-std/antt-cache" "$cache"
  if [ -z "${SKIP_PARSE:-}" ]; then
    # The syntax step on the changed files, then the same with a syntax error, which must fail.
    "$here/parse.sh" "$out/parse" > "$out/parse.out" 2> "$out/parse.err"
    note "parse: status $? ($(tail -1 "$out/parse.out"))"
    BREAK=1 "$here/parse.sh" "$out/parse-broken" > "$out/parse-broken.out" 2> "$out/parse-broken.err"
    note "parse with BREAK=1: status $? (must not be 0)"
  fi
  sed "s|@|$repo|" "$here/crates.in" > "$out/crates"
  rm -rf "$out/work"
  cd "$repo"
  local start=$(date +%s)
  JOBS=$jobs BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=$cache TIME="/usr/bin/time -l" \
    WORK=$out/work nice -n 10 /usr/bin/time -l /opt/homebrew/bin/bash bootstrap/stage0-cache.sh \
    "$base" "$out/crates" "$out/app" > "$out/build.out" 2> "$out/build.err"
  status=$?
  note "stage0 status $status, wall $(( $(date +%s) - start )) s"
  kill $sampler 2>/dev/null
  rmdir "$lock"
  trap - EXIT
  note "lock $lock released"
  return $status
}

if [ -z "${SKIP_BUILD:-}" ]; then build || exit 1; fi
cd "$out"
file app | tee -a "$log"
codesign -v app || { note "codesign -v app failed"; exit 1; }
rm -f t42.o thello.o t42 thello
./app > app.stdout 2> app.stderr
status=$?
cat app.stdout
note "app status $status"
[ $status = 0 ] || exit 1
for t in t42 thello; do
  "$here/link.sh" $t.o $t || exit 1
  ./$t > $t.stdout
  status=$?
  note "$t: status $status, stdout '$(cat $t.stdout)'"
  [ $status = 42 ] || exit 1
done
[ "$(cat thello.stdout)" = "hello from P3.9" ] || { note "thello printed the wrong text"; exit 1; }
otool -hv t42.o thello.o | tee -a "$log"
note "pass"
