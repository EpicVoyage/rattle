#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# P4.1's checks. Everything runs natively on the Mac, under nice.
#
#   run.sh table      clang ground truth: gen_table.py writes abi-table.json (light, no lock)
#   run.sh app        the Rattle side: rattle_app.py makes a test app on core that runs aapcs.rt on each row;
#                     stage0 with BACKEND=backend-a64 compiles it to a native arm64 program, which runs, and its
#                     output is compared with abi-table.json
#   run.sh check      the edited crates (adapters, and foreign's c.rt) through stage0's front end on stand-ins
#                     (stage0/make_crates.py), with x86 output, which isn't run
#   run.sh negative   the same with one type error added to code.rt, and then to c.rt: each must fail
#
# REPO (default the clone this is in) is the tree that stage0 runs from: while another task has the x86
# instructions changed and reference/mounts not regenerated, stage0's mounts check fails there, and an export of
# HEAD (with the A64 assembler that P4.1 uses copied in) does instead. SRC (default $REPO/compiler/backend/abi/ffi)
# is where the checked sources are. A stage0 run takes the
# side lock slot when memory allows (free+inactive+speculative >= 18 GB, JOBS=1, checked every minute), or else
# waits for the main slot (JOBS=2). Output goes under $OUT (default scratch/w3b-P4.1/runs).
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=${REPO:-$(cd "$here/../../.." && pwd)}
root=/Volumes/StorSSD/rattle
SRC=${SRC:-$repo/compiler/backend/abi/ffi}
OUT=${OUT:-$root/scratch/w3b-P4.1/runs}
base=$root/scratch/P0/base-core
mkdir -p "$OUT"
# so that a stopped run still releases its lock slot
trap 'exit 143' INT TERM

free_bytes() {
  vm_stat | LC_ALL=C awk '/Pages (free|inactive|speculative)/ { gsub("\\.", "", $NF); n += $NF } END { printf "%d", n * 16384 }'
}

lock=
take_lock() {
  while :; do
    if (($(free_bytes) >= 18000000000)) && mkdir "$root/.buildlock-b" 2>/dev/null; then
      lock=$root/.buildlock-b JOBS=1
      break
    fi
    if mkdir "$root/.buildlock" 2>/dev/null; then
      lock=$root/.buildlock JOBS=2
      break
    fi
    sleep 30
  done
  echo "$(date '+%F %T') took $lock, JOBS=$JOBS, free $(($(free_bytes) / 1000000)) MB" >> "$OUT/timeline"
}

release_lock() {
  [ -n "$lock" ] && rmdir "$lock" 2>/dev/null
  echo "$(date '+%F %T') released $lock" >> "$OUT/timeline"
  lock=
}

# stage0 TAG CRATES BACKEND: one stage0-cache.sh run on the core base, under the lock. Notes the lowest free
# memory every minute while the side slot is held.
stage0() {
  local tag=$1 crates=$2 backend=$3 cache=$OUT/cache-$3 st watcher
  [ -d "$cache" ] || /bin/cp -cR "$([ "$backend" = backend-a64 ] && echo "$root/scratch/w2-P1.10/cache-a64" ||
    echo "$root/antt-cache")" "$cache"
  rm -rf "$OUT/$tag.work" "$OUT/$tag.bin" "$OUT/$tag.bin.sums.new"
  take_lock
  trap 'release_lock' EXIT
  ( while sleep 60; do echo "$(date '+%T') free $(($(free_bytes) / 1000000)) MB" >> "$OUT/$tag.mem"; done ) &
  watcher=$!
  local s=$(date +%s)
  (cd "$repo" && JOBS=$JOBS BACKEND=$backend SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=$cache WORK=$OUT/$tag.work \
    nice -n 10 /usr/bin/time -l /opt/homebrew/bin/bash bootstrap/stage0-cache.sh "$base" "$crates" "$OUT/$tag.bin" \
    > "$OUT/$tag.out" 2> "$OUT/$tag.err")
  st=$?
  kill "$watcher" 2>/dev/null
  release_lock
  trap - EXIT
  echo "$(date '+%F %T') $tag status $st wall $(($(date +%s) - s)) s" | tee -a "$OUT/timeline"
  return $st
}

case ${1:-} in
  table)
    nice -n 10 python3 "$here/gen_table.py" "$OUT/table" "$here/abi-table.json"
    ;;
  app)
    app=$OUT/app
    AAPCS=$SRC/adapters/src/aapcs.rt python3 "$here/rattle_app.py" gen "$here/abi-table.json" "$app" || exit 1
    printf 'core %s\nos %s\n' "$repo/library/core/src/lib.rt" "$app/main.rt" > "$app/crates"
    stage0 app "$app/crates" backend-a64 || { tail -30 "$OUT/app.err"; exit 1; }
    file "$OUT/app.bin"
    codesign -v "$OUT/app.bin" && echo "codesign -v: ok"
    "$OUT/app.bin" > "$OUT/app.stdout"
    echo "app exit $?"
    python3 "$here/rattle_app.py" compare "$here/abi-table.json" "$OUT/app.stdout"
    ;;
  check)
    python3 "$here/stage0/make_crates.py" "$SRC" "$OUT/check" || exit 1
    stage0 check "$OUT/check/crates" backend || { tail -30 "$OUT/check.err"; exit 1; }
    echo "front-end check passed"
    ;;
  negative)
    status=0
    for mutant in code c; do
      python3 "$here/stage0/make_crates.py" "$SRC" "$OUT/negative-$mutant" "$mutant" || exit 1
      if stage0 "negative-$mutant" "$OUT/negative-$mutant/crates" backend; then
        echo "negative control in $mutant: stage0 PASSED, but it should have failed"
        status=1
      else
        echo "negative control in $mutant: stage0 failed, as it should:"
        grep -m3 -i -E "error|mismatch|expected" "$OUT/negative-$mutant.err"
      fi
    done
    exit $status
    ;;
  *)
    echo "usage: run.sh table|app|check|negative" >&2
    exit 2
    ;;
esac
