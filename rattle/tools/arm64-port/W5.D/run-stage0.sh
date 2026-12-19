#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# W5.D: stage0's front end over the crates whose spec attributes W5.D edited.
#   run-stage0.sh NAME x86|a64|neg|neg-a64 BASE
# The crates are P3.6's lists (tools/arm64-port/P3.6/crates-{x86,a64}) up to x64_backend, plus P3.6's
# stub app. The edited crates (assembler, x64_backend) come from TREE (default: this repository); the
# rest from /Volumes/StorSSD/rattle/rattle, so that a BASE made from those lists (P3.6's
# scratch/w3-P3.6/s0/{x86,a64}.work, which stage0-cache.sh only reads) keeps their steps.
# `neg` (`neg-a64`) is x86 (a64) with an x64_backend copy whose target.rt has a type error in a body: the run must
# show a `skipped` line for it. stage0 reads a clause as text, so it checks the edited clauses'
# braces and nothing else of them; their meaning is for the Rattle prover (see REVIEW.md).
# Holds one of wave 5's build slots (.buildlock-b, -d or -e, whichever is free first), JOBS=2, nice 10;
# writes OUT/NAME.{out,err,timeline,crates}. OUT defaults to /Volumes/StorSSD/rattle/scratch/w5-W5.D/s0.
set -uo pipefail
name=$1 kind=$2 base=$3
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
tree=${TREE:-$(cd "$here/../../.." && pwd)}
shared=/Volumes/StorSSD/rattle/rattle
P=${OUT:-/Volumes/StorSSD/rattle/scratch/w5-W5.D/s0}
mkdir -p "$P"
list=$shared/tools/arm64-port/P3.6/crates-x86 backend=$tree/compiler/backend/codegen/baseline
case $kind in a64|neg-a64) list=$shared/tools/arm64-port/P3.6/crates-a64;; esac
if [ "$kind" = neg ] || [ "$kind" = neg-a64 ]; then
  # A copy of the crate, links resolved (cp -RL; P3.6 met relative links that broke in a cp -R).
  rm -rf "$P/neg-crate" && mkdir -p "$P/neg-crate" && cp -RL "$backend/src" "$P/neg-crate/src" || exit 2
  perl -pi -e 's/^    Instruction::WRITES_A64$/    Instruction::WRITES_A64 + 1u32/' "$P/neg-crate/src/target.rt"
  grep -q 'WRITES_A64 + 1u32' "$P/neg-crate/src/target.rt" || { echo "neg: no edit" >&2; exit 2; }
  backend=$P/neg-crate
fi
awk -v t="$tree" -v b="$backend" -v s="$shared" '
  $1 == "memo" { exit }
  $1 == "assembler" { sub(s, t, $2) }
  $1 == "x64_backend" { sub(s "/compiler/backend/codegen/baseline", b, $2) }
  $1 != "app" { print }' "$list" > "$P/$name.crates"
echo "app $shared/tools/arm64-port/P3.6/app/main.rt core std" >> "$P/$name.crates"
echo "waiting for a slot $(date '+%F %T')" > "$P/$name.timeline"
lock=
until for s in .buildlock-b .buildlock-d .buildlock-e; do mkdir /Volumes/StorSSD/rattle/$s 2>/dev/null && { lock=/Volumes/StorSSD/rattle/$s; break; }; done; [ -n "${lock:-}" ]; do sleep 15; done
trap 'rmdir "$lock"; echo "slot $lock released $(date "+%F %T")" >> "$P/$name.timeline"' EXIT
trap 'exit 143' TERM INT HUP
echo "slot $lock taken $(date '+%F %T')" >> "$P/$name.timeline"
cd "$tree"
rm -rf "$P/$name.work" "$P/$name.sums.new"
s=$(date +%s)
JOBS=2 BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-/Volumes/StorSSD/rattle/antt-cache} \
  WORK=$P/$name.work nice -n 10 /usr/bin/time -l /opt/homebrew/opt/coreutils/libexec/gnubin/timeout 14400 \
  /opt/homebrew/bin/bash bootstrap/stage0-cache.sh "$base" "$P/$name.crates" "$P/$name" > "$P/$name.out" 2> "$P/$name.err"
st=$?
echo "status $st wall $(( $(date +%s) - s )) s, ended $(date '+%F %T')" >> "$P/$name.timeline"
grep -E '^skipped ' "$P/$name.err" | sed 's/^skipped [0-9]* //' | sort > "$P/$name.skips"
echo "skips: $(wc -l < "$P/$name.skips"), in edited crates: $(grep -cE '^(assembler|x64_backend)::' "$P/$name.skips")" >> "$P/$name.timeline"
exit $st
