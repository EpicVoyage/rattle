#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# all.sh [STEP...]: W5.A's checks in order, once base-core and base-std exist (bases.sh): the ladder parts
# fixed and new (ladder.sh), core.sh's a64 and negative, the ladder part shifts, core.sh's x86, and the
# ladder parts again and hashmap. Each build takes a build slot of its own (slot.sh), so the steps run one
# after another. OUT/all.log (OUT defaults to /Volumes/StorSSD/rattle/scratch/w5-W5.A) has each step's status.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${OUT:-/Volumes/StorSSD/rattle/scratch/w5-W5.A}
log=$out/all.log
[ -f "$out/base-core/sums" ] && [ -f "$out/base-std/sums" ] || { echo "all.sh: make the bases first (bases.sh)" >&2; exit 2; }
[ $# -gt 0 ] || set -- fixed new a64 negative shifts x86 again hashmap
status=0
for step; do
  echo "$(date '+%F %T') start $step" >> "$log"
  case $step in
    fixed | new | shifts | again | hashmap) nice -n 10 bash "$here/ladder.sh" "$step" ;;
    a64 | negative | x86) nice -n 10 bash "$here/core.sh" "$step" ;;
    *) echo "all.sh: no step $step" >&2; exit 2 ;;
  esac > "$out/logs/all-$step.log" 2>&1
  code=$?
  echo "$(date '+%F %T') end $step: status $code" >> "$log"
  [ $code = 0 ] || status=1
done
exit $status
