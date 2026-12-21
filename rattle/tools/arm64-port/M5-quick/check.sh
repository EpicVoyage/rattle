#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eu
bin=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
cd "$(dirname "$0")"
root=$(cd ../../.. && pwd)
work=$(mktemp -d "${TMPDIR:-/tmp}/m5.XXXXXXXX")
echo "Output $work"
runtime=$root/compiler/backend/runtime/darwin
for test in memory constant words; do
    for mode in baseline quick; do
        out="$work/$test-$mode"
        set --
        if [ "$mode" = baseline ]; then set -- --baseline; fi
        "$bin" build --unproved --threads 3 --target aarch64-macos --crate-name app \
            --output "$out.o" --library-crates core core="$root/library/core/src/lib.rt" \
            app="$PWD/$test.rt,core" "$@" </dev/null
        cc -arch arm64 "$out.o" "$runtime/shim.c" "$runtime/threads.c" -o "$out"
        rc=0
        "$out" > "$out.stdout" 2> "$out.stderr" || rc=$?
        echo "$test $mode exit $rc"
        [ "$rc" = 42 ] || exit 1
    done
    for stream in stdout stderr; do
        cmp "$work/$test-baseline.$stream" "$work/$test-quick.$stream"
    done
done
# A fallback-only build passes the exit checks but lacks the two-word leaf.
python3 -B - "$work" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "../M7-writes")
from measure import section
for mode in ("baseline", "quick"):
    text = section((Path(sys.argv[1]) / f"constant-{mode}.o").read_bytes())
    if (text[:8] == bytes.fromhex("460580d2 c0035fd6")) != (mode == "quick"):
        raise SystemExit(f"unexpected {mode} entry sequence")
PY
# Confirm the arithmetic examples also reached the flat ARM64 encoder.
python3 - "$work/words-quick.o" <<'PY'
import re
import subprocess
import sys
assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
for name, op in (("combine", "eor"), ("mix", "orr"), ("product", "mul"), ("signed", "sxtb")):
    match = re.search(rf"^app::{name}:\n((?:[0-9a-f]+\s+[^\n]+\n)+)", assembly, re.M)
    if not match:
        raise SystemExit(f"missing {name}")
    body = match[1].split("\tret")[0]
    if not re.search(rf"\s{op}\s", body) or "stp\tx29" in body:
        raise SystemExit(f"{name} did not use the expected Quick leaf lowering")
PY
# Check the first operation in each memory leaf so fallback cannot hide a gap.
python3 - "$work/memory-quick.o" <<'PY'
import re
import subprocess
import sys
assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
for name, suffix, register in (("byte", "b", "w"), ("half", "h", "w"),
                               ("word", "", "w"), ("wide", "", "x")):
    for prefix, op in (("", "ldr"), ("put_", "str")):
        label = prefix + name
        if not re.search(rf"^app::{label}:\n[0-9a-f]+\s+{op}{suffix}\s+{register}\d+,", assembly, re.M):
            raise SystemExit(f"missing native memory operation in {label}")
PY
