#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
bin=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
cd "$(dirname "$0")"
root=$(cd ../../.. && pwd)
runtime=$root/compiler/backend/runtime/darwin
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for mode in baseline optimized; do
    flag=--baseline
    if [ "$mode" = optimized ]; then flag=--notes; fi
    out=$work/$mode
    "$bin" build --unproved --threads 3 --target aarch64-macos --crate-name app \
      --output "$out.o" --library-crates core core="$root/library/core/src/lib.rt" \
      app="$PWD/product-test.rt,core" "$flag" </dev/null 2>"$out.log" || { cat "$out.log"; exit 1; }
    if grep -F 'is left to the baseline generator' "$out.log"; then exit 1; fi
    cc -arch arm64 "$out.o" "$runtime/shim.c" "$runtime/threads.c" -o "$out"
    rc=0
    perl -e 'alarm 30; exec @ARGV or die $!' "$out" > "$out.stdout" 2> "$out.stderr" || rc=$?
    echo "$mode exit $rc"
    [ "$rc" = 42 ]
    otool -tv "$out.o" >"$out.asm"
done
cmp "$work/baseline.stdout" "$work/optimized.stdout"
cmp "$work/baseline.stderr" "$work/optimized.stderr"
python3 - "$work/optimized.asm" <<'PY'
from pathlib import Path
import re
import sys

assembly = Path(sys.argv[1]).read_text()
for name, opcode, reg, amount in [
    ("add64", "add", "x", 4), ("sub64", "sub", "x", 5),
    ("add32", "add", "w", 8), ("sub32", "sub", "[wx]", 3),
    ("wrap32", "sub", "w", 6),
]:
    body = assembly.split(f"app::{name}:\n")[1].split("\tret")[0]
    pattern = rf"\s{opcode}\s+{reg}\d+, ({reg}\d+), \1, lsl #{amount}\b"
    if not re.search(pattern, body) or "\tmul\t" in body:
        raise SystemExit(f"unexpected native product in {name}: {body}")
ordinary = assembly.split("app::ordinary:\n")[1].split("\tret")[0]
if "\tmul\t" not in ordinary:
    raise SystemExit("missing control multiply")
offsets = assembly.split("app::offsets:\n")[1].split("\tret")[0]
for pattern in [
    r"\sadd\s+w\d+, w\d+, #0xfff\b",
    r"\ssub\s+w\d+, w\d+, #0x3, lsl #12\b",
    # 4097 has two nonzero fields. It still needs the wide sequence.
    r"\sadd\s+(x\d+), x\d+, #0x1, lsl #12\n[0-9a-f]+\s+add\s+\1, \1, #0x1\b",
]:
    if not re.search(pattern, offsets):
        raise SystemExit(f"unexpected native offsets: {offsets}")
print("Verified five shifted products, two W offsets and both control sequences")
PY
