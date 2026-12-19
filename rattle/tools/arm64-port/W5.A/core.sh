#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# core.sh STEP...: W5.A's checks on core alone, each stage0 run in a build slot of its own (slot.sh). STEPs:
#   a64       core/shifts_ok and core/sys_calls with BACKEND=backend-a64 on W5.A's base-core, run natively:
#             shifts_ok's status has to be its rustc -O twin's, and sys_calls' stdout and status its C twin's.
#   negative  core/sys_calls through a copy of this tree whose front end doesn't map clock_gettime (made
#             afresh, on no base, as its front hash differs): the build has to fail, and say why.
#   x86       core/raw_write and core/shifts_ok without its dialect line (so no shift checks) with stage0's
#             default backend (x86, SKIP_BACKEND_PROOF=1), once through this tree and once through a copy
#             of it at HEAD on P0's base-core: each pair of ELF files has to be the same, byte for byte.
# Results go to OUT/core (OUT defaults to /Volumes/StorSSD/rattle/scratch/w5-W5.A); core/results.txt has
# a line for each check. The exit status is 0 if every check passed.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tree=$(cd "$here/../../.." && pwd)
out=${OUT:-/Volumes/StorSSD/rattle/scratch/w5-W5.A}
work=$out/core
source "$here/slot.sh"
mkdir -p "$work"
results=$work/results.txt
fail=0
note() { echo "$(date '+%F %T') $*" | tee -a "$results"; }
check() { if [ "$1" = 0 ]; then note "PASS $2"; else note "FAIL $2"; fail=1; fi; }

# build NAME TREE BACKEND BASE CRATES [CACHE]: one stage0-cache.sh run in TREE; its log is NAME.log.
build() {
  local name=$1 from=$2 backend=$3 base=$4 crates=$5 cache=${6:-$out/antt-cache} start status
  rm -rf "${work:?}/$name.work" "$work/$name.bin"
  take_slot
  start=$(date +%s)
  ( cd "$from" && JOBS=2 BACKEND=$backend SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=$cache WORK=$work/$name.work \
      nice -n 10 /usr/bin/time -l bash bootstrap/stage0-cache.sh "$base" "$crates" "$work/$name.bin" ) > "$work/$name.log" 2>&1
  status=$?
  release_slot
  note "built $name ($backend, $(basename "$(dirname "$from")")): stage0 status $status, $(( $(date +%s) - start )) s"
  return $status
}

crates() { # FILE NAME ROOT
  printf 'core %s\n%s %s core\n' "$tree/library/core/src/lib.rt" "$2" "$3" > "$1"
}

a64() {
  crates "$work/shifts_ok.crates" app "$here/core/shifts_ok/main.rt"
  if build shifts_ok "$tree" backend-a64 "$out/base-core" "$work/shifts_ok.crates"; then
    "$work/shifts_ok.bin"; local status=$?
    note "shifts_ok: status $status, its rustc -O twin's $(cat "$here/core/shifts_ok/expected.status")"
    [ "$status" = "$(cat "$here/core/shifts_ok/expected.status")" ]; check $? "shifts_ok (a64) as rustc -O"
  else check 1 "shifts_ok (a64) builds"; fi

  crates "$work/sys_calls.crates" alloc "$here/core/sys_calls/main.rt"
  if build sys_calls "$tree" backend-a64 "$out/base-core" "$work/sys_calls.crates"; then
    rm -rf "${work:?}/sys_calls.run" && mkdir -p "$work/sys_calls.run"
    (cd "$work/sys_calls.run" && "$work/sys_calls.bin" > ../sys_calls.stdout); local status=$?
    note "sys_calls: status $status (twin's $(cat "$here/core/sys_calls/expected.status"))"
    diff "$here/core/sys_calls/expected.stdout" "$work/sys_calls.stdout" > "$work/sys_calls.diff"
    local same=$?
    [ $same = 0 ] && [ "$status" = "$(cat "$here/core/sys_calls/expected.status")" ]
    check $? "sys_calls (a64) as its C twin (stdout diff in sys_calls.diff)"
  else check 1 "sys_calls (a64) builds"; fi
}

negative() {
  local broken=$out/broken/rattle
  if [ ! -d "$broken" ]; then
    mkdir -p "$out/broken"
    for link in antt x86-model; do ln -sfn "/Volumes/StorSSD/rattle/$link" "$out/broken/$link"; done
    /bin/cp -cR "$tree" "$broken" || return 1
    perl -0pi -e 's/\| some name ↦ some \(of_mir \(Mir.system_call \(string_of name\)\)\)/| some name ↦\n        if spells "clock_gettime" name then none else some (of_mir (Mir.system_call (string_of name)))/ or die "no mapping"' \
      "$broken/reference/src/Encoding/Lang.antt" || return 1
    perl -0pi -e 's/^(from std\.Path use refl, ◌≡◌\n)/$1from RattleReference.Prelude use if◌then◌else◌\n/m or die "no import"' \
      "$broken/reference/src/Encoding/Lang.antt" || return 1
    grep -n 'clock_gettime' "$broken/reference/src/Encoding/Lang.antt" | tee -a "$results"
  fi
  [ -d "$out/antt-cache-broken" ] || /bin/cp -cR "$out/antt-cache" "$out/antt-cache-broken"
  crates "$work/negative.crates" alloc "$here/core/sys_calls/main.rt"
  rm -rf "${work:?}/negative.base"
  build negative "$broken" backend-a64 "$work/negative.base" "$work/negative.crates" "$out/antt-cache-broken"
  local status=$?
  grep -E '^error' "$work/negative.log" | head -3 | tee -a "$results"
  [ $status != 0 ] && grep -q 'has no MIR or layout for, function_item' "$work/negative.log"
  check $? "negative control: sys_calls with clock_gettime unmapped fails to build (stage0 status $status)"
}

x86() {
  local head=$out/head/rattle
  if [ ! -d "$head" ]; then
    mkdir -p "$out/head"
    for link in antt x86-model; do ln -sfn "/Volumes/StorSSD/rattle/$link" "$out/head/$link"; done
    /bin/cp -cR "$tree" "$head" || return 1
    for file in reference/src/Encoding/Lang.antt reference/src/Names/Lookups.antt reference/src/Elaboration/Operations.antt; do
      git -C /Volumes/StorSSD/rattle show "45fa2b2:rattle/$file" > "$head/$file" || return 1
    done
  fi
  [ -d "$out/antt-cache-head" ] || /bin/cp -cR /Volumes/StorSSD/rattle/scratch/w3-P2.3/antt-cache "$out/antt-cache-head"
  grep -v '^#!\[dialect(Rust)\]$' "$here/core/shifts_ok/main.rt" > "$work/shifts_rattle.rt"
  local name root crate shared=/Volumes/StorSSD/rattle/rattle/library/core/src/lib.rt
  for name in raw_write shifts_rattle; do
    if [ $name = raw_write ]; then root=$here/core/raw_write/main.rt crate=alloc; else root=$work/shifts_rattle.rt crate=app; fi
    crates "$work/$name-x86.crates" $crate "$root"
    # P0's base has the shared tree's core, which is the same as HEAD's.
    printf 'core %s\n%s %s core\n' "$shared" $crate "$root" > "$work/$name-x86-head.crates"
    build "$name-x86" "$tree" backend "$out/base-core" "$work/$name-x86.crates" || { check 1 "$name (x86) builds"; continue; }
    build "$name-x86-head" "$head" backend /Volumes/StorSSD/rattle/scratch/P0/base-core "$work/$name-x86-head.crates" \
      "$out/antt-cache-head" || { check 1 "$name (x86, HEAD) builds"; continue; }
    file "$work/$name-x86.bin" | tee -a "$results"
    cmp "$work/$name-x86.bin" "$work/$name-x86-head.bin" >> "$results" 2>&1
    check $? "$name (x86): the new front end's ELF is the old one's, byte for byte ($(wc -c < "$work/$name-x86.bin") bytes)"
  done
}

[ $# -gt 0 ] || set -- a64 negative x86
for step; do
  case $step in
    a64 | negative | x86) $step ;;
    *) echo "core.sh: no step $step" >&2; exit 2 ;;
  esac
done
exit $fail
