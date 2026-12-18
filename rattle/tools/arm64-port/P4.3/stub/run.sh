#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run.sh [FOLDER]: links bootstrap/image around a stub of the compiler's object and runs it (P4.3).
#
# The image's own main.rs and allocator.rs (main.rs leaves memory.rs out on macOS), with the release
# profile of its Cargo.toml (fat LTO), but none of antt: stub/antt.shims stands in for stage 2's shims,
# and stub/rattle.c for the program. That calls the shims, the Linux shim
# (compiler/backend/runtime/darwin/shim.c) and libSystem's memory functions, and exits 0 only if each
# check held. Then it checks the symbols, the signature, that the same inputs link to the same bytes,
# and that a changed object is linked again.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P)
repo=$(cd "$here/../../../.." && pwd -P)
out=${1:-$repo/../scratch/w3b-P4.3/stub}
mkdir -p "$out"
out=$(cd "$out" && pwd -P)

flags=(-arch arm64 -O2 -Wall -Werror)
# No -g, so that no object path lands in the image's debug map.
clang "${flags[@]}" -c "$repo/compiler/backend/runtime/darwin/shim.c" -o "$out/shim.o"
# No builtins, so that memcpy and the rest are calls.
clang "${flags[@]}" -fno-builtin -c "$here/rattle.c" -o "$out/rattle.o"

# The image's manifest without its library and its dependencies, which are antt's.
awk '/^\[(lib|dependencies)\]/ { skip = 1; next } /^\[/ { skip = 0 } !skip' \
  "$repo/bootstrap/image/Cargo.toml" > "$out/Cargo.toml"

link() {
  WORKSPACE=$out/workspace CARGO_TARGET_DIR=$out/target MANIFEST=$out/Cargo.toml \
    "$here/../link-image.sh" "$here/antt.shims" "$1" "$out/rattle.o" "$out/shim.o"
}

link "$out/image"
echo "--- file, signature and symbols"
file "$out/image"
codesign -dv "$out/image" 2>&1 | grep -E 'Signature|flags'
nm -m "$out/image" | grep -E ' _(main|memcpy|memmove|memset|memcmp|bcmp|rattle_linux_call|rattle_shim_stub_3a_3achurn_0000000000000005)$'
# memcpy and the rest are libSystem's: main.rs leaves memory.rs out on macOS.
nm -u "$out/image" | grep -E '^_(memcpy|memset|memcmp)$'
! nm -m "$out/image" | grep -E '\(__TEXT,__text\) external _(memcpy|memmove|memset|memcmp|bcmp)$'
otool -L "$out/image"

echo "--- run"
"$out/image" first second

echo "--- the same inputs give the same bytes"
link "$out/image.again"
cmp "$out/image" "$out/image.again"

echo "--- a changed object is linked again"
clang "${flags[@]}" -fno-builtin -DRATTLE_STUB_CHANGED -c "$here/rattle.c" -o "$out/rattle.o"
link "$out/image.changed"
if cmp -s "$out/image" "$out/image.changed"; then
  echo "error: the image didn't change with its object" >&2
  exit 1
fi
"$out/image.changed" first second | tail -2
echo "stub image: all checks held"
