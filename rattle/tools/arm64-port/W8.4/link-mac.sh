#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# link-mac.sh STORE_TGZ OUTDIR: W8.4 step 3. Unpacks the store that C2 wrote on x86-64 Linux, finds the
# linked top crate (store/link/*/bootstrap, the Mach-O MH_OBJECT that `link --target aarch64-macos` writes),
# and makes the signed arm64 executable OUTDIR/stage1/bootstrap with the W8.4 tree's P3.9/link.sh:
#   cc -arch arm64 bootstrap.o shim.o threads.o -o OUT  (ld signs ad hoc; link.sh checks codesign -v)
# shim.o and threads.o are compiled from the tree's compiler/backend/runtime/darwin/{shim,threads}.c.
set -euo pipefail
[ $# = 2 ] || { echo "usage: link-mac.sh STORE_TGZ OUTDIR" >&2; exit 2; }
W=${W:-/Volumes/StorSSD/rattle/scratch/w8-W8.4}
tgz=$1 out=$2
mkdir -p "$out" && out=$(cd "$out" && pwd)
rm -rf "$out/store" && tar -xzf "$tgz" -C "$out"
objs=("$out"/store/link/*/bootstrap)
[ ${#objs[@]} = 1 ] && [ -f "${objs[0]}" ] || { echo "error: not exactly one linked bootstrap in the store" >&2; exit 1; }
mkdir -p "$out/stage1"
cp "${objs[0]}" "$out/stage1/bootstrap.o"
LINK_DIR=$out/link "$W/tree/rattle/tools/arm64-port/P3.9/link.sh" "$out/stage1/bootstrap.o" "$out/stage1/bootstrap"
file "$out/stage1/bootstrap"
shasum -a 256 "$out/stage1/bootstrap.o" "$out/stage1/bootstrap" "$out/link/shim.o" "$out/link/threads.o"
