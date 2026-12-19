#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# stage0-cache.sh BASE CRATES OUTPUT: runs reference/stage0/stage0.sh --unproved on the crates of CRATES, in an
# order of its own, in a copy of the WORK folder BASE, keeping every step of BASE whose inputs are unchanged.
#
# stage0.sh skips any step whose result is there, and checks no hashes, so it would reuse a step whose input
# changed. So BASE has a file `sums`, with a line for each crate in the order that BASE was built in: its name,
# root, dependencies and a hash of its folder's files, as stage0.sh reads them. The first line is for the front
# end, and when it differs nothing is kept.
#
# A crate is fresh if BASE has its line and all its dependencies are fresh, and core, which stage0.sh shows to
# every crate: so its own files and those of everything below it are as they were (a Merkle key, kept as the
# lines). Item ids are numbered in crate order, so a crate's names (its Part, Imported and Crate steps) and its
# MIR batches hold only for the ids that the crates before it gave, and are kept only for the longest run of
# fresh crates at the start of BASE's order. The crates then run in this order: that run, the other fresh
# crates in BASE's order, then the rest in the order of CRATES, and the last of CRATES, which has main, at the
# end. So the crates that change and those above them come last, and a WORK made this way keeps everything
# else when they change again. A crate's syntax depends only on its own files, so its Syntax steps stay
# wherever it moves, unless its root or its files changed. The steps of the whole program go: Ends, the MIR
# batches from the first item of the first crate that isn't kept on, BuiltIn, Definers, Main and what
# assemble.sh writes.
#
# If BASE doesn't exist, the run makes it. The copy is WORK, by default OUTPUT.work, which mustn't exist yet.
# On APFS it is a clone, so it takes little room. A run that succeeds writes `sums` in WORK, in the order that it
# ran, which can then be the BASE of others, and `order`, the list of crates that stage0.sh was given.
#
# PLAN=1 prints what would be kept and dropped, and touches nothing. SUMS=FILE takes the new lines from FILE
# instead of the sources. SCHEME=prefix keeps only the crates before the first line that differs, in the order
# of CRATES, as the first stage0-cache.sh did.

set -euo pipefail
here=$(dirname "$(realpath "$0")")
# The copy in tools/arm64-port/W6.2 uses the bootstrap folder of its tree.
[ -f "$here/modules.sh" ] || here=$(realpath "$here/../../../bootstrap")
if [ "$(uname -s)" = Darwin ]; then source "$here/mac-env.sh"; fi
if ((BASH_VERSINFO[0] * 100 + BASH_VERSINFO[1] < 404)); then
  [ -z "${STAGE0_BASH:-}" ] || { echo "error: stage0-cache.sh needs Bash 4.4 or later" >&2; exit 2; }
  STAGE0_BASH=1 exec bash "$0" "$@"
fi
shopt -s inherit_errexit
export LC_ALL=C

[ $# = 3 ] || { echo "usage: stage0-cache.sh BASE CRATES OUTPUT" >&2; exit 2; }
base=$(realpath -m "$1") manifest=$(realpath "$2") output=$(realpath -m "$3")
work=$(realpath -m "${WORK:-$output.work}")
plan_only=${PLAN:-} scheme=${SCHEME:-merkle}
[[ $scheme =~ ^(merkle|prefix)$ ]] || { echo "error: SCHEME is merkle or prefix" >&2; exit 2; }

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
new=$output.sums.new
[ -z "$plan_only" ] || new=$(mktemp)
if [ "${SUMS:-}" ]; then cp "$SUMS" "$new"; else sums > "$new"; fi

# run ORDER: stage0.sh on the crates of the file ORDER, whose lines are those of `sums`, in WORK.
run() {
  mkdir -p "$work"
  sed -E 's/^crate ([^ ]+) ([^ ]+) (.*) [0-9a-f]{64}$/\1 \2 \3/; s/ +$//' "$1" > "$work/order"
  WORK=$work "$BASH" "$here/../reference/stage0/stage0.sh" --unproved "$work/order" "$output"
  { head -n 1 "$new"; cat "$1"; } > "$work/sums"
  rm -f "$new"
}

if [ ! -e "$base" ] && [ -z "$plan_only" ]; then
  echo "stage0-cache: making $base" >&2
  work=$base
  tail -n +2 "$new" > "$output.order.sums"
  run "$output.order.sums"
  rm -f "$output.order.sums"
  exit
fi
[ -f "$base/sums" ] || { echo "error: $base has no file sums, so it wasn't made by stage0-cache.sh" >&2; exit 2; }

# The plan. Each line is a word and a crate: `prefix` for those that keep all their steps, in BASE's order;
# `order` for each crate in the order of the run; `syntax` for those that keep their Syntax steps; `first` for
# the first crate of BASE that isn't kept. `same` alone if nothing changed, `front` alone if the front end did.
plan=$(awk -v scheme="$scheme" '
  function own(line,   w, n) { n = split(line, w, " "); return w[3] " " w[n] }
  NR == FNR { if (FNR == 1) bfront = $0; else { nb++; bname[nb] = $2; bline[$2] = $0; bown[$2] = own($0) }; next }
  FNR == 1 { nfront = $0; next }
  {
    nn++; name = $2; nname[nn] = name; nline[name] = $0; nown[name] = own($0); deps[name] = ""
    fresh[name] = (name in bline) && bline[name] == $0
    for (i = 4; i < NF; i++) { deps[name] = deps[name] " " $i; if (!fresh[$i]) fresh[name] = 0 }
    # Every crate sees the first, core, whether it lists it or not.
    if (nn > 1 && !fresh[nname[1]]) fresh[name] = 0
  }
  END {
    if (bfront != nfront) { print "front"; exit }
    last = nname[nn]
    if (scheme == "prefix") {
      for (k = 0; k < nb && k < nn && bline[bname[k + 1]] == nline[nname[k + 1]] && bname[k + 1] == nname[k + 1]; k++)
        kept[bname[k + 1]] = 1
      if (k == nb && k == nn) { print "same"; exit }
      for (i = 1; i <= k; i++) { print "prefix", bname[i]; print "syntax", bname[i] }
      for (i = 1; i <= nn; i++) print "order", nname[i]
      if (k < nb) print "first", bname[k + 1]
      exit
    }
    # The run of fresh crates at the start of BASE. The last of CRATES ends it, unless it is the last crate.
    for (k = 0; k < nb; k++) {
      name = bname[k + 1]
      if (!(name in fresh) || !fresh[name] || (name == last && k + 1 < nn)) break
      kept[name] = 1
    }
    if (k == nb && k == nn) { print "same"; exit }
    for (i = 1; i <= k; i++) { print "prefix", bname[i]; order[++placed] = bname[i] }
    for (i = k + 1; i <= nb; i++) if (bname[i] in fresh && fresh[bname[i]] && bname[i] != last) order[++placed] = bname[i]
    for (i = 1; i <= nn; i++) if (!fresh[nname[i]] && nname[i] != last) order[++placed] = nname[i]
    order[++placed] = last
    # Every crate after its dependencies, or else the order of CRATES and nothing kept.
    for (i = 1; i <= placed; i++) {
      split(deps[order[i]], d, " ")
      for (j in d) if (!(d[j] in done)) bad = 1
      done[order[i]] = 1
    }
    if (bad || placed != nn) { print "unordered"; exit }
    for (i = 1; i <= nn; i++) print "order", order[i]
    for (i = 1; i <= nn; i++) if (nname[i] in bown && bown[nname[i]] == nown[nname[i]]) print "syntax", nname[i]
    if (k < nb) print "first", bname[k + 1]
  }' "$base/sums" "$new")

if [ "$plan" = unordered ]; then
  echo "stage0-cache: no order puts each crate after its dependencies; nothing of $base is kept" >&2
  plan=front
fi
words() { echo "$plan" | sed -n "s/^$1 //p"; }
prefix=$(words prefix) order=$(words order) syntax=$(words syntax) first=$(words first)
crates=$( { sed -n 's/^crate \([^ ]*\) .*/\1/p' "$base/sums" "$new"; } | sort -u)

if [ "$plan_only" ]; then
  case $plan in
    same) echo "same" ;;
    front) echo "front" ;;
    *) echo "$plan" ;;
  esac
  [[ $plan =~ ^(same|front)$ ]] || cd "$base"
fi

if [ -z "$plan_only" ]; then
  [ ! -e "$work" ] || { echo "error: $work exists; remove it, or set WORK to another folder" >&2; exit 2; }
  mkdir -p "$(dirname "$work")"
  if [ "$(uname -s)" = Darwin ]; then /bin/cp -cR "$base" "$work"; else cp -a --reflink=auto "$base" "$work"; fi
  cd "$work"
  rm -f sums order
fi

# ordered: the lines of the new sums, in the order of the plan.
ordered() { for name in $order; do grep "^crate $name " "$new"; done; }

case $plan in
  same)
    # Nothing changed, so every step stays, in BASE's order. assemble.sh writes its own again.
    echo "stage0-cache: nothing changed since $base" >&2
    [ -z "$plan_only" ] || exit 0
    order=$(sed -n 's/^crate \([^ ]*\) .*/\1/p' "$base/sums")
    ordered > "$output.order.sums"
    run "$output.order.sums"
    rm -f "$output.order.sums"
    exit ;;
  front)
    echo "stage0-cache: the front end changed, so nothing of $base is kept" >&2
    [ -z "$plan_only" ] || exit 0
    find . -mindepth 1 -delete
    tail -n +2 "$new" > "$output.order.sums"
    run "$output.order.sums"
    rm -f "$output.order.sums"
    exit ;;
esac

echo "stage0-cache: keeping $(echo $prefix | wc -w) crates' names and MIR and $(echo $syntax | wc -w) crates' syntax" \
  "of $base; order:" $order >&2

# The id of the first item of the first crate that isn't kept, from its names' header, as stage0.sh reads it.
start=
if [ "$first" ] && [ -e "Crate_$first" ]; then
  start=$(head -c 200 "Crate_$first" | sed -En '1s/^[^=]*= \[\]; count = ([0-9]+).*/\1/p')
elif [ -z "$first" ] && [ -e Ends ]; then
  # Only crates were added, so their items come after all of BASE's, where its last batch ends.
  start=$(grep -oE '[0-9]+' Ends | tail -n 1)
fi

# The steps that go, from one listing of the folder: of a crate that isn't kept, its names; of one whose syntax
# isn't kept, its Syntax steps; the steps of the whole program; a MIR batch that runs into the first item that
# changed.
gone=$(ls -f | awk -v prefix=" $(echo $prefix) " -v syntax=" $(echo $syntax) " -v start="$start" \
    -v cuts="$( [ ! -e Ends ] || grep -oE '[0-9]+' Ends | xargs)" '
  BEGIN {
    n = split(cuts, cut, " ")
    for (i = 1; i <= n; i++) if (start == "" || cut[i] + 0 > start + 0) mir["Mir" (i == 1 ? 0 : cut[i - 1])] = 1
    split("Ends BuiltIn Definers Main Uncompiled Whole Every", whole, " ")
    for (i in whole) print whole[i]
  }
  /^(Part|Syntax)[0-9]+_[^.]+$|^(Crate|Imported|Seen)_[^.]+$/ {
    name = $0; sub(/^[A-Za-z]+[0-9]*_/, "", name)
    if (/^Syntax/ ? index(syntax, " " name " ") == 0 : index(prefix, " " name " ") == 0) print
  }
  $0 in mir { print }')

if [ "$plan_only" ]; then
  echo "$gone" | sed 's/^/drop /'
  rm -f "$new"
  exit
fi

echo "$gone" | awk '{ print; print $0 ".list"; print $0 ".log"; print $0 ".out"; print $0 ".new";
  print "src/" $0 ".antt"; print "src/Step" $0 ".antt" }' | xargs rm -f
# stage0.sh writes them all again, and a crate that has fewer files now would keep stale ones.
rm -rf pieces
rm -f skipped skipped.paths uncompiled statics stubs made calls again errors
# A module that has no file any more leaves the list of the project's modules.
awk 'NR == FNR { there["pub mod " $0] = 1; next } $0 in there' <(ls -f src | sed -n 's/\.antt$//p') src/Lib.antt \
  > src/Lib.antt.new
mv src/Lib.antt.new src/Lib.antt

ordered > "$output.order.sums"
run "$output.order.sums"
rm -f "$output.order.sums"
