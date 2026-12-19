#!/bin/bash
# check.sh DIR: the fast checker for a cfg crate folder (DIR/src/lib.rt). exp1's check.sh, with a choice of target.
#
# Runs a native compiler's object (--baseline), interface and codegen-interface steps for the crate, against
# cached library interfaces (object first: it type and borrow checks the bodies in a fraction of a second).
# Then the object step of the API probe check/api, which names every public item of TASK.md with its exact
# type, against the crate's new interface. Prints the compiler's messages; exit 0 if everything passes:
#   1 a compiler step failed   2 usage   3 a rule of TASK.md's "Constraints" is broken (files, dialect)
# No build slot: each step is one short process. Every run has its own temp dir, so many may run at once.
#   CHECK_TARGET=arm64 (default) the native arm64-emitting compiler arm64/$(cat arm64/CURRENT)/stage1/bootstrap,
#                  --target aarch64-macos, its lib/ (W8.5's compiler: about 5x faster than the x86 one)
#   CHECK_TARGET=x86   exp1's compiler stage1/bootstrap (arm64 Mach-O that emits x86-64), --target x86_64-linux, lib/
#   CHECK_TARGET=both  arm64, then x86 if arm64 passed (eval.sh scores on x86 by default)
#   KEEP=1     keep the temp dir (its path is printed)
#   NO_API=1   skip the API probe (e.g. while the concept is still being written)
#   FAST=1     only the object step: the bodies' type and borrow check, no interface, no API probe;
#              for trying body candidates; run the full check before calling the crate done
#   RULES_ONLY=1  only the constraint rules (eval.sh uses this)
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 1 ] && [ -d "$1" ] || { echo "usage: check.sh CRATE_DIR" >&2; exit 2; }
dir=$(cd "$1" && pwd)
root=$dir/src/lib.rt
[ -f "$root" ] || { echo "check.sh: no $root" >&2; exit 3; }
export LC_ALL=C
# ARM64_DIR: prepare-arm64.sh's output (CURRENT, SHA/stage1, SHA/lib); X86_STAGE1, X86_LIB: the x86 path.
ARM64=${ARM64_DIR:-$here/arm64}

# The rules that the compiler does not check (TASK.md, "Constraints").
bad=0
while IFS= read -r f; do
  case $f in
    *.rt) ;;
    *) echo "check.sh: $f: only .rt files may be in src/"; bad=1 ;;
  esac
done < <(cd "$dir/src" && find . -type f -o -type l | sed 's|^\./|src/|' | sort)
if grep -nE '#!\[(dialect|targets)' -r "$dir/src" --include='*.rt'; then
  echo "check.sh: #![dialect(..)] and #![targets(..)] are not allowed (TASK.md, Constraints)"; bad=1
fi
if grep -nwE 'unsafe|extern' -r "$dir/src" --include='*.rt' | grep -vE '^[^:]*:[0-9]+:\s*//'; then
  echo "check.sh: unsafe and extern are not allowed (TASK.md, Constraints)"; bad=1
fi
[ $bad = 0 ] || { echo "check.sh: FAIL (constraints)"; exit 3; }
[ "${RULES_ONLY:-0}" = 1 ] && exit 0

tmp=$(mktemp -d "${TMPDIR:-/tmp}/cfgcheck.XXXXXX") || exit 1
if [ "${KEEP:-0}" = 1 ]; then echo "check.sh: temp dir $tmp"; else trap 'rm -rf "$tmp"' EXIT; fi
now() { perl -MTime::HiRes=time -e 'printf "%.2f", time'; }
since() { awk -v a="$1" -v b="$(now)" 'BEGIN { printf "%.2f", b - a }'; }
t0=$(now)

# setup TARGET: sets cc, L, tgt
setup() {
  case $1 in
    arm64) local sha; sha=$(cat "$ARM64/CURRENT" 2>/dev/null) || { echo "check.sh: no $ARM64/CURRENT (run prepare-arm64.sh)"; return 1; }
           cc=$ARM64/$sha/stage1/bootstrap L=$ARM64/$sha/lib tgt=aarch64-macos ;;
    x86)   cc=${X86_STAGE1:-$here/stage1/bootstrap} L=${X86_LIB:-$here/lib} tgt=x86_64-linux ;;
    *) echo "check.sh: CHECK_TARGET must be arm64, x86 or both" >&2; exit 2 ;;
  esac
  [ -x "$cc" ] && [ -f "$L/std.interface" ] || { echo "check.sh: missing compiler or library for $1"; return 1; }
}

step() { # step CRATE STEP ROOT [ARG...]
  local name=$1 s=$2 src=$3; shift 3
  local extra=(); [ "$s" = object ] && extra=(--baseline)
  local s0=$(now)
  (cd "$w" && nice -n 10 "$cc" "$s" --library-crates core,os,access,heap,global,alloc,std --target "$tgt" \
     --crate-name "$name" --output "$w/$name.$s" \
     --interface "$L/core.interface" --codegen-interface "$L/core.codegen-interface" \
     --interface "$L/std.interface" --codegen-interface "$L/std.codegen-interface" \
     "$@" ${extra[@]+"${extra[@]}"} "$src") > "$w/out" 2>&1
  local st=$?
  # Paths of the temp dir and the crate mean nothing to the reader; show them relative.
  sed -e "s|$w/||g" -e "s|$dir/||g" -e "s|$here/||g" "$w/out"
  echo "check.sh: [$tgt] $name $s: $([ $st = 0 ] && echo ok || echo "FAILED (exit $st)") ($(since $s0) s)"
  return $st
}

check_one() { # check_one TARGET
  setup "$1" || return 1
  w=$tmp/$1; mkdir -p "$w"
  local steps="object interface codegen-interface"; [ "${FAST:-0}" = 1 ] && steps=object
  for s in $steps; do
    step cfg $s "$root" || return 1
  done
  if [ "${NO_API:-0}" != 1 ] && [ "${FAST:-0}" != 1 ]; then
    step api object "$here/check/api/src/lib.rt" --interface "$w/cfg.interface" --codegen-interface "$w/cfg.codegen-interface" || {
      echo "check.sh: the API probe failed: a public item's name or signature differs from TASK.md"; return 1; }
  fi
}

ok=1
case ${CHECK_TARGET:-arm64} in
  both) check_one arm64 && check_one x86 || ok=0 ;;
  *) check_one "${CHECK_TARGET:-arm64}" || ok=0 ;;
esac
echo "check.sh: $([ $ok = 1 ] && echo PASS || echo FAIL)$([ "${FAST:-0}" = 1 ] && echo " (FAST: object step only)") [${CHECK_TARGET:-arm64}] in $(since $t0) s"
[ $ok = 1 ]
