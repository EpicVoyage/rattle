#!/usr/bin/env bash
# make-patch.sh: patch.diff, the source fixes of tree-fix against tree (git archive of HEAD), for `git apply`
# at the repository root. Only the files in targets-roots.txt changed.
set -euo pipefail
W=/Volumes/StorSSD/rattle/scratch/w9-W9.1
cd "$W"
while read -r root; do
  diff -u --label "a/rattle/$root" --label "b/rattle/$root" "tree/rattle/$root" "tree-fix/rattle/$root" |
    sed "1i\\
diff --git a/rattle/$root b/rattle/$root" || true
done < targets-roots.txt
