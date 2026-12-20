#!/bin/bash
# time-sign.sh OLD OLDSTORE NEW NEWSTORE OUT [ROUNDS]: alternates OLD's and NEW's `link --executable`, each over
# the 58 objects of its STORE's last build (which it built: the step checks that; selfbuild's order, as P5.1's
# link-exec.sh), ROUNDS times (default 3), and prints wall
# and CPU (user+sys) seconds per run, and the same for the link step to a Mach-O object alone (no signing), from /usr/bin/time -p; then cmp of every output against the first.
# The caller holds the build slot.
set -uo pipefail
old=$1 oldstore=$2 new=$3 newstore=$4 out=$5 rounds=${6:-3}
C=/Volumes/StorSSD/rattle/scratch/speed1/cobj
mkdir -p "$out"
objects() { python3 -c '
import json, os, sys
s = sys.argv[1]; k = json.load(open(os.path.join(s, "last-build.json")))["keys"]
print(" ".join(os.path.join(s, "crates", n, k[n], n + ".object") for n in sorted(k, key=lambda n: n + ".object")))' "$1"; }
common="--library-crates core,os,access,heap,global,alloc,std --crate-name bootstrap --unproved --target aarch64-macos"
exe="--executable --native-object $C/shim.o --native-object $C/threads.o"
# "WALL s (cpu CPU s, INSTRUCTIONS G instructions)" from /usr/bin/time -l; the instructions retired do not
# depend on which core (performance or efficiency) the process got, which the shared machine's load decides.
wall() { /usr/bin/time -l "$@" 2>&1 >/dev/null | tr , . | LC_ALL=C awk '$2 == "real" { r = $1; u = $3; s = $5 } /instructions retired/ { i = $1 } END { printf "%.2f s (cpu %.2f s, %.2f G instructions)", r, u + s, i / 1e9 }'; }
for r in $(seq 1 "$rounds"); do
  for which in old new; do
    cc=$old store=$oldstore; [ $which = new ] && cc=$new store=$newstore
    rm -f "$out/$which.$r"
    echo "round $r $which: link --executable $(wall nice -n 10 "$cc" link $common $exe --output "$out/$which.$r" $(objects "$store"))"
    rm -f "$out/$which.o"
    echo "round $r $which: link to an object $(wall nice -n 10 "$cc" link $common --output "$out/$which.o" $(objects "$store"))"
  done
done
first=$out/old.1
for f in "$out"/old.[0-9]* "$out"/new.[0-9]*; do cmp "$first" "$f" && echo "same: $(basename "$f")"; done
shasum -a 256 "$first"
codesign -v -v "$out/new.1" 2>&1
