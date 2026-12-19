#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# harness.sh OUT: the A64 harness on the backend-a64 of CLONE (default scratch/w5-W5.C/tree/rattle):
# run-cases.sh, floats/run.sh, commands/check.py, calls/run.sh, and sp-cases.sh with frame 4096 (the
# sp-relative path) and 4080 (its negative control, which must fail). Run it under slot.sh. Each
# suite's log is OUT/<suite>.log; the summary is OUT/summary.txt. Exit 0 only if all pass and the
# negative control fails.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
clone=${CLONE:-/Volumes/StorSSD/rattle/scratch/w5-W5.C/tree/rattle}
out=${1:?usage: harness.sh OUT}
mkdir -p "$out" && out=$(cd "$out" && pwd)
h=$clone/tools/a64-harness
export ANTT=/Volumes/StorSSD/rattle/rattle/build/cargo-mac/release/antt
export ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-/Volumes/StorSSD/rattle/scratch/w5-W5.C/antt-cache}
export BACKEND=$clone/bootstrap/backend-a64
: > "$out/summary.txt"
status=0
note() { echo "$1: $2 ($(tail -1 "$out/$1.log"))" | tee -a "$out/summary.txt"; }
run() {  # NAME WANT(0 pass, 1 fail) COMMAND...
  local name=$1 want=$2; shift 2
  nice -n 10 "$@" > "$out/$name.log" 2>&1; local st=$?
  if [ $want = 0 ] && [ $st = 0 ]; then note "$name" "pass"
  elif [ $want = 1 ] && [ $st != 0 ]; then note "$name" "failed, as the negative control must"
  else note "$name" "UNEXPECTED exit $st"; status=1; fi
}
run cases 0 bash "$h/run-cases.sh" "$out/cases"
run floats 0 bash "$h/floats/run.sh" "$out/floats"
rm -rf "$out/commands"
run commands 0 python3 -I "$h/commands/check.py" "$out/commands" --backend "$BACKEND" --antt "$ANTT"
rm -rf "$out/calls-tree"; cp -cR "$BACKEND" "$out/calls-tree"
# calls/run.sh wants absolute mounts (INTERFACES.md section 10).
perl -pi -e 's#"(\.\./)+#"'"$clone"'/#g' "$out/calls-tree/antt-project.json" 2>/dev/null
run calls 0 bash "$h/calls/run.sh" "$out/calls-tree" "$out/calls"
REPO=$clone run sp-4096 0 bash "$here/sp-cases.sh" "$out/sp-4096" 4096
REPO=$clone run sp-4080-neg 1 bash "$here/sp-cases.sh" "$out/sp-4080" 4080
exit $status
