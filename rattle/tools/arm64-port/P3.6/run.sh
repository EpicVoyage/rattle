#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# P3.6: builds twin.c (C twins of the A64 side of the baseline hooks, on tools/x86-oracle/replay/lower.c)
# with UBSan, compares the words of the five new encode.rt arms with clang's (golden.txt), and runs the
# native tests. run.sh [time] also times the memory routines. Writes under OUT (default scratch).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${OUT:-/Volumes/StorSSD/rattle/scratch/w3-P3.6/twin}
mkdir -p "$out"
nice -n 10 clang -std=c11 -O1 -g -Wall -Wno-unused-function -fsanitize=undefined -fno-sanitize-recover=all \
  "$here/twin.c" -o "$out/twin"
# Golden words: each line of golden.txt is NAME|insn|insn..., assembled on its own by clang.
"$out/twin" words > "$out/words.twin"
: > "$out/words.clang"
while IFS='|' read -r name rest; do
  printf '%s\n' "$rest" | tr '|' '\n' > "$out/case.s"
  clang -c -arch arm64 -x assembler "$out/case.s" -o "$out/case.o"
  printf '%s' "$name" >> "$out/words.clang"
  otool -t "$out/case.o" | awk 'NR > 2 || /^[0-9a-f]+\t/ { for (i = 2; i <= NF; i++) printf " %s", $i }' >> "$out/words.clang"
  echo >> "$out/words.clang"
done < "$here/golden.txt"
grep -v '^imm_pair' "$out/words.twin" > "$out/words.twin.cases"
if diff "$out/words.clang" "$out/words.twin.cases"; then
  echo "words: $(wc -l < "$out/words.clang") cases match clang"
else
  echo "words: MISMATCH"; exit 1
fi
grep '^imm_pair' "$out/words.twin"
nice -n 10 "$out/twin" "$@"
