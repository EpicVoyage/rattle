#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# sp-cases.sh OUT [FRAME]: the A64 harness cases (tools/a64-harness/gen_cases.py, cases.c) with the
# frame words deep in the frame, so that loads reach them from sp: the word code is A64.antt's
# framed_into / framed_jump_if_zero with a frame of FRAME bytes (default 4096, which is where
# runword's sp is: x29 - 4096), and each case's inputs sit at x29-2024-8k instead of x29-24-8k.
# A FRAME other than 4096 is the negative control: the code then reads the wrong words and cases fail.
# REPO (default: this script's repository) gives tools/a64-harness and build/mounts; BACKEND (default
# REPO/bootstrap/backend-a64) the backend under test; ANTT and ANTT_CACHE_DIR as in run-cases.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=${REPO:-$(cd "$here/../../.." && pwd)}
out=${1:?usage: sp-cases.sh OUT [FRAME]}
frame=${2:-4096}
mkdir -p "$out" && out=$(cd "$out" && pwd)
backend=$(cd "${BACKEND:-$repo/bootstrap/backend-a64}" && pwd)
antt=${ANTT:-$repo/build/cargo-mac/release/antt}
harness=$repo/tools/a64-harness
project=$out/project
rm -rf "$project"
python3 -I "$harness/gen_cases.py" "$project"
cases=$project/src/Cases.antt
# Deep inputs, and the framed entry points.
perl -0pi -e '
  s/arg k = load Bits64 \(below \(24 \+ 8 \* k\)\)/arg k = load Bits64 (below (2024 + 8 * k))/ or die "arg";
  s/from RattleMiniA64\.A64 use into, is_chain, jump_if_zero/from RattleMiniA64.A64 use framed_into, framed_jump_if_zero, is_chain/ or die "use";
  s/\(into places w (X[36]) depth\)/(framed_into places FRAME w $1 depth)/g;
  s/jump_if_zero places w depth 4/framed_jump_if_zero places FRAME w depth 4/ or die "jiz";
  s/\(load Bits32 \(below 32\)\)/(load Bits32 (below 2032))/g or die "b32";
  s/\(load Bits32 \(below 48\)\)/(load Bits32 (below 2048))/g or die "d32";
' "$cases"
sed -i '' "s/FRAME/$frame/g" "$cases"
[ "$(grep -c "framed_into places $frame w X" "$cases")" = 2 ] || { echo "sp-cases.sh: Cases.antt not as expected" >&2; exit 2; }
cat > "$project/antt-project.json" <<JSON
{
  "name": "A64Cases",
  "mounts": {
    "RattleMiniA64": "$backend",
    "Rattle.assembler": "$repo/build/mounts/assembler",
    "Rattle.object": "$repo/build/mounts/object",
    "native": "$repo/antt/lib/native",
    "std": "$repo/antt/lib"
  },
  "native-extensions": ["nat", "char", "string"]
}
JSON
(cd "$project" && TERM=dumb "$antt" check src/Cases.antt > "$out/check.log" 2>&1) || {
  cat "$out/check.log"; echo "sp-cases.sh: antt check failed" >&2; exit 1; }
(cd "$project" && TERM=dumb "$antt" nf src/Cases.antt cases > "$out/cases.nf" 2> "$out/nf.log") || {
  cat "$out/nf.log"; echo "sp-cases.sh: antt nf failed" >&2; exit 1; }
# cases.c with the inputs at x29-2024-8k (and the frame check's input range moved with them).
perl -0pe '
  s/memcpy\(\(void \*\)\(m->x29 - 24 - 8 \* \(uint64_t\)i\)/memcpy((void *)(m->x29 - 2024 - 8 * (uint64_t)i)/ or die "inputs";
  s/inputs_at = m\.x29 - 88;/inputs_at = m.x29 - 2088;/ or die "inputs_at";
  s/at < m\.x29 - 16\)\)/at < m.x29 - 2016))/ or die "range";
' "$harness/cases.c" > "$out/cases-deep.c"
clang -arch arm64 -O2 -Wall -Wextra -Werror -I "$project" -I "$harness" -o "$out/cases" "$out/cases-deep.c"
# How many loads and stores the cases make from sp (the path under test).
python3 -I - "$out/cases.nf" > "$out/sp-forms.txt" <<'PY'
import re, sys
# Each case is (id ∷ size ∷ bytes… ∷ [size ∷ bytes…] ∷ []); a size of 2^32 is no code.
sp = total = 0
for group in re.findall(r"\(([^()]*)\)", open(sys.argv[1]).read()):
    nums = [int(x) for x in re.findall(r"\d+", group)][1:]
    while nums:
        size, nums = nums[0], nums[1:]
        if size == 0 or size >= 2**32: continue
        code, nums = nums[:size], nums[size:]
        for i in range(0, len(code) - 3, 4):
            w = code[i] | code[i+1] << 8 | code[i+2] << 16 | code[i+3] << 24
            total += 1
            # load/store, unsigned scaled offset (bits 29-27 = 111, 25-24 = 01), Rn = 31: sp.
            if (w >> 27) & 7 == 7 and (w >> 24) & 3 == 1 and (w >> 5) & 31 == 31: sp += 1
print("words", total, "sp-based scaled loads/stores", sp)
PY
cat "$out/sp-forms.txt"
"$out/cases" "$out/cases.nf" "${@:3}"
