#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# native-a64.sh CRATES OUTPUT: the compiler command for tools/arm64-ladder/run.sh that builds a ladder
# program with a native arm64-emitting Rattle compiler (no stage0):
#     tools/arm64-ladder/run.sh -r m1.1,m1.2,m1.3,m1.4 -- $PWD/tools/arm64-ladder/native/native-a64.sh
# (run-rung.sh beside it does that with the build slot and native-catalog.py's catalog).
#
# 1. selfbuild.py (tools/arm64-port/W6.3, content-keyed) runs interface, codegen-interface and object of
#    every crate in CRATES with --compile-target aarch64-macos into the shared STORE, so the library
#    crates (core, ...) are built once for the whole rung and the program crate each time.
# 2. `COMPILER link --unproved --target aarch64-macos` over every crate's object, in the order of
#    steps.sh's "$2"/*.object glob (as selfbuild.py's own link, which only links a root named main.rt).
# 3. P3.9/link.sh: cc -arch arm64 OBJ shim.o threads.o, ld signs ad hoc, codesign -v (W8.4/W8.5's
#    Mac link step; shim.o and threads.o built once into STORE/mac).
#
# Variables:
#   COMPILER  the arm64-emitting compiler (default scratch/w8-W8.2/compiler/bootstrap, a copy of
#             W8.5's native5/bootstrap, sha256 ed04ae30...0d891; give stage1b or any other here)
#   STORE     selfbuild's store (default scratch/w8-W8.2/store-<first 12 of COMPILER's sha256>)
#   SLOT      the build slot, held only while compiler processes run (default .buildlock-d; none: no slot)
#   JOBS      compiler processes at once (default 3)
#   RATTLE    the tree whose tools are used (default LADDER_REPO, else this script's repository)
# The program's crate runs only the program's steps; a failed library step is cached as failed by
# selfbuild (rerun with RETRY=1). Each phase's wall time goes to the log as "native-a64: phase ... s".
set -uo pipefail
[ $# = 2 ] || { echo "usage: native-a64.sh CRATES OUTPUT" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
W=/Volumes/StorSSD/rattle/scratch/w8-W8.2
manifest=$1 output=$2
RATTLE=${RATTLE:-${LADDER_REPO:-$(cd "$here/../../.." && pwd)}}
COMPILER=${COMPILER:-$W/compiler/bootstrap}
[ -x "$COMPILER" ] || { echo "native-a64: no compiler $COMPILER" >&2; exit 2; }
sha=$(shasum -a 256 "$COMPILER" | cut -c 1-64)
STORE=${STORE:-$W/store-${sha:0:12}}
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-d}
JOBS=${JOBS:-3}
folder=${LADDER_DIR:-$(dirname "$output")}
selfbuild=$RATTLE/tools/arm64-port/W6.3/selfbuild.py
libs=core,os,access,heap,global,alloc,std   # selfbuild.py's LIBRARY_CRATES
mkdir -p "$STORE" "$folder"
now() { perl -MTime::HiRes=time -e 'printf "%.2f", time'; }
since() { perl -e "printf '%.1f', $(now) - $1"; }
echo "native-a64: compiler $COMPILER (sha256 $sha), store $STORE, tree $RATTLE" >&2

# selfbuild.py writes STORE/last-build.json; the store lock keeps two hooks from mixing theirs up.
lock=$STORE.lock
until mkdir "$lock" 2>/dev/null; do sleep 1; done
trap 'rmdir "$lock" 2>/dev/null' EXIT
trap 'exit 130' INT TERM

t0=$(now)
rm -f "$STORE/last-build.json"  # so that a selfbuild that stops early shows no other build's problems
slot=(--slot "$SLOT"); [ "$SLOT" = none ] && slot=()
retry=(); [ "${RETRY:-0}" = 1 ] && retry=(--retry-failed)
nice -n 10 python3 "$selfbuild" build --rattle "$RATTLE" --crates "$manifest" --stage1 "$COMPILER" \
  --store "$STORE" --compile-target aarch64-macos --jobs "$JOBS" --slot-poll 2 ${slot[@]+"${slot[@]}"} ${retry[@]+"${retry[@]}"} \
  > "$folder/selfbuild.out" 2> "$folder/selfbuild.err"
status=$?
cp "$STORE/last-build.json" "$folder/last-build.json" 2>/dev/null
grep -E '^(.{8} (start|end) |PROBLEM|ok )' "$folder/selfbuild.err" "$folder/selfbuild.out" -h | grep -v ' start ' >&2
echo "native-a64: phase steps $(since "$t0") s (selfbuild exit $status)" >&2
if [ $status != 0 ]; then
  # The failed steps' stderr, which says why.
  python3 - "$folder/last-build.json" >&2 <<'EOF'
import json, sys
s = json.load(open(sys.argv[1]))
for p in s["problems"]:
    print("--- %s %s:" % (p["crate"], p["step"]))
    print("\n".join(p["text"].rstrip().splitlines()[-25:]))
    last = [l for l in p["text"].splitlines() if l.startswith("error")]
    if last:
        print("error: %s %s: %s" % (p["crate"], p["step"], last[-1][:150]))
EOF
  exit 1
fi

# Link: every object, sorted as "$name.object".
name=$(tail -n 1 "$manifest" | awk '{print $1}')
objs=$(python3 - "$folder/last-build.json" "$STORE" <<'EOF'
import json, os, sys
s = json.load(open(sys.argv[1]))
for n in sorted(s["keys"], key=lambda n: n + ".object"):
    print(os.path.join(sys.argv[2], "crates", n, s["keys"][n], n + ".object"))
EOF
)
rmdir "$lock"; trap - EXIT
# The program's runtime sizes, as bazel/rules.bzl's _runtime_options gives them to the link step.
sizes=$(python3 - "$folder/program.json" <<'EOF2'
import json, sys
try:
    flags = json.load(open(sys.argv[1])).get("flags", {})
except OSError:
    flags = {}
for name in ("foreign_stack", "stack_size", "table_space"):
    if flags.get(name):
        print("--" + name.replace("_", "-"), flags[name])
EOF2
)
[ -z "$sizes" ] || echo "native-a64: link options $sizes" >&2
t1=$(now)
obj=$folder/$name.linked.o
rm -f "$obj"
# shellcheck disable=SC2086
nice -n 10 "$COMPILER" link --library-crates "$libs" --crate-name "$name" --output "$obj" --unproved \
  --target aarch64-macos $sizes $objs > "$folder/link.log" 2>&1
status=$?
cat "$folder/link.log" >&2
echo "native-a64: phase link $(since "$t1") s (exit $status)" >&2
[ $status = 0 ] && [ -f "$obj" ] || { echo "error: link: exit $status" >&2; exit 1; }

# The Mac step: cc with the shim and the runtime's C half, codesign.
t2=$(now)
source "$RATTLE/bootstrap/mac-env.sh" >/dev/null 2>&1 || true
mac=$STORE/mac
if [ ! -f "$mac/threads.o" ]; then
  mkdir -p "$mac.tmp.$$" &&
    clang -arch arm64 -Wall -Werror -O2 -c "$RATTLE/compiler/backend/runtime/darwin/shim.c" -o "$mac.tmp.$$/shim.o" &&
    clang -arch arm64 -Wall -Werror -O2 -c "$RATTLE/compiler/backend/runtime/darwin/threads.c" -o "$mac.tmp.$$/threads.o" &&
    { mv "$mac.tmp.$$" "$mac" 2>/dev/null || rm -rf "$mac.tmp.$$"; }
fi
SHIM_O=$mac/shim.o THREADS_O=$mac/threads.o LINK_DIR=$folder/link \
  "$RATTLE/tools/arm64-port/P3.9/link.sh" "$obj" "$output" >&2
status=$?
echo "native-a64: phase mac-link $(since "$t2") s (exit $status); total $(since "$t0") s" >&2
exit $status
