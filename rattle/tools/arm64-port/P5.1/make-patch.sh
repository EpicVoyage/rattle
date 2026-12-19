#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# make-patch.sh OUT: writes P5.1's patch.diff (a/ and b/ paths from the repository root) from
# BASE (a `git archive HEAD` of rattle/compiler with W8.5's patch.diff applied) to TREE (P5.1's tree),
# over the files that P5.1 changes. `git apply` takes it at the root of a HEAD checkout after W8.5's.
set -euo pipefail
out=$1
S=/Volumes/StorSSD/rattle/scratch/p5-1
export GIT_CEILING_DIRECTORIES=$S
: > "$out"
for f in backend/link/src/lib.rt backend/link/src/macho.rt backend/link/src/macho/executable.rt \
         backend/link/src/macho/exports.rt backend/link/src/macho/reader.rt backend/link/src/macho/sign.rt \
         cli/src/arguments.rt cli/src/steps.rt; do
  a=$S/base/rattle/compiler/$f b=$S/tree/rattle/compiler/$f
  [ -e "$a" ] || a=/dev/null
  (cd "$S" && git diff --no-index --no-color -- "${a#$S/}" "${b#$S/}" || true) \
    | sed -e "s|a/base/rattle/|a/rattle/|g; s|b/base/rattle/|b/rattle/|g; s|a/tree/rattle/|a/rattle/|g; s|b/tree/rattle/|b/rattle/|g" >> "$out"
done
