#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# link-app.sh STORE_TGZ OUTDIR [NAME]: unpacks a selfbuild store from a cross build (C2 on Modal), takes
# its linked top crate (store/link/*/NAME, default app: a Mach-O MH_OBJECT for arm64) and makes the signed
# executable OUTDIR/NAME with the tree's P3.9/link.sh (cc -arch arm64 OBJ shim.o threads.o).
set -euo pipefail
[ $# -ge 2 ] || { echo "usage: link-app.sh STORE_TGZ OUTDIR [NAME]" >&2; exit 2; }
X=${X:-/Volumes/StorSSD/rattle/scratch/w8-W8.4/w85}
tgz=$1 out=$2 name=${3:-app}
source "$X/tree/rattle/bootstrap/mac-env.sh" >/dev/null 2>&1 || true
mkdir -p "$out" && out=$(cd "$out" && pwd)
rm -rf "$out/store" && tar -xzf "$tgz" -C "$out"
objs=("$out"/store/link/*/"$name")
[ ${#objs[@]} = 1 ] && [ -f "${objs[0]}" ] || { echo "error: not exactly one linked $name in the store" >&2; exit 1; }
cp "${objs[0]}" "$out/$name.o"
LINK_DIR=$out/link "$X/tree/rattle/tools/arm64-port/P3.9/link.sh" "$out/$name.o" "$out/$name"
shasum -a 256 "$out/$name.o" "$out/$name"
