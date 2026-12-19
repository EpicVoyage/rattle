#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# Builds the shim and model.c with clang for arm64 and runs it. The argument is a scratch folder.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-${TMPDIR:-/tmp}/rattle-w4.1}
mkdir -p "$out"
flags=(-arch arm64 -Wall -Werror -O1 -g)
nice -n 10 clang "${flags[@]}" -c "$here/../../../compiler/backend/runtime/darwin/shim.c" -o "$out/shim.o"
nice -n 10 clang "${flags[@]}" "$here/model.c" "$out/shim.o" -o "$out/model"
nice -n 10 "$out/model" "$out"

# The negative control: with two rules made wrong, the checks must fail.
nice -n 10 clang "${flags[@]}" -DNEGATIVE "$here/model.c" "$out/shim.o" -o "$out/model-negative"
if nice -n 10 "$out/model-negative" "$out" > "$out/negative.log"; then
    echo "negative control passed, which it must not"; exit 1
fi
echo "negative control: $(grep -c ^FAIL "$out/negative.log") failures, as expected"
