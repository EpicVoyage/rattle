#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")"
here=$PWD
root=$(cd ../../.. && pwd)
"${ANTT:-$root/build/cargo-mac/release/antt}" check -j 1 --no-cache src
w=$(mktemp -d "${TMPDIR:-/tmp}/m7-writes.XXXXXXXX")
echo "Native results: $w"
clang -arch arm64 -Wall -Wextra -Werror gateway.c gateway.S -o "$w/gateway"
"$w/gateway"
mkdir -p "$w/crate/src"
mkdir -p "$w/crate/specs"
{
    echo 'pub mod Selector'
    echo "pub mod Batch"
    echo "from Rattle.writes.types use Cond, Fixup, Branch, Condition, Address, Eq, Ne, Hs, Lo, Mi, Pl, Vs, Vc, Hi, Ls, Ge, Lt, Gt, Le, Al, Nv"
    echo "pub from Rattle.writes.specs.Batch use Bound, Ready, run"
    echo 'pub from Rattle.writes.specs.Selector use select'
    echo "pub from Rattle.core.specs.Numbers.Bits use little_endian"
    echo "from RattleGenerated.Prelude use bit_or, true, false, ◌*◌, ◌/◌, ◌-ℤ◌, ◌+◌, List, take, drop, ◌++◌"
    cat "$here/../M7-distances/src/Contract.antt"
    cat "$here/Extra.antt"
    cat "$here/Step.antt"
} > "$w/crate/specs/Lib.antt"
cp "$here/../M7-conditions/src/Selector.antt" "$w/crate/specs/"
cp "$here/Batch.antt" "$w/crate/specs/"
cp -R "$here/proofs" "$w/crate/"
python3 "$here/extract.py" > "$w/crate/src/main.rt"
cd "$root"
tools/prove/rattle-prove --threads 3 --target aarch64-macos --work "$w/work" --output "$w/test" "$@" "writes=$w/crate,core"
"$w/test"
