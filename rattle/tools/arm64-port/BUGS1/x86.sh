#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# x86.sh COMPILER STORE OUT NAME CRATES [IMAGE]: the x86-64 Linux side of BUGS1's check, natively on the Mac.
# COMPILER (a native compiler that emits x86-64: S/bin/xstage.sh's, or W6.3's stage 1) builds the Rattle crates of CRATES (`NAME ROOT DEPS...`, the
# program last) with `--compile-target x86_64-linux` (selfbuild.py, 2 processes), then writes
#   OUT/NAME.imports.o   `rattle imports`: the ELF object that names the foreign functions, for the image
#   OUT/NAME             `rattle link --image IMAGE`, if IMAGE is given (made on Linux from the imports and C)
#   OUT/NAME.standalone  `rattle link` with no image, if the program needs none
# The caller holds the build slot.
set -uo pipefail
[ $# -ge 5 ] || { echo "usage: x86.sh COMPILER STORE OUT NAME CRATES [IMAGE]" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
tree=$(cd "$here/../../.." && pwd)
compiler=$1 store=$2 out=$3 name=$4 crates=$5 image=${6:-}
LIBS=core,os,access,heap,global,alloc,std
mkdir -p "$out" "$store"
python3 "$tree/tools/arm64-port/W6.3/selfbuild.py" build --rattle "$tree" --crates "$crates" --stage1 "$compiler" \
  --store "$store" --compile-target x86_64-linux --jobs "${JOBS:-2}" > "$out/$name.selfbuild.out" 2> "$out/$name.selfbuild.err" ||
  { tail -5 "$out/$name.selfbuild.err" >&2; exit 1; }
objs=()
for crate in $(awk '{print $1}' "$crates" | sort -t. -k1,1); do
  objs+=("$(python3 "$tree/tools/rattle-mac/crates.py" keys "$store/last-build.json" "$store" "$crate" object)")
done
"$compiler" imports --library-crates $LIBS --crate-name "$name" --output "$out/$name.imports.o" \
  --target x86_64-linux "${objs[@]}" > "$out/$name.imports.log" 2>&1 || { cat "$out/$name.imports.log" >&2; exit 1; }
if [ -n "$image" ]; then
  "$compiler" link --library-crates $LIBS --crate-name "$name" --output "$out/$name" --unproved --target x86_64-linux \
    --image "$image" "${objs[@]}" > "$out/$name.link.log" 2>&1 || { cat "$out/$name.link.log" >&2; exit 1; }
fi
"$compiler" link --library-crates $LIBS --crate-name "$name" --output "$out/$name.standalone" --unproved \
  --target x86_64-linux "${objs[@]}" > "$out/$name.standalone.log" 2>&1 || rm -f "$out/$name.standalone"
printf '%s\n' "${objs[@]}" > "$out/$name.objects"
exit 0
