#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")"
here=$PWD
root=$(cd ../../.. && pwd)
"${ANTT:-$root/build/cargo-mac/release/antt}" check -j 1 --no-cache src
python3 oracle.py
w=$(mktemp -d "${TMPDIR:-/tmp}/m7-conditions.XXXXXXXX")
echo "Native results: $w"
mkdir -p "$w/crate/src"
mkdir -p "$w/crate/specs"
{
    echo 'pub mod Selector'
    echo 'pub from Rattle.conditions.specs.Selector use select'
    cat "$here/../M7-distances/src/Contract.antt"
} > "$w/crate/specs/Lib.antt"
cp "$here/src/Selector.antt" "$w/crate/specs/"
cp -R "$here/proofs" "$w/crate/"
python3 "$here/extract.py" > "$w/crate/src/main.rt"
cd "$root"
tools/prove/rattle-prove --threads 3 --target aarch64-macos --work "$w/work" --output "$w/test" "$@" "conditions=$w/crate,core"
"$w/test"
