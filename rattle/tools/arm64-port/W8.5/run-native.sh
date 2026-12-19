#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run-native.sh COMPILER OUTDIR CRATES [STATUS]: W8.4's run-app.sh, generalized. The native arm64-emitting
# compiler builds the crate list CRATES (selfbuild.py: interface, codegen-interface and object of each
# crate, then its link step, --compile-target aarch64-macos), P3.9/link.sh makes the signed executable,
# and it runs: its status must be STATUS (default 42), and its stdout goes to OUTDIR/stdout.
# Takes the build slot .buildlock-c only while the compiler runs.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
X=${X:-/Volumes/StorSSD/rattle/scratch/w8-W8.4/w85}
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-c}
JOBS=${JOBS:-4}
[ $# -ge 3 ] || { echo "usage: run-native.sh COMPILER OUTDIR CRATES [STATUS]" >&2; exit 2; }
cc1=$1 out=$2 crates=$3 want=${4:-42}
R=$X/tree/rattle
mkdir -p "$out" && out=$(cd "$out" && pwd)
cp "$crates" "$out/app.crates"
name=$(awk '$2 ~ /main\.rt$/ { print $1; exit }' "$out/app.crates")
until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
trap 'rmdir "$SLOT" 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM
set +e
/usr/bin/time -p nice -n 10 python3 "$here/../W8.4/selfbuild.py" build --rattle "$R" --crates "$out/app.crates" \
  --stage1 "$cc1" --store "$out/store" --compile-target aarch64-macos --jobs "$JOBS" --link > "$out/build.out" 2> "$out/build.err"
status=$?
set -e
rmdir "$SLOT"; trap - EXIT
tail -n 3 "$out/build.err"; tail -n 1 "$out/build.out"
[ $status = 0 ] || { echo "selfbuild: exit $status" >&2; exit 1; }
obj=$(ls "$out"/store/link/*/"$name")
cp "$obj" "$out/$name.o"
source "$R/bootstrap/mac-env.sh" >/dev/null 2>&1 || true
LINK_DIR=$out/link "$R/tools/arm64-port/P3.9/link.sh" "$out/$name.o" "$out/$name" > "$out/link.out" 2>&1
set +e; "$out/$name" > "$out/stdout"; got=$?; set -e
echo "$name: exit $got (want $want); stdout: $(head -c 200 "$out/stdout")"
[ $got = "$want" ]
