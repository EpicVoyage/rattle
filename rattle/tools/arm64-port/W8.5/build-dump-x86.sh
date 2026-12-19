#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# build-dump-x86.sh VARIANT: builds tables-dump (with x86/assembler) for x86_64-linux with W6.3's native
# x86-emitting stage 1, on C2's sources, whose crates target x86_64-linux only, and the crate list
# $X/dump-VARIANT.crates: new takes the tables crate of W8.5's c2src (the fix), old that of W8.4's c2src
# (HEAD's line.rt and routine.rt). Everything else is the same. The ELF is copied to
# $X/dump-VARIANT/tables-dump; run it on x86-64 Linux (ddc_modal.py::run) and compare the outputs.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
W=${W:-/Volumes/StorSSD/rattle/scratch/w8-W8.4}
X=${X:-$W/w85}
v=$1
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-c}
STAGE1=${STAGE1:-$W/x86stage1/stage1/bootstrap}
echo "6678f0efbea0835b3f699e78c5ce998bcb02e249efb67bd01d89b92a89fa3829  $STAGE1" | shasum -a 256 -c -
until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
trap 'rmdir "$SLOT" 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM
nice -n 10 python3 "$here/../W8.4/selfbuild.py" build --rattle "$X/c2src/rattle" --crates "$X/dump-$v.crates" \
  --stage1 "$STAGE1" --store "$X/dumpstore" --compile-target x86_64-linux --jobs 4 --link \
  > "$X/dump-$v.out" 2> "$X/dump-$v.err" || { tail -30 "$X/dump-$v.err"; exit 1; }
rmdir "$SLOT"; trap - EXIT
linked=$(sed -n 's/.*linked: //p' "$X/dump-$v.out" | tail -n 1)
mkdir -p "$X/dump-$v"; cp "$linked" "$X/dump-$v/tables-dump"
tail -n 1 "$X/dump-$v.out"; file "$X/dump-$v/tables-dump"
