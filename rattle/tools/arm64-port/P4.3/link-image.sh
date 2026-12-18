#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# link-image.sh SHIMS OUTPUT OBJECT...: the macOS form of steps.sh's lay_out_image and build_image (P4.3).
#
# On Linux the image is linked once around `rattle imports`' ELF object, and `rattle link --image` then
# joins each stage's program to it. On macOS there is no join (P4.2): stage 1 writes the whole program
# as a Mach-O object that has `_main` and names the shims, and Apple's ld links the image around it. So
# the image is the program, and each stage links its own. Here:
#
#   - no for-musl.sh (RUSTC_WRAPPER), no rust-lld, no `--target x86_64-unknown-linux-musl`;
#   - no `-Lnative=.` and no `#[link(name = "rattle.imports")]` (main.rs leaves it out on macOS), since
#     rustc would hand ld64 a `-lrattle.imports`; the objects go to ld as `-Clink-arg`s instead;
#   - no `--build-id=sha1`: ld64 writes an LC_UUID that is a hash of the output, and signs the file ad hoc.
#
# SHIMS is the antt.shims that `rattle shims` wrote. The OBJECTs are the program's object and the shim
# of Linux's system calls (compiler/backend/runtime/darwin/shim.c), in that order.
#
# Environment:
#   WORKSPACE         where the image's crate is laid out (build/cargo/image-mac)
#   CARGO_TARGET_DIR  Cargo's target folder (build/cargo)
#   MANIFEST          the Cargo.toml to lay out (bootstrap/image/Cargo.toml); the stub test gives one
#                     with no antt in it
#   CARGO, RUSTC      rustup's proxies, so that ../antt/rust-toolchain.toml picks the toolchain. mac-env.sh
#                     puts Homebrew's first on the PATH, and Cargo runs the `rustc` that it finds there.
#   CARGO_JOBS        cargo's -j (1)
set -euo pipefail

[ $# -ge 3 ] || { echo "usage: $0 SHIMS OUTPUT OBJECT..." >&2; exit 2; }
[ "$(uname -s)" = Darwin ] || { echo "error: $0 is for macOS; steps.sh's build_image links the image on Linux" >&2; exit 2; }

absolute() { (cd "$(dirname "$1")" && echo "$(pwd -P)/$(basename "$1")"); }
shims=$(absolute "$1")
output=$(absolute "$2")
shift 2
objects=()
for object in "$@"; do
  [ -f "$object" ] || { echo "error: no object $object" >&2; exit 1; }
  objects+=("$(absolute "$object")")
done

cd "$(dirname "$0")/../../.."
source bootstrap/mac-env.sh
repo=$PWD
workspace=$(realpath -m "${WORKSPACE:-build/cargo/image-mac}")
target_dir=$(realpath -m "${CARGO_TARGET_DIR:-build/cargo}")
manifest=$(realpath "${MANIFEST:-bootstrap/image/Cargo.toml}")
cargo=${CARGO:-$HOME/.cargo/bin/cargo}
rustc=${RUSTC:-$(dirname "$cargo")/rustc}
RUSTFLAGS=$(grep -o -- '-C[^"]*' bazel/rust.bzl | xargs)

# lay_out_image, with links relative to wherever the workspace is.
mkdir -p "$workspace/objects"
install -m 644 "$manifest" "$workspace/Cargo.toml"
install -m 644 bootstrap/image/*.rs ../antt/Cargo.lock "$workspace"
ln -sfn "$(realpath --relative-to="$workspace" ../antt)" "$workspace/antt"
ln -sfn "$(realpath --relative-to="$workspace" compiler/antt-facade)" "$workspace/facade"
install -m 644 "$shims" "$workspace/antt.shims"

# Cargo doesn't look into a file that a link argument names. So each object is copied under a name with
# a hash of its bytes: a new object is a new argument, and Cargo links again.
link_args=()
rm -f "$workspace"/objects/*.o
for object in "${objects[@]}"; do
  hash=$(shasum -a 256 "$object" | cut -c 1-16)
  copy=$workspace/objects/$hash-$(basename "$object")
  install -m 644 "$object" "$copy"
  link_args+=("-Clink-arg=$copy")
done

# As build_image does: none of the caller's variables but these, and Cargo still reads its configuration.
# ZERO_AR_DATE keeps ld64 from writing archive members' times into the debug map.
(cd ../antt && env -i PATH="$PATH" HOME="$HOME" ${CARGO_HOME:+"CARGO_HOME=$CARGO_HOME"} \
  ${RUSTUP_HOME:+"RUSTUP_HOME=$RUSTUP_HOME"} RUSTC="$rustc" RUSTFLAGS="$RUSTFLAGS" ZERO_AR_DATE=1 \
  "$cargo" rustc --release --offline --target aarch64-apple-darwin --target-dir "$target_dir" \
  -j "${CARGO_JOBS:-1}" --manifest-path "$workspace/Cargo.toml" --bin image -- "${link_args[@]}")

# Only when the manifest is antt's: the stub has crates of its own.
if [ "$manifest" = "$repo/bootstrap/image/Cargo.toml" ]; then
  awk 'NR == FNR { known[$0]; next } /^(source|checksum) / && !($0 in known) { print; found = 1 } END { exit found }' \
    ../antt/Cargo.lock "$workspace/Cargo.lock" >&2 || { echo "error: the image's lock file has crates that antt's lacks" >&2; exit 1; }
fi

install -m 755 "$target_dir/aarch64-apple-darwin/release/image" "$output"
codesign -v "$output"
