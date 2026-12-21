#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")"
here=$PWD
root=$(cd ../../.. && pwd)
"${ANTT:-$root/build/cargo-mac/release/antt}" check -j 1 --no-cache src
w=$(mktemp -d "${TMPDIR:-/tmp}/m7-steps.XXXXXXXX")
echo "Native results: $w"
mkdir -p "$w/crate/src"
cp -R "$here/native/proofs" "$w/crate/"
python3 "$here/native/extract.py" > "$w/crate/src/main.rt"
cd "$root"
tools/prove/rattle-prove --threads 3 --target aarch64-macos --work "$w/work" --output "$w/test" "$@" "branches=$w/crate,core"
"$w/test"
