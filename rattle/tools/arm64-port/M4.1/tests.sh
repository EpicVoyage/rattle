#!/bin/bash
# M4.1: the tests of stage 2's `rattle` (W9.1's x86-64 Linux ELF) on x86-64 Linux.
#   tests.sh TEST OUT        TEST: a (usage), b (build --unproved), c (proof steps on small crates),
#                            d (proof steps of library/core), env (only the logic's hashes and folders)
# Variables: RATTLE (the ELF), SRC (the rattle/ folder of a checkout of HEAD, with ../antt and ../x86-model),
# THREADS (default: nproc). Each command's status, wall, user, sys and max RSS go to OUT/steps.tsv; its
# output to OUT/TAG.out and OUT/TAG.err. The script ends with 0 only if every check passed.
set -uo pipefail
test=$1
mkdir -p "$2"
O=$(cd "$2" && pwd)
R=${RATTLE:-/opt/m41/rattle}
S=${SRC:-/src/rattle}
here=$(cd "$(dirname "$0")" && pwd)
threads=${THREADS:-$(nproc)}
W=$O/work
mkdir -p "$W"
failures=0
export LC_ALL=C

# t TAG COMMAND...: runs it under GNU time.
t() {
  local tag=$1 status
  shift
  echo "== $tag: $*" | cut -c1-400
  /usr/bin/time -f '%e %U %S %M' -o "$O/$tag.time" "$@" > "$O/$tag.out" 2> "$O/$tag.err"
  status=$?
  read -r e u s m < <(tail -1 "$O/$tag.time")
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$tag" "$status" "$e" "$u" "$s" "$m" >> "$O/steps.tsv"
  echo "   status $status, wall ${e}s, user ${u}s, sys ${s}s, max RSS $((m / 1024)) MiB"
  head -c 1500 "$O/$tag.err" | sed "s/^/   err| /"; echo
  return $status
}

# check WHAT CONDITION...
check() {
  local what=$1
  shift
  if "$@"; then echo "CHECK ok: $what"; else echo "CHECK FAILED: $what"; failures=$((failures + 1)); fi
}

# runs PROGRAM: its exit status, in $O/run.status
runs() {
  local status
  "$1" > "$O/$(basename "$1").run.out" 2>&1
  status=$?
  echo "   $(basename "$1") exited with $status"
  echo "$status" > "$O/$(basename "$1").run.status"
  return 0
}
status_of() { cat "$O/$(basename "$1").run.status"; }
# st TAG: the exit status that t recorded for it
st() { awk -F'\t' -v t="$1" '$1 == t { s = $2 } END { print s }' "$O/steps.tsv"; }

printf 'tag\tstatus\twall_s\tuser_s\tsys_s\tmax_rss_kib\n' > "$O/steps.tsv"
{ uname -a; nproc; grep -m1 'model name' /proc/cpuinfo; grep MemTotal /proc/meminfo; } > "$O/machine.txt" 2>&1
cat "$O/machine.txt"
sha256sum "$R" | tee "$O/rattle.sha256"

logic_env() {
  [ -s "$W/env/logic.args" ] || t logic-env bash "$here/logic-env.sh" "$S" "$W/env" || return 1
  mapfile -t logic < "$W/env/logic.args"
}

case $test in
  a)
    file "$R" | tee "$O/file.txt"
    t help "$R" --help
    check '--help exits 0' test "$(st help)" = 0
    check '--help prints the usage of the full CLI (contracts, theorem, verdict)' \
      bash -c "grep -q '^  contracts ROOT' '$O/help.out' && grep -q '^  theorem ROOT' '$O/help.out' && grep -q '^  verdict THEOREM' '$O/help.out'"
    t no-arguments "$R"
    t version "$R" --version
    t unknown-step "$R" frobnicate --crate-name x --output "$W/x"
    # There is no --version (main.rt checks only for --help): like any unknown word, exit 1 with the usage.
    usage_exit() { local t; for t in no-arguments version unknown-step; do
      [ "$(st $t)" = 1 ] && grep -q '^usage: rattle STEP' "$O/$t.err" || return 1; done; }
    check 'no arguments, --version and an unknown step exit 1 with the usage on stderr' usage_exit
    ;;

  b)
    echo 'fn main() -> u8 { 42 }' > "$W/main.rt"
    libs=(--library-crates core)
    crates=(core="$S/library/core/src/lib.rt" app="$W/main.rt,core")
    t build-baseline "$R" build --unproved --baseline --threads "$threads" --crate-name app --output "$W/app-baseline" "${libs[@]}" "${crates[@]}" < /dev/null
    if [ -x "$W/app-baseline" ]; then
      file "$W/app-baseline"
      runs "$W/app-baseline"
      check 'build --unproved --baseline: app exits 42' test "$(status_of "$W/app-baseline")" = 42
    else
      check 'build --unproved --baseline wrote an executable' false
    fi
    t build-dev "$R" build --unproved --threads "$threads" --crate-name app --output "$W/app-dev" "${libs[@]}" "${crates[@]}" < /dev/null
    if [ -x "$W/app-dev" ]; then
      file "$W/app-dev"
      runs "$W/app-dev"
      check 'build --unproved (dev): app exits 42' test "$(status_of "$W/app-dev")" = 42
    else
      check 'build --unproved (dev) wrote an executable' false
    fi
    ;;

  c)
    logic_env || { echo "CHECK FAILED: logic-env"; exit 1; }
    L=(--logic-hashes "$W/env/logic.hashes" "${logic[@]:2}")
    t logic "$R" logic --crate-name core --library-crates core --threads "$threads" --output "$W/logic" "${L[@]}"
    check 'logic exits 0' test -d "$W/logic"
    du -sh "$W/logic" 2> /dev/null | tee "$O/logic.du"

    # One library crate with a contract, and a program that uses it, as tests/prover/linking.sh proves them:
    # interface, contracts, theorem (given its own contracts), typing, then the program's verdict.
    p=(--library-crates core,global --threads "$threads" "${L[@]}" --checked-logic "$W/logic")
    step() { local s=$1 c=$2; shift 2; t "$c.$s" "$R" "$s" --crate-name "$c" --output "$W/$c.$s" "$@"; }
    # answers CRATE FUNCTION GOAL...: a proofs/Lib.antt that answers each goal with grind_qf, as the
    # compiler's own error message suggests.
    answers() {
      local crate=$1 function=$2 goal
      shift 2
      printf '%s\n' 'from RattleGenerated.Prelude use ThisTarget' 'mod proofs ⦃this_target : ThisTarget⦄ where'
      for goal; do printf '%s\n' "from Rattle.$crate.crate.needs use $function-$goal-goal"; done
      for goal; do printf '%s\n' "pub $function-$goal {𝓁} : $function-$goal-goal {𝓁}" "$function-$goal known = grind_qf"; done
    }
    contract='pub fn next(n: u8) -> u8 requires { n < 42 } ensures { result ≤ 42 } { n + 1 }'
    echo "#![total] $contract" > "$W/low.rt"
    answers low next overflow_add-result returns > "$W/low.Lib.antt"
    step interface low --library-crates core,global "$W/low.rt"
    step contracts low "${p[@]}" "$W/low.rt"
    step theorem low "${p[@]}" "$W/low.rt" --contracts "$W/low.contracts" --antt "Lib.antt=$W/low.Lib.antt"
    step typing low "${p[@]}" "$W/low.theorem"
    check 'low: contracts, theorem and typing' test -s "$W/low.typing"
    echo '#![total] fn main() -> u8 { low::next(41) }' > "$W/app.rt"
    answers app main next-requires > "$W/app.Lib.antt"
    dep=(--interface "$W/low.interface" --contracts "$W/low.contracts")
    step contracts app "${p[@]}" "${dep[@]}" "$W/app.rt"
    step theorem app "${p[@]}" "${dep[@]}" --contracts "$W/app.contracts" --antt "Lib.antt=$W/app.Lib.antt" "$W/app.rt"
    step typing app "${p[@]}" --contracts "$W/low.contracts" "$W/app.theorem"
    t app.verdict "$R" verdict --crate-name app --output "$W/app" "${p[@]}" --fuel 0 --no-fallback "$W/low.typing" "$W/app.typing"
    if [ -x "$W/app" ]; then
      file "$W/app"
      runs "$W/app"
      check 'the verdict holds and its program exits 42' test "$(status_of "$W/app")" = 42
    else
      check 'verdict wrote the program' false
    fi
    # Expected refusals: the same crate without its proofs; a call that breaks `next`'s requires; an
    # ensures that the body breaks.
    step contracts bare "${p[@]}" "$W/low.rt"
    step theorem bare "${p[@]}" "$W/low.rt" --contracts "$W/bare.contracts"
    check 'without proofs/ the theorem is refused (exit 1, "has goals that proofs/ doesn'"'"'t answer")' \
      bash -c "test '$(st bare.theorem)' = 1 && grep -q \"has goals that proofs/ doesn't answer\" '$O/bare.theorem.err'"
    echo '#![total] fn main() -> u8 { low::next(200) }' > "$W/bad.rt"
    answers bad main next-requires > "$W/bad.Lib.antt"
    step contracts bad "${p[@]}" "${dep[@]}" "$W/bad.rt"
    step theorem bad "${p[@]}" "${dep[@]}" --contracts "$W/bad.contracts" --antt "Lib.antt=$W/bad.Lib.antt" "$W/bad.rt"
    check 'next(200) is refused (theorem exits 1: next-requires, the goal does not follow)' \
      bash -c "test '$(st bad.theorem)' = 1 && grep -q 'next-requires' '$O/bad.theorem.err' && grep -q 'the goal does not follow' '$O/bad.theorem.err'"
    echo "#![total] ${contract/result ≤ 42/result < 5}" > "$W/wrong.rt"
    answers wrong next overflow_add-result returns > "$W/wrong.Lib.antt"
    step contracts wrong "${p[@]}" "$W/wrong.rt"
    step theorem wrong "${p[@]}" "$W/wrong.rt" --contracts "$W/wrong.contracts" --antt "Lib.antt=$W/wrong.Lib.antt"
    check 'a false ensures is refused (theorem exits 1: grind_qf, the goal does not follow)' \
      bash -c "test '$(st wrong.theorem)' = 1 && grep -q 'next-returns known = grind_qf' '$O/wrong.theorem.err' && grep -q 'the goal does not follow' '$O/wrong.theorem.err'"

    # Upstream's own tests of the steps, unchanged: each passes if it exits 0 (bazel/logic.bzl's logic_test).
    pairs=()
    for ((i = 3; i < ${#logic[@]}; i += 2)); do pairs+=("${logic[i]%%=*}" "${logic[i]#*=}"); done
    for name in ${UPSTREAM:-recorded linking}; do
      [ "$name" != none ] || continue
      t "upstream-$name" env RATTLE="$R" LOGIC_HASHES="$W/env/logic.hashes" \
        bash "$S/tests/prover/$name.sh" "$W/upstream-$name" "${pairs[@]}"
      check "tests/prover/$name.sh exits 0" test "$(st "upstream-$name")" = 0
    done
    ;;

  d)
    logic_env || { echo "CHECK FAILED: logic-env"; exit 1; }
    L=(--logic-hashes "$W/env/logic.hashes" "${logic[@]:2}")
    [ -d "$W/logic" ] || t logic "$R" logic --crate-name core --library-crates core --threads "$threads" --output "$W/logic" "${L[@]}"
    # library/core as proofs.bzl proves a shared, sliced, large library crate (library/core/BUILD.bazel):
    # --max-type-depth 2 for contracts and theorem (needs_type_depth), --sliced, its four unproved modules.
    core=$S/library/core
    p=(--library-crates core --threads "$((threads > 12 ? threads : 12))" "${L[@]}" --checked-logic "$W/logic" --untracked)
    specs=($(cd "$core" && find -L specs -name '*.antt' | sort | sed 's|^specs/\(.*\)|--antt\n\1='"$core"'/specs/\1|'))
    impls=($(cd "$core" && find -L proofs -path 'proofs/Impls*.antt' | sort | sed 's|^\(.*\)|--antt\n../\1='"$core"'/\1|'))
    proofs=($(cd "$core" && find -L proofs -name '*.antt' | sort | sed 's|^proofs/\(.*\)|--antt\n\1='"$core"'/proofs/\1|'))
    unproved=(--unproved-module any-outline-unproved --unproved-module mem-unproved --unproved-module object-unproved
      --unproved-module slice-disjoint-unproved)
    echo "core: ${#specs[@]} spec words, ${#impls[@]} impl words, ${#proofs[@]} proof words"
    t core.contracts "$R" contracts --crate-name core --output "$W/core.contracts" "${p[@]}" --max-type-depth 2 \
      "${specs[@]}" "${impls[@]}" "$core/src/lib.rt"
    check 'core contracts' test -s "$W/core.contracts"
    t core.theorem "$R" theorem --crate-name core --output "$W/core.theorem" "${p[@]}" --max-type-depth 2 \
      --contracts "$W/core.contracts" "${unproved[@]}" "${proofs[@]}" --sliced "$core/src/lib.rt"
    check 'core theorem' test -s "$W/core.theorem"
    t core.typing "$R" typing --crate-name core --output "$W/core.typing" "${p[@]}" "$W/core.theorem" --sliced
    check 'core typing' test -s "$W/core.typing"
    ls -la "$W"/core.* > "$O/core.files" 2>&1
    ;;

  env)
    logic_env
    ;;
esac

# The small outputs come back; the large ones only as sizes and hashes.
( cd "$W" && find . -type f -printf '%s\t%p\n' | sort -k2 > "$O/work.sizes" )
( cd "$W" && find . -maxdepth 1 -type f \( -name '*.theorem' -o -name '*.typing' -o -name '*.contracts' -o -name '*.interface' -o -name app -o -name 'app-*' \) -exec sha256sum {} + | sort -k2 > "$O/work.sha256" ) 2> /dev/null
echo "failures: $failures"
exit $((failures > 0))
