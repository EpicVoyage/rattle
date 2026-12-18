#!/opt/homebrew/bin/bash
# Builds test.c (ref.c with UB/overflow/shift/truncation sanitizers), runs the property and JIT tests, then
# assembles every out/*.s with clang and diffs otool's words against out/*.expect.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p out
clang -std=c11 -O1 -g -Wall -Wno-unused-function \
  -fsanitize=undefined,unsigned-integer-overflow,implicit-conversion -fno-sanitize-recover=all test.c -o test
./test
status=0
for s in out/*.s; do
  name=${s%.s}
  clang -c -arch arm64 "$s" -o "$name.o"
  otool -t "$name.o" | tail -n +3 | cut -f2- -d' ' | tr ' ' '\n' | grep -v '^$' > "$name.got"
  if diff -q "$name.expect" "$name.got" > /dev/null; then
    echo "clang $(basename "$name"): $(wc -l < "$name.got") words match"
  else
    echo "clang $(basename "$name"): MISMATCH"
    paste -d' ' <(grep -v '^\.text' "$s") "$name.expect" "$name.got" | awk '$(NF-1) != $NF' | head -20
    status=1
  fi
done
# Offsets that imm_offset_form sends to a register: clang must refuse every line.
want=$(grep -vc '^\.text' out/rejects.asm)
errors=$( (clang -c -arch arm64 -x assembler out/rejects.asm -o out/rejects.o 2>&1 || true) | grep -c 'error:' || true)
echo "clang rejects: $errors errors for $want register-form offsets"
[ "$errors" = "$want" ] || status=1
exit $status
