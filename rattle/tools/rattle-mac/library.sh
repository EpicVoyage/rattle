#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# library.sh NAME PATH/TO/src/lib.rt NEW_OUTPUT_DIRECTORY
set -euo pipefail
if [[ $# != 3 ]]; then
  echo "usage: $0 NAME PATH/TO/src/lib.rt NEW_OUTPUT_DIRECTORY" >&2
  exit 2
fi
here=$(cd "$(dirname "$0")" && pwd)
RATTLE_SRC=$(cd "$here/../.." && pwd)
export RATTLE_SRC
mkdir "$3"
out=$(cd "$3" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
rustc=${RUSTC:-rustc}
"$rustc" --edition 2021 --crate-type rlib --crate-name rattle_build \
  "$here/../cargo/rattle-build/src/lib.rs" -o "$tmp/librattle_build.rlib"
"$rustc" --edition 2021 "$here/library/driver.rs" \
  --extern "rattle_build=$tmp/librattle_build.rlib" -o "$tmp/driver"
"$tmp/driver" "$1" "$2" "$tmp" >"$out/build.log"
clang -arch arm64 -Wall -Werror -O2 -c "$here/library/start.c" -o "$tmp/start.o"
ar rcs "$tmp/librattle_build_objects.a" "$tmp/start.o"
cp "$tmp/rattle_bindings.rs" "$here/library/rattle.h" "$out/"
cp "$tmp/librattle_build_objects.a" "$out/"
