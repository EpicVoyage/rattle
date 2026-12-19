#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# make-patch.sh: patch.diff of the clone's changed files against HEAD (read-only on the repository).
set -euo pipefail
C=/Volumes/StorSSD/rattle/scratch/w5-W5.C/tree2/rattle
T=/Volumes/StorSSD/rattle/scratch/w5-W5.C/patchtree
OUT=/Volumes/StorSSD/rattle/rattle/tools/arm64-port/W5.C/patch.diff
rm -rf "$T"; mkdir -p "$T"
files=(bootstrap/backend-a64/INTERFACES.md bootstrap/backend-a64/src/A64.antt bootstrap/backend-a64/src/Code.antt
  bootstrap/backend-a64/src/Commands.antt bootstrap/backend-a64/src/Control.antt
  bootstrap/backend-a64/src/Statements/Atomics.antt bootstrap/backend-a64/src/Statements/Calls.antt
  bootstrap/backend-a64/src/Statements/Floats.antt
  third_party/compiler-builtins/compiler/backend/codegen/baseline/src/long/division.rt
  tools/a64-harness/calls/CallsTest.antt)
for f in "${files[@]}"; do
  mkdir -p "$T/a/rattle/$(dirname "$f")" "$T/b/rattle/$(dirname "$f")"
  git -C /Volumes/StorSSD/rattle show "HEAD:rattle/$f" > "$T/a/rattle/$f"
  cp "$C/$f" "$T/b/rattle/$f"
done
cd "$T"
git diff --no-index --no-prefix a b > "$OUT" || true
sed -i '' -e 's#^diff --git a/a/#diff --git a/#; s# b/b/# b/#; s#^--- a/a/#--- a/#; s#^+++ b/b/#+++ b/#' "$OUT"
cd /Volumes/StorSSD/rattle && git apply --check -v "$OUT" 2>&1 | tail -3
wc -l "$OUT"; grep '^diff --git' "$OUT"
