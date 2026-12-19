#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# ladder.sh PART...: W5.A's ladder runs, through compile.sh (a build slot for each program) on W5.A's bases,
# with this tree's front end. Each part's results are in OUT/ladder/PART (OUT defaults to
# /Volumes/StorSSD/rattle/scratch/w5-W5.A). PARTs:
#   fixed    instant and read_dir of P2.3's catalog, which failed to build before W5.A
#   new      this folder's catalog: sleep, hashmap_new, dirs
#   shifts   tests/dialect/panics: shift, word_shift, wide_shift and wide_shift_back (each has to panic)
#   again    the p2.3 programs that passed before W5.A: println, args, read_file, read_dir_raw, vec_1e6
#   hashmap  p2.3's hashmap_10k, which takes about 40 minutes to build
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tree=$(cd "$here/../../.." && pwd)
out=${OUT:-/Volumes/StorSSD/rattle/scratch/w5-W5.A}
cd "$tree" || exit 2
run=tools/arm64-ladder/run.sh compile=tools/arm64-port/W5.A/compile.sh m2=tools/arm64-ladder/m2/catalog.json
status=0
for part; do
  case $part in
    fixed) $run -c $m2 -r p2.3 -m '/(instant|read_dir):' -t 120 -b 10800 -w "$out/ladder/fixed" -- $compile ;;
    new) $run -c tools/arm64-port/W5.A/catalog.json -r w5.a -t 120 -b 10800 -w "$out/ladder/new" -- $compile ;;
    shifts) $run -r m1.1,m1.2 -m 'dialect/panics:(shift|word_shift|wide_shift|wide_shift_back)$' -t 60 -b 10800 \
      -w "$out/ladder/shifts" -- $compile ;;
    again) $run -c $m2 -r p2.3 -m '/(println|args|read_file|read_dir_raw|vec_1e6):' -t 300 -b 10800 -w "$out/ladder/again" -- $compile ;;
    hashmap) $run -c $m2 -r p2.3 -m '/hashmap_10k:' -t 120 -b 10800 -w "$out/ladder/hashmap" -- $compile ;;
    *) echo "ladder.sh: no part $part" >&2; exit 2 ;;
  esac || status=1
done
exit $status
