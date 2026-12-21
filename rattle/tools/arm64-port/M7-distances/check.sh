#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")"
here=$PWD
root=$(cd ../../.. && pwd)
"${ANTT:-$root/build/cargo-mac/release/antt}" check -j 1 --no-cache src
w=$(mktemp -d "${TMPDIR:-/tmp}/m7-distances.XXXXXXXX")
echo "Native results: $w"
mkdir -p "$w/crate/src"
mkdir -p "$w/crate/specs"
cp "$here/src/Contract.antt" "$w/crate/specs/Lib.antt"
cp -R "$here/proofs" "$w/crate/"
python3 "$here/extract.py" > "$w/crate/src/main.rt"
cd "$root"
tools/prove/rattle-prove --threads 3 --target aarch64-macos --work "$w/work" --output "$w/test" "$@" "distances=$w/crate,core"
"$w/test"
