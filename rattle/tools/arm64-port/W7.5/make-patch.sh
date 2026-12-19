#!/bin/bash
# make-patch.sh: writes patch.diff, W7.5's clone against git HEAD, for the files under reference/ that it changes.
set -euo pipefail
clone=/Volumes/StorSSD/rattle/scratch/w7-W7.5/tree
out=/Volumes/StorSSD/rattle/rattle/tools/arm64-port/W7.5/patch.diff
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
: > "$out"
for f in rattle/reference/src/Names/Attributes.antt rattle/reference/src/Names/Declarations.antt; do
  git -C /Volumes/StorSSD/rattle show "HEAD:$f" > "$tmp/old"
  git diff --no-index --no-color --src-prefix=a/ --dst-prefix=b/ "$tmp/old" "$clone/$f" |
    sed "s|^diff --git .*|diff --git a/$f b/$f|; s|^--- .*|--- a/$f|; s|^+++ .*|+++ b/$f|" >> "$out" || true
done
cd /Volumes/StorSSD/rattle && git apply --check "$out" && echo "patch.diff: $(grep -c '^[+-][^+-]' "$out") changed lines, applies to HEAD"
