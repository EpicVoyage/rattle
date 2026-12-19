#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# run.sh [OUT]: builds dot.c for ARMv8.6-A + I8MM + BF16 and runs it on one P-core-preferring thread,
# only on a chip with FEAT_I8MM and FEAT_BF16 (M2 and later). Prints the chip and the table.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-${TMPDIR:-/tmp}/m1plus-dot}
for f in FEAT_I8MM FEAT_BF16; do
  [ "$(sysctl -n hw.optional.arm.$f 2>/dev/null)" = 1 ] || { echo "this chip has no $f"; exit 0; }
done
clang -O2 -arch arm64 -march=armv8.6-a+i8mm+bf16+fp16 "$here/dot.c" -o "$out"
sysctl -n machdep.cpu.brand_string
nice -n 10 "$out"
