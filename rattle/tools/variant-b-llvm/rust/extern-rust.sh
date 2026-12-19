#!/bin/bash
# extern-rust.sh OUT NAME ROOT RUSTCRATE.rs: a Rattle program with an `extern "Rust"` block
# (compiler/backend/abi/ffi/README.md#rust), built through variant B on the Mac. Steps:
#   1. `rattle shims`: the Rust side of each import (rattle_shim_* functions, extern "C");
#   2. `rattle mir` of the program, then mir2ll.py + clang (build.sh's steps, without its link);
#   3. rustc: the Rust crate as an rlib, then a staticlib root that holds the shims;
#   4. one link: the Rattle object, rt/, the Darwin shim, the staticlib.
# Core-only programs (the library MIR is core's). Caller holds the build slot.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
out=$1 name=$2 root=$3 rcrate=$4
W=${WORK:-/Volumes/StorSSD/rattle/scratch/variant-b/work}
C=${COMPILER:-/Volumes/StorSSD/rattle/scratch/variant-b/bin/bootstrap}
RUSTC=${RUSTC:-/opt/homebrew/bin/rustc}
I=$W/iface
mkdir -p "$out"
common=(--library-crates core,os,access,heap,global,alloc,std --crate-name "$name" --target aarch64-macos
        --interface "$I/core.interface" --codegen-interface "$I/core.codegen-interface")
nice -n 10 "$C" shims "${common[@]}" --output "$out/$name.shims.rs" "$root"
nice -n 10 "$C" mir "${common[@]}" --output "$out/$name.mir" "$root"
rname=$(basename "$rcrate" .rs)
nice -n 10 "$RUSTC" --edition 2024 --crate-type rlib --crate-name "$rname" -O -C panic=abort "$rcrate" -o "$out/lib$rname.rlib"
# The shims come first: they start with an inner attribute.
{ cat "$out/$name.shims.rs"; echo; echo "extern crate $rname;"; } > "$out/shimroot.rs"
nice -n 10 "$RUSTC" --edition 2024 --crate-type staticlib --crate-name "${name}_shims" -O -C panic=abort \
  --extern "$rname=$out/lib$rname.rlib" -L "$out" "$out/shimroot.rs" -o "$out/lib${name}_shims.a"
MIRDEC_CACHE=$W/cache nice -n 10 python3 "$here/mir2ll.py" --cpu apple-m1 -o "$out/$name.ll" --sys-c "$out/$name.sys.c" \
  --report "$out/$name.report.json" "$W/lib/core.mir" "$out/$name.mir"
L=/opt/homebrew/opt/llvm/bin
"$L/clang" -target arm64-apple-macosx13.0.0 -O2 -fno-strict-aliasing -c "$out/$name.ll" -o "$out/$name.o" -Wno-override-module
clang -arch arm64 -mmacosx-version-min=13.0 -O2 -c "$here/rt/rt.c" -o "$out/rt.o"
clang -arch arm64 -mmacosx-version-min=13.0 -O2 -c "$here/rt/sys_darwin.c" -o "$out/sys.o"
clang -arch arm64 -mmacosx-version-min=13.0 -O2 -c "$out/$name.sys.c" -o "$out/wrap.o"
clang -arch arm64 -mmacosx-version-min=13.0 -O2 -w -c "$here/../../compiler/backend/runtime/darwin/shim.c" -o "$out/shim.o"
clang -arch arm64 -mmacosx-version-min=13.0 "$out/$name.o" "$out/rt.o" "$out/sys.o" "$out/wrap.o" "$out/shim.o" \
  "$out/lib${name}_shims.a" -o "$out/$name"
echo "extern-rust: built $out/$name"
