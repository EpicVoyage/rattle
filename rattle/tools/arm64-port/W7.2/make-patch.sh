#!/bin/bash
# make-patch.sh: writes tools/arm64-port/W7.2/patch.diff, the diff of W7.2's clone against HEAD with
# W5.C/patch.diff applied (W7.2 builds on W5.C's Floats.antt, so apply W5.C first, then this). The files of
# tools/arm64-port/W7.2 itself are delivered in that folder, not in the patch.
set -euo pipefail
clone=/Volumes/StorSSD/rattle/scratch/w7-W7.2/after  # the clone of HEAD + W5.C with W7.2's backend
repo=/Volumes/StorSSD/rattle
out=$repo/rattle/tools/arm64-port/W7.2/patch.diff
files=(
  rattle/bootstrap/backend-a64/src/A64/Encoding.antt
  rattle/bootstrap/backend-a64/src/A64/Golden.antt
  rattle/bootstrap/backend-a64/src/A64/Instructions.antt
  rattle/bootstrap/backend-a64/src/Statements/Floats.antt
  rattle/tools/a64-harness/floats/floats.c
  rattle/tools/a64-harness/floats/gen.py
)
base=$(mktemp -d)
trap 'rm -rf "$base"' EXIT
for f in "${files[@]}"; do
  mkdir -p "$base/$(dirname "$f")"
  git -C "$repo" show "HEAD:$f" > "$base/$f"
done
includes=()
for f in "${files[@]}"; do includes+=(--include="$f"); done
(cd "$base" && git apply "${includes[@]}" "$repo/rattle/tools/arm64-port/W5.C/patch.diff")  # W5.C's hunks on these files
: > "$out"
for f in "${files[@]}"; do
  (cd "$base" && git diff --no-index --no-prefix -- "$f" "$clone/$f" || true) |
    perl -pe 's{^diff --git \S+ \S+$}{diff --git a/'"$f"' b/'"$f"'}; s{^--- \Q'"$f"'\E$}{--- a/'"$f"'}; s{^\+\+\+ \S+$}{+++ b/'"$f"'}' >> "$out"
done
echo "make-patch: $(grep -c '^diff --git' "$out") files, $(wc -l < "$out") lines in $out"
