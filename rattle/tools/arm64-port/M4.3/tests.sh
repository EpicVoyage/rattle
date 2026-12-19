#!/bin/bash
# M4.3: the tests of rattle-prove, the proof driver without Bazel, on any host.
#   tests.sh RATTLE OUT TEST...
# TEST: same      M4.1's crates (low and app, in /tmp/out/work as M4.1 had them), proved and built in one command;
#                 their outputs against M4.1's results (exact, and with the compiler's identity masked)
#       refusals  M4.1's three wrong cases, each one command; the errors against M4.1's, byte for byte
#       library   a contracted library crate on std and a program that calls it, in crate folders, twice:
#                 the first run proves the standard library into the cache, the second reuses it
#       recorded  upstream's tests/prover/recorded.sh, with the driver's logic
# Variables: SRC (the rattle/ folder of the tree, with the driver at tools/prove/rattle-prove), REF (M4.1's
# results/), THREADS (default 4), CACHE (default OUT/cache), CRATES (default: crates/ beside this script).
# Each command's status, wall and max RSS go to OUT/steps.tsv, its output to OUT/TAG.out and OUT/TAG.err.
# The script ends with 0 only if every check passed.
set -uo pipefail
export LC_ALL=C
R=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
mkdir -p "$2"
O=$(cd "$2" && pwd)
shift 2
here=$(cd "$(dirname "$0")" && pwd)
S=${SRC:?set SRC to the rattle/ folder}
D=$S/tools/prove/rattle-prove
REF=${REF:-$here/../M4.1/results}
threads=${THREADS:-4}
cache=${CACHE:-$O/cache}
crates=${CRATES:-$here/crates}
W=/tmp/out/work
failures=0
host=$(uname -s)-$(uname -m)

if command -v sha256sum > /dev/null; then sum() { sha256sum "$@"; }; else sum() { shasum -a 256 "$@"; }; fi
if /usr/bin/time -f %e true 2> /dev/null; then
  timed() { /usr/bin/time -f '%e %M' -o "$1" "${@:2}"; }      # GNU: KiB
else
  timed() { /usr/bin/time -l -o "$1" "${@:2}"; }              # BSD: bytes
fi

# t TAG COMMAND...: runs it, timed
t() {
  local tag=$1 status wall rss
  shift
  echo "== $tag: $*" | cut -c1-600
  timed "$O/$tag.time" "$@" > "$O/$tag.out" 2> "$O/$tag.err"
  status=$?
  if grep -q 'maximum resident' "$O/$tag.time"; then
    wall=$(awk '/ real / { print $1 }' "$O/$tag.time")
    rss=$(awk '/maximum resident/ { printf "%d", $1 / 1024 }' "$O/$tag.time")
  else
    read -r wall rss < <(tail -1 "$O/$tag.time")
  fi
  printf '%s\t%s\t%s\t%s\n' "$tag" "$status" "$wall" "$rss" >> "$O/steps.tsv"
  echo "   status $status, wall ${wall}s, max RSS $((${rss:-0} / 1024)) MiB"
  grep -v '^rattle-prove: ' "$O/$tag.err" | head -c 1500 | sed 's/^/   err| /'
  return $status
}
check() {
  local what=$1
  shift
  if "$@"; then echo "CHECK ok: $what"; else echo "CHECK FAILED: $what"; failures=$((failures + 1)); fi
}
st() { awk -F'\t' -v t="$1" '$1 == t { s = $2 } END { print s }' "$O/steps.tsv"; }
runs() { "$1" > /dev/null 2>&1; echo $?; }
can_run_x86() { [ "$host" = Linux-x86_64 ]; }
# What a step's output is made of, with the compiler's identity masked: its source hash in the header, and
# antt's `src-HASH.bid-BUILDID`. Hashes of what it read remain.
masked() { perl -0777 -pe 's/rattle [0-9a-f]{16}/rattle ################/g; s/src-[0-9a-f]{64}\.bid-[0-9a-f]+/src-#.bid-#/g' "$1"; }
# compare FILE REFERENCE: prints "exact", or the sizes and differing bytes once masked
compare() {
  local a=$O/masked.a b=$O/masked.b
  if cmp -s "$1" "$2"; then echo exact; return; fi
  masked "$1" > "$a"; masked "$2" > "$b"
  if cmp -s "$a" "$b"; then echo "equal once the compiler's identity is masked"; return; fi
  echo "differs: $(wc -c < "$1" | tr -d ' ') vs $(wc -c < "$2" | tr -d ' ') bytes, masked $(wc -c < "$a" | tr -d ' ') vs $(wc -c < "$b" | tr -d ' '), $(cmp -l "$a" "$b" 2> /dev/null | wc -l | tr -d ' ') bytes differ"
}

printf 'tag\tstatus\twall_s\tmax_rss_kib\n' > "$O/steps.tsv"
{ uname -a; sum "$R"; } | tee "$O/machine.txt"
common=(--rattle "$R" --source "$S" --cache "$cache" --threads "$threads")

answers() {
  local crate=$1 function=$2 goal
  shift 2
  printf '%s\n' 'from RattleGenerated.Prelude use ThisTarget' 'mod proofs ⦃this_target : ThisTarget⦄ where'
  for goal; do printf '%s\n' "from Rattle.$crate.crate.needs use $function-$goal-goal"; done
  for goal; do printf '%s\n' "pub $function-$goal {𝓁} : $function-$goal-goal {𝓁}" "$function-$goal known = grind_qf"; done
}
# M4.1's inputs, at its paths (the outputs record them)
m41_inputs() {
  rm -rf "$W" && mkdir -p "$W"
  contract='pub fn next(n: u8) -> u8 requires { n < 42 } ensures { result ≤ 42 } { n + 1 }'
  echo "#![total] $contract" > "$W/low.rt"
  answers low next overflow_add-result returns > "$W/low.Lib.antt"
  echo '#![total] fn main() -> u8 { low::next(41) }' > "$W/app.rt"
  answers app main next-requires > "$W/app.Lib.antt"
  echo '#![total] fn main() -> u8 { low::next(200) }' > "$W/bad.rt"
  answers bad main next-requires > "$W/bad.Lib.antt"
  echo "#![total] ${contract/result ≤ 42/result < 5}" > "$W/wrong.rt"
  answers wrong next overflow_add-result returns > "$W/wrong.Lib.antt"
  for f in low.rt app.rt bad.rt wrong.rt; do cmp -s "$W/$f" "$REF/c4/work/$f" || echo "warning: $f differs from M4.1's"; done
}
# As M4.1 gave them: the library's names for every step, x86-64 Linux, --fuel 0 --no-fallback.
m41=(--work "$W" --target x86_64-linux --library-crates core,global --fuel 0 --no-fallback)

for test; do
  case $test in
    same)
      m41_inputs
      p=(--proof low/Lib.antt="$W/low.Lib.antt" --proof app/Lib.antt="$W/app.Lib.antt")
      # The verdict's MIR first: any rattle writes it. Then the executable, where rattle has x86's assembler.
      t same.mir bash "$D" "${common[@]}" "${m41[@]}" "${p[@]}" --mir --output "$W/app.mir" low="$W/low.rt" app="$W/app.rt",low
      check 'one command proves low and app, and the verdict holds (MIR)' test "$(st same.mir)" = 0
      sum "$W/app.mir" | tee "$O/app.mir.sha256"
      cp "$W/app.mir" "$O/app.mir" 2> /dev/null
      t same.exe bash "$D" "${common[@]}" "${m41[@]}" "${p[@]}" --output "$W/app" low="$W/low.rt" app="$W/app.rt",low
      if can_run_x86; then
        check 'the second command reuses every step and writes the executable' \
          bash -c "test '$(st same.exe)' = 0 && test \$(grep -c 'proved already' '$O/same.exe.err') = 2"
        check 'the verdict'"'"'s program exits 42' test "$(runs "$W/app")" = 42
      else
        check 'here the verdict refuses only for want of an x86-64 assembler' \
          bash -c "grep -q \"assembler can't write code for \\\`x86_64-linux\\\`\" '$O/same.exe.err'"
      fi
      (cd "$W" && sum low.interface low.contracts low.theorem low.typing app.contracts app.theorem app.typing app 2> /dev/null) |
        sort -k2 > "$O/same.sha256"
      : > "$O/same.compare"
      exact=0 all=0
      for f in low.interface low.contracts low.theorem low.typing app.contracts app.theorem app.typing app; do
        [ -f "$W/$f" ] || continue
        all=$((all + 1))
        if [ -f "$REF/c4/work/$f" ]; then
          verdict=$(compare "$W/$f" "$REF/c4/work/$f")
        elif [ "$(sum "$W/$f" | cut -c1-64)" = "$(awk -v f="./$f" '$2 == f { print $1 }' "$REF/c4/work.sha256")" ]; then
          verdict=exact     # M4.1 kept only its sha256
        else
          verdict="differs from the sha256 in M4.1's work.sha256"
        fi
        [ "$verdict" = exact ] && exact=$((exact + 1))
        echo "$f: $verdict" | tee -a "$O/same.compare"
      done
      if [ "${SAME_EXACT:-0}" = 1 ]; then
        check "all $all outputs are M4.1's, byte for byte" test "$exact" = "$all"
      fi
      ;;

    refusals)
      [ -f "$W/low.done" ] || m41_inputs
      t bare bash "$D" "${common[@]}" "${m41[@]}" --prove-only bare="$W/low.rt"
      t bad bash "$D" "${common[@]}" "${m41[@]}" --proof low/Lib.antt="$W/low.Lib.antt" --proof bad/Lib.antt="$W/bad.Lib.antt" \
        --output "$W/bad" low="$W/low.rt" bad="$W/bad.rt",low
      t wrong bash "$D" "${common[@]}" "${m41[@]}" --proof wrong/Lib.antt="$W/wrong.Lib.antt" --output "$W/wrong" wrong="$W/wrong.rt"
      for case in bare bad wrong; do
        grep -v '^rattle-prove: ' "$O/$case.err" > "$O/$case.rattle.err"
        check "$case: refused (exit 1) at its theorem, with M4.1's message byte for byte" \
          bash -c "test '$(st $case)' = 1 && grep -q '^rattle-prove: the theorem step of $case failed' '$O/$case.err' &&
            cmp '$O/$case.rattle.err' '$REF/c4/$case.theorem.err'"
      done
      ;;

    library)
      rm -rf "$O/crates" && cp -R "$crates" "$O/crates"
      out=$O/library
      mkdir -p "$out"
      for run in 1 2; do
        t "library.$run" bash "$D" "${common[@]}" --verbose --output "$out/app" --work "$out/work" \
          mylib="$O/crates/mylib",std app="$O/crates/app",mylib,std
        check "run $run: one command proves the crate graph and builds app" test "$(st library.$run)" = 0
        if [ -x "$out/app" ] && { can_run_x86 || [ "$host" = Darwin-arm64 ]; }; then
          check "run $run: app exits 42" test "$(runs "$out/app")" = 42
        fi
      done
      # The MIR that the verdict verified, which no compiler's identity is in, to compare across hosts. For
      # aarch64-macos the driver wrote it already.
      if [ ! -f "$out/app.mir" ]; then
        t library.mir bash "$D" "${common[@]}" --mir --output "$out/app.mir" --work "$out/work" \
          mylib="$O/crates/mylib",std app="$O/crates/app",mylib,std
      fi
      sum "$out/app.mir" | tee "$O/library.mir.sha256"
      check 'run 2 reuses the logic and the 7 crates of the library' \
        bash -c "test \$(grep -c 'proved already' '$O/library.2.err') -ge 7 && ! grep -q 'rattle-prove: logic: logic' '$O/library.2.err'"
      grep -h 'rattle-prove:   [a-z]* of ' "$O/library.1.err" > "$O/library.1.steps"
      (cd "$cache/crates" && for d in */; do sum "$d"*.contracts "$d"*.theorem "$d"*.typing 2> /dev/null; done) > "$O/library.sha256"
      du -sk "$cache"/* > "$O/cache.du" 2> /dev/null
      ;;

    recorded)
      logic=$(ls -dt "$cache"/logic-*/ 2> /dev/null | head -1)
      [ -f "$logic/done" ] || { echo "CHECK FAILED: no checked logic in $cache (run another test first)"; failures=$((failures + 1)); continue; }
      pairs=()
      while read -r name folder; do
        case $folder in @table) pairs+=("$name" "${logic}call-table/src") ;; *) pairs+=("$name" "$S/$folder/src") ;; esac
      done < "$logic/sets"
      t upstream-recorded env RATTLE="$R" LOGIC_HASHES="${logic}logic.hashes" bash "$S/tests/prover/recorded.sh" "$O/recorded" "${pairs[@]}"
      check 'tests/prover/recorded.sh exits 0' test "$(st upstream-recorded)" = 0
      ;;

    *) echo "unknown test $test"; failures=$((failures + 1)) ;;
  esac
done
echo "failures: $failures"
exit $((failures > 0))
