#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# parse.sh OUT: the syntax step of reference/stage0/stage0.sh alone (as tools/arm64-port/P3.9/parse.sh
# does), on a copy of compiler/backend/codegen/src/program.rt, the file 4B.2 changed, and of its test app.
# BREAK=1 adds a syntax error to the copy of program.rt, as a negative control. ANTT_CACHE_DIR defaults to OUT/antt-cache, a
# clone of the shared cache.
set -euo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)
here=$repo/reference/stage0
[ $# = 1 ] || { echo "usage: parse.sh OUT" >&2; exit 2; }
out=$(mkdir -p "$1" && cd "$1" && pwd)
source "$repo/bootstrap/mac-env.sh"
export ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-$out/antt-cache} JOBS=${JOBS:-1}
[ -d "$ANTT_CACHE_DIR" ] || cp -cR /Volumes/StorSSD/rattle/antt-cache "$ANTT_CACHE_DIR"
rm -rf "$out/src" "$out/work"
mkdir -p "$out/src/p4b2" "$out/work/src"
echo "//! The files of 4B.2, each parsed on its own." > "$out/src/p4b2/lib.rt"
cp "$repo/compiler/backend/codegen/src/program.rt" "$out/src/p4b2/program.rt"
cp "$repo/tools/arm64-port/4B.2/app/main.rt" "$out/src/p4b2/app.rt"
[ -z "${BREAK:-}" ] || echo "fn broken( -> u8 { 1 }" >> "$out/src/p4b2/program.rt"
echo "p4b2 src/p4b2/lib.rt" > "$out/crates"
manifest=$out/crates
cd "$out/work"
sed "s|: \"\\([.m]\\)|: \"$here/../\\1|; s|\"RattleReference\"|\"Build\"|
  s|\"mounts\": {|& \"RattleReference\": \"$here/..\", \"RattleStage0\": \"$here\",\
 \"RattleMini\": \"$repo/bootstrap/backend\", \"RattleMiniProof\": \"$repo/bootstrap/proof\",\
 $(for it in link linux object; do printf '"Rattle.%s": "%s",' $it "$repo/build/mounts/$it"; done)|" "$here/../antt-project.json" > antt-project.json
touch src/Lib.antt
export imports=$here/imports
source "$repo/bootstrap/modules.sh"
# The functions of stage0.sh between `with_strings` and `parse`, unchanged.
eval "$(sed -n '/^with_strings() {/,/^export -f with_strings/p' "$here/stage0.sh")"
echo "syntax: $(ls Syntax*.list | wc -l) batches" >&2
ls Syntax*.list | sed 's/\.list$//' | each parse
echo "parsed: $(ls Syntax*.list | sed 's/\.list$//' | tr '\n' ' ')"
