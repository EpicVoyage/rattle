#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# fake-compiler.sh BINARIES CRATES OUTPUT: stands in for stage0.sh in run.sh's self-test. It "compiles" by
# copying a prebuilt C program from BINARIES: the one that FAKE_PICK names for this crate, or hello.
# FAKE_PICK is "crate=binary crate=binary ...". Some names are not binaries: `fail` exits 1, `hang` never ends,
# `nothing` exits 0 without writing OUTPUT, and `exit124` exits 124 at once, as stage0.sh does when xargs
# aborts on a failed step (a build failure, not a timeout).
set -u
binaries=$1 crates=$2 output=$3
[ -s "$crates" ] || { echo "fake-compiler: no CRATES list $crates" >&2; exit 2; }
# The last line is the program: its name, its root, the crates it uses.
read -r name root _ < <(tail -n 1 "$crates")
[ "$name" = "$LADDER_CRATE" ] || { echo "fake-compiler: CRATES ends with $name, not $LADDER_CRATE" >&2; exit 2; }
[ -f "$root" ] || { echo "fake-compiler: no root $root" >&2; exit 2; }
pick=hello
for pair in ${FAKE_PICK:-}; do
  [ "${pair%%=*}" = "$name" ] && pick=${pair#*=}
done
echo "fake-compiler: $name ($root) -> $pick"
case $pick in
  fail) echo "error: fake-compiler was told to fail" >&2; exit 1 ;;
  hang) while :; do sleep 1; done ;;
  nothing) exit 0 ;;
  exit124) echo "xargs: bash: exited with status 255; aborting" >&2; exit 124 ;;
  *) cp "$binaries/$pick" "$output" ;;
esac
