#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run-app.sh COMPILER OUTDIR CRATES STATUS [STDOUT]: W8.5's run-native.sh with selfbuild's --mac-link: COMPILER
# builds CRATES for aarch64-macos into a fresh store OUTDIR/store (build slot .buildlock-b, held only while
# compiling), links, makes the signed executable, runs it; its exit status must be STATUS and, if given,
# its stdout must be STDOUT.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# -ge 4 ] || { echo "usage: run-app.sh COMPILER OUTDIR CRATES STATUS [STDOUT]" >&2; exit 2; }
cc1=$1 out=$2 crates=$3 want=$4
mkdir -p "$out" && out=$(cd "$out" && pwd)
name=$(awk '$2 ~ /main\.rt$/ { print $1; exit }' "$crates")
"$here/build-stage.sh" "$cc1" "$out/store" "$crates" "$out/$name" || { echo "build failed: $(tail -n 2 "$out/store.out")"; exit 1; }
tail -n 2 "$out/store.out"
"$out/$name" > "$out/stdout"; got=$?
echo "$name: exit $got (want $want); stdout: $(head -c 200 "$out/stdout")"
[ "$got" = "$want" ] || exit 1
[ $# -lt 5 ] || [ "$(cat "$out/stdout")" = "$5" ] || { echo "stdout differs from: $5"; exit 1; }
