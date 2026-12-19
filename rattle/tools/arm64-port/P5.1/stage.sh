#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# stage.sh COMPILER STORE OUT: one stage of the self-build. COMPILER builds the 58 crates of
# scratch/p5-1/tree.crates for aarch64-macos (build.sh, 4 processes, slot .buildlock-g), then its own
# link step writes the signed executable OUT with `--executable` (link-exec.sh, in the slot): no cc, ld
# or codesign. With CC_LINK=1 it also times the old route on the same objects: the link step's Mach-O
# object (OUT.o) and P3.9/link.sh (cc) on it (OUT.cc).
set -uo pipefail
[ $# = 3 ] || { echo "usage: stage.sh COMPILER STORE OUT" >&2; exit 2; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cc1=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
store=$2 out=$3
S=${S:-/Volumes/StorSSD/rattle/scratch/p5-1}
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-g}
"$here/build.sh" "$cc1" "$store" "$S/tree.crates" || exit 1
mkdir -p "$(dirname "$out")"
until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
trap 'rmdir "$SLOT" 2>/dev/null || true' EXIT
"$here/link-exec.sh" "$cc1" "$store" bootstrap "$out" ${LINK_ARGS:-} | tee "$out.link-exec"
st=${PIPESTATUS[0]}
if [ "${CC_LINK:-0}" = 1 ]; then
  objects=$(python3 -c '
import json, os, sys
s = sys.argv[1]; k = json.load(open(os.path.join(s, "last-build.json")))["keys"]
print(" ".join(os.path.join(s, "crates", n, k[n], n + ".object") for n in sorted(k, key=lambda n: n + ".object")))' "$store")
  rm -f "$out.o" "$out.cc"
  t0=$(python3 -c 'import time; print(time.time())')
  nice -n 10 "$cc1" link --library-crates core,os,access,heap,global,alloc,std --crate-name bootstrap --output "$out.o" \
    --unproved --target aarch64-macos $objects
  t1=$(python3 -c 'import time; print(time.time())')
  (source "$S/tree/rattle/bootstrap/mac-env.sh" >/dev/null 2>&1
   SHIM_O=$S/cobj/shim.o THREADS_O=$S/cobj/threads.o LINK_DIR=$out.cc-link "$S/tree/rattle/tools/arm64-port/P3.9/link.sh" "$out.o" "$out.cc")
  t2=$(python3 -c 'import time; print(time.time())')
  python3 -c "import sys; a, b, c = map(float, sys.argv[1:]); print('old route: link step to a Mach-O object %.2f s, then cc (ld, signing) %.2f s' % (b - a, c - b))" "$t0" "$t1" "$t2" | tee -a "$out.link-exec"
fi
shasum -a 256 "$out" | tee -a "$out.link-exec"
exit $st
