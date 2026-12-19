#!/bin/bash
# run_series.sh NAME "ARGS" [NAME "ARGS" ...]: loop.py runs back to back on the warm container, each
# scored in the background by evalrun.py (eval.sh, x86) as soon as it ends.
set -uo pipefail
cd "$(dirname "$0")"
export MODAL_PROFILE=${MODAL_PROFILE:-rattle}
PY=${PY:-/Volumes/StorSSD/modal-venv/bin/python}
mkdir -p logs
while [ $# -ge 2 ]; do
  name=$1 args=$2; shift 2
  [ -d runs/$name ] && { echo "skip $name (exists)"; continue; }
  nice -n 10 $PY loop.py $name $args --no-eval > logs/$name.log 2>&1
  echo "$name: exit $? $(grep -m1 -o '"wall_s_total": [0-9.]*' runs/$name/summary.json 2>/dev/null)"
  (nice -n 15 $PY evalrun.py $name >> logs/eval.log 2>&1 &)
done
