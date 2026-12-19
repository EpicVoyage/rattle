#!/bin/bash
# predict-test.sh STAGE1 STORE WORK [GRAPH_DIR]: selfbuild.py predict (graph/regions.py's invalidated,
# before hashing) against what the key-based skip rebuilds and what the outputs show, on two touches of
# the library crates (--target std), after a build of them in STORE:
#  b. global with one more pub const (touch-test.sh's touch): an interface change
#  d. a body-only edit of heap's count_filled (a no-op let): no interface change expected
# Each touch is built (so both keys' outputs are in STORE), then predicted. Prints predict's table.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
B=$1 STORE=$2 W=$3 G=${4:-$here/../graph}
mkdir -p "$W"
d() { nice -n 10 python3 "$here/selfbuild.py" build --stage1 "$B" --store "$STORE" --target std ${COMPILE_TARGET:+--compile-target "$COMPILE_TARGET"} --jobs ${JOBS:-2} ${SLOT:+--slot "$SLOT" --slot-poll ${SLOT_POLL:-10}} "$@"; }
p() { nice -n 10 python3 "$here/selfbuild.py" predict --stage1 "$B" --store "$STORE" --target std ${COMPILE_TARGET:+--compile-target "$COMPILE_TARGET"} --graph-dir "$G" "$@"; }
ran() { python3 -c 'import json,sys; l=json.load(open(sys.argv[1])); print(" ".join(r["crate"] for r in l["crates"] if r["ran"]) or "none")' "$STORE/last-build.json"; }
rm -rf "$W/global" "$W/heap"; mkdir -p "$W/global" "$W/heap"
cp -RL "$here/../../../library/global/src" "$W/global/src"
printf '\n/// Added by touch-test.sh, to change the interface.\npub const SELFBUILD_PROBE: u32 = 1;\n' >> "$W/global/src/lib.rt"
cp -RL "$here/../../../library/heap/src" "$W/heap/src"
python3 - "$W/heap/src/hints.rt" <<'EOF'
import sys
p = sys.argv[1]; s = open(p).read()
old = "pub fn count_filled(is_more: bool) {\n"
assert s.count(old) == 1
open(p, "w").write(s.replace(old, old + "    let _probe: u32 = 1;\n"))
EOF
fail=0
echo "== base build (the tree)"; d > "$W/base.out" 2> "$W/base.log"; echo "exit $?; rebuilt: $(ran)"
echo "== b. global touched (pub const added)"; d --override global="$W/global/src/lib.rt" > "$W/pb.out" 2> "$W/pb.log"; echo "exit $?; rebuilt: $(ran)"
p --override global="$W/global/src/lib.rt"
echo "== d. heap's count_filled body touched"; d --override heap="$W/heap/src/lib.rt" > "$W/pd.out" 2> "$W/pd.log"; s=$?; echo "exit $s; rebuilt: $(ran)"
[ $s = 0 ] || { fail=1; grep -E 'PROBLEM' "$W/pd.out" | cut -c1-300; }
p --override heap="$W/heap/src/lib.rt"
exit $fail
