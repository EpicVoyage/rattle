#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")"
w=$(mktemp -d "${TMPDIR:-/tmp}/m7-shift.XXXXXXXX")
echo "Native results: $w"
mkdir -p "$w/crate/src"
cp -R proofs specs "$w/crate/"
python3 extract.py > "$w/crate/src/main.rt"
cd ../../..
tools/prove/rattle-prove --threads 3 --target aarch64-macos --work "$w/work" --output "$w/test" "$@" "shift=$w/crate,std"
"$w/test"
