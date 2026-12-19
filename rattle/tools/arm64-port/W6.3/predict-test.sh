#!/bin/bash
# predict-test.sh STAGE1 STORE WORK [GRAPH_DIR]: selfbuild.py predict (graph/regions.py's invalidated,
# before hashing) against what the key-based skip rebuilds and what the outputs show, on two touches of
# the library crates (--target std), after a build of them in STORE:
#  b. global with one more pub const (touch-test.sh's touch): an interface change. The keys rebuild
#     global, alloc and std, and the model has to predict all three (before selfbuild-3 it said global)
#  d. a body-only edit of heap's count_filled (a no-op let): heap's interfaces come out the same bytes,
#     so the keys (over the dependencies' interface outputs) rebuild heap only, and std stays cached
# Each touch is built (so both keys' outputs are in STORE), then predicted. Prints predict's table and,
# per build, the crates that ran and their CPU time (user + sys). PROBE=N sets the probes' value (to
# build new ones in a store that has the old). Exit 1 if a rebuild set or a prediction is wrong.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
B=$1 STORE=$2 W=$3 G=${4:-$here/../graph}
PROBE=${PROBE:-1}
mkdir -p "$W"
d() { nice -n 10 python3 "$here/selfbuild.py" build --stage1 "$B" --store "$STORE" --target std ${COMPILE_TARGET:+--compile-target "$COMPILE_TARGET"} --jobs ${JOBS:-2} ${SLOT:+--slot "$SLOT" --slot-poll ${SLOT_POLL:-10}} "$@"; }
p() { nice -n 10 python3 "$here/selfbuild.py" predict --stage1 "$B" --store "$STORE" --target std ${COMPILE_TARGET:+--compile-target "$COMPILE_TARGET"} --graph-dir "$G" "$@"; }
ran() { python3 -c 'import json,sys; l=json.load(open(sys.argv[1])); print(" ".join(r["crate"] for r in l["crates"] if r["ran"]) or "none")' "$STORE/last-build.json"; }
mark() { if [ -f "$STORE/log.jsonl" ]; then wc -l < "$STORE/log.jsonl" | tr -d ' '; else echo 0; fi; }
cpu() { python3 -c '
import json, sys
ev = [json.loads(l) for l in open(sys.argv[1]).readlines()[int(sys.argv[2]):] if l.strip()]
e = [x for x in ev if x.get("event") == "end" and x.get("step") != "link"]
print("%.1f s CPU in %d steps" % (sum(x["user"] + x["sys"] for x in e), len(e)))' "$STORE/log.jsonl" "$1"; }
want() { if [ "$2" = "$1" ]; then echo "ok: $3"; else echo "FAIL: $3: want '$1', got '$2'"; fail=1; fi; }
rm -rf "$W/global" "$W/heap"; mkdir -p "$W/global" "$W/heap"
cp -RL "$here/../../../library/global/src" "$W/global/src"
printf '\n/// Added by touch-test.sh, to change the interface.\npub const SELFBUILD_PROBE: u32 = %s;\n' "$PROBE" >> "$W/global/src/lib.rt"
cp -RL "$here/../../../library/heap/src" "$W/heap/src"
python3 - "$W/heap/src/hints.rt" "$PROBE" <<'EOF'
import sys
p = sys.argv[1]; s = open(p).read()
old = "pub fn count_filled(is_more: bool) {\n"
assert s.count(old) == 1
open(p, "w").write(s.replace(old, old + "    let _probe: u32 = %s;\n" % sys.argv[2]))
EOF
fail=0
echo "== base build (the tree)"; m=$(mark); d > "$W/base.out" 2> "$W/base.log"; s=$?; echo "exit $s; rebuilt: $(ran); $(cpu $m)"
[ $s = 0 ] || fail=1
echo "== b. global touched (pub const added)"; m=$(mark)
d --override global="$W/global/src/lib.rt" > "$W/pb.out" 2> "$W/pb.log"; s=$?; r=$(ran); echo "exit $s; rebuilt: $r; $(cpu $m)"
[ $s = 0 ] || { fail=1; grep -E 'PROBLEM' "$W/pb.out" | cut -c1-300; }
want "global alloc std" "$r" "b. the pub const rebuilds global, alloc and std"
p --override global="$W/global/src/lib.rt" | tee "$W/pb.predict"; want 0 "${PIPESTATUS[0]}" "b. predict: every needed crate is predicted"
echo "== d. heap's count_filled body touched"; m=$(mark)
d --override heap="$W/heap/src/lib.rt" > "$W/pd.out" 2> "$W/pd.log"; s=$?; r=$(ran); echo "exit $s; rebuilt: $r; $(cpu $m)"
[ $s = 0 ] || { fail=1; grep -E 'PROBLEM' "$W/pd.out" | cut -c1-300; }
want heap "$r" "d. a body-only edit of heap rebuilds heap only (std stays cached)"
p --override heap="$W/heap/src/lib.rt" | tee "$W/pd.predict"; want 0 "${PIPESTATUS[0]}" "d. predict: every needed crate is predicted"
want '[]' "$(tail -1 "$W/pd.predict" | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin).get("keys_rebuild_not_needed")))')" \
  "d. the keys rebuild nothing that is not needed"
echo "predict-test: $([ $fail = 0 ] && echo PASS || echo FAIL)"
exit $fail
