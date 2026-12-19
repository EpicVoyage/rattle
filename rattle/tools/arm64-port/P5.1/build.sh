#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# build.sh COMPILER STORE CRATES [SELFBUILD_ARG...]: COMPILER (a native arm64-emitting Rattle) builds the
# crates of CRATES for aarch64-macos with the tree's selfbuild.py (4 processes, nice 10), holding the
# build slot .buildlock-g only while it runs. The log goes to STORE.out and STORE.err, with the wall time.
set -uo pipefail
[ $# -ge 3 ] || { echo "usage: build.sh COMPILER STORE CRATES [SELFBUILD_ARG...]" >&2; exit 2; }
cc1=$1 store=$2 crates=$3
shift 3
R=${R:-/Volumes/StorSSD/rattle/scratch/p5-1/tree/rattle}
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-g}
until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
trap 'rmdir "$SLOT" 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM
start=$(date +%s)
/usr/bin/time -l nice -n 10 python3 "$R/tools/arm64-port/W6.3/selfbuild.py" build --rattle "$R" --crates "$crates" \
  --stage1 "$cc1" --store "$store" --compile-target aarch64-macos --jobs "${JOBS:-4}" "$@" > "$store.out" 2> "$store.err"
st=$?
echo "exit $st wall $(( $(date +%s) - start )) s" >> "$store.out"
tail -n 4 "$store.out"
exit $st
