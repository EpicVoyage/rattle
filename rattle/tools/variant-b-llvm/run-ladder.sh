#!/bin/bash
# run-ladder.sh WORK [SHARDS] [SKIP.tsv]: the M1 rung of tools/arm64-ladder (m1.1-m1.4) through variant B:
# the native compiler's mir step, mir2ll.py and LLVM (ladder-hook.sh). The catalog is W8.2's native one
# (native-catalog.py: what only stage0 couldn't build is runnable again). SHARDS run.sh processes (default
# 4, each one program at a time) share the build slot .buildlock-j, held for the whole run under nice 10.
# Programs whose id is in SKIP.tsv (an earlier results.tsv) are left out. Rows: WORK/results.tsv.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
work=$1 shards=${2:-4} skip=${3:-/dev/null}
mkdir -p "$work" && work=$(cd "$work" && pwd) || exit 2
python3 "$repo/tools/arm64-port/W8.2/native-catalog.py" "$repo/tools/arm64-ladder/catalog.json" "$work/native-catalog.json" || exit 2
python3 - "$work" "$shards" "$skip" <<'PY' || exit 2
import json, sys
work, n, skip = sys.argv[1], int(sys.argv[2]), sys.argv[3]
done = {l.split("\t")[8] for l in open(skip) if l[0].isdigit()}
c = json.load(open(work + "/native-catalog.json"))
m1 = [p for p in c["programs"] if p.get("rung", "").startswith("m1.") and p["id"] not in done]
for s in range(n):
    mine = {p["id"] for i, p in enumerate(m1) if i % n == s}
    d = json.loads(json.dumps(c))
    for p in d["programs"]:
        if p["id"] not in mine:
            p["rung"] = "elsewhere"
    json.dump(d, open("%s/catalog-%d.json" % (work, s), "w"))
print("run-ladder: %d programs left, %d shards" % (len(m1), n))
PY
L=/Volumes/StorSSD/rattle/.buildlock-j
until mkdir "$L" 2>/dev/null; do sleep 5; done
pids=()
trap 'kill ${pids[@]+"${pids[@]}"} 2>/dev/null; rmdir "$L" 2>/dev/null' EXIT
trap 'exit 130' INT TERM HUP
start=$(date +%s)
for s in $(seq 0 $((shards - 1))); do
  nice -n 10 "$repo/tools/arm64-ladder/run.sh" -c "$work/catalog-$s.json" -r m1.1,m1.2,m1.3,m1.4 -b 1800 \
    -w "$work/shard-$s" -- "$here/ladder-hook.sh" > "$work/shard-$s.log" 2>&1 &
  pids+=($!)
done
wait
pids=()
{ head -n 1 "$work/shard-0/results.tsv"; for s in $(seq 0 $((shards - 1))); do tail -n +2 "$work/shard-$s/results.tsv"; done; } > "$work/results.tsv"
awk -F'\t' 'NR > 1 { n[$3]++ } END { for (k in n) print "run-ladder:", k, n[k] }' "$work/results.tsv"
echo "run-ladder: wall $(($(date +%s) - start)) s"
