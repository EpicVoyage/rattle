#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# probes.sh TREE STORE OUT [TEST...]: builds each probe of tests/ for aarch64-macos with the native compiler
# on TREE's core..std (one shared selfbuild STORE, so std is built once per tree), runs it in OUT/TEST/ as
# run_one below says (arguments, environment, stdin, signals), and writes OUT/TEST/result (exit status, then
# stdout). A second run with RATTLE_SHIM_LOG=2 counts the calls that reached the shim (OUT/TEST/shim-calls).
# The caller holds the build slot (tools/slot.sh). RUN=0 only builds (TESTS=../examples builds the examples). TARGET=x86_64-linux builds with X86 and only builds.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
tree=$(cd "$1" && pwd) store=$2 out=$3; shift 3
tests=${*:-env thread sync tcp udp dns process signal rand io fsmore clock}
target=${TARGET:-aarch64-macos}
S=/Volumes/StorSSD/rattle/scratch/p5-3
compiler=${COMPILER:-$S/bin/native}
[ "$target" = aarch64-macos ] || compiler=${X86:-$S/bin/x86stage1}
T=${TESTS:-$here/../tests}
L=$tree/rattle/library
SB=$tree/rattle/tools/arm64-port/W6.3/selfbuild.py
mkdir -p "$out" "$store"
source "$tree/rattle/bootstrap/mac-env.sh" >/dev/null 2>&1 || true

# run_one TEST DIR LOGLEVEL: runs DIR/p53_TEST the way TEST needs, stdout to DIR/stdout (or /dev/null
# with a log level), and prints its exit status.
run_one() {
  local t=$1 d=$2 log=$3 so=stdout se=stderr
  [ -n "$log" ] && { so=/dev/null; se=shim.log; }
  (
    cd "$d" || exit 99
    export RATTLE_SHIM_LOG=$log P53_PROBE=yes P53_OTHER=1
    [ -n "$log" ] || unset RATTLE_SHIM_LOG
    case $t in
      env) ./p53_env one "two words" three < /dev/null > $so 2> $se ;;
      signal)
        rm -f ready.out; ./p53_signal > sig.out 2> $se < /dev/null & pid=$!
        for _ in $(seq 100); do grep -q ready sig.out 2>/dev/null && break; sleep 0.1; done
        for s in USR1 HUP TERM; do kill -$s $pid 2>/dev/null; sleep 0.3; done
        ( sleep 10; kill -9 $pid 2>/dev/null ) & killer=$!
        wait $pid; st=$?; kill $killer 2>/dev/null
        sed 's/ready [0-9]*/ready PID/' sig.out > $so; exit $st ;;
      *) ./p53_$t < stdin > $so 2> $se ;;
    esac
  )
  echo $?
}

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
p53_$t $T/$t/main.rt core std
EOT
  mac=(); [ "$target" = aarch64-macos ] && mac=(--mac-link "$d/p53_$t")
  start=$(date +%s)
  python3 "$SB" build --rattle "$tree/rattle" --crates "$d/$t.crates" --stage1 "$compiler" --store "$store" \
    --compile-target "$target" --jobs "${JOBS:-4}" --link ${mac[@]+"${mac[@]}"} > "$d/build.out" 2> "$d/build.err"
  status=$?
  if [ $status != 0 ]; then
    echo "$t: BUILD FAILED ($(( $(date +%s) - start )) s)"; grep -E '^error' "$d/build.err" | head -n 5
    python3 - "$store/last-build.json" <<'PY' 2>/dev/null | head -n 30
import json, sys
s = json.load(open(sys.argv[1]))
for p in s.get("problems", []):
    lines = [l for l in p["text"].splitlines() if l.strip()]
    print("--- %s %s" % (p["crate"], p["step"])); print("\n".join(lines[:25]))
PY
    fail=1; continue
  fi
  if [ "$target" != aarch64-macos ]; then
    linked=$(sed -n 's/.*linked: //p' "$d/build.out" | tail -n 1); cp "$linked" "$d/p53_$t"
    echo "$t: built $(file -b "$d/p53_$t" | cut -d, -f1-2); sha256 $(shasum -a 256 "$d/p53_$t" | cut -c1-16)"; continue
  fi
  [ "${RUN:-1}" = 1 ] || { echo "$t: built in $(( $(date +%s) - start )) s: $d/p53_$t"; continue; }
  printf 'one\ntwo\nthree\n' > "$d/stdin"
  st=$(run_one "$t" "$d" "")
  { echo "exit $st"; cat "$d/stdout"; } > "$d/result"
  run_one "$t" "$d" 2 > /dev/null
  sed -n 's/^rattle-shim: \([a-z0-9_]*\)(.*/\1/p' "$d/shim.log" | sort | uniq -c | sort -rn > "$d/shim-calls"
  echo "$t: exit $st, $(wc -l < "$d/stdout" | tr -d ' ') lines, built in $(( $(date +%s) - start )) s; shim calls: $(awk '{printf "%s %s, ", $2, $1}' "$d/shim-calls")"
done
exit $fail
