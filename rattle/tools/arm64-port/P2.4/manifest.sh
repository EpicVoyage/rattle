#!/opt/homebrew/bin/bash
# Writes $S/stage1.crates as compile_with_antt does, from the HEAD snapshot. A crate whose source folder is
# byte-identical (by stage0-cache.sh's folder hash) in the shared repo gets the shared repo's path, so the
# WORK's sums match runs from the shared tree (base-std's 7 library crates, and P3.10 later).
set -euo pipefail
S=/Volumes/StorSSD/rattle/scratch/w3-P2.4 R=/Volumes/StorSSD/rattle/rattle
cd $S/root/rattle
source bootstrap/mac-env.sh; export LC_ALL=C
eval "$(sed -n '/^name() {/,/^}/p; /^root() {/,/^}/p; /^dependencies() {/,/^}/p; /^crates() (/,/^)/p' bootstrap/steps.sh)"
fh() { (cd "$1" && find . -name '*.rt' -print0 | sort -z | xargs -0 sha256sum | sha256sum | sed 's/ .*//'); }
for crate in $(crates compiler/cli/bootstrap); do
  r=$(root "$crate"); p=$PWD/$r
  case $r in build/*) ;; *) [ -e "$R/$r" ] && [ "$(fh "$(dirname "$p")")" = "$(fh "$(dirname "$R/$r")")" ] && p=$R/$r ;; esac
  echo "$(name "$crate") $p" $(for d in $(dependencies "$crate"); do name "$d"; done)
done > $S/stage1.crates
