#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# build-stage.sh COMPILER STORE CRATES OUT: COMPILER (a native arm64-emitting Rattle) builds every crate
# of CRATES for aarch64-macos (selfbuild.py, 4 processes, in the build slot .buildlock-b), links them, and
# makes the signed executable OUT with selfbuild's --mac-link. The log goes to STORE.out and STORE.err,
# with the wall time and /usr/bin/time -l's peak RSS (the largest of the driver's children) appended.
# SB= another selfbuild.py (default: the one beside, in the W8.1 clone's tools/arm64-port/W6.3).
set -uo pipefail
[ $# = 4 ] || { echo "usage: build-stage.sh COMPILER STORE CRATES OUT" >&2; exit 2; }
cc1=$1 store=$2 crates=$3 out=$4
SB=${SB:-/Volumes/StorSSD/rattle/scratch/w8-W8.1/tree/rattle/tools/arm64-port/W6.3/selfbuild.py}
rattle=$(dirname "$(dirname "$(dirname "$(dirname "$SB")")")")
start=$(date +%s)
/usr/bin/time -l nice -n 10 python3 "$SB" build --rattle "$rattle" --crates "$crates" \
  --stage1 "$cc1" --store "$store" --compile-target aarch64-macos --jobs "${JOBS:-4}" --link --mac-link "$out" \
  --slot "${SLOT:-/Volumes/StorSSD/rattle/.buildlock-b}" --slot-poll "${SLOT_POLL:-10}" > "$store.out" 2> "$store.err"
st=$?
echo "exit $st wall $(( $(date +%s) - start )) s" >> "$store.out"
exit $st
