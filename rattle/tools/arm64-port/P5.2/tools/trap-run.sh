#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# trap-run.sh TREE RUNDIR TEST NUMBERS: relinks RUNDIR/TEST's Mach-O object (as run-tests.sh left it) with
# TREE's shim behind tests/trap (make-trap.sh), runs it with RATTLE_SHIM_TRAP=NUMBERS and the same stdin,
# and compares its exit status and stdout with RUNDIR/TEST/result. A trapped call ends it with SIGABRT (134).
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
tree=$(cd "$1" && pwd) d=$2/$3 t=$3 numbers=$4
T=${TESTS:-$here/../tests}
"$T/trap/make-trap.sh" "$tree/rattle/compiler/backend/runtime/darwin/shim.c" "$d/trap-shim.o" || exit 1
source "$tree/rattle/bootstrap/mac-env.sh" >/dev/null 2>&1 || true
SHIM_O=$d/trap-shim.o LINK_DIR=$d/trap-link "$tree/rattle/tools/arm64-port/P3.9/link.sh" "$d/p52_$t.o" "$d/p52_$t.trap" > "$d/trap-link.log" 2>&1 || { cat "$d/trap-link.log"; exit 1; }
(cd "$d" && RATTLE_SHIM_TRAP=$numbers ./p52_$t.trap < stdin > trap.stdout 2> trap.stderr); st=$?
{ echo "exit $st"; cat "$d/trap.stdout"; } > "$d/trap.result"
if cmp -s "$d/trap.result" "$d/result"; then same=same; else same=DIFFERS; fi
echo "$t with RATTLE_SHIM_TRAP=$numbers: exit $st, result $same as without the trap; $(grep -m1 p52-trap "$d/trap.stderr")"
[ "$same" = same ]
