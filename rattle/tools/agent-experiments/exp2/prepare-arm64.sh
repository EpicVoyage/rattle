#!/bin/bash
# prepare-arm64.sh STAGE1: makes arm64/SHA/ for the native path (eval.sh EVAL_TARGET=arm64, selftest.sh), SHA
# being the first 12 hex digits of STAGE1's sha256 (exp1's prepare-arm64.sh, plus the link objects):
#   stage1/bootstrap  a cp -c copy of the arm64-emitting compiler
#   lib/              core..std's interface, codegen-interface and object, built for aarch64-macos by it
#   link/shim.o, link/threads.o   P3.9/link.sh's two C objects, built once (link.sh rebuilds them otherwise)
#
#   LIB_STORE=DIR  take lib/ from a selfbuild store that this exact compiler wrote (its last-build.json's
#                  stage1_sha256 must match, and each step's --target must be aarch64-macos); files are
#                  cloned with cp -c, the store is only read. No build, no slot.
#   otherwise      build core..std with W8.4's selfbuild.py into arm64/SHA/store, from TREE (default: the W8.5
#                  tree), holding the build slot /Volumes/StorSSD/rattle/.buildlock-f (minutes of CPU).
#   RATTLE_ROOT=DIR the tree whose tools/arm64-port/P3.9/link.sh and compiler/backend/runtime/darwin/*.c are used
#                  (default: W8.5's tree, scratch/w8-W8.4/w85/tree/rattle, as W8.4/READY says).
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 1 ] && [ -x "$1" ] || { echo "usage: prepare-arm64.sh STAGE1" >&2; exit 2; }
src=$1
R=${RATTLE_ROOT:-/Volumes/StorSSD/rattle/scratch/w8-W8.4/w85/tree/rattle}
full=$(shasum -a 256 "$src" | cut -d' ' -f1)
ARM64=${ARM64_DIR:-$here/arm64}
A=$ARM64/${full:0:12}
rm -rf "$A/lib.tmp"; mkdir -p "$A/stage1" "$A/lib.tmp" "$A/link"
[ -f "$A/stage1/bootstrap" ] || /bin/cp -c "$src" "$A/stage1/bootstrap"
crates="core os access heap global alloc std"

if [ ! -f "$A/link/shim.o" ] || [ ! -f "$A/link/threads.o" ]; then
  export MACOSX_DEPLOYMENT_TARGET=${MACOSX_DEPLOYMENT_TARGET:-13.0}   # as bootstrap/mac-env.sh
  clang -arch arm64 -Wall -Werror -O2 -c "$R/compiler/backend/runtime/darwin/shim.c" -o "$A/link/shim.o"
  clang -arch arm64 -Wall -Werror -O2 -c "$R/compiler/backend/runtime/darwin/threads.c" -o "$A/link/threads.o"
  echo "prepare-arm64.sh: built $A/link/shim.o and threads.o from $R"
fi

if [ -n "${LIB_STORE:-}" ]; then
  python3 - "$LIB_STORE" "$full" "$A/lib.tmp" $crates <<'PY'
import json, os, subprocess, sys
store, sha, out, names = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
last = json.load(open(os.path.join(store, "last-build.json")))
if last.get("stage1_sha256") != sha:
    sys.exit("prepare-arm64.sh: %s was built by stage 1 %s, not %s" % (store, last.get("stage1_sha256"), sha))
keys = {c["crate"]: c["key"] for c in last["crates"]} if "crates" in last else last["keys"]
for n in names:
    d = os.path.join(store, "crates", n, keys[n])
    meta = json.load(open(os.path.join(d, "meta.json")))
    for step, info in meta["steps"].items():
        cmd = info["cmd"]
        t = [cmd[i + 1] for i, x in enumerate(cmd) if x == "--target"]
        if t != ["aarch64-macos"]:
            sys.exit("prepare-arm64.sh: %s %s was built for %s" % (n, step, t))
        if info.get("status") != 0:
            sys.exit("prepare-arm64.sh: %s %s did not succeed in %s" % (n, step, store))
        subprocess.run(["/bin/cp", "-c", os.path.join(d, "%s.%s" % (n, step)), out], check=True)
print("prepare-arm64.sh: lib/ taken from %s" % store)
PY
else
  T=${TREE:-/Volumes/StorSSD/rattle/scratch/w8-W8.4/w85/tree/rattle}
  lib=$T/library
  printf '%s\n' "core $lib/core/src/lib.rt" "os $lib/os/src/lib.rt core" "access $lib/access/src/lib.rt core os" \
    "global $lib/global/src/lib.rt core" "alloc $lib/alloc/src/lib.rt core global" \
    "heap $lib/heap/src/lib.rt core access os" "std $lib/std/src/lib.rt core access alloc global heap os" > "$A/lib.crates"
  slot=${BUILD_SLOT:-/Volumes/StorSSD/rattle/.buildlock-f}
  echo "prepare-arm64.sh: waiting for the build slot $slot"
  until mkdir "$slot" 2>/dev/null; do sleep 5; done
  trap 'rmdir "$slot" 2>/dev/null || true' EXIT
  trap 'exit 130' INT TERM
  nice -n 10 python3 "${SELFBUILD:-/Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.4/selfbuild.py}" build --rattle "$T" \
    --crates "$A/lib.crates" --stage1 "$A/stage1/bootstrap" --store "$A/store" --compile-target aarch64-macos --jobs 2
  rmdir "$slot"; trap - EXIT
  LIB_STORE=$A/store exec "$0" "$src"
fi
rm -rf "$A/lib" && mv "$A/lib.tmp" "$A/lib"
ls "$A/lib"
# The compiler that check.sh and selftest.sh use (eval.sh picks its own from READY, and calls this if needed).
echo "${full:0:12}" > "$ARM64/CURRENT"
