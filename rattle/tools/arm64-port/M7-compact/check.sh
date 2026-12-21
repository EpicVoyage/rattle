#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d "${TMPDIR:-/tmp}/m7compact.XXXXXXXX")
echo "Test output: $work"
build=../../rattle-mac/build.sh
bash "$build" test.crates -o "$work/compact" "$@"
"$work/compact"
echo "Compact slots, fallback and gateway checks passed"

# Run the original 35-word fixture against the real object crate on macOS.
# Its stage0-only Symbol { id } type has to be mapped to three distinct symbols.
python3 - "$work" <<'PY'
from pathlib import Path
import sys
out = Path(sys.argv[1])
source = Path("../../../compiler/backend/arm64/assembler/tests/stage0/app/main.rt").read_text()
assert source.count("Symbol { id }") == 1
source = source.replace("use object::Symbol;", "use object::{Runtime, Symbol};")
source = source.replace("Symbol { id }", """match id {
        1 => Symbol::Runtime(Runtime::Panic),
        2 => Symbol::Runtime(Runtime::MapPages),
        _ => Symbol::Runtime(Runtime::Overflow),
    }""")
(out / "original.rt").write_text('#![targets("aarch64-macos")]\n' + source)
lines = Path("test.crates").read_text().splitlines()
with (out / "original.crates").open("w") as manifest:
    for line in lines[:-1]:
        name, path, *deps = line.split()
        print(name, Path(path).resolve(), *deps, file=manifest)
    print("original original.rt assembler object std", file=manifest)
PY
bash "$build" "$work/original.crates" -o "$work/original" "$@"
rc=0
"$work/original" || rc=$?
if [ "$rc" -ne 42 ]; then
    echo "Original assembler fixture returned $rc, expected 42" >&2
    exit 1
fi
echo "Default assembler golden words, relocations and joining passed"
