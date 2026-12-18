#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# stage0-cache.sh BASE CRATES OUTPUT: runs reference/stage0/stage0.sh --unproved CRATES OUTPUT in a copy of the
# WORK folder BASE, keeping the steps of the crates that BASE has too, unchanged and in the same places.
#
# stage0.sh skips any step whose result is there, and checks no hashes, so it would reuse a step whose input
# changed. So BASE has a file `sums`, with a line for each crate: its name, root, dependencies and a hash of
# its folder's files, as stage0.sh reads them. From the first crate whose line differs, the copy loses that
# crate's steps and those of every crate after it, since their ids and names depend on those before. It loses
# the steps of the whole program too: Ends, the MIR batches from that crate's first item on, BuiltIn, Definers,
# Main and what assemble.sh writes. The first line of `sums` is for the front end, and when it differs nothing
# is kept.
#
# If BASE doesn't exist, the run makes it. The copy is WORK, by default OUTPUT.work, which mustn't exist yet.
# On APFS it is a clone, so it takes little room. A run that succeeds writes `sums` in WORK, which can then be
# the BASE of others: as one for core, one for core to bump, and one for std.

set -euo pipefail
if [ "$(uname -s)" = Darwin ]; then source "$(dirname "$0")/mac-env.sh"; fi
if ((BASH_VERSINFO[0] * 100 + BASH_VERSINFO[1] < 404)); then
  [ -z "${STAGE0_BASH:-}" ] || { echo "error: stage0-cache.sh needs Bash 4.4 or later" >&2; exit 2; }
  STAGE0_BASH=1 exec bash "$0" "$@"
fi
shopt -s inherit_errexit
export LC_ALL=C

[ $# = 3 ] || { echo "usage: stage0-cache.sh BASE CRATES OUTPUT" >&2; exit 2; }
here=$(dirname "$(realpath "$0")")
base=$(realpath -m "$1") manifest=$(realpath "$2") output=$(realpath -m "$3")
work=$(realpath -m "${WORK:-$output.work}")

# The front end's sources and settings, then a line for each crate. A crate's hash covers the paths and the
# bytes of the .rt files in its root's folder, which are what stage0.sh's `pieces` reads. The front end
# (reference/stage0) mounts bootstrap/backend for its Source whatever BACKEND is, and backend-a64's Source
# is that one, so all backends share the front line, and a base made with one serves the others.
sums() {
  {
    echo "${MAX_TYPE_DEPTH:-} ${SEARCH_DEPTH:-} ${MAX_MACRO_DEPTH:-} ${SOURCE_BYTES:-}"
    cd "$here/.."
    find reference/src reference/stage0/src reference/stage0/imports reference/stage0/stage0.sh reference/mounts \
      bootstrap/modules.sh bootstrap/backend/src/Source.antt -type f -print0 | sort -z | xargs -0 sha256sum
  } | sha256sum | sed 's/ .*//; s/^/front /'
  local name root dependencies folder
  while read -r name root dependencies || [ "$name" ]; do
    root=$(cd "$(dirname "$manifest")" && realpath -e --no-symlinks "$root")
    folder=${root%/*}
    echo "crate $name $root $dependencies $(cd "$folder" && find . -name '*.rt' -print0 | sort -z |
      xargs -0 sha256sum | sha256sum | sed 's/ .*//')"
  done < "$manifest"
}
sums > "$output.sums.new"

if [ ! -e "$base" ]; then
  echo "stage0-cache: making $base" >&2
  WORK=$base "$BASH" "$here/../reference/stage0/stage0.sh" --unproved "$manifest" "$output"
  mv "$output.sums.new" "$base/sums"
  exit
fi
[ -f "$base/sums" ] || { echo "error: $base has no file sums, so it wasn't made by stage0-cache.sh" >&2; exit 2; }
[ ! -e "$work" ] || { echo "error: $work exists; remove it, or set WORK to another folder" >&2; exit 2; }

mkdir -p "$(dirname "$work")"
if [ "$(uname -s)" = Darwin ]; then /bin/cp -cR "$base" "$work"; else cp -a --reflink=auto "$base" "$work"; fi
cd "$work"

# The first line that differs, counting the front end's as 0. The crates before it keep their steps.
kept=$(awk 'NR == FNR { old[FNR] = $0; n = FNR; next } { new[FNR] = $0; m = FNR }
  END { for (i = 1; i <= (n > m ? n : m); i++) if (old[i] != new[i]) { print i - 1; exit }; print -1 }' sums "$output.sums.new")
new_crates=$(sed -n 's/^crate \([^ ]*\) .*/\1/p' "$output.sums.new")
old_crates=$(sed -n 's/^crate \([^ ]*\) .*/\1/p' sums)
if ((kept == -1)); then
  # Nothing changed, so every step stays. assemble.sh writes its own again.
  echo "stage0-cache: nothing changed since $base" >&2
  rm -f sums
  WORK=$work "$BASH" "$here/../reference/stage0/stage0.sh" --unproved "$manifest" "$output"
  mv "$output.sums.new" "$work/sums"
  exit
fi
if ((kept == 0)); then
  echo "stage0-cache: the front end changed, so nothing of $base is kept" >&2
  find . -mindepth 1 -delete
  WORK=$work "$BASH" "$here/../reference/stage0/stage0.sh" --unproved "$manifest" "$output"
  mv "$output.sums.new" "$work/sums"
  exit
fi

# The crates that lose their steps: from the first that differs on, in either list.
changed=$( { echo "$old_crates" | tail -n +"$kept"; echo "$new_crates" | tail -n +"$kept"; } | grep . | sort -u || :)
first=$(echo "$old_crates" | sed -n "${kept}p")
echo "stage0-cache: kept $((kept - 1)) crates of $base; rebuilding" $changed >&2

# The id of the first item of the first crate that changed, from its names' header, as stage0.sh reads it.
start=
if [ "$first" ] && [ -e "Crate_$first" ]; then
  start=$(head -c 200 "Crate_$first" | sed -En '1s/^[^=]*= \[\]; count = ([0-9]+).*/\1/p')
elif [ -z "$first" ] && [ -e Ends ]; then
  # Only crates were added, so their items come after all of BASE's, where its last batch ends.
  start=$(grep -oE '[0-9]+' Ends | tail -n 1)
fi

gone=()
for name in $changed; do
  for step in Syntax*_"$name" Part*_"$name"; do
    [[ ! $step =~ ^(Syntax|Part)[0-9]+_"$name"$ ]] || gone+=("$step")
  done
  gone+=("Crate_$name" "Imported_$name" "Seen_$name")
  rm -f pieces/"$name".*
done
gone+=(Ends BuiltIn Definers Main Uncompiled Whole Every)
# A MIR batch goes if it runs into the first item that changed.
if [ -e Ends ]; then
  cuts=(0 $(grep -oE '[0-9]+' Ends))
  for ((i = 1; i < ${#cuts[@]}; i++)); do
    if [ -z "$start" ] || ((cuts[i] > start)); then gone+=("Mir${cuts[i - 1]}"); fi
  done
fi
for step in "${gone[@]}"; do
  rm -f "$step" "$step".{list,log,out,new} "src/$step.antt" "src/Step$step.antt"
done
rm -f skipped skipped.paths uncompiled statics stubs made calls again errors sums
# A module that has no file any more leaves the list of the project's modules.
while read -r line; do
  [ -e "src/${line#pub mod }.antt" ] && echo "$line"
done < src/Lib.antt > src/Lib.antt.new || :
mv src/Lib.antt.new src/Lib.antt

WORK=$work "$BASH" "$here/../reference/stage0/stage0.sh" --unproved "$manifest" "$output"
mv "$output.sums.new" "$work/sums"
