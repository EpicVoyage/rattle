#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run-app.sh COMPILER OUTDIR: runs an arm64-emitting compiler natively on the Mac on core plus an app that
# exits 42 (tools/arm64-ladder/ci/base-core/main.rt of the W8.4 tree), with selfbuild.py and
# --compile-target aarch64-macos --link, then links the Mach-O object with P3.9/link.sh and runs it.
# Takes the build slot .buildlock-i only while the compiler runs.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
W=${W:-/Volumes/StorSSD/rattle/scratch/w8-W8.4}
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-i}
[ $# = 2 ] || { echo "usage: run-app.sh COMPILER OUTDIR" >&2; exit 2; }
cc1=$1 out=$2
mkdir -p "$out" && out=$(cd "$out" && pwd)
R=$W/tree/rattle
printf 'core %s\napp %s core\n' "$R/library/core/src/lib.rt" "$R/tools/arm64-ladder/ci/base-core/main.rt" > "$out/app.crates"
until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
trap 'rmdir "$SLOT" 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM
nice -n 10 python3 "$here/selfbuild.py" build --rattle "$R" --crates "$out/app.crates" --stage1 "$cc1" \
  --store "$out/store" --compile-target aarch64-macos --jobs 2 --link
rmdir "$SLOT"; trap - EXIT
obj=$(ls "$out"/store/link/*/app)
cp "$obj" "$out/app.o"
LINK_DIR=$out "$R/tools/arm64-port/P3.9/link.sh" "$out/app.o" "$out/app42"
set +e; "$out/app42"; status=$?; set -e
echo "app42: exit $status"
[ $status = 42 ]
