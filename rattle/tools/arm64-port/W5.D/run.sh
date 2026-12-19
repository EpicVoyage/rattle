#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run.sh OUT: W5.D's checks of the specs for P3.6's target hooks, with plain antt.
#
# The Rattle prover that checks a crate's proofs (`bazel test //compiler/backend/codegen/baseline:
# x64_backend_test`, `//compiler/backend/x86/assembler:assembler_test`) is part of the `rattle`
# command, which this Mac doesn't have (REVIEW.md). What antt can check alone is checked here:
#
# 1. The mounts. reference/mounts/generate.sh --check passes, and the x86 assembler's AnTT types,
#    which bootstrap/mounts makes from src/instruction.rt, are the same as from HEAD's file: the new
#    clauses change no mounted type. The new modules are not in bootstrap/mounts/modules, so
#    stage0 and bootstrap/proof don't load them.
# 2. x86/assembler/specs/Targets.antt, codegen/baseline/specs/Targets.antt (the x86 lemmas and the
#    fragments for either target), arm64/assembler/specs/Targets.antt (against the A64 enum, whose
#    AnTT type this makes with bootstrap/mounts/types.awk), and check/src/Shadow.antt (each new
#    clause, shown to follow from its body's steps). antt exits 0 for each, with no hole or axiom.
# 3. Negative controls: four wrong statements, each of which antt must refuse (exit 1).
#
# The checks run in OUT/tree, an APFS clone of this repository with links to antt and x86-model,
# whose bootstrap/mounts lists also name the new modules, so its build/mounts has them. Nothing is
# written outside OUT. Light: antt -j 1 under nice 10, no build slot. REUSE=1 keeps OUT/tree.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../../.." && pwd)
[ $# = 1 ] || { echo "usage: run.sh OUT" >&2; exit 2; }
out=$(mkdir -p "$1" && cd "$1" && pwd)
log=$out/timeline
note() { echo "$(date '+%F %T') $*" | tee -a "$log" >&2; }
fail=0

tree=$out/tree/rattle
if [ "${REUSE:-}" != 1 ] || [ ! -d "$tree" ]; then
  rm -rf "$out/tree"
  mkdir -p "$out/tree"
  ln -sfn /Volumes/StorSSD/rattle/antt "$out/tree/antt"
  ln -sfn /Volumes/StorSSD/rattle/x86-model "$out/tree/x86-model"
  /bin/cp -cR "$repo" "$tree" || exit 2
  note "snapshot $tree made"
fi
cd "$tree" || exit 2
source bootstrap/mac-env.sh
export LC_NUMERIC=C
export ANTT_CACHE_DIR=$out/antt-cache
mkdir -p "$ANTT_CACHE_DIR"

# ---- 1. The mounts
nice -n 10 bash reference/mounts/generate.sh --check > "$out/ref-check.err" 2>&1; st=$?
note "reference/mounts/generate.sh --check: status $st"; [ $st = 0 ] || fail=1
types() { # FILE: the AnTT types that bootstrap/mounts/generate.sh writes for the assembler crate
  printf 'from Prim.Native.Nat use ℕ\nfrom RattleIntegers.Integer use ℤ\nfrom std.Bool use Bool\nfrom std.List use List\n'
  { echo "#file instruction-. .*"; cat "$1"; } | awk -f bootstrap/mounts/types.awk
}
git -C "$repo/.." show 45fa2b2:rattle/compiler/backend/x86/assembler/src/instruction.rt > "$out/instruction.head.rt" 2> /dev/null &&
  types "$out/instruction.head.rt" > "$out/types.head.antt" &&
  types compiler/backend/x86/assembler/src/instruction.rt > "$out/types.now.antt" &&
  cmp -s "$out/types.head.antt" "$out/types.now.antt"; st=$?
note "x86 assembler types from instruction.rt, HEAD vs now: $([ $st = 0 ] && echo same || echo DIFFER)"
[ $st = 0 ] || fail=1

grep -qx 'assembler.Targets' bootstrap/mounts/modules ||
  printf 'assembler.Targets\nx64_backend.Targets\n' >> bootstrap/mounts/modules
grep -q '^x64_backend folder' bootstrap/mounts/sources ||
  echo 'x64_backend folder compiler/backend/codegen/baseline' >> bootstrap/mounts/sources
nice -n 10 bash bootstrap/mounts/generate.sh > "$out/mounts.err" 2>&1 || { note "generate.sh failed"; exit 1; }

# The A64 crate's types, and a project for its specs.
a64=$out/a64mount/assembler
mkdir -p "$a64/src/specs"
types compiler/backend/arm64/assembler/src/instruction.rt > "$a64/src/types.antt"
ln -sfn "$tree/compiler/backend/arm64/assembler/specs/Targets.antt" "$a64/src/specs/Targets.antt"
printf 'pub mod specs\npub mod types\n' > "$a64/src/Lib.antt"
printf 'pub mod Targets\n' > "$a64/src/specs.antt"
cat > "$a64/antt-project.json" << EOF
{
  "name": "Mounted_assembler_a64",
  "mounts": {
    "Rattle.assembler": ".",
    "RattleIntegers": "$tree/logic/semantics/integers",
    "native": "$tree/../antt/lib/native",
    "std": "$tree/../antt/lib"
  },
  "native-extensions": ["nat", "char", "string"]
}
EOF
diff <(grep -vE '^  (LoadAcquire|StoreRelease|Fence|PushFrame|PopFrame) :' "$a64/src/types.antt") \
  build/mounts/assembler/src/types.antt > /dev/null; st=$?
note "A64 enum is x86's plus LoadAcquire, StoreRelease, Fence, PushFrame, PopFrame: $([ $st = 0 ] && echo yes || echo NO)"
[ $st = 0 ] || fail=1

# The shadow project.
shadow=$out/check
mkdir -p "$shadow/src"
cp "$here/check/src/"*.antt "$shadow/src/"
m=$tree/build/mounts
cat > "$shadow/antt-project.json" << EOF
{
  "name": "W5DShadow",
  "mounts": {
    "Rattle.assembler": "$m/assembler", "Rattle.object": "$m/object", "Rattle.base": "$m/base",
    "Rattle.x64_backend": "$m/x64_backend", "Rattle.x64_refinement": "$m/x64_refinement",
    "RattleIntegers": "$tree/logic/semantics/integers", "RattleLanguage": "$tree/logic/semantics/language",
    "native": "$tree/../antt/lib/native", "std": "$tree/../antt/lib"
  },
  "native-extensions": ["nat", "char", "string"]
}
EOF

# ---- 2. The checks
x86=$m/assembler/src/specs/Targets.antt
baseline=$m/x64_backend/src/specs/Targets.antt
arm=$a64/src/specs/Targets.antt
check() { # NAME FILE: antt check, its time and verdict line
  local s=$(date +%s.%N)
  nice -n 10 "$ANTT" check -j 1 "$2" > "$out/$1.log" 2>&1; local st=$?
  local t=$(printf '%.2f' "$(echo "$(date +%s.%N) - $s" | bc)")
  note "$1: status $st in ${t}s: $(grep -E 'admitted' "$out/$1.log" | sed 's/;.*//' | tail -1)"
  grep -iE 'axiom' "$out/$1.log" | head -3 | sed 's/^/    /' | tee -a "$log"
  return $st
}
for it in "x86-targets $x86" "baseline-targets $baseline" "a64-targets $arm" "shadow $shadow/src/Shadow.antt"; do
  check $it || fail=1
done
for f in "$x86" "$baseline" "$arm" "$shadow/src/Shadow.antt"; do
  "$ANTT" fmt --check "$f" > /dev/null 2>&1 || { note "not formatted: $f"; fail=1; }
done

# ---- 3. Negative controls: a wrong statement, which antt must refuse
negative() { # NAME FILE SED [CHECKED]: edits the file (through its link), checks CHECKED (FILE), restores
  local real=$(realpath "$2")
  cp "$real" "$out/saved.antt"
  sed -i "$3" "$real"
  if cmp -s "$real" "$out/saved.antt"; then note "$1: the edit matched nothing"; fail=1; return; fi
  check "neg-$1" "${4:-$2}"; local st=$?
  cp "$out/saved.antt" "$real"
  [ $st = 1 ] && note "neg-$1: refused, as it must be" || { note "neg-$1: NOT refused (status $st)"; fail=1; }
}
# A64's entry size claimed on x86.
negative entry-size "$baseline" 's/^pub entry_size_x86 : jump_entry_size ≡ pos 5$/pub entry_size_x86 : jump_entry_size ≡ pos 4/'
# The x86 helper's frame one word lower than the baseline's: open_frame_x86 and the rest fail.
negative frame-offset "$x86" '/^open_frame = /s/negsuc 7/negsuc 15/' "$baseline"
# `pass_many` on A64 rather than on x86.
negative compare-routine "$baseline" 's/    ▹ When (not writes_a64) PassMany/    ▹ When writes_a64 PassMany/'
# The A64 startup spec with the frame closed before the items start: start_and_jump_a64's steps
# (Shadow.antt) no longer meet it.
negative startup-order "$baseline" '/^StartupCodeA64 main items =$/,/RefersToSymbol Jump/{s/^    ▹ StartAll items$/    ▹ CLOSE/; s/^    ▹ Pair close_frame$/    ▹ StartAll items/; s/^    ▹ CLOSE$/    ▹ Pair close_frame/}' "$shadow/src/Shadow.antt"
check shadow-again "$shadow/src/Shadow.antt" > /dev/null 2>&1 || fail=1

note "run.sh: $([ $fail = 0 ] && echo PASS || echo FAIL)"
exit $fail
