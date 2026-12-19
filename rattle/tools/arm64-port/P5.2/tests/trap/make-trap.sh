#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# make-trap.sh SHIM_C OUT.o: the shim of SHIM_C with trap.c in front of rattle_linux_call, as one object
# that P3.9/link.sh takes as SHIM_O.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
clang -arch arm64 -Wall -Werror -O2 -Drattle_linux_call=rattle_linux_call_inner -c "$1" -o "$work/shim.o"
clang -arch arm64 -Wall -Werror -O2 -c "$here/trap.c" -o "$work/trap.o"
ld -r -arch arm64 "$work/shim.o" "$work/trap.o" -o "$2"
