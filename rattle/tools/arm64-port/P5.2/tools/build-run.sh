#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# build-run.sh COMPILER OUTDIR CRATES [STATUS [TARGET]]: COMPILER builds the crate list CRATES with selfbuild.py
# (W6.3's, from TREE) for TARGET (default aarch64-macos), 4 processes, nice -n 10, holding the build slot SLOT
# (default .buildlock-h) only while it compiles. For aarch64-macos, selfbuild's --mac-link makes the signed
# executable OUTDIR/NAME (through TREE's P3.9/link.sh, which builds TREE's shim.c and threads.c), and it runs:
# its status must be STATUS (default 0); stdout goes to OUTDIR/stdout, stderr to OUTDIR/stderr. For
# x86_64-linux it only builds and links (an x86-64 ELF; this Mac can't run it) and copies it to OUTDIR/NAME.
set -uo pipefail
[ $# -ge 3 ] || { echo "usage: build-run.sh COMPILER OUTDIR CRATES [STATUS [TARGET]]" >&2; exit 2; }
cc1=$1 out=$2 crates=$3 want=${4:-0} target=${5:-aarch64-macos}
TREE=${TREE:-/Volumes/StorSSD/rattle/scratch/p5-2/tree}
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-h}
SB=$TREE/rattle/tools/arm64-port/W6.3/selfbuild.py
mkdir -p "$out" && out=$(cd "$out" && pwd)
cp "$crates" "$out/app.crates"
name=$(awk '$2 ~ /main\.rt$/ { print $1; exit }' "$out/app.crates")
mac=(); [ "$target" = aarch64-macos ] && mac=(--mac-link "$out/$name")
until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
trap 'rmdir "$SLOT" 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM
start=$(date +%s)
jobs=${JOBS:-4}
source "$TREE/rattle/bootstrap/mac-env.sh" >/dev/null 2>&1 || true
nice -n 10 python3 "$SB" build --rattle "$TREE/rattle" --crates "$out/app.crates" --stage1 "$cc1" \
  --store "${STORE:-$out/store}" --compile-target "$target" --jobs "$jobs" --link ${mac[@]+"${mac[@]}"} > "$out/build.out" 2> "$out/build.err"
status=$?
rmdir "$SLOT"; trap - EXIT
echo "build: exit $status, $(( $(date +%s) - start )) s; $(tail -n 1 "$out/build.out")"
[ "${RUN:-1}" = 1 ] || { [ $status = 0 ] || tail -n 30 "$out/build.err"; [ $status = 0 ] && [ "$target" != aarch64-macos ] && { linked=$(sed -n 's/.*linked: //p' "$out/build.out" | tail -n 1); cp "$linked" "$out/$name"; }; exit $status; }
[ $status = 0 ] || { tail -n 30 "$out/build.err"; exit 1; }
if [ "$target" != aarch64-macos ]; then
  linked=$(sed -n 's/.*linked: //p' "$out/build.out" | tail -n 1)
  cp "$linked" "$out/$name"; file "$out/$name"; shasum -a 256 "$out/$name"; exit 0
fi
set +e; (cd "$out" && "./$name" > stdout 2> stderr); got=$?; set -e
echo "$name: exit $got (want $want); stdout: $(head -c 300 "$out/stdout")"
[ "$got" = "$want" ]
