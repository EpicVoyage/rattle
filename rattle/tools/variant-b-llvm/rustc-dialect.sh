#!/bin/bash
# rustc-dialect.sh OUT [TEST...]: is tests/dialect's Rust plain Rust? Each test's src/ is copied to
# OUT/TEST, `#![dialect(Rust)]` lines are deleted and .rt files renamed .rs (so that rustc's
# `mod name;` finds them); then rustc --edition 2024 checks the crate (--emit=metadata: types, traits,
# borrows; no code). Writes OUT/summary.tsv: test, status (ok/error), the first error line.
# RUSTC (default Homebrew's rustc). No test is changed in place.
set -uo pipefail
out=$1; shift
RUSTC=${RUSTC:-/opt/homebrew/bin/rustc}
D=/Volumes/StorSSD/rattle/rattle/tests/dialect
mkdir -p "$out"
tests=("$@")
[ ${#tests[@]} -gt 0 ] || tests=($(cd "$D" && for t in */; do t=${t%/}; [ -f "$t/src/main.rt" ] || [ -f "$t/src/main.rs" ] && echo "$t"; done))
: > "$out/summary.tsv"
for t in "${tests[@]}"; do
  w=$out/$t
  rm -rf "$w"; mkdir -p "$w"; cp -RL "$D/$t/src" "$w/src"   # -L: some tests link their files from third_party
  find "$w/src" -name '*.rt' | while read -r f; do sed '/^#!\[dialect(Rust)\]/d' "$f" > "${f%.rt}.rs"; rm "$f"; done
  root=$w/src/main.rs
  # Rattle's `fn main() -> u8` is the exit status; rustc's main must return a Termination. The only
  # edit to the program: that main is renamed and a two-line main calls it.
  if grep -q '^fn main() -> u8' "$root"; then
    sed -i '' 's/^fn main() -> u8/fn rattle_main() -> u8/' "$root"
    printf '\nfn main() { std::process::exit(rattle_main() as i32) }\n' >> "$root"
  fi
  if [ "${RUN:-0}" = 1 ]; then
    if "$RUSTC" --edition 2024 --crate-type bin --crate-name "$t" -O -o "$w/prog" "$root" > "$w/rustc.log" 2>&1; then
      exp=0; [ -f "$D/$t/BUILD.bazel" ] && exp=$(grep -oE 'status = [0-9]+' "$D/$t/BUILD.bazel" | grep -oE '[0-9]+' | head -1)
      exp=${exp:-0}
      (cd "$w" && timeout 20 ./prog > stdout 2> stderr < /dev/null); st=$?
      same=-; [ -f "$D/$t/expected.txt" ] && { cmp -s "$w/stdout" "$D/$t/expected.txt" && same=same || same=differs; }
      printf '%s\tran\tstatus %s (expected %s), stdout %s\n' "$t" "$st" "$exp" "$same" >> "$out/summary.tsv"
    else
      printf '%s\terror\t%s\n' "$t" "$(grep -m1 -E '^error' "$w/rustc.log")" >> "$out/summary.tsv"
    fi
    continue
  fi
  if "$RUSTC" --edition 2024 --crate-type bin --crate-name "$t" --emit=metadata -o "$w/meta" "$root" > "$w/rustc.log" 2>&1; then
    printf '%s\tok\t\n' "$t" >> "$out/summary.tsv"
  else
    first=$(grep -m1 -E '^error' "$w/rustc.log")
    printf '%s\terror\t%s\n' "$t" "$first" >> "$out/summary.tsv"
  fi
done
awk -F'\t' '{n[$2]++} END {for (k in n) print k, n[k]}' "$out/summary.tsv"
