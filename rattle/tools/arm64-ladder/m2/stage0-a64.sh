#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# stage0-a64.sh CRATES OUTPUT: the compiler command for tools/arm64-ladder/run.sh on the Mac. It builds one
# ladder program with reference/stage0 and BACKEND=backend-a64 (unproved), through bootstrap/stage0-cache.sh
# on a cached base WORK, and holds the build lock while stage0 runs:
#     tools/arm64-ladder/run.sh -r m2.2 -n 5 -- tools/arm64-ladder/m2/stage0-a64.sh
#     tools/arm64-ladder/run.sh -c tools/arm64-ladder/m2/catalog.json -r p2.3 -- tools/arm64-ladder/m2/stage0-a64.sh
#
# The base is BASE_STD (default scratch/base-std: core, os, access, global, alloc, heap, std) when the
# program's second crate is os, and BASE_CORE (default scratch/P0/base-core) otherwise; stage0-cache.sh
# keeps the steps of the crates that the manifest has in the same order, and rebuilds the rest.
#
# stage0 (reference/stage0/src/Lib.antt main_id) only takes `fn main() -> u8` or `-> ExitCode`; for any
# other main, the program has no entry and the backend fails with "needs ... function_item (callee 2^255
# C.no_args)". So when the program's main returns (), ! or a Result, this copies the root's folder (its .rt
# files) to LADDER_DIR/wrapped, renames main there to ladder_inner_main and adds a main that does what
# Rust's Termination does: () gives 0, Ok gives 0 (or the ExitCode), Err prints "Error: {:?}" to stderr
# and gives 1. The wrapped crate is the program's last line, so no base step is lost. WRAP=0 turns it off.
#
# Variables: JOBS (default 2), LOCK (default /Volumes/StorSSD/rattle/.buildlock, `none` for no lock),
# ANTT_CACHE_DIR (default scratch/w3-P2.3/antt-cache), KEEP_WORK=0 to delete the program's WORK after a
# successful build (default: keep it), STAGE0_REPO (below). The WORK is LADDER_DIR/work, or OUTPUT.work.
set -uo pipefail
[ $# = 2 ] || { echo "usage: stage0-a64.sh CRATES OUTPUT" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)
scratch=/Volumes/StorSSD/rattle/scratch
manifest=$1 output=$2
folder=${LADDER_DIR:-$(dirname "$output")}
work=$folder/work
[ -n "${LADDER_DIR:-}" ] || work=$output.work
lock=${LOCK:-/Volumes/StorSSD/rattle/.buildlock}

if [ "$(sed -n '2s/ .*//p' "$manifest")" = os ]; then base=${BASE_STD:-$scratch/base-std}; else base=${BASE_CORE:-$scratch/P0/base-core}; fi

# The main that stage0 can't take, if any.
read -r name root deps < <(tail -n 1 "$manifest")
kind=$(perl -0777 -ne '
  if (/^([ \t]*(?:#\[[^\n]*\n[ \t]*)*)(?:pub\s+)?fn\s+main\s*\(\s*\)\s*([^{]*?)\s*(?:\n\s*(?:ensures|spec|always|requires)\b[^{]*)?\{/m) {
    my $r = $2; $r =~ s/\s+/ /g;
    if ($r eq "") { print "unit" } elsif ($r eq "-> !") { print "never" }
    elsif ($r =~ /^-> (?:std::process::|process::)?ExitCode$/ || $r eq "-> u8") { print "ok" }
    elsif ($r =~ /^-> (?:[\w:]+::)?Result<\s*(?:std::process::|process::)?ExitCode\b/) { print "result_exit" }
    elsif ($r =~ /^-> (?:[\w:]+::)?Result</) { print "result" }
    else { print "other" }
  } else { print "none" }' "$root")
crates=$manifest
if [ "${WRAP:-1}" = 1 ] && [[ $kind =~ ^(unit|never|result|result_exit)$ ]]; then
  top=${root%/*} wrapped=$folder/wrapped
  rm -rf "$wrapped" && mkdir -p "$wrapped"
  (cd "$top" && find . -name '*.rt' -print0 | cpio -0pdm --quiet "$wrapped") || exit 2
  file=$wrapped/${root##*/}
  attrs=$(perl -0777 -ne 'if (/^((?:[ \t]*#\[[^\n]*\n)*)[ \t]*(?:pub\s+)?fn\s+main\s*\(/m) { my $a = $1; print join(" ", grep { /^#\[(partial|unconfined)\]$/ } map { s/^\s+|\s+$//gr } split /\n/, $a) }' "$root")
  perl -0777 -pi -e 's/^([ \t]*(?:pub\s+)?)fn(\s+)main(\s*\()/${1}fn${2}ladder_inner_main$3/m' "$file"
  case $kind in
    unit) body='-> u8 { ladder_inner_main(); 0 }' ;;
    never) body='-> u8 { ladder_inner_main() }' ;;
    result) body='-> u8 { match ladder_inner_main() { Ok(_) => 0, Err(error) => { eprintln!("Error: {:?}", error); 1 } } }' ;;
    result_exit) body='-> std::process::ExitCode { match ladder_inner_main() { Ok(code) => code, Err(error) => { eprintln!("Error: {:?}", error); std::process::ExitCode::from(1) } } }' ;;
  esac
  printf '\n// Added by tools/arm64-ladder/m2/stage0-a64.sh: stage0 takes only main() -> u8 or ExitCode.\n%s\nfn main() %s\n' "$attrs" "$body" >> "$file"
  crates=$folder/crates.wrapped
  { sed '$d' "$manifest"; echo "$name $file $deps"; } > "$crates"
  echo "stage0-a64: main returns $kind; built through $file" >&2
fi

[ "${DRY:-0}" = 0 ] || exit 0
rm -rf "$work"
waited=$(date +%s)
if [ "$lock" != none ]; then
  until mkdir "$lock" 2>/dev/null; do sleep 1; done
  trap 'rmdir "$lock" 2>/dev/null' EXIT
fi
start=$(date +%s)
echo "stage0-a64: base $base, lock wait $((start - waited)) s, started $(date '+%F %T')" >&2
# STAGE0_REPO: run stage0 from another checkout (a snapshot whose reference/mounts match its compiler
# sources, when the working tree's don't), with this repository's backend-a64 and darwin runtime copied in
# first. The crates still come from CRATES, so their roots and the base's sums stay the same.
tree=${STAGE0_REPO:-$repo}
if [ "$tree" != "$repo" ]; then
  rsync -a --delete "$repo/bootstrap/backend-a64/" "$tree/bootstrap/backend-a64/" &&
    rsync -a --delete "$repo/compiler/backend/runtime/darwin/" "$tree/compiler/backend/runtime/darwin/" || exit 2
  echo "stage0-a64: stage0 from $tree (backend-a64 and runtime/darwin copied from $repo)" >&2
fi
cd "$tree" || exit 2
JOBS=${JOBS:-2} BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-$scratch/w3-P2.3/antt-cache} \
  WORK=$work nice -n 10 /usr/bin/time -l bash bootstrap/stage0-cache.sh "$base" "$crates" "$output"
status=$?
if [ "$lock" != none ]; then rmdir "$lock"; trap - EXIT; fi
if [ $status = 124 ]; then
  # Not a timeout: xargs exits 124 when a child exits 255, as a failed step does (bootstrap/modules.sh's
  # evaluate), and stage0.sh passes that on. run.sh and timeout(1) read 124 as a timeout, so it becomes 1.
  echo "stage0-a64: stage0 exited 124, since a step failed (exit 255) under xargs; that is status 1, not a timeout" >&2
  status=1
fi
echo "stage0-a64: status $status, stage0 took $(($(date +%s) - start)) s" >&2
[ $status != 0 ] || [ "${KEEP_WORK:-1}" = 1 ] || rm -rf "$work"
exit $status
