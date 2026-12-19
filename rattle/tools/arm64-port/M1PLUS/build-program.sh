#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# build-program.sh COMPILER OUTDIR CRATES NAME STATUS: the native arm64-emitting compiler builds the
# crate list CRATES (selfbuild.py: interface, codegen-interface and object of each crate, then the link
# step of the root crate NAME, whose root must be a main.rt), P3.9/link.sh makes the signed program
# OUTDIR/NAME, which runs: its exit status must be STATUS, its stdout goes to OUTDIR/stdout. W8.5's
# run-native.sh without its scratch paths, for CI. JOBS (default 3) compiler processes; SLOT, if set,
# is a lock folder held while they run (selfbuild's --slot).
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
R=$(cd "$here/../../.." && pwd)
[ $# = 5 ] || { echo "usage: build-program.sh COMPILER OUTDIR CRATES NAME STATUS" >&2; exit 2; }
cc1=$1 out=$2 crates=$3 name=$4 want=$5
mkdir -p "$out" && out=$(cd "$out" && pwd)
slot=(); [ -z "${SLOT:-}" ] || slot=(--slot "$SLOT" --slot-poll 5)
start=$(date +%s)
set +e
python3 "$R/tools/arm64-port/W6.3/selfbuild.py" build --rattle "$R" --crates "$crates" --stage1 "$cc1" \
  --store "$out/store" --compile-target aarch64-macos --jobs "${JOBS:-3}" --link ${slot[@]+"${slot[@]}"} \
  > "$out/build.out" 2> "$out/build.err"
status=$?
set -e
echo "selfbuild: exit $status, $(( $(date +%s) - start )) s"; tail -n 1 "$out/build.out"
[ $status = 0 ] || { tail -n 30 "$out/build.err" >&2; exit 1; }
obj=$(ls "$out"/store/link/*/"$name")
cp "$obj" "$out/$name.o"
export MACOSX_DEPLOYMENT_TARGET=${MACOSX_DEPLOYMENT_TARGET:-13.0}
LINK_DIR=$out/link "$R/tools/arm64-port/P3.9/link.sh" "$out/$name.o" "$out/$name" > "$out/link.out" 2>&1 ||
  { cat "$out/link.out" >&2; exit 1; }
set +e; "$out/$name" > "$out/stdout"; got=$?; set -e
echo "$name: exit $got (want $want); stdout: $(head -c 200 "$out/stdout")"
[ "$got" = "$want" ]
