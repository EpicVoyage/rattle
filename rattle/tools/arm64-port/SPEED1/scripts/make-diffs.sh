#!/bin/bash
# make-diffs.sh OUTDIR: 1.diff, 2.diff, 3.diff and patch.diff (all three) against f8e938d45, from the pristine
# archive base/ and the edited trees (tree/ for changes 1 and 3, tree2/ for change 2), for git apply at the
# repository root.
set -euo pipefail
S=/Volumes/StorSSD/rattle/scratch/speed1
out=$1
one() {  # one ROOT PATH: the diff of one file (new if base has none)
  local a=$S/base/$2 b=$S/$1/$2
  if [ -e "$a" ]; then diff -u --label "a/$2" --label "b/$2" "$a" "$b" || true
  else diff -u --label /dev/null --label "b/$2" /dev/null "$b" || true; fi
}
{ for f in rattle/bootstrap/steps.sh rattle/tools/arm64-port/W6.3/README.md rattle/tools/arm64-port/W6.3/selfbuild.py \
    rattle/tools/arm64-port/W6.3/test/driver_test.py rattle/tools/arm64-port/W6.3/test/fake-stage1.py; do one tree $f; done; } > "$out/1.diff"
{ for f in rattle/compiler/backend/link/src/macho/executable.rt rattle/compiler/backend/link/src/macho/sign.rt \
    rattle/compiler/backend/link/src/macho/sign/digest.rs rattle/compiler/backend/link/src/macho/sign/digest/libsystem.rt; do one tree2 $f; done; } > "$out/2.diff"
one tree antt/kernels/proved/store/src/raw.rs > "$out/3.diff"
cat "$out/1.diff" "$out/2.diff" "$out/3.diff" > "$out/patch.diff"
