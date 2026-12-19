#!/bin/bash
# make-patch.sh: writes patch.diff beside it, the diff of W7.6's clone against HEAD for the files it changes.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tree=/Volumes/StorSSD/rattle/scratch/w7-W7.6/tree
files="bootstrap/assemble.sh reference/stage0/README.md tools/arm64-ladder/catalog.json tools/arm64-ladder/catalog.py
  tools/arm64-ladder/ladder.pl tools/arm64-ladder/m2/stage0-a64.sh tools/arm64-ladder/run.sh
  tools/arm64-ladder/selftest/catalog.json tools/arm64-ladder/selftest/fake-compiler.sh tools/arm64-ladder/selftest/selftest.sh"
old=$(mktemp -d)
trap 'rm -rf "$old"' EXIT
for f in $files; do
  mkdir -p "$old/a/rattle/$(dirname "$f")" "$old/b/rattle/$(dirname "$f")"
  git -C /Volumes/StorSSD/rattle show "HEAD:rattle/$f" > "$old/a/rattle/$f"
  cp "$tree/rattle/$f" "$old/b/rattle/$f"
  chmod "$(stat -f %Lp "$tree/rattle/$f")" "$old/a/rattle/$f"    # the archive kept HEAD's modes
done
# --no-prefix with the folders a and b gives a/rattle/... and b/rattle/..., git apply's -p1 form.
(cd "$old" && git diff --no-index --no-prefix a b || [ $? = 1 ]) > "$here/patch.diff.tmp"
mv "$here/patch.diff.tmp" "$here/patch.diff"
git -C /Volumes/StorSSD/rattle apply --check "$here/patch.diff" 2>&1 && echo "make-patch: git apply --check passes on the shared tree" ||
  echo "make-patch: git apply --check fails on the shared tree (its working copy)"
grep -c '^diff --git' "$here/patch.diff"
