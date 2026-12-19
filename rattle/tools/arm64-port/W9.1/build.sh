#!/usr/bin/env bash
# TREE=DIR build.sh STORE [selfbuild options...] (TREE: the clone, default $W/tree-fix): builds compiler/cli/rattle's closure with the native x86-emitting
# stage 1 under the wave's slot. selfbuild.py takes the slot with mkdir (polling every 5 s) only while its
# processes run, and removes it on every exit path (normal end, failure, SIGTERM, SIGINT).
set -euo pipefail
W=/Volumes/StorSSD/rattle/scratch/w9-W9.1
store=$1; shift
tree=${TREE:-$W/tree-fix}
exec nice -n 10 python3 "$tree/rattle/tools/arm64-port/W6.3/selfbuild.py" build \
  --rattle "$tree/rattle" --top compiler/cli/rattle \
  --stage1 "$W/stage1/bootstrap" --store "$store" \
  --compile-target x86_64-linux --jobs 4 \
  --slot /Volumes/StorSSD/rattle/.buildlock-e --slot-poll 5 "$@"
