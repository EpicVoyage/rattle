#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# all-checks.sh OUT: W5.C's checks of the clone CLONE (default scratch/w5-W5.C/tree2/rattle), one
# after the other, each in a wave-5 build slot of its own (slot.sh lets it go between them):
#   1. harness.sh (A64 cases, floats, commands, calls, sp-cases and its negative control)
#   2. m1.sh (the M1 ladder, t1-t3)
#   3. check-s0.sh (division.rt through stage0's front end, with its negative control)
#   4. the p2.3 programs that pass at HEAD but vec_1e6 (which is built on its own):
#      hashmap_10k, println, args, read_file, read_dir_raw
# STEPS (default "harness m1 s0 p23") picks steps.
# Logs in OUT; OUT/summary.txt has one line per step.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
export CLONE=${CLONE:-/Volumes/StorSSD/rattle/scratch/w5-W5.C/tree2/rattle}
out=${1:?usage: all-checks.sh OUT}
mkdir -p "$out" && out=$(cd "$out" && pwd)
step() { local name=$1; shift; local s=$(date +%s); "$@" > "$out/$name.log" 2>&1; local st=$?
  echo "$name: exit $st, $(( $(date +%s) - s )) s" >> "$out/summary.txt"; }
touch "$out/summary.txt"
want() { case " ${STEPS:-harness m1 s0 p23} " in *" $1 "*) return 0;; esac; return 1; }
want harness && step harness "$here/slot.sh" "$here/harness.sh" "$out/harness"
want m1 && step m1 "$here/m1.sh" "$out/m1"
want s0 && step s0 "$here/check-s0.sh" "$CLONE" "$out/s0"
want p23 && (cd /Volumes/StorSSD/rattle/rattle && step p23 nice -n 10 tools/arm64-ladder/run.sh -c tools/arm64-ladder/m2/catalog.json \
  -r p2.3 -m ':(println|args|read_file|read_dir_raw|hashmap_10k)$' -t 900 -w "$out/p23" -- "$here/stage0-clone.sh")
cat "$out/summary.txt"
