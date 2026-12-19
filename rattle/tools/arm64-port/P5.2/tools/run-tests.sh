#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run-tests.sh TREE STORE OUT [TEST...]: builds each test of tests/ (io memory time files by default) for
# aarch64-macos with the native compiler, on TREE's core..std, into one shared selfbuild STORE (so std
# is built once per tree), and runs it in OUT/TEST/: stdin is three lines, and the exit status and
# stdout go to OUT/TEST/result. With RATTLE_SHIM_LOG=2 it runs it again, and OUT/TEST/shim-calls counts
# the calls that reached the shim, by name.
# NOLOG=1 skips the RATTLE_SHIM_LOG=2 run.
# TARGET=x86_64-linux builds the same tests with X86 (W8.4's x86-emitting stage 1) and only builds them.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
tree=$(cd "$1" && pwd) store=$2 out=$3; shift 3
tests=${*:-io memory time files}
target=${TARGET:-aarch64-macos}
P=/Volumes/StorSSD/rattle/scratch/p5-2
compiler=${COMPILER:-$P/bin/native}
[ "$target" = aarch64-macos ] || compiler=${X86:-$P/bin/x86stage1}
T=${TESTS:-$here/../tests}
L=$tree/rattle/library
mkdir -p "$out"
fail=0
for t in $tests; do
  d=$out/$t; mkdir -p "$d"
  cat > "$d/$t.crates" <<EOT
core $L/core/src/lib.rt
os $L/os/src/lib.rt core
access $L/access/src/lib.rt core os
global $L/global/src/lib.rt core
alloc $L/alloc/src/lib.rt core global
heap $L/heap/src/lib.rt core access os
std $L/std/src/lib.rt core access alloc global heap os
p52_$t $T/$t/main.rt core std
EOT
  if ! RUN=0 STORE=$store TREE=$tree "$here/build-run.sh" "$compiler" "$d" "$d/$t.crates" 0 "$target" > "$d/build.log" 2>&1; then
    echo "$t: BUILD FAILED"; tail -n 20 "$d/build.log"; fail=1; continue
  fi
  exe=$d/p52_$t
  if [ "$target" != aarch64-macos ]; then
    echo "$t: built $(file -b "$exe" | cut -d, -f1-2); sha256 $(shasum -a 256 "$exe" | cut -c1-16)"; continue
  fi
  printf 'one\ntwo\nthree\n' > "$d/stdin"
  (cd "$d" && ./p52_$t < stdin > stdout 2> stderr); st=$?
  { echo "exit $st"; cat "$d/stdout"; } > "$d/result"
  [ "${NOLOG:-0}" = 1 ] && { echo "$t: exit $st; $(head -c 300 "$d/stdout")"; continue; }
  (cd "$d" && RATTLE_SHIM_LOG=2 ./p52_$t < stdin > /dev/null 2> shim.log)
  sed -n 's/^rattle-shim: \([a-z0-9_]*\)(.*/\1/p' "$d/shim.log" | sort | uniq -c | sort -rn > "$d/shim-calls"
  echo "$t: exit $st, $(wc -l < "$d/stdout") lines; shim calls: $(awk '{printf "%s %s, ", $2, $1}' "$d/shim-calls")"
done
exit $fail
