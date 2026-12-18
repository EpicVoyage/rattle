#!/opt/homebrew/bin/bash
# The syntax step of reference/stage0/stage0.sh alone, on copies of the files that P3.7 changed.
set -euo pipefail
repo=/Volumes/StorSSD/rattle/rattle
here=$repo/reference/stage0
source "$repo/bootstrap/mac-env.sh"
export ANTT_CACHE_DIR=/Volumes/StorSSD/rattle/antt-cache JOBS=2
scratch=$(cd "$(dirname "$0")" && pwd)
rm -rf "$scratch/src" "$scratch/work"
mkdir -p "$scratch/src/link/layout" "$scratch/src/link/macho" "$scratch/work/src"
link=$repo/compiler/backend/link/src
cp "$link/lib.rt" "$link/section.rt" "$link/layout.rt" "$link/macho.rt" "$scratch/src/link/"
cp "$link/layout/measure.rt" "$scratch/src/link/layout/"
cp "$link"/macho/*.rt "$scratch/src/link/macho/"
[ -z "${BREAK:-}" ] || echo "fn broken( -> u8 { 1 }" >> "$scratch/src/link/macho/format.rt"
echo "link src/link/lib.rt" > "$scratch/crates"
manifest=$scratch/crates
cd "$scratch/work"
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
