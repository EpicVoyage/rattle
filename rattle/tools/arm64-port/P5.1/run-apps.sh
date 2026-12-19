#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run-apps.sh COMPILER OUTDIR: P5.1's small programs. COMPILER (a native compiler with `link
# --executable`) builds each crate list below into one store (build.sh, slot .buildlock-g), its own
# link step writes the signed executable (link-exec.sh, also in the slot), and the program runs:
#
#   core-app.crates     exit 42                     (tools/arm64-ladder/ci/base-core)
#   std-app.crates      exit 0,  stdout "hello std" (tools/arm64-ladder/ci/base-std)
#   threads-app.crates  exit 42, stdout "threads 49999500000 159998400000" (P5.1/threads)
#
# Each line of OUTDIR/results.txt is "NAME exit GOT want WANT stdout ... ok|FAIL". Exit 0 if all pass.
set -uo pipefail
[ $# = 2 ] || { echo "usage: run-apps.sh COMPILER OUTDIR" >&2; exit 2; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cc1=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
out=$2
S=${S:-/Volumes/StorSSD/rattle/scratch/p5-1}
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-g}
mkdir -p "$out" && out=$(cd "$out" && pwd)
: > "$out/results.txt"
failed=0
while read -r list name want stdout; do
  "$here/build.sh" "$cc1" "$out/store" "$S/$list" > "$out/$name.build" 2>&1 || { echo "$name build FAIL" | tee -a "$out/results.txt"; failed=1; continue; }
  until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
  "$here/link-exec.sh" "$cc1" "$out/store" "$name" "$out/$name" > "$out/$name.link" 2>&1
  linked=$?
  rmdir "$SLOT"
  [ $linked = 0 ] || { echo "$name link FAIL: $(tail -n 3 "$out/$name.link")" | tee -a "$out/results.txt"; failed=1; continue; }
  "$out/$name" > "$out/$name.stdout" 2>&1
  got=$?
  text=$(head -c 200 "$out/$name.stdout")
  verdict=ok
  [ "$got" = "$want" ] || verdict=FAIL
  [ "$stdout" = "-" ] || [ "$text" = "${stdout//_/ }" ] || verdict=FAIL
  [ $verdict = ok ] || failed=1
  echo "$name exit $got want $want stdout \"$text\" $verdict" | tee -a "$out/results.txt"
done <<'LIST'
core-app.crates app 42 -
std-app.crates hello 0 hello_std
threads-app.crates threads 42 threads_49999500000_159998400000
LIST
exit $failed
