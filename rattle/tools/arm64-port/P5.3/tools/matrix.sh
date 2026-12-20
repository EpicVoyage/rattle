#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# matrix.sh TREE STORE WORK [SHARDS]: runs P5.3's std matrix (matrix-select.py's 324 ladder programs) with the
# native compiler on TREE, through W8.2's hook (native-a64.sh) and the ladder's run.sh, in SHARDS (default 3)
# parallel shards. STORE must already hold TREE's core..std (probes.sh builds them); each shard gets a copy,
# so that the shards don't wait on one store lock, and builds with one process (JOBS=1). The caller holds the
# build slot. Then each program that passed runs once more, alone, with RATTLE_SHIM_LOG=2 (ladder.pl's run, so
# as before), and its stderr lists the calls that reached the shim (not during the builds: the native compiler
# has the shim too). WORK/results.tsv joins the shards' rows; WORK/modules.tsv has each program's module.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
tree=$(cd "$1" && pwd) store=$2 work=$3 shards=${4:-3}
S=/Volumes/StorSSD/rattle/scratch/p5-3
compiler=${COMPILER:-$S/bin/native}
R=$tree/rattle
mkdir -p "$work" && work=$(cd "$work" && pwd)
python3 "$R/tools/arm64-port/W8.2/native-catalog.py" "$R/tools/arm64-ladder/catalog.json" "$work/native-catalog.json" > /dev/null || exit 2
python3 "$here/matrix-select.py" "$work/native-catalog.json" modules > "$work/modules.tsv"
pids=()
for k in $(seq 0 $((shards - 1))); do
  ids=$(awk -F'\t' -v k=$k -v n=$shards '(NR - 1) % n == k { print $1 }' "$work/modules.tsv")
  regex=$(printf '%s\n' $ids | perl -ne 'chomp; push @a, quotemeta; END { print "^(?:", join("|", @a), ")\$" }')
  mkdir -p "$work/shard$k"
  rm -rf "$work/store$k"; cp -Rc "$store" "$work/store$k"; rm -rf "$work/store$k.lock"
  ( cd "$R" && COMPILER=$compiler STORE=$work/store$k SLOT=none JOBS=1 RATTLE=$R LADDER_REPO=$R \
      tools/arm64-ladder/run.sh -c "$work/native-catalog.json" -r m2 -m "$regex" -t 30 -b 1800 -q -w "$work/shard$k" \
      -- "$R/tools/arm64-port/W8.2/native-a64.sh" > "$work/shard$k.out" 2>&1 ) &
  pids+=($!)
done
for p in "${pids[@]}"; do wait $p; done
head -n 1 "$work/shard0/results.tsv" > "$work/results.tsv"
for k in $(seq 0 $((shards - 1))); do tail -n +2 "$work/shard$k/results.tsv" >> "$work/results.tsv"; done
tail -n 2 "$work"/shard*.out
# The shim's calls, from a second run of each passing program.
awk -F'\t' '$3 == "PASS" { print $9 }' "$work/results.tsv" > "$work/passed.txt"
for k in $(seq 0 $((shards - 1))); do
  find "$work/shard$k" -name program.json | while read -r pj; do
    folder=$(dirname "$pj")
    id=$(perl -MJSON::PP -0777 -ne 'print decode_json($_)->{id}' "$pj")
    grep -qxF "$id" "$work/passed.txt" && [ -x "$folder/program" ] || continue
    ( cd "$R" && RATTLE_SHIM_LOG=2 perl tools/arm64-ladder/ladder.pl run "$folder" "$folder/program" 30 "$R" > "$folder/shim-run.tsv" 2>&1 )
    cp "$folder/stderr" "$folder/shim.log"
  done
done
echo "shim logs: $(find "$work" -name shim.log | wc -l | tr -d ' ') of $(wc -l < "$work/passed.txt" | tr -d ' ') passing programs"
