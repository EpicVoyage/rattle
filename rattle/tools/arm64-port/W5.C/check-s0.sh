#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# check-s0.sh TREE OUT: the front-end check of the new division.rt through stage0's reference front
# end, as P3.6/run-stage0.sh did for HEAD's (P3.6/crates-a64), with arm64_encode, assembler,
# table_linking, recipes, x64_refinement and x64_backend from TREE. It also has x64_backend_neg, a copy
# of TREE's baseline crate where WIDE_SLOT is given a u64 for its u32: the negative control, which
# must show up as "skipped" lines while x64_backend must not. It runs bootstrap/stage0-cache.sh on
# P3.6's base (scratch/w3-P3.6/s0/x86.work, only read) in one of wave 5's build slots (.buildlock-b/-d/-e), and writes OUT/a64.{out,err}.
set -uo pipefail
tree=$(cd "$1" && pwd) out=$(mkdir -p "$2" && cd "$2" && pwd)
base=${BASE:-/Volumes/StorSSD/rattle/scratch/w3-P3.6/s0/x86.work}
here=$(cd "$(dirname "$0")" && pwd)
rm -rf "$out/neg"; cp -RL "$tree/compiler/backend/codegen/baseline/src" "$out/neg"
perl -pi -e 's/^const WIDE_SLOT: u32 = 56;$/const WIDE_SLOT: u32 = 56u64;/' "$out/neg/long/division.rt"
grep -q '56u64' "$out/neg/long/division.rt" || { echo "the negative control was not made" >&2; exit 2; }
sed -e "s#@TREE@#$tree#g; s#@NEG@#$out/neg#g" "$here/crates-a64-check.template" > "$out/crates"
lock=
until [ -n "$lock" ]; do
  for s in .buildlock-b .buildlock-d .buildlock-e; do
    if mkdir "/Volumes/StorSSD/rattle/$s" 2>/dev/null; then lock=/Volumes/StorSSD/rattle/$s; break; fi
  done
  [ -n "$lock" ] || sleep 10
done
trap 'rmdir "$lock"' EXIT
echo "slot $lock taken $(date '+%F %T')" > "$out/timeline"
rm -rf "$out/a64.work" "$out/a64.sums.new"
s=$(date +%s)
cd "$tree" && JOBS=2 BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 \
  ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-/Volumes/StorSSD/rattle/scratch/w5-W5.C/antt-cache-s0} WORK=$out/a64.work \
  nice -n 10 /usr/bin/time -l bash bootstrap/stage0-cache.sh "$base" "$out/crates" "$out/a64" \
  > "$out/a64.out" 2> "$out/a64.err"
st=$?
echo "status $st wall $(( $(date +%s) - s )) s" >> "$out/timeline"
echo "skipped lines in all: $(grep -c '^skipped ' "$out/a64.err")" >> "$out/timeline"
for c in x64_backend x64_backend_neg; do
  echo "$c: $(grep -Ec "^skipped [0-9]+ $c::" "$out/a64.err") skipped" >> "$out/timeline"
done
cat "$out/timeline"
exit $st
