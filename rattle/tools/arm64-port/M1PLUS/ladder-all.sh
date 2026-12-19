#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# ladder-all.sh WORK: the ladder's rungs past M1 with the native arm64-emitting compiler, in LANES
# parallel run.sh lanes (default 4), each building with one compiler process.
#   1. native-catalog.py (W8.2) on TREE's catalog, then lanes.py: lane catalogs and warm crate lists;
#   2. selfbuild.py builds every library crate the programs use into WORK/store-warm (JOBS=LANES);
#   3. each lane gets an APFS clone of that store and runs tools/arm64-ladder/run.sh with W8.2's hook
#      native-a64.sh (COMPILER, its own STORE, JOBS=1, SLOT=none), into WORK/lane-K.
# The build slot SLOT (default .buildlock-f) is held for steps 2-3 only and removed on every exit.
# Variables: W82 (default ../W8.2), TREE (default scratch/m1plus/tree), COMPILER (default scratch/m1plus/compiler/bootstrap),
# RUNGS (default m2.1..m2.9,m3.1,m3.2), LANES, TIMEOUT (run seconds, default 60), WARM=0 skips step 2.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: ladder-all.sh WORK" >&2; exit 2; }
work=$1
M=/Volumes/StorSSD/rattle/scratch/m1plus
TREE=${TREE:-$M/tree}
COMPILER=${COMPILER:-$M/compiler/bootstrap}
RUNGS=${RUNGS:-m2.1,m2.2,m2.3,m2.4,m2.5,m2.6,m2.7,m2.8,m2.9,m3.1,m3.2}
LANES=${LANES:-4}
TIMEOUT=${TIMEOUT:-60}
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-f}
W82=${W82:-$(cd "$here/../W8.2" && pwd)}   # W8.2's hook and catalog filter (not in HEAD's tree)
hook=$W82/native-a64.sh
mkdir -p "$work" && work=$(cd "$work" && pwd) || exit 2
python3 "$W82/native-catalog.py" "$TREE/rattle/tools/arm64-ladder/catalog.json" \
  "$work/native-catalog.json" || exit 2
python3 "$here/lanes.py" "$work/native-catalog.json" "$TREE/rattle" "$work/lanes" "$LANES" "$RUNGS" || exit 2

pids=()
cleanup() {
  for p in ${pids[@]+"${pids[@]}"}; do kill -TERM -- "-$p" 2>/dev/null; done
  # Whatever is left of the lanes: every process of theirs names a path under WORK/lane-K or store-K.
  pkill -TERM -f "$work/(lane|store)" 2>/dev/null
  sleep 1
  pkill -KILL -f "$work/(lane|store)" 2>/dev/null
  rmdir "$SLOT" 2>/dev/null
}
waited=0
until mkdir "$SLOT" 2>/dev/null; do sleep 5; waited=$((waited + 5)); done
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
echo "ladder-all: took $SLOT after $waited s at $(date '+%F %T')"
t0=$(date +%s)

if [ "${WARM:-1}" = 1 ]; then
  for f in "$work"/lanes/warm-*.crates; do
    s=$(date +%s)
    nice -n 10 python3 "$TREE/rattle/tools/arm64-port/W6.3/selfbuild.py" build --rattle "$TREE/rattle" --crates "$f" \
      --stage1 "$COMPILER" --store "$work/store-warm" --compile-target aarch64-macos --jobs "$LANES" \
      > "$work/$(basename "$f" .crates).out" 2> "$work/$(basename "$f" .crates).err"
    echo "ladder-all: warm $(basename "$f"): selfbuild exit $?, $(($(date +%s) - s)) s; $(tail -n 1 "$work/$(basename "$f" .crates).out")"
  done
fi

set -m  # each lane in a process group of its own, so that cleanup can stop the whole lane
for k in $(seq 1 "$LANES"); do
  rm -rf "$work/store-$k"
  cp -c -R "$work/store-warm" "$work/store-$k" || exit 2
  rm -f "$work/store-$k/last-build.json"
  ( cd "$TREE/rattle" &&
    COMPILER=$COMPILER STORE=$work/store-$k SLOT=none JOBS=1 nice -n 10 tools/arm64-ladder/run.sh \
      -c "$work/lanes/lane-$k.json" -r all -t "$TIMEOUT" -b 3600 -w "$work/lane-$k" -- "$hook" \
      > "$work/lane-$k.out" 2>&1
    echo "lane $k: run.sh exit $?, wall $(($(date +%s) - t0)) s" >> "$work/lane-$k.out" ) &
  pids+=($!)
done
for p in "${pids[@]}"; do wait "$p"; done
pids=()
echo "ladder-all: all lanes done, wall $(($(date +%s) - t0)) s at $(date '+%F %T')"
grep -h '^summary' "$work"/lane-*.out
