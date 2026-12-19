#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# parse.sh, run by run.sh in $P/work with P and repo set: the syntax step of reference/stage0/stage0.sh
# alone (as tools/arm64-port/P3.9/parse.sh does) on the crate $P/src/p4b3, whose files are copies of
# those that 4B.3 changed, each a module of its own.
set -euo pipefail
here=$repo/reference/stage0
source "$repo/bootstrap/mac-env.sh"
export JOBS=${JOBS:-1}
echo "p4b3 $P/src/p4b3/lib.rt" > "$P/crates"
for f in "$P"/src/p4b3/*.rt; do
  name=$(basename "$f" .rt)
  [ "$name" = lib ] || echo "mod $name;" >> "$P/src/p4b3/lib.rt"
done
manifest=$P/crates
sed "s|: \"\\([.m]\\)|: \"$here/../\\1|; s|\"RattleReference\"|\"Build\"|
  s|\"mounts\": {|& \"RattleReference\": \"$here/..\", \"RattleStage0\": \"$here\",\
 \"RattleMini\": \"$repo/bootstrap/backend\", \"RattleMiniProof\": \"$repo/bootstrap/proof\",\
 $(for it in link linux object; do printf '"Rattle.%s": "%s",' $it "$repo/build/mounts/$it"; done)|" "$here/../antt-project.json" > antt-project.json
touch src/Lib.antt
export imports=$here/imports
source "$repo/bootstrap/modules.sh"
eval "$(sed -n '/^with_strings() {/,/^export -f with_strings/p' "$here/stage0.sh")"
echo "syntax: $(ls Syntax*.list | wc -l) batches" >&2
ls Syntax*.list | sed 's/\.list$//' | each parse
echo "parsed: $(ls Syntax*.list | sed 's/\.list$//' | tr '\n' ' ')"
