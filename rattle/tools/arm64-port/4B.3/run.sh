#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run.sh OUT [MODE...]: 4B.3's checks of abi/ffi/hosted on Mach-O and of the CLI changes, through stage0
# with BACKEND=backend-a64. Modes, in this order by default:
#
#   words      the real enter.rt, routines.rt and boundary.rt of the tree, under stage0/hosted's stand-in
#              root, on the real A64 assembler (arm64/assembler, arm64/encode) and the real object, base
#              and limits crates, with stand-ins for runtime and adapters. stage0/app prints the words
#              of the hosted runtime and of mach_exports; it runs here, and check.py checks them.
#   head       the same with git HEAD's enter.rt, routines.rt and boundary.rt (and no mach_exports):
#              check.py --expect-violations must find what the change fixes (negative control).
#   typeerror  words, with an i32 where `C_STACK` is used turned into a u64: stage0 must refuse it.
#   parse      stage0's syntax step on the edited CLI files (steps.rt, hosted.rt, build/jobs.rt,
#              build/kept.rt), then again with a syntax error, which must fail.
#
# It takes a build slot (.buildlock or .buildlock-b) for the whole run, with JOBS=2, and frees it on
# exit. BASE is a std WORK with object and the crates below it (default: P3.9's e2e WORK).
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../../.." && pwd)
scratch=/Volumes/StorSSD/rattle/scratch
[ $# -ge 1 ] || { echo "usage: run.sh OUT [words|head|typeerror|parse]..." >&2; exit 2; }
out=$(mkdir -p "$1" && cd "$1" && pwd)
shift
modes=("$@")
[ ${#modes[@]} -gt 0 ] || modes=(words head typeerror parse)
base=${BASE:-$scratch/w3b-P3.9/e2e/work}
cache=${CACHE:-$out/antt-cache}
log=$out/timeline
note() { echo "$(date '+%F %T') $*" | tee -a "$log" >&2; }

note "waiting for a build slot"
while :; do
  for s in .buildlock .buildlock-b; do
    if mkdir "/Volumes/StorSSD/rattle/$s" 2>/dev/null; then lock=/Volumes/StorSSD/rattle/$s; break 2; fi
  done
  sleep 30
done
trap 'rmdir "$lock"; echo "$(date "+%F %T") slot $lock released" >> "$log"' EXIT
note "slot $lock taken"
[ -d "$cache" ] || cp -cR "$scratch/w3-std/antt-cache" "$cache"
export JOBS=2 BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=$cache

# tree MODE: the crates' sources as this mode checks them, in OUT/MODE/tree.
tree() {
  local mode=$1 t=$out/$1/tree
  rm -rf "$out/$mode"
  mkdir -p "$t/arm64"
  cp -R "$here/stage0/runtime" "$here/stage0/adapters" "$here/stage0/hosted" "$here/stage0/app" "$t/"
  cp -R "$repo/compiler/backend/arm64/encode/src" "$t/arm64/encode"
  cp -R "$repo/compiler/backend/arm64/assembler/src" "$t/arm64/assembler"
  local f
  for f in boundary enter routines; do
    if [ "$mode" = head ]; then
      git -C "$repo" show "HEAD:rattle/compiler/backend/abi/ffi/hosted/src/$f.rt" > "$t/hosted/$f.rt"
    else
      cp "$repo/compiler/backend/abi/ffi/hosted/src/$f.rt" "$t/hosted/"
    fi
  done
  if [ "$mode" = head ]; then
    perl -pi -e 's/library_runtime, mach_exports, runtime/library_runtime, runtime/' "$t/hosted/lib.rt"
    perl -ni -e 'print unless /exports-begin/ .. /exports-end/' "$t/app/main.rt"
    ! grep -q "mach_exports," "$t/hosted/lib.rt" && ! grep -q "hosted::mach_exports" "$t/app/main.rt" || { note "head: mach_exports still named"; return 3; }
  fi
  if [ "$mode" = typeerror ]; then
    perl -pi -e 's/store\(&mut asm, at\(Rsp, C_STACK\), R10\);/store(&mut asm, at(Rsp, C_STACK as u64), R10);/' "$t/hosted/enter.rt"
    grep -q 'C_STACK as u64' "$t/hosted/enter.rt" || { note "typeerror: no mutation made"; return 3; }
  fi
  sed "s|@|$repo|; s|%|$t|" "$here/crates.in" > "$t/crates"
  (cd "$t" && find . -name '*.rt' -print0 | sort -z | xargs -0 shasum -a 256) > "$out/$mode/tree.sums"
}

stage0() {
  local mode=$1 from=$2 start status
  start=$(date +%s)
  (cd "$repo" && WORK=$out/$mode/work nice -n 10 /usr/bin/time -l /opt/homebrew/bin/bash \
    bootstrap/stage0-cache.sh "$from" "$out/$mode/tree/crates" "$out/$mode/app" \
    > "$out/$mode/stage0.out" 2> "$out/$mode/stage0.err")
  status=$?
  note "$mode: stage0 status $status, wall $(( $(date +%s) - start )) s"
  return $status
}

failed=0
for mode in "${modes[@]}"; do
  case $mode in
    words | head)
      tree "$mode" || { failed=1; continue; }
      from=$base
      [ "$mode" = head ] && [ -f "$out/words/work/sums" ] && from=$out/words/work
      if ! stage0 "$mode" "$from"; then failed=1; continue; fi
      (cd "$out/$mode" && ./app > dump.txt 2> app.err)
      note "$mode: app status $? ($(wc -l < "$out/$mode/dump.txt") lines)"
      flag=
      [ "$mode" = head ] && flag=--expect-violations
      python3 -I "$here/check.py" "$out/$mode/dump.txt" $flag > "$out/$mode/check.out" 2>&1
      status=$?
      note "$mode: check.py $flag status $status"
      cat "$out/$mode/check.out" >> "$log"
      [ $status = 0 ] || failed=1
      ;;
    typeerror)
      tree typeerror || { failed=1; continue; }
      from=$base
      [ -f "$out/words/work/sums" ] && from=$out/words/work
      if stage0 typeerror "$from"; then
        note "typeerror: stage0 accepted the mutant, which it must not"; failed=1
      else
        note "typeerror: refused, as it must be ($(grep -m1 -i 'error' "$out/typeerror/stage0.err" | cut -c1-200))"
      fi
      ;;
    parse)
      for broken in "" 1; do
        p=$out/parse${broken:+-broken}
        rm -rf "$p"; mkdir -p "$p/src/p4b3" "$p/work/src"
        echo "//! The files of 4B.3, each parsed on its own." > "$p/src/p4b3/lib.rt"
        cp "$repo/compiler/cli/src/steps.rt" "$p/src/p4b3/steps.rt"
        cp "$repo/compiler/cli/rattle/src/hosted.rt" "$p/src/p4b3/hosted.rt"
        cp "$repo/compiler/cli/rattle/src/build/jobs.rt" "$p/src/p4b3/jobs.rt"
        cp "$repo/compiler/cli/rattle/src/build/kept.rt" "$p/src/p4b3/kept.rt"
        for f in enter routines lib; do cp "$repo/compiler/backend/abi/ffi/hosted/src/$f.rt" "$p/src/p4b3/hosted_$f.rt"; done
        [ -z "$broken" ] || echo "fn broken( -> u8 { 1 }" >> "$p/src/p4b3/jobs.rt"
        (cd "$p/work" && P=$p repo=$repo /opt/homebrew/bin/bash "$here/parse.sh" > "$p/parse.out" 2> "$p/parse.err")
        status=$?
        note "parse${broken:+ with a syntax error}: status $status ($(tail -1 "$p/parse.out"))"
        if [ -z "$broken" ]; then [ $status = 0 ] || failed=1; else [ $status != 0 ] || failed=1; fi
      done
      ;;
  esac
done
note "done, failed=$failed"
exit $failed
