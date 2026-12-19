#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# warm-image.sh RATTLE SHIMS: builds the macOS image's dependencies (antt's crates and the facade library) for
# aarch64-apple-darwin in RATTLE's build/cargo, exactly as P4.3's link-image.sh lays the crate out and calls
# Cargo (same workspace, target folder, RUSTFLAGS, environment), but `cargo build --lib` in place of
# `cargo rustc --bin image`: no LTO of the image and no link. A later link-image.sh then only builds the image
# itself. SHIMS may be any antt.shims (only the bin reads it). Cargo -j ${CARGO_JOBS:-4}, nice -n 10, in the
# build slot ${SLOT:-.buildlock-i} (mkdir; removed on every exit path).
set -euo pipefail
rattle=$(cd "$1" && pwd -P); shims=$(realpath "$2")
slot=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-i}
until mkdir "$slot" 2>/dev/null; do sleep 5; done
trap 'rmdir "$slot"' EXIT
cd "$rattle"
source bootstrap/mac-env.sh
workspace=$(realpath -m build/cargo/image-mac)
target_dir=$(realpath -m build/cargo)
cargo=$HOME/.cargo/bin/cargo
rustc=$HOME/.cargo/bin/rustc
RUSTFLAGS=$(grep -o -- '-C[^"]*' bazel/rust.bzl | xargs)
mkdir -p "$workspace/objects"
install -m 644 bootstrap/image/Cargo.toml "$workspace/Cargo.toml"
install -m 644 bootstrap/image/*.rs ../antt/Cargo.lock "$workspace"
ln -sfn "$(realpath --relative-to="$workspace" ../antt)" "$workspace/antt"
ln -sfn "$(realpath --relative-to="$workspace" compiler/antt-facade)" "$workspace/facade"
install -m 644 "$shims" "$workspace/antt.shims"
cd ../antt
time env -i PATH="$PATH" HOME="$HOME" RUSTC="$rustc" RUSTFLAGS="$RUSTFLAGS" ZERO_AR_DATE=1 \
  nice -n 10 "$cargo" build --release --offline --target aarch64-apple-darwin --target-dir "$target_dir" \
  -j "${CARGO_JOBS:-4}" --manifest-path "$workspace/Cargo.toml" --lib
