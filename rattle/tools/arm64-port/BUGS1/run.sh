#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run.sh WORK [CASE...]: BUGS1's reproducers and regression tests, built natively by tools/rattle-mac/build.sh
# with RATTLE_BIN and run here. Each prints PASS or FAIL with its status. The exit status is the number of
# FAILs. The caller holds the build slot; build.sh runs with --slot none, --jobs ${JOBS:-2}, --store $STORE.
#
#   early          tests/ffi/early as it is: builds, and C's constructor calls too_soon before main: 132
#   early-import   the same plus one import (repro/early), the hosted path even before the fix: 132
#   hfa            repro/hfa: every float of aggregates of floats to and from C: 0
#   variadic       repro/variadic: snprintf with the `()` marker formats "2.5": 0
#   values         tests/ffi/values (its snprintf now marked variadic): 0
#   overflow       tests/ffi/overflow, with the C line that the ladder hook makes (crates.py bazel-crates,
#                  so Bazel's -O0): 138 on macOS (SIGBUS at the guard; Linux: 139)
#   stack          repro/stack: C goes 2100 pages deep on a thread and on main (138 each), 1900 on main (0)
#   lines          crates.py gives a Bazel cc rule cflag=-O0 first, and native-catalog.py gives overflow 138
set -uo pipefail
[ $# -ge 1 ] || { echo "usage: run.sh WORK [CASE...]" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
tree=$(cd "$here/../../.." && pwd)
work=$1; shift
mkdir -p "$work" && work=$(cd "$work" && pwd)
cases=("$@"); [ ${#cases[@]} -gt 0 ] || cases=(early early-import hfa variadic values overflow stack lines)
: "${RATTLE_BIN:?set RATTLE_BIN to the native rattle}"
STORE=${STORE:-$work/store}
fails=0
# As program_test's default `ulimits`, which the ladder applies to each of these.
ulimit -s 8192 || exit 2

# build NAME CRATES-TEXT: writes WORK/NAME/NAME.crates and builds WORK/NAME/NAME; prints build.sh's last line.
build() {
  mkdir -p "$work/$1"
  printf '%s\n' "$2" > "$work/$1/$1.crates"
  "$tree/tools/rattle-mac/build.sh" "$work/$1/$1.crates" -o "$work/$1/$1" --store "$STORE" --slot none \
    --jobs "${JOBS:-2}" > "$work/$1/build.log" 2>&1
}

# check NAME WANTED [ARGS...]: runs WORK/NAME/NAME in its folder.
check() {
  local name=$1 wanted=$2; shift 2
  local got
  (cd "$work/$name" && "./$name" "$@" > "stdout${*:+.$*}" 2> "stderr${*:+.$*}" < /dev/null); got=$?
  local tag="$name${*:+ $*}"
  if [ "$got" = "$wanted" ]; then printf 'PASS  %-22s status %s\n' "$tag" "$got"
  else printf 'FAIL  %-22s status %s, wanted %s\n' "$tag" "$got" "$wanted"; fails=$((fails + 1)); fi
}

built() { # NAME: whether the build succeeded, else a FAIL line with build.sh's last error
  [ -x "$work/$1/$1" ] && return 0
  printf 'FAIL  %-22s build failed: %s\n' "$1" "$(grep -m1 -E 'error|Undefined|_too_soon' "$work/$1/build.log")"
  fails=$((fails + 1)); return 1
}

lib="core $tree/library/core/src/lib.rt
os $tree/library/os/src/lib.rt core
access $tree/library/access/src/lib.rt core os
global $tree/library/global/src/lib.rt core
alloc $tree/library/alloc/src/lib.rt core global
heap $tree/library/heap/src/lib.rt core access os
std $tree/library/std/src/lib.rt core access alloc global heap os"

for case in "${cases[@]}"; do
  rm -f "$work/$case/$case"
  case $case in
    early)
      build early "callers_c c:$tree/tests/ffi/early/callers.c cflag=-O0
core $tree/library/core/src/lib.rt
early $tree/tests/ffi/early/src/main.rt core"
      built early && check early 132 ;;
    early-import)
      build early-import "callers_c c:$tree/tests/ffi/early/callers.c cflag=-O0
core $tree/library/core/src/lib.rt
early $here/repro/early/src/with_import.rt core"
      built early-import && check early-import 132 ;;
    hfa)
      build hfa "hfa_c c:$here/repro/hfa/hfa.c
$lib
hfa $here/repro/hfa/src/main.rt core std"
      built hfa && check hfa 0 ;;
    variadic)
      build variadic "$lib
variadic $here/repro/variadic/src/main.rt core std"
      built variadic && check variadic 0 ;;
    values)
      build values "values_c c:$tree/tests/ffi/values/values.c cflag=-O0
$lib
values $tree/tests/ffi/values/src/main.rt core std"
      built values && check values 0 ;;
    overflow)
      probes=$(python3 "$tree/tools/rattle-mac/crates.py" bazel-crates "$tree" //tests/ffi/probes:probes)
      build overflow "$probes
$lib
probes $tree/tests/ffi/probes/src/lib.rt core
overflow $tree/tests/ffi/overflow/src/main.rt core std probes"
      built overflow && check overflow 138 ;;
    stack)
      build stack "depth_c c:$here/repro/stack/depth.c
$lib
stack $here/repro/stack/src/main.rt core std"
      built stack && { check stack 138 2100; check stack 138 2100 main; check stack 0 1900 main; } ;;
    lines)
      line=$(python3 "$tree/tools/rattle-mac/crates.py" bazel-crates "$tree" //tests/ffi/probes:probes)
      case $line in
        *" cflag=-O0"*) printf 'PASS  %-22s %s\n' "crates.py -O0" "$line" ;;
        *) printf 'FAIL  %-22s %s\n' "crates.py -O0" "$line"; fails=$((fails + 1)) ;;
      esac
      mkdir -p "$work/lines"
      python3 "$tree/tools/arm64-port/W8.2/native-catalog.py" "$tree/tools/arm64-ladder/catalog.json" \
        "$work/lines/native-catalog.json" > "$work/lines/native-catalog.out"
      st=$(python3 -c "import json,sys; c=json.load(open(sys.argv[1])); print([p['expect']['status'] for p in c['programs'] if p['id'] == 'tests/ffi/overflow:overflow'][0])" "$work/lines/native-catalog.json")
      if [ "$st" = 138 ]; then printf 'PASS  %-22s overflow expects %s; %s\n' "native-catalog.py" "$st" "$(cat "$work/lines/native-catalog.out")"
      else printf 'FAIL  %-22s overflow expects %s\n' "native-catalog.py" "$st"; fails=$((fails + 1)); fi
      # catalog.py keeps chosen_reserve's foreign_stack, and the tracked catalog is what catalog.py writes.
      python3 -I "$tree/tools/arm64-ladder/catalog.py" --repo "$tree" --output "$work/lines/catalog.json" > /dev/null 2>&1
      fs=$(python3 -c "import json,sys; c=json.load(open(sys.argv[1])); print([p['flags'].get('foreign_stack') for p in c['programs'] if p['id'] == 'tests/ffi/chosen_reserve:chosen_reserve'][0])" "$work/lines/catalog.json")
      if [ "$fs" = 1048576 ] && cmp -s "$work/lines/catalog.json" "$tree/tools/arm64-ladder/catalog.json"; then
        printf 'PASS  %-22s chosen_reserve foreign_stack %s; catalog.json is catalog.py'"'"'s output\n' "catalog.py" "$fs"
      else printf 'FAIL  %-22s chosen_reserve foreign_stack %s, or catalog.json differs\n' "catalog.py" "$fs"; fails=$((fails + 1)); fi ;;
    *) echo "unknown case $case" >&2; exit 2 ;;
  esac
done
exit $fails
