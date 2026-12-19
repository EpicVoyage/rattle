#!/opt/homebrew/bin/bash
# Unit tests of stage0-cache2.sh's plan (PLAN=1, SUMS=...), on fake BASE folders: a sums file, a names header
# per crate, Ends and the MIR batch files. No antt runs. Each case prints PASS or FAIL; the last case is a
# negative control that expects a wrong answer and must FAIL.
set -uo pipefail
here=$(dirname "$(realpath "$0")") T=${T:-/Volumes/StorSSD/rattle/scratch/w6-W6.2/plan-tests}
rm -rf "$T"; mkdir -p "$T"
h() { printf '%064d' "$1"; }
F="front $(printf '%064d' 7)"
# base NAME "crate deps count"...: a BASE whose crates have those dependencies and item counts, two MIR
# batches per crate.
base() {
  local dir=$T/$1 start=0 ends=() line name deps count; shift
  mkdir -p "$dir"; echo "$F" > "$dir/sums"
  for line; do
    read -r name count deps <<< "$line"
    echo "crate $name /src/$name/lib.rt $deps $(h 1)" | sed 's/  */ /g' >> "$dir/sums"
    echo "record {failures = []; count = $start; own = λ x. empty }" > "$dir/Crate_$name"
    touch "$dir/Syntax100_$name" "$dir/Mir$start" "$dir/Mir$((start + count / 2))"
    ends+=($((start + count / 2)) $((start + count)))
    start=$((start + count))
  done
  printf '%s ∷ ' "${ends[@]}" > "$dir/Ends"; echo '[]' >> "$dir/Ends"
  touch "$dir/BuiltIn" "$dir/Definers"
}
# sums FILE "crate hash deps"...
sums() {
  local file=$T/$1 line name v deps; shift
  echo "$F" > "$file"
  for line; do read -r name v deps <<< "$line"; echo "crate $name /src/$name/lib.rt $deps $(h $v)" | sed 's/  */ /g' >> "$file"; done
}
plan() { PLAN=1 SUMS=$T/$2 bash "${SCRIPT:-$here/stage0-cache2.sh}" "$T/$1" /dev/null "$T/out" 2> /dev/null; }
words() { sed -n "s/^$1 //p" | xargs; }
check() {
  local label=$1 got=$2 want=$3
  if [ "$got" = "$want" ]; then echo "PASS $label: $got"; else echo "FAIL $label: got '$got', want '$want'"; fi
}

base b1 "core 100" "a 10 core" "b 10 core" "c 10 core a" "app 4 core a b c"

# 1. a changed: core kept; b moves before a; syntax of core b c app kept; MIR up to id 100 kept.
sums s1 "core 1" "a 2 core" "b 1 core" "c 1 core a" "app 1 core a b c"
p=$(plan b1 s1)
check "edit a: prefix" "$(echo "$p" | words prefix)" "core"
check "edit a: order" "$(echo "$p" | words order)" "core b a c app"
check "edit a: syntax" "$(echo "$p" | words syntax)" "core b c app"
check "edit a: MIR dropped" "$(echo "$p" | words drop | tr ' ' '\n' | grep '^Mir' | sort -V | xargs)" "Mir100 Mir105 Mir110 Mir115 Mir120 Mir125 Mir130 Mir132"
check "edit a: names dropped" "$(echo "$p" | words drop | tr ' ' '\n' | grep '^Crate_' | sort | xargs)" "Crate_a Crate_app Crate_b Crate_c"

# 2. The same edit on a WORK in that order keeps core and b.
base b2 "core 100" "b 10 core" "a 10 core" "c 10 core a" "app 4 core a b c"
p=$(plan b2 s1)
check "edit a again: prefix" "$(echo "$p" | words prefix)" "core b"
check "edit a again: order" "$(echo "$p" | words order)" "core b a c app"

# 3. core changed: nothing fresh, even a crate that doesn't list core; syntax of the others kept.
sums s3 "core 2" "a 1" "b 1 core" "c 1 core a" "app 1 core a b c"
base b3 "core 100" "a 10" "b 10 core" "c 10 core a" "app 4 core a b c"
p=$(plan b3 s3)
check "edit core: prefix" "$(echo "$p" | words prefix)" ""
check "edit core: order" "$(echo "$p" | words order)" "core a b c app"
check "edit core: syntax" "$(echo "$p" | words syntax)" "a b c app"

# 4. Nothing changed, CRATES in another order: same.
sums s4 "core 1" "b 1 core" "a 1 core" "c 1 core a" "app 1 core a b c"
check "permuted, unchanged" "$(plan b1 s4)" "same"

# 5. A crate added before others in CRATES: it runs after the fresh ones; everything of b1 but app kept.
sums s5 "core 1" "z 1 core" "a 1 core" "b 1 core" "c 1 core a" "app 1 core a b c z"
p=$(plan b1 s5)
check "added z: order" "$(echo "$p" | words order)" "core a b c z app"
check "added z: prefix" "$(echo "$p" | words prefix)" "core a b c"

# 6. A crate removed: those after it in BASE lose their names.
sums s6 "core 1" "b 1 core" "c 1 core" "app 1 core b c"
base b6 "core 100" "a 10 core" "b 10 core" "c 10 core" "app 4 core a b c"
p=$(plan b6 s6)
check "removed a: prefix" "$(echo "$p" | words prefix)" "core"
check "removed a: dropped" "$(echo "$p" | words drop | tr ' ' '\n' | grep -E '^(Crate|Syntax)' | sort | xargs)" "Crate_a Crate_app Crate_b Crate_c Syntax100_a"

# 7. main unchanged but a crate it doesn't use changed: main still runs last.
sums s7 "core 1" "a 2 core" "b 1 core" "app 1 core b"
base b7 "core 100" "a 10 core" "b 10 core" "app 4 core b"
p=$(plan b7 s7)
check "main last: order" "$(echo "$p" | words order)" "core b a app"
check "main last: prefix" "$(echo "$p" | words prefix)" "core"

# 8. The front end changed: nothing kept.
sed "1s/.*/front $(h 8)/" "$T/s1" > "$T/s8"
check "front changed" "$(plan b1 s8)" "front"

# 9. Negative control: a wrong expectation (that b1's a is kept after an edit) must FAIL.
p=$(plan b1 s1)
check "negative control (must FAIL)" "$(echo "$p" | words prefix)" "core a"

# 10. Mutation: without core as every crate's implicit dependency, case 3 has to fail.
if [ -z "${SCRIPT:-}" ]; then
  mkdir -p "$T/mutant"
  ln -sf "$(realpath "$here/../../../bootstrap/modules.sh")" "$(realpath "$here/../../../bootstrap/mac-env.sh")" "$T/mutant/"
  grep -v 'if (nn > 1 && !fresh\[nname\[1\]\]) fresh\[name\] = 0' "$here/stage0-cache2.sh" > "$T/mutant/stage0-cache2.sh"
  p=$(SCRIPT=$T/mutant/stage0-cache2.sh plan b3 s3)
  check "mutant without implicit core (must FAIL)" "$(echo "$p" | words order)" "core a b c app"
fi
