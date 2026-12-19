#!/bin/bash
# eval.sh ARM_CRATE_DIR: the hidden evaluation of a kvmap crate (for the experimenter; arms never run it).
#
# Copies ARM_CRATE_DIR/src, builds kvmap and the hidden test app private/tests with a native stage-1
# compiler, links a program, runs it and reports the exit code and which checks failed.
#
#   x86 (default): this folder's stage1/bootstrap, --target x86_64-linux, lib/ (store4's core..std); the
#     ELF runs on Modal (modal_run.py, profile $MODAL_PROFILE (default `rattle`), ledger.tsv; refuses once the ledger reaches $0.90).
#   arm64: used when /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.4/READY exists (or EVAL_TARGET=arm64):
#     the arm64-emitting compiler named there, --target aarch64-macos, the library built for it by
#     prepare-arm64.sh (arm64/SHA/lib), its link step to a Mach-O object, P3.9/link.sh, run natively.
#   EVAL_TARGET=x86|arm64 forces one.
#
# Exit: 0 all checks pass; 1 a check failed; 2 usage; 3 TASK.md's constraints broken; 4 kvmap does not
# compile, or the test app does not compile against it (its API differs from TASK.md); 5 the program
# crashed or timed out; 6 infrastructure (the link step, Modal, budget, no arm64 compiler).
# Everything of a run (sources, logs, program, result) is kept in private/runs/.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 1 ] && [ -d "$1/src" ] || { echo "usage: eval.sh ARM_CRATE_DIR   (a folder with src/lib.rt)" >&2; exit 2; }
arm=$(cd "$1" && pwd)
READY=${READY:-/Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.4/READY}
target=${EVAL_TARGET:-}
[ -n "$target" ] || { [ -e "$READY" ] && target=arm64 || target=x86; }
modal=${MODAL:-/Volumes/StorSSD/modal-venv/bin/modal}
STOP_AT=${STOP_AT:-0.90}
# PRIVATE_DIR: the unpublished hidden tests (tests/src/main.rt) and the runs; ARM64_DIR: prepare-arm64.sh's output.
PRIVATE=${PRIVATE_DIR:-$here/private} ARM64=${ARM64_DIR:-$here/arm64}
export ARM64_DIR=$ARM64

name=$(basename "$arm")
run=$PRIVATE/runs/$(date +%Y%m%d-%H%M%S)-$name-$target-$$
mkdir -p "$run/kvmap" "$run/build"
cp -R "$arm/src" "$run/kvmap/src"
log=$run/eval.log
say() { echo "$*" | tee -a "$log"; }
say "eval.sh: $arm ($target), run folder $run"

RULES_ONLY=1 "$here/check.sh" "$run/kvmap" 2>&1 | tee -a "$log"
[ "${PIPESTATUS[0]}" = 0 ] || { say "eval.sh: RESULT constraints-broken"; exit 3; }

if [ "$target" = arm64 ]; then
  # READY: lines NAME=VALUE (STAGE1=, LINK_SH=, LIB_STORE=, TREE=), or just the compiler's path.
  STAGE1=${ARM64_STAGE1:-} LINK_SH=${LINK_SH:-} LIB_STORE=${LIB_STORE:-} TREE=${TREE:-}
  if [ -f "$READY" ]; then
    while IFS= read -r line; do
      case $line in
        STAGE1=*|LINK_SH=*|LIB_STORE=*|TREE=*) v=${line#*=}; k=${line%%=*}; [ -n "${!k}" ] || printf -v "$k" %s "$v" ;;
        /*) [ -n "$STAGE1" ] || STAGE1=$line ;;
      esac
    done < "$READY"
  fi
  [ -n "$STAGE1" ] && [ -x "$STAGE1" ] || { say "eval.sh: no arm64-emitting compiler (STAGE1= in $READY or ARM64_STAGE1)"; exit 6; }
  sha=$(shasum -a 256 "$STAGE1" | cut -c1-12)
  A=$ARM64/$sha
  if [ ! -f "$A/lib/std.object" ]; then
    say "eval.sh: no aarch64 library for compiler $sha; running prepare-arm64.sh (build slot)"
    LIB_STORE=$LIB_STORE TREE=$TREE "$here/prepare-arm64.sh" "$STAGE1" 2>&1 | tee -a "$log"
    [ "${PIPESTATUS[0]}" = 0 ] && [ -f "$A/lib/std.object" ] || { say "eval.sh: RESULT infrastructure (prepare-arm64.sh failed)"; exit 6; }
  fi
  cc=$A/stage1/bootstrap L=$A/lib tgt=aarch64-macos
  LINK_SH=${LINK_SH:-/Volumes/StorSSD/rattle/rattle/tools/arm64-port/P3.9/link.sh}
else
  cc=${X86_STAGE1:-$here/stage1/bootstrap} L=${X86_LIB:-$here/lib} tgt=x86_64-linux
fi

libs=(--library-crates core,os,access,heap,global,alloc,std --target "$tgt")
deps=(--interface "$L/core.interface" --codegen-interface "$L/core.codegen-interface"
      --interface "$L/std.interface" --codegen-interface "$L/std.codegen-interface")
B=$run/build
step() { # step TAG CMD...
  local tag=$1; shift
  (cd "$B" && nice -n 10 "$@") > "$B/$tag.log" 2>&1
  local st=$?
  sed -e "s|$run/||g" -e "s|$here/||g" "$B/$tag.log" | tee -a "$log"
  say "eval.sh: $tag: $([ $st = 0 ] && echo ok || echo "FAILED (exit $st)")"
  return $st
}
t0=$(date +%s)
k=$run/kvmap/src/lib.rt
{ step kvmap.interface "$cc" interface "${libs[@]}" --crate-name kvmap --output "$B/kvmap.interface" "${deps[@]}" "$k" &&
  step kvmap.codegen-interface "$cc" codegen-interface "${libs[@]}" --crate-name kvmap --output "$B/kvmap.codegen-interface" "${deps[@]}" "$k" &&
  step kvmap.object "$cc" object "${libs[@]}" --crate-name kvmap --output "$B/kvmap.object" "${deps[@]}" --baseline "$k"; } ||
  { say "eval.sh: RESULT does-not-build (kvmap itself)"; exit 4; }
step tests.object "$cc" object "${libs[@]}" --crate-name tests --output "$B/tests.object" "${deps[@]}" \
  --interface "$B/kvmap.interface" --codegen-interface "$B/kvmap.codegen-interface" --baseline "$PRIVATE/tests/src/main.rt" ||
  { say "eval.sh: RESULT does-not-build (the hidden test app against kvmap: its public API differs from TASK.md)"; exit 4; }
step link "$cc" link "${libs[@]}" --crate-name tests --output "$B/kvtests.linked" --unproved \
  "$L/access.object" "$L/alloc.object" "$L/core.object" "$L/global.object" "$L/heap.object" "$L/os.object" "$L/std.object" \
  "$B/kvmap.object" "$B/tests.object" ||
  { say "eval.sh: RESULT infrastructure (the compiler's link step failed; kvmap and the tests compiled)"; exit 6; }
say "eval.sh: built in $(( $(date +%s) - t0 )) s"

result=$run/result.json
if [ "$target" = arm64 ]; then
  LINK_DIR=$B/link "$LINK_SH" "$B/kvtests.linked" "$B/kvtests" > "$B/link-mac.log" 2>&1 ||
    { cat "$B/link-mac.log" | tee -a "$log"; say "eval.sh: RESULT infrastructure (link.sh)"; exit 6; }
  python3 - "$B/kvtests" "$result" <<'EOF'
import json, signal, subprocess, sys, time
t = time.time(); r = {}
try:
    p = subprocess.run([sys.argv[1]], capture_output=True, timeout=60)
    r = {"status": p.returncode, "stdout": p.stdout.decode("utf-8", "replace"), "stderr": p.stderr.decode("utf-8", "replace")}
    if p.returncode < 0: r["signal"] = signal.Signals(-p.returncode).name
except subprocess.TimeoutExpired as e:
    r = {"status": None, "timeout": 60, "stdout": (e.stdout or b"").decode("utf-8", "replace"), "stderr": ""}
r["run_s"] = round(time.time() - t, 3)
json.dump(r, open(sys.argv[2], "w"), indent=1)
EOF
else
  file "$B/kvtests.linked" | grep -q 'ELF 64-bit.*x86-64' || { say "eval.sh: RESULT infrastructure (not an x86-64 ELF)"; exit 6; }
  spent=$(awk -F'\t' 'NR > 1 { s += $NF } END { printf "%.5f", s + 0 }' "$here/ledger.tsv" 2>/dev/null || echo 0)
  awk -v s="$spent" -v m="$STOP_AT" 'BEGIN { exit !(s + 0 < m + 0) }' ||
    { say "eval.sh: RESULT infrastructure (Modal budget: \$$spent of \$$STOP_AT spent)"; exit 6; }
  ( cd "$here" && MODAL_PROFILE=${MODAL_PROFILE:-rattle} "$modal" run modal_run.py --elf "$B/kvtests.linked" --out "$result" \
      --tag "eval-$name" ) > "$run/modal.log" 2>&1
  [ -f "$result" ] || { tail -20 "$run/modal.log" | tee -a "$log"; say "eval.sh: RESULT infrastructure (Modal run failed)"; exit 6; }
fi

python3 - "$result" <<'EOF' | tee -a "$log"
import json, sys
r = json.load(open(sys.argv[1]))
out = r.get("stdout", "")
lines = [l for l in out.splitlines() if l.startswith(("ok ", "FAIL "))]
fails = [l[5:] for l in lines if l.startswith("FAIL ")]
st = r.get("status")
print("eval.sh: program exit %s%s, %d checks printed, %d failed%s" % (
    st, " (%s)" % r["signal"] if "signal" in r else "", len(lines), len(fails),
    ", estimated Modal cost $%s" % r["estimate_dollars"] if "estimate_dollars" in r else ""))
for f in fails:
    print("eval.sh: FAILED check %s" % f)
summary = [l for l in out.splitlines() if l.startswith("kvmap tests:")]
if summary: print("eval.sh: " + summary[-1])
if st is None or st < 0 or not summary:
    last = lines[-1] if lines else "none"
    print("eval.sh: the program %s; the last check printed: %s (the crash is in the check after it)" % (
        "timed out" if st is None else "crashed", last))
    if r.get("stderr"): print("eval.sh: stderr: " + r["stderr"][-500:])
    print("eval.sh: RESULT crashed"); sys.exit(5)
if st == 0 and not fails:
    print("eval.sh: RESULT pass"); sys.exit(0)
print("eval.sh: RESULT fail (first failing check: %s)" % st); sys.exit(1)
EOF
exit "${PIPESTATUS[0]}"
