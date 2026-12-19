#!/bin/bash
# run_all.sh: arm D's whole session back to back on one warm container, then stop the app.
#   info (cold start) -> bench (decode speed, TTFT) -> D-fork -> D-serial -> D-fork-N3 (if budget allows)
set -uo pipefail
cd "$(dirname "$0")"
export MODAL_PROFILE=${MODAL_PROFILE:-rattle}
PY=${PY:-/Volumes/StorSSD/modal-venv/bin/python}
MODAL=${MODAL:-/Volumes/StorSSD/modal-venv/bin/modal}
T0=$(date +%s)
[ "${SKIP_INFO:-0}" = 1 ] || nice -n 10 $PY session.py info || { echo "info failed"; exit 1; }
nice -n 10 $PY session.py bench "1,4,16,48" || echo "bench failed (continuing)"
nice -n 10 $PY loop.py ${PFX:-}D-fork --mode fork
nice -n 10 $PY loop.py ${PFX:-}D-serial --mode serial
spent=$(LC_ALL=C awk -F'\t' 'NR > 1 && $2 != "billing" { s += $6 } END { printf "%.2f", s }' ledger.tsv)
if LC_ALL=C awk -v s="$spent" 'BEGIN { exit !(s < 4.0) }'; then
  nice -n 10 $PY loop.py ${PFX:-}D-fork-N3 --mode fork3
else
  echo "D-fork-N3 not run: ledger at \$$spent"
fi
T1=$(date +%s)
# The container's lifetime not covered by the lines above (eval.sh, gaps) plus the 120 s scaledown.
$PY - "$T0" "$T1" <<'EOF'
import sys, loop
t0, t1 = int(sys.argv[1]), int(sys.argv[2])
lines = [l.split("\t") for l in (loop.HERE / "ledger.tsv").read_text().splitlines()[1:]]
covered = sum(float(l[4]) for l in lines if l[0] >= __import__("time").strftime("%Y-%m-%d %H:%M:%S", __import__("time").localtime(t0)))
rest = max(0, (t1 - t0) - covered) + 120
loop.ledger("session", "gaps + 120 s scaledown", rest, f"session wall {t1 - t0} s")
print("session wall", t1 - t0, "s; uncovered + scaledown", round(rest, 1), "s")
EOF
$MODAL app stop rattle-exp1-armD -y 2>&1 | tail -2 || true
LC_ALL=C awk -F'\t' 'NR > 1 && $2 != "billing" { s += $6 } END { printf "ledger total: $%.4f\n", s }' ledger.tsv
