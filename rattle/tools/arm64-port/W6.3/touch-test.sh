#!/bin/bash
# touch-test.sh STAGE1 STORE WORK: the rebuild and negative-control checks with a real stage 1, on the
# library crates (--target std), after a full build of them in STORE. COMPILE_TARGET=NAME passes --compile-target.
#  a. a rerun with nothing changed runs no step
#  b. global touched (a copy with one more pub const, by --override): global, alloc and std rebuild;
#     core, os, access and heap are taken from the store
#  c. negative control: alloc's key leaves out global (--ignore-dep alloc:global); built so, then global
#     touched: alloc's key is unchanged, so the store has it, and the built-against check must reject it
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
B=$1 STORE=$2 W=$3
mkdir -p "$W"
d() { nice -n 10 python3 "$here/selfbuild.py" build --stage1 "$B" --store "$STORE" --target std ${COMPILE_TARGET:+--compile-target "$COMPILE_TARGET"} --jobs ${JOBS:-2} ${SLOT:+--slot "$SLOT" --slot-poll ${SLOT_POLL:-10}} "$@"; }
ran() { python3 -c 'import json,sys; l=json.load(open(sys.argv[1])); print(" ".join(r["crate"] for r in l["crates"] if r["ran"]) or "none")' "$STORE/last-build.json"; }
rm -rf "$W/global"; mkdir -p "$W/global"; cp -RL "$here/../../../library/global/src" "$W/global/src"
printf '\n/// Added by touch-test.sh, to change the interface.\npub const SELFBUILD_PROBE: u32 = 1;\n' >> "$W/global/src/lib.rt"
fail=0
echo "== a. rerun, nothing changed"; d > "$W/a.out" 2> "$W/a.log"; a=$?; r=$(ran); echo "exit $a; rebuilt: $r"
[ $a = 0 ] && [ "$r" = none ] || fail=1
echo "== b. global touched"; d --override global="$W/global/src/lib.rt" > "$W/b.out" 2> "$W/b.log"; b=$?; r=$(ran); echo "exit $b; rebuilt: $r"
[ $b = 0 ] && [ "$r" = "global alloc std" ] || fail=1
grep -E '^(core|os|access|global|alloc|heap|std) ' "$W/b.out"
echo "== c1. alloc keyed without global (a wrong key), global as in the tree"; d --ignore-dep alloc:global > "$W/c1.out" 2> "$W/c1.log"; c1=$?; echo "exit $c1; rebuilt: $(ran)"
echo "== c2. the same wrong key, global touched"; d --ignore-dep alloc:global --override global="$W/global/src/lib.rt" > "$W/c2.out" 2> "$W/c2.log"; c2=$?; echo "exit $c2; rebuilt: $(ran)"
grep -E 'STALE|PROBLEM' "$W/c2.log" "$W/c2.out" | cut -c1-300
[ $c1 = 0 ] && [ $c2 != 0 ] && grep -q 'STALE alloc' "$W/c2.log" || fail=1
echo "touch-test: $([ $fail = 0 ] && echo PASS || echo FAIL)"
exit $fail
