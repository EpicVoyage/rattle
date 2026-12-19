#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# time-links.sh COMPILER STORE OUTDIR [ROUNDS]: times the two routes from the same 58 crate objects to a
# signed compiler, alternating, ROUNDS times (default 3), in the build slot:
#   new: COMPILER link --executable --native-object shim.o --native-object threads.o (one process),
#        with the default one thread and with --threads 4
#   old: COMPILER link (to a Mach-O object), then P3.9/link.sh: cc -arch arm64 (ld, ad hoc signing)
# and the writer alone, given the same Mach-O object: P5.1's macho-exec driver (4 threads) and
# ref/macho_exec.py, against cc alone. Prints one line per run: wall and CPU (user+sys) seconds, from
# /usr/bin/time -p. The machine is shared, and nice -n 10 yields to the rest, so CPU time is the steadier figure.
set -uo pipefail
[ $# -ge 3 ] || { echo "usage: time-links.sh COMPILER STORE OUTDIR [ROUNDS]" >&2; exit 2; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cc1=$1 store=$2 out=$3 rounds=${4:-3}
S=/Volumes/StorSSD/rattle/scratch/p5-1
SLOT=/Volumes/StorSSD/rattle/.buildlock-g
mkdir -p "$out"
objects=$(python3 -c '
import json, os, sys
s = sys.argv[1]; k = json.load(open(os.path.join(s, "last-build.json")))["keys"]
print(" ".join(os.path.join(s, "crates", n, k[n], n + ".object") for n in sorted(k, key=lambda n: n + ".object")))' "$store")
common="--library-crates core,os,access,heap,global,alloc,std --crate-name bootstrap --unproved --target aarch64-macos"
# "WALL s (cpu CPU s)": wall and user+sys seconds, from /usr/bin/time -p (decimal commas or points).
wall() { /usr/bin/time -p "$@" 2>&1 >/dev/null | tr , . | LC_ALL=C awk '/^real/ { r = $2 } /^user/ { u = $2 } /^sys/ { s = $2 } END { printf "%.2f s (cpu %.2f s)", r, u + s }'; }
until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
trap 'rmdir "$SLOT" 2>/dev/null || true' EXIT
for r in $(seq 1 "$rounds"); do
  rm -f "$out/new" "$out/new4" "$out/old.o" "$out/old"
  t=$(wall nice -n 10 "$cc1" link $common --output "$out/new" --executable --native-object $S/cobj/shim.o --native-object $S/cobj/threads.o $objects)
  echo "round $r new: link --executable           $t"
  t=$(wall nice -n 10 "$cc1" link $common --threads 4 --output "$out/new4" --executable --native-object $S/cobj/shim.o --native-object $S/cobj/threads.o $objects)
  echo "round $r new: link --executable --threads 4 $t"
  t1=$(wall nice -n 10 "$cc1" link $common --output "$out/old.o" $objects)
  t2=$(source $S/tree/rattle/bootstrap/mac-env.sh >/dev/null 2>&1; SHIM_O=$S/cobj/shim.o THREADS_O=$S/cobj/threads.o LINK_DIR=$out/cc-link wall nice -n 10 $S/tree/rattle/tools/arm64-port/P3.9/link.sh "$out/old.o" "$out/old")
  echo "round $r old: link to object $t1 + cc $t2"
  mkdir -p "$out/w" "$out/py"
  rm -f "$out/w/bootstrap" "$out/py/bootstrap"
  # Named bootstrap, as the link step's signature is (--crate-name).
  t=$(wall nice -n 10 $S/dev/macho-exec "$out/w/bootstrap" "$out/old.o" $S/cobj/shim.o $S/cobj/threads.o)
  echo "round $r writer alone (macho-exec, 4 threads) $t"
  t=$(wall nice -n 10 python3 "$here/ref/macho_exec.py" "$out/py/bootstrap" "$out/old.o" $S/cobj/shim.o $S/cobj/threads.o)
  echo "round $r reference alone (macho_exec.py)  $t"
done
cmp "$out/new" "$out/new4" && echo "link --executable: --threads 4 == --threads 1"
cmp "$out/new" "$out/w/bootstrap" && echo "link --executable == macho-exec on the link step's object"
cmp "$out/w/bootstrap" "$out/py/bootstrap" && echo "macho-exec == macho_exec.py"
shasum -a 256 "$out/new" "$out/old"
