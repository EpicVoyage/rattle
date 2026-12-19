#!/bin/bash
# 4B.4 checks, light (1 core, no stage0, no build slot). run.sh SCRATCH
#   1. stage1-crates.txt: `crates compiler/cli/bootstrap` from bootstrap/steps.sh (refreshed here).
#   2. stage1_edges.py: planner edges (incl. MIR calls-exact) from stage 1 into the deferred crates: must be 0.
#   3. text_refs.py: no stage-1 crate that depends on a deferred crate names it in code; negative control.
#   4. image_error_reach.py: messages::image_error is not reached for aarch64-macos; negative control.
#   5. notices/fake.sh: notices.sh on fake Linux = the original (calls and output); fake Darwin; negatives.
#   6. notices/real.sh: notices.sh natively on this Mac (network for cargo fetch).
set -euo pipefail
scratch=$1
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)
mkdir -p "$scratch"
cd "$repo"
nice -n 10 bash -c 'source bootstrap/steps.sh > /dev/null 2>&1; crates compiler/cli/bootstrap' > "$here/stage1-crates.txt"
nice -n 10 python3 -I "$here/stage1_edges.py"
nice -n 10 python3 -I "$here/text_refs.py" "$repo" "$here/stage1-crates.txt"
nice -n 10 python3 -I "$here/image_error_reach.py" "$repo" "$here/stage1-crates.txt"
# Negative controls: a code reference to o3_graph in codegen, and link_inputs without its --image refusal.
neg=$scratch/neg
rm -rf "$neg"; mkdir -p "$neg/refs/compiler/backend/codegen" "$neg/image/compiler"
cp compiler/backend/codegen/BUILD.bazel "$neg/refs/compiler/backend/codegen/"
cp -cR compiler/backend/codegen/src "$neg/refs/compiler/backend/codegen/src"
echo 'use o3_graph::Graph;' >> "$neg/refs/compiler/backend/codegen/src/program.rt"
echo compiler/backend/codegen > "$neg/list"
! python3 -I "$here/text_refs.py" "$neg/refs" "$neg/list" > "$neg/refs.out" || { echo "FAIL: negative refs passed"; exit 1; }
cp -cR compiler/cli "$neg/image/compiler/cli"
python3 -I - "$neg/image/compiler/cli/src/steps.rt" <<'PY'
import re, sys
p = sys.argv[1]; s = open(p).read()
s, n = re.subn(r'(if let Some\(path\) = arguments\.image \{)\s*if is_mach_object \{\s*return Err\(format!\(.*?\)\);\s*\}',
              r'\1', s, count=1, flags=re.S)
assert n == 1, 'guard not found'
open(p, 'w').write(s)
PY
! python3 -I "$here/image_error_reach.py" "$neg/image" > "$neg/image.out" || { echo "FAIL: negative image passed"; exit 1; }
echo "ok: both negative controls fail"
git show HEAD:./bootstrap/notices.sh > "$scratch/notices.orig.sh"
nice -n 10 bash "$here/notices/fake.sh" "$scratch/fake-linux" Linux "$scratch/notices.orig.sh" bootstrap/notices.sh
nice -n 10 bash "$here/notices/fake.sh" "$scratch/fake-darwin" Darwin bootstrap/notices.sh
sed 's/\[ "\$darwin" \] || { cat; return; }/true;/' bootstrap/notices.sh > "$scratch/mutant.sh"
! nice -n 10 bash "$here/notices/fake.sh" "$scratch/fake-neg" Linux "$scratch/notices.orig.sh" "$scratch/mutant.sh" > "$scratch/fake-neg.out" 2>&1 ||
  { echo "FAIL: negative notices passed"; exit 1; }
! nice -n 10 bash "$here/notices/fake.sh" "$scratch/fake-neg-d" Darwin "$scratch/notices.orig.sh" > "$scratch/fake-neg-d.out" 2>&1 ||
  { echo "FAIL: the original notices.sh passed the Darwin check"; exit 1; }
echo "ok: notices negatives fail"
[ "${REAL:-1}" = 0 ] || nice -n 10 bash "$here/notices/real.sh" "$scratch" 2> >(grep -v 'not an executable' >&2)
