#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export OUT_DIR="$work/lib"
../../../tools/rattle-mac/library.sh kit ../../../tools/cargo/tests/boundary/rattle/kit/src/lib.rt "$OUT_DIR"
cd "$work"
lib="$OUT_DIR/librattle_build_objects.a"
lipo -verify_arch arm64 "$lib"
clang -arch arm64 -Wall -Werror -I"$OUT_DIR" "$OLDPWD/consumer.c" "$lib" -o c-test
"${RUSTC:-rustc}" --edition 2021 "$OLDPWD/consumer.rs" -L "$OUT_DIR" -l static=rattle_build_objects -o rust-test
for consumer in c-test rust-test; do
    perl -e 'alarm 30; exec @ARGV or die $!' "./$consumer"
    echo "$consumer passed"
done
