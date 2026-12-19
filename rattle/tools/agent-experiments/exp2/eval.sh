#!/bin/bash
# eval.sh ARM_CRATE_DIR: the hidden evaluation of a cfg crate (for the experimenter; arms never run it).
#
# Copies ARM_CRATE_DIR/src, builds cfg and the five hidden test apps private/tests/t*/ with a native stage-1
# compiler, links one program per app, runs them, and reports every check's verdict and the score.
#
#   x86 (the default): stage1/bootstrap (exp1's W6.3 compiler, an arm64 Mach-O that emits x86-64),
#     --target x86_64-linux, lib/ (store4's core..std); the ELFs run on Modal (modal_run.py, profile $MODAL_PROFILE
#     (default `rattle`) set for the call, ledger.tsv; refuses once the ledger reaches STOP_AT, default $0.90).
#   EVAL_TARGET=arm64: natively on this Mac. The arm64-emitting compiler named in
#     /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.4/READY (COMPILER / path, checked against its sha256;
#     or ARM64_STAGE1), --target aarch64-macos, its library arm64/SHA/lib (made once by prepare-arm64.sh, which
#     builds it holding the build slot unless LIB_STORE names a store this compiler wrote), its link step to a
#     Mach-O object, then cc with P3.9's shim.o and threads.o (arm64/SHA/link/), and runapps.py runs them here.
#
# A test app prints `ok ID NAME` / `FAIL ID NAME` per check and exits with the first failing ID. After a crash
# (a panic is SIGILL) or a timeout (TIMEOUT s per run, default 20), runapps.py marks the next check `crash` and
# runs the app again from the check after it, so every check gets a verdict.
#
# Exit: 0 all checks pass; 1 a check failed; 2 usage; 3 TASK.md's constraints broken; 4 cfg does not compile, or
# a test app does not compile against it (its public API differs from TASK.md; the other apps still run);
# 5 a check crashed or timed out; 6 infrastructure (the link step, Modal, budget, no arm64 compiler).
# Everything of a run (sources, logs, programs, result.json, eval.log) is kept in private/runs/.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 1 ] && [ -d "$1/src" ] || { echo "usage: eval.sh ARM_CRATE_DIR   (a folder with src/lib.rt)" >&2; exit 2; }
arm=$(cd "$1" && pwd)
export LC_ALL=C MACOSX_DEPLOYMENT_TARGET=${MACOSX_DEPLOYMENT_TARGET:-13.0}
READY=${READY:-/Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.4/READY}
target=${EVAL_TARGET:-x86}
case $target in x86|arm64) ;; *) echo "eval.sh: EVAL_TARGET must be x86 or arm64" >&2; exit 2 ;; esac
modal=${MODAL:-/Volumes/StorSSD/modal-venv/bin/modal}
STOP_AT=${STOP_AT:-0.90}
# PRIVATE_DIR: the unpublished hidden tests (tests/apps.json, tests/t*/src/main.rt) and the runs.
# ARM64_DIR: prepare-arm64.sh's output. RATTLE_HOME: the base of READY's relative paths.
PRIVATE=${PRIVATE_DIR:-$here/private} ARM64=${ARM64_DIR:-$here/arm64}
export ARM64_DIR=$ARM64
apps_json=$PRIVATE/tests/apps.json
apps=$(python3 -c 'import json,sys; print(" ".join(sorted(json.load(open(sys.argv[1])))))' "$apps_json")

name=$(basename "$arm")
run=$PRIVATE/runs/$(date +%Y%m%d-%H%M%S)-$name-$target-$$
mkdir -p "$run/cfg" "$run/build" "$run/elfs"
cp -R "$arm/src" "$run/cfg/src"
log=$run/eval.log
say() { echo "$*" | tee -a "$log"; }
now() { perl -MTime::HiRes=time -e 'printf "%.1f", time'; }
since() { awk -v a="$1" -v b="$(now)" 'BEGIN { printf "%.1f", b - a }'; }
T0=$(now)
say "eval.sh: $arm ($target), run folder $run"

RULES_ONLY=1 "$here/check.sh" "$run/cfg" 2>&1 | tee -a "$log"
[ "${PIPESTATUS[0]}" = 0 ] || { say "eval.sh: RESULT constraints-broken"; exit 3; }

if [ "$target" = arm64 ]; then
  STAGE1=${ARM64_STAGE1:-} want=
  if [ -z "$STAGE1" ] && [ -f "$READY" ]; then
    # W8.5's READY: a COMPILER block with `path` (relative to /Volumes/StorSSD/rattle) and `sha256` lines.
    STAGE1=$(awk '/^COMPILER/ { c = 1; next } c && $1 == "path" { print $2; exit }' "$READY")
    want=$(awk '/^COMPILER/ { c = 1; next } c && $1 == "sha256" { print $2; exit }' "$READY")
    case $STAGE1 in /*|"") ;; *) STAGE1=${RATTLE_HOME:-/Volumes/StorSSD/rattle}/$STAGE1 ;; esac
  fi
  [ -n "$STAGE1" ] && [ -x "$STAGE1" ] || { say "eval.sh: RESULT infrastructure (no arm64-emitting compiler: READY's COMPILER path, or ARM64_STAGE1)"; exit 6; }
  full=$(shasum -a 256 "$STAGE1" | cut -d' ' -f1)
  [ -z "$want" ] || [ "$full" = "$want" ] || { say "eval.sh: RESULT infrastructure ($STAGE1 has sha256 $full, READY says $want)"; exit 6; }
  A=$ARM64/${full:0:12}
  if [ ! -f "$A/lib/std.object" ] || [ ! -f "$A/link/shim.o" ]; then
    say "eval.sh: no aarch64 library for compiler ${full:0:12}; running prepare-arm64.sh"
    LIB_STORE=${LIB_STORE:-} "$here/prepare-arm64.sh" "$STAGE1" 2>&1 | tee -a "$log"
    [ "${PIPESTATUS[0]}" = 0 ] && [ -f "$A/lib/std.object" ] || { say "eval.sh: RESULT infrastructure (prepare-arm64.sh failed)"; exit 6; }
  fi
  cc=$A/stage1/bootstrap L=$A/lib tgt=aarch64-macos
else
  cc=${X86_STAGE1:-$here/stage1/bootstrap} L=${X86_LIB:-$here/lib} tgt=x86_64-linux
fi
say "eval.sh: compiler $cc ($(shasum -a 256 "$cc" | cut -c1-12)), --target $tgt"

common=(--library-crates core,os,access,heap,global,alloc,std --target "$tgt"
        --interface "$L/core.interface" --codegen-interface "$L/core.codegen-interface"
        --interface "$L/std.interface" --codegen-interface "$L/std.codegen-interface")
B=$run/build
step() { # step TAG CMD...: one compiler step, its output in build/TAG.log
  local tag=$1; shift
  (cd "$B" && nice -n 10 "$@") > "$B/$tag.log" 2>&1
  local st=$?
  echo "eval.sh: $tag: $([ $st = 0 ] && echo ok || echo "FAILED (exit $st)")" >> "$B/$tag.log"
  return $st
}
show() { sed -e "s|$run/||g" -e "s|$here/||g" "$B/$1.log" | tee -a "$log"; }
k=$run/cfg/src/lib.rt
for s in interface codegen-interface object; do
  extra=(); [ $s = object ] && extra=(--baseline)
  step cfg.$s "$cc" $s "${common[@]}" --crate-name cfg --output "$B/cfg.$s" ${extra[@]+"${extra[@]}"} "$k"; st=$?
  show cfg.$s
  [ $st = 0 ] || { say "eval.sh: RESULT does-not-build (cfg itself)"; exit 4; }
done
say "eval.sh: cfg built in $(since $T0) s"

# Each test app: object against cfg's interface, the compiler's link, and on arm64 the Mac link. In parallel.
app_build() {
  local a=$1
  step $a.object "$cc" object "${common[@]}" --crate-name $a --output "$B/$a.object" \
    --interface "$B/cfg.interface" --codegen-interface "$B/cfg.codegen-interface" --baseline "$PRIVATE/tests/$a/src/main.rt" ||
    { echo compile > "$B/$a.status"; return; }
  step $a.link "$cc" link --library-crates core,os,access,heap,global,alloc,std --target "$tgt" --crate-name $a \
    --output "$B/$a.linked" --unproved "$L/access.object" "$L/alloc.object" "$B/cfg.object" "$L/core.object" \
    "$L/global.object" "$L/heap.object" "$L/os.object" "$B/$a.object" "$L/std.object" || { echo link > "$B/$a.status"; return; }
  if [ "$target" = arm64 ]; then
    step $a.cc cc -arch arm64 "$B/$a.linked" "$A/link/shim.o" "$A/link/threads.o" -o "$run/elfs/$a" || { echo link > "$B/$a.status"; return; }
  else
    cp "$B/$a.linked" "$run/elfs/$a"
  fi
  echo ok > "$B/$a.status"
}
t1=$(now)
# JOBS at a time (default 2: this machine's rule of at most two cores for local builds).
n=0
for a in $apps; do
  app_build $a &
  n=$((n + 1)); [ $((n % ${JOBS:-2})) = 0 ] && wait
done
wait
built=() broken=() infra=0
for a in $apps; do
  for f in object link cc; do [ -f "$B/$a.$f.log" ] && show $a.$f; done
  case $(cat "$B/$a.status" 2>/dev/null) in
    ok) built+=("$a") ;;
    compile) broken+=("$a"); say "eval.sh: test app $a does not compile against this cfg (its public API differs from TASK.md)" ;;
    *) infra=1; say "eval.sh: test app $a: the link failed" ;;
  esac
done
[ $infra = 0 ] || { say "eval.sh: RESULT infrastructure (a link step failed; cfg and the tests compiled)"; exit 6; }
say "eval.sh: test apps built in $(since $t1) s (${#built[@]} of $(echo $apps | wc -w | tr -d ' ') compiled); $(since $T0) s so far"

result=$run/result.json
t2=$(now)
if [ ${#built[@]} = 0 ]; then
  echo '{"apps": {}}' > "$result"
elif [ "$target" = arm64 ]; then
  python3 - "$run/elfs" "$apps_json" "$result" "${TIMEOUT:-20}" "$here" "${built[@]}" <<'PY'
import json, os, sys, time
sys.path.insert(0, sys.argv[5])  # runapps.py, beside eval.sh
import runapps
elfs, apps, out, timeout = sys.argv[1], json.load(open(sys.argv[2])), sys.argv[3], int(sys.argv[4])
names = sys.argv[6:]
t = time.time()
r = {"apps": runapps.run_all({n: os.path.join(elfs, n) for n in names}, {n: apps[n] for n in names}, timeout)}
r["run_s"] = round(time.time() - t, 3)
json.dump(r, open(out, "w"), indent=1)
PY
else
  for a in "${built[@]}"; do file "$run/elfs/$a" | grep -q 'ELF 64-bit.*x86-64' || { say "eval.sh: RESULT infrastructure ($a is not an x86-64 ELF)"; exit 6; }; done
  spent=$(awk -F'\t' 'NR > 1 { s += $NF } END { printf "%.5f", s + 0 }' "$here/ledger.tsv" 2>/dev/null || echo 0)
  awk -v s="$spent" -v m="$STOP_AT" 'BEGIN { exit !(s + 0 < m + 0) }' ||
    { say "eval.sh: RESULT infrastructure (Modal budget: \$$spent of \$$STOP_AT spent)"; exit 6; }
  python3 -c 'import json,sys; a=json.load(open(sys.argv[1])); json.dump({n: a[n] for n in sys.argv[3:]}, open(sys.argv[2], "w"))' \
    "$apps_json" "$run/apps.json" "${built[@]}"
  ( cd "$here" && MODAL_PROFILE=${MODAL_PROFILE:-rattle} "$modal" run modal_run.py --elfs "$run/elfs" --apps "$run/apps.json" --out "$result" \
      --tag "eval-$name" --timeout-s "${TIMEOUT:-20}" ) > "$run/modal.log" 2>&1
  [ -f "$result" ] || { tail -20 "$run/modal.log" | tee -a "$log"; say "eval.sh: RESULT infrastructure (Modal run failed)"; exit 6; }
fi
say "eval.sh: ran in $(since $t2) s ($target); $(since $T0) s in all"

python3 - "$result" "$apps_json" "${broken[@]+"${broken[@]}"}" <<'PY' | tee -a "$log"
import json, sys
r = json.load(open(sys.argv[1])); apps = json.load(open(sys.argv[2])); broken = set(sys.argv[3:])
total = passed = 0; fails = []; crashes = []
for name in sorted(apps):
    ids = apps[name]
    if name in broken:
        print("eval.sh: %s: 0 of %d (does not compile)" % (name, len(ids))); total += len(ids); continue
    a = r["apps"][name]; v = {int(k): x for k, x in a["checks"].items()}
    p = sum(1 for i, _ in ids if v.get(i) == "ok"); total += len(ids); passed += p
    first = a["runs"][0]
    sig = (" (%s)" % first["signal"]) if "signal" in first else ""
    print("eval.sh: %s: %d of %d passed; first run's exit %s%s; %d run(s)%s" % (name, p, len(ids), first["status"], sig, len(a["runs"]),
          ", modal estimate $%s" % r["estimate_dollars"] if name == sorted(apps)[0] and "estimate_dollars" in r else ""))
    for i, n in ids:
        if v.get(i) == "fail": fails.append("%d %s" % (i, n)); print("eval.sh: FAILED check %d %s" % (i, n))
        elif v.get(i) != "ok": crashes.append("%d %s" % (i, n)); print("eval.sh: %s in check %d %s" % (v.get(i).upper(), i, n))
    for run in a["runs"]:
        if "stderr" in run and run.get("crashed_in"): print("eval.sh:   check %s stderr: %s" % (run["crashed_in"], run["stderr"].strip()[-200:]))
print("eval.sh: cfg tests: %d of %d passed" % (passed, total))
if broken: print("eval.sh: RESULT does-not-build (test apps: %s)" % ", ".join(sorted(broken))); sys.exit(4)
if crashes: print("eval.sh: RESULT crashed (%d checks crashed or timed out)" % len(crashes)); sys.exit(5)
if fails: print("eval.sh: RESULT fail (first failing check: %s)" % fails[0]); sys.exit(1)
print("eval.sh: RESULT pass"); sys.exit(0)
PY
exit "${PIPESTATUS[0]}"
