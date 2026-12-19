#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# build-c2.sh: W8.4 step 1. Builds C2, an x86-64 Linux ELF of the arm64-emitting compiler, with the
# native (arm64 Mach-O, x86-emitting) stage 1 of W6.3. Sources ($W/c2src, see README): 2a2075b +
# W6.1/patch.diff + W6.3/source-fixes.diff + scratch/w8-shared/relocations-fix.diff, generated crates by
# generate.sh with RATTLE_TARGET=aarch64-macos, compiler_source then pinned to 059c9165ee576dde. Crate
# list: W6.1's (c2.crates), roots moved to the clone.
#
#   W=/Volumes/StorSSD/rattle/scratch/w8-W8.4 build-c2.sh
#
# Takes the build slot .buildlock-i only while the driver runs, and gives it back on every exit.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
W=${W:-/Volumes/StorSSD/rattle/scratch/w8-W8.4}
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-i}
JOBS=${JOBS:-4}
STAGE1=${STAGE1:-$W/x86stage1/stage1/bootstrap}   # a cp -c copy of scratch/w6-W6.3/stage1/bootstrap
echo "6678f0efbea0835b3f699e78c5ce998bcb02e249efb67bd01d89b92a89fa3829  $STAGE1" | shasum -a 256 -c -

until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
trap 'rmdir "$SLOT" 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM
nice -n 10 python3 "$here/selfbuild.py" build --rattle "$W/c2src/rattle" --crates "$W/c2.crates" \
  --stage1 "$STAGE1" --store "$W/c2store" --compile-target x86_64-linux --jobs "$JOBS" --link "$@"
