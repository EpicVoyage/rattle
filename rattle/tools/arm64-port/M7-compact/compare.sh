#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eu
if [ "$#" -ne 2 ]; then
    echo "Usage: bash compare.sh STANDARD_COMPILER COMPACT_COMPILER" >&2
    exit 2
fi
standard=$(python3 -c 'import os,sys; print(os.path.abspath(sys.argv[1]))' "$1")
compact=$(python3 -c 'import os,sys; print(os.path.abspath(sys.argv[1]))' "$2")
cd "$(dirname "$0")"
root=$(mktemp -d "${TMPDIR:-/tmp}/m7compare.XXXXXXXX")
echo "Comparison output: $root"
run() {
    mkdir "$root/$1"
    TMPDIR="$root/$1" RATTLE_BIN="$2" RATTLE_LIB=none bash check.sh --store "$root/$1/store"
}
run standard "$standard"
run compact "$compact"
python3 -B - "$root" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, "../M7-writes")
from measure import section

def size(mode, program):
    binary, = (Path(sys.argv[1]) / mode).glob("m7compact.*/" + program)
    return len(section(binary.read_bytes()))

for name in ("compact", "original"):
    before, after = size("standard", name), size("compact", name)
    print(f"{name} __text: {before} -> {after} bytes ({(after / before - 1):+.2%})")
PY
