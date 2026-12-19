#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run-rung.sh WORK [RUN.SH OPTION...]: a ladder rung with the native arm64-emitting compiler
# (native-a64.sh; COMPILER= picks another one, e.g. stage1b): by default M1 (m1.1..m1.4; a later
# -r RUNGS replaces it, as run.sh takes the last one), from the clone TREE (default
# scratch/w8-W8.2/tree: HEAD + W8.5/patch.diff) and native-catalog.py's catalog. The build slot SLOT
# (default .buildlock-d) is taken once and held for the whole rung, which builds without a pause
# (only the ~0.5 s runs between builds), and removed on every exit path; the hook gets SLOT=none.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# -ge 1 ] || { echo "usage: run-rung.sh WORK [RUN.SH OPTION...]" >&2; exit 2; }
work=$1; shift
W=/Volumes/StorSSD/rattle/scratch/w8-W8.2
TREE=${TREE:-$W/tree}
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-d}
mkdir -p "$work" && work=$(cd "$work" && pwd) || exit 2
cat=$work/native-catalog.json
python3 "$here/native-catalog.py" "$TREE/rattle/tools/arm64-ladder/catalog.json" "$cat" || exit 2
if [ "$SLOT" != none ]; then
  waited=0
  until mkdir "$SLOT" 2>/dev/null; do sleep 2; waited=$((waited + 2)); done
  trap 'rmdir "$SLOT" 2>/dev/null' EXIT
  trap 'exit 130' INT TERM
  echo "run-rung: took $SLOT after ${waited} s at $(date '+%F %T')"
fi
cd "$TREE/rattle" || exit 2
start=$(date +%s)
SLOT=none nice -n 10 tools/arm64-ladder/run.sh -c "$cat" -r m1.1,m1.2,m1.3,m1.4 -b 1800 -w "$work" "$@" \
  -- "$here/native-a64.sh"
status=$?
echo "run-rung: run.sh exit $status, wall $(($(date +%s) - start)) s"
exit $status
