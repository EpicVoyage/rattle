#!/bin/bash
# check.sh DIR: the fast checker for a kvmap crate folder (DIR/src/lib.rt).
#
# Runs the native stage-1 compiler's object (--baseline), interface and codegen-interface steps for the
# crate, for x86_64-linux, against the cached library interfaces in lib/ (object first: it type and borrow
# checks the bodies in under a second; interface has a fixed cost of ~5 s). Then the object step of the API
# probe check/api, which names every public item of TASK.md with its exact type, against the crate's new
# interface. Prints the compiler's messages; exit 0 if everything passes, non-zero otherwise:
#   1 a compiler step failed   2 usage   3 a rule of TASK.md's "Constraints" is broken (files, dialect)
# No build slot: each step is one short process. Every run has its own temp dir, so many may run at once.
#   KEEP=1     keep the temp dir (its path is printed)
#   NO_API=1   skip the API probe (e.g. while the concept is still being written)
#   FAST=1     only the object step (<1 s): the bodies' type and borrow check, no interface, no API probe;
#              for trying body candidates; run the full check before calling the crate done
#   RULES_ONLY=1  only the constraint rules (eval.sh uses this)
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# X86_STAGE1, X86_LIB: the x86-emitting native stage 1 and its x86_64-linux library (default: beside this file).
cc=${X86_STAGE1:-$here/stage1/bootstrap} L=${X86_LIB:-$here/lib}
[ $# = 1 ] && [ -d "$1" ] || { echo "usage: check.sh CRATE_DIR" >&2; exit 2; }
dir=$(cd "$1" && pwd)
root=$dir/src/lib.rt
[ -f "$root" ] || { echo "check.sh: no $root" >&2; exit 3; }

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

tmp=$(mktemp -d "${TMPDIR:-/tmp}/kvcheck.XXXXXX") || exit 1
if [ "${KEEP:-0}" = 1 ]; then echo "check.sh: temp dir $tmp"; else trap 'rm -rf "$tmp"' EXIT; fi
libs=(--library-crates core,os,access,heap,global,alloc,std --target x86_64-linux)
deps=(--interface "$L/core.interface" --codegen-interface "$L/core.codegen-interface"
      --interface "$L/std.interface" --codegen-interface "$L/std.codegen-interface")
now() { perl -MTime::HiRes=time -e 'printf "%.1f", time'; }
since() { awk -v a="$1" -v b="$(now)" 'BEGIN { printf "%.1f", b - a }'; }
t0=$(now)

step() { # step CRATE STEP ROOT [ARG...]
  local name=$1 s=$2 src=$3; shift 3
  local extra=(); [ "$s" = object ] && extra=(--baseline)
  local s0=$(now)
  (cd "$tmp" && nice -n 10 "$cc" "$s" "${libs[@]}" --crate-name "$name" --output "$tmp/$name.$s" \
     "$@" ${extra[@]+"${extra[@]}"} "$src") > "$tmp/out" 2>&1
  local st=$?
  # Paths of the temp dir and the crate mean nothing to the reader; show them relative.
  sed -e "s|$tmp/||g" -e "s|$dir/||g" -e "s|$here/||g" "$tmp/out"
  echo "check.sh: $name $s: $([ $st = 0 ] && echo ok || echo "FAILED (exit $st)") ($(since $s0) s)"
  return $st
}

ok=1
steps="object interface codegen-interface"; [ "${FAST:-0}" = 1 ] && steps=object
for s in $steps; do
  step kvmap $s "$root" "${deps[@]}" || { ok=0; break; }
done
if [ $ok = 1 ] && [ "${NO_API:-0}" != 1 ] && [ "${FAST:-0}" != 1 ]; then
  api=(--interface "$tmp/kvmap.interface" --codegen-interface "$tmp/kvmap.codegen-interface")
  for s in object; do
    step api $s "$here/check/api/src/lib.rt" "${deps[@]}" "${api[@]}" || {
      ok=0; echo "check.sh: the API probe failed: a public item's name or signature differs from TASK.md"; break; }
  done
fi
echo "check.sh: $([ $ok = 1 ] && echo PASS || echo FAIL)$([ "${FAST:-0}" = 1 ] && echo " (FAST: object step only)") in $(since $t0) s"
[ $ok = 1 ]
