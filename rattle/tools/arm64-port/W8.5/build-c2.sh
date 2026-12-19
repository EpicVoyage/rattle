#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# build-c2.sh: W8.4's build-c2.sh on W8.5's copy of C2's sources ($X/c2src: W8.4's c2src plus the
# tables fix and its compiler_source), into a copy of W8.4's store, so that only the changed crates
# rebuild. C2 is an x86-64 Linux ELF of the arm64-emitting compiler, built by W6.3's native stage 1.
# The result is copied to $X/$OUT/c2-arm64-emitting-x86_64-linux.
#
#   OUT=c2c build-c2.sh
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
W=${W:-/Volumes/StorSSD/rattle/scratch/w8-W8.4}
X=${X:-$W/w85}
OUT=${OUT:-c2c}
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-i}
JOBS=${JOBS:-4}
STAGE1=${STAGE1:-$W/x86stage1/stage1/bootstrap}   # a cp -c copy of scratch/w6-W6.3/stage1/bootstrap
echo "6678f0efbea0835b3f699e78c5ce998bcb02e249efb67bd01d89b92a89fa3829  $STAGE1" | shasum -a 256 -c -

until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
trap 'rmdir "$SLOT" 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM
nice -n 10 python3 "$here/../W8.4/selfbuild.py" build --rattle "$X/c2src/rattle" --crates "$X/c2.crates" \
  --stage1 "$STAGE1" --store "$X/c2store" --compile-target x86_64-linux --jobs "$JOBS" --link "$@" \
  > "$X/$OUT-build.out" 2> "$X/$OUT-build.err" || { tail -40 "$X/$OUT-build.err"; tail -20 "$X/$OUT-build.out"; exit 1; }
rmdir "$SLOT"; trap - EXIT
linked=$(sed -n 's/.*linked: //p' "$X/$OUT-build.out" | tail -n 1)
mkdir -p "$X/$OUT"
cp "$linked" "$X/$OUT/c2-arm64-emitting-x86_64-linux"
tail -n 1 "$X/$OUT-build.out"
file "$X/$OUT/c2-arm64-emitting-x86_64-linux"
shasum -a 256 "$X/$OUT/c2-arm64-emitting-x86_64-linux"
