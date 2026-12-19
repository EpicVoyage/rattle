#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# make-patch.sh [OUTPUT]: W5.A's patch against HEAD of /Volumes/StorSSD/rattle (made on 45fa2b2; HEAD's later
# commits don't touch these files), from this tree: the three front-end files only. The scripts and test
# programs of tools/arm64-port/W5.A are delivered as files in that folder, not in the patch, so the patch
# never collides with them. It checks that the patch applies (git apply --check, which changes nothing).
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tree=$(cd "$here/../../.." && pwd)
repo=/Volumes/StorSSD/rattle
output=${1:-$here/patch.diff}
: > "$output.new"
for file in reference/src/Encoding/Lang.antt reference/src/Names/Lookups.antt reference/src/Elaboration/Operations.antt; do
  echo "diff --git a/rattle/$file b/rattle/$file" >> "$output.new"
  git -C "$repo" show "HEAD:rattle/$file" | diff -u --label "a/rattle/$file" --label "b/rattle/$file" - "$tree/$file" >> "$output.new"
done
mv "$output.new" "$output"
git -C "$repo" apply --check "$output" && echo "make-patch.sh: $output applies to HEAD ($(grep -c '^+++ ' "$output") files)"
