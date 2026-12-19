#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# link-mac.sh STORE OUT: the rest of bootstrap.sh's stage 2 for aarch64-macos (M4 step 3), after build.sh has
# built every crate of $M/tree.crates into STORE. In OUT:
#   1. antt.shims: `shims` of compiler/antt (with its dependencies' interfaces from STORE), --target aarch64-macos;
#   2. rattle.o: `link --unproved --target aarch64-macos` over the 210 objects (selfbuild's own link step, as
#      steps.sh's "$2"/*.object; for a program with `extern "Rust"` it writes the hosted Mach-O object,
#      steps.rt link_hosted_mach_object), copied from STORE/link/*/rattle;
#   3. shim.o, threads.o: compiler/backend/runtime/darwin/{shim,threads}.c as P3.9's link.sh builds them;
#   4. rattle: P4.3's link-image.sh antt.shims rattle rattle.o shim.o threads.o (Cargo, aarch64-apple-darwin,
#      CARGO_JOBS=4, under the slot .buildlock-i), then `rattle --help`.
# Steps 1-2 run the compiler under .buildlock-c. Each step's log is OUT/<step>.log; the script stops at the
# first step that fails and says which.
set -uo pipefail
M=${M:-/Volumes/StorSSD/rattle/scratch/m4-2}
store=$1 out=$2
cc1=${CC1:-$M/stage1/bootstrap}
R=$M/tree/rattle
mkdir -p "$out"
out=$(cd "$out" && pwd -P)
held=()
take() { until mkdir "$1" 2>/dev/null; do sleep 5; done; held+=("$1"); }
give() { rmdir "$1"; held=("${held[@]/$1}"); }
trap 'for s in "${held[@]}"; do [ -z "$s" ] || rmdir "$s" 2>/dev/null; done' EXIT
SLOT_C=/Volumes/StorSSD/rattle/.buildlock-c SLOT_I=/Volumes/StorSSD/rattle/.buildlock-i
timed() { local name=$1; shift; local t=$(date +%s)
  /usr/bin/time -l "$@" > "$out/$name.log" 2>&1; local st=$?
  echo "$name: exit $st, $(( $(date +%s) - t )) s, peak RSS $(awk '/maximum resident/{printf "%d MB", $1/1e6}' "$out/$name.log")"
  return $st; }

# 1. shims
key() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["keys"][sys.argv[2]])' "$store/last-build.json" "$1"; }
read -r -a antt_row < <(grep '^antt ' "$M/tree.crates")
opts=()
for d in "${antt_row[@]:2}"; do
  k=$(key "$d")
  opts+=(--interface "$store/crates/$d/$k/$d.interface" --codegen-interface "$store/crates/$d/$k/$d.codegen-interface")
done
take $SLOT_C
timed shims nice -n 10 "$cc1" shims --library-crates core,os,access,heap,global,alloc,std --crate-name antt \
  --output "$out/antt.shims" --target aarch64-macos "${opts[@]}" "${antt_row[1]}" || { echo "stopped at: shims"; exit 1; }
give $SLOT_C

# 2. the program's object, by selfbuild's link step (everything else from the store)
SB=$R/tools/arm64-port/W6.3/selfbuild.py
t=$(date +%s)
nice -n 10 python3 "$SB" build --rattle "$R" --crates "$M/tree.crates" --stage1 "$cc1" --store "$store" \
  --compile-target aarch64-macos --jobs 4 --link --slot $SLOT_C --slot-poll 5 > "$out/link.log" 2>&1
st=$?
linked=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["linked"] or "")' "$store/last-build.json")
echo "link: exit $st, $(( $(date +%s) - t )) s, $(grep -h 'link rattle' "$out/link.log" | tail -1)"
[ $st = 0 ] && [ -n "$linked" ] || { echo "stopped at: link"; tail -5 "$out/link.log"; exit 1; }
cp "$linked" "$out/rattle.o"
file "$out/rattle.o"; otool -hv "$out/rattle.o" | tail -1

# 3. the C halves
clang -arch arm64 -Wall -Werror -O2 -c "$R/compiler/backend/runtime/darwin/shim.c" -o "$out/shim.o" &&
  clang -arch arm64 -Wall -Werror -O2 -c "$R/compiler/backend/runtime/darwin/threads.c" -o "$out/threads.o" ||
  { echo "stopped at: shim.o/threads.o"; exit 1; }

# 4. the image around the object
take $SLOT_I
CARGO_JOBS=4 timed image nice -n 10 "$R/tools/arm64-port/P4.3/link-image.sh" "$out/antt.shims" "$out/rattle" \
  "$out/rattle.o" "$out/shim.o" "$out/threads.o" || { echo "stopped at: image (link-image.sh)"; tail -30 "$out/image.log"; exit 1; }
give $SLOT_I
file "$out/rattle"; shasum -a 256 "$out/rattle"
"$out/rattle" --help > "$out/help.txt" 2>&1; echo "rattle --help: exit $?"; head -20 "$out/help.txt"
