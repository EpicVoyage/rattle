#!/bin/bash
# time-writer.sh OBJECT OUT [ROUNDS]: P5.1's macho-exec (the executable writer alone, 4 threads), built from
# HEAD's sign.rt (writer-old) and from the clone's (writer-new) by the same compiler, alternating on the
# same Mach-O object; then P5.1's Python reference once, and cmp of every output. The caller holds the slot.
set -uo pipefail
S=/Volumes/StorSSD/rattle/scratch/speed1
obj=$1 out=$2 rounds=${3:-5}
C=$S/cobj
# "WALL s (cpu CPU s, INSTRUCTIONS G instructions)" from /usr/bin/time -l; the instructions retired do not
# depend on which core (performance or efficiency) the process got, which the shared machine's load decides.
wall() { /usr/bin/time -l "$@" 2>&1 >/dev/null | tr , . | LC_ALL=C awk '$2 == "real" { r = $1; u = $3; s = $5 } /instructions retired/ { i = $1 } END { printf "%.2f s (cpu %.2f s, %.2f G instructions)", r, u + s, i / 1e9 }'; }
for r in $(seq 1 "$rounds"); do
  for w in old new; do
    mkdir -p "$out/$w.$r"; rm -f "$out/$w.$r/bootstrap"
    echo "round $r writer-$w $(wall nice -n 10 $S/writer-$w/macho-exec "$out/$w.$r/bootstrap" "$obj" $C/shim.o $C/threads.o)"
  done
done
mkdir -p "$out/py"; rm -f "$out/py/bootstrap"
echo "reference (macho_exec.py, hashlib) $(wall nice -n 10 python3 $S/tree2/rattle/tools/arm64-port/P5.1/ref/macho_exec.py "$out/py/bootstrap" "$obj" $C/shim.o $C/threads.o)"
for f in "$out"/*/bootstrap; do cmp "$out/py/bootstrap" "$f" && echo "same as the reference: ${f#$out/}"; done
