#!/bin/bash
# make-patch.sh OUT: patch.diff against a46483a4d, from the scratch tree: the one new file, tools/prove/rattle-prove.
set -euo pipefail
cd /Volumes/StorSSD/rattle/scratch/m4-3/tree
f=rattle/tools/prove/rattle-prove
{
  echo "diff --git a/$f b/$f"
  echo "new file mode 100755"
  echo "--- /dev/null"
  echo "+++ b/$f"
  diff -u /dev/null "$f" | tail -n +3
} > "$1"
