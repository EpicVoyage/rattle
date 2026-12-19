#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# build.sh STORE [selfbuild options...]: the full `rattle` CLI's crates (M=scratch/m4-2: $M/tree.crates, the
# 210 crates of gen-crates.sh) for --compile-target aarch64-macos, steps interface, codegen-interface and
# object (--baseline), by the native arm64-emitting compiler $M/stage1/bootstrap (named so that quiet.sh counts it as a stage-1 compiler) (W8.1's stage 2, sha256
# ed04ae30...d891), through the tree's selfbuild.py, 4 processes, slot .buildlock-c (selfbuild takes it with
# mkdir only while its processes run and removes it on every exit path), nice -n 10.
# Logs: STORE.out / STORE.err (selfbuild, then `exit N wall S s` and /usr/bin/time -l), STORE.rss (every 5 s:
# time, number of compiler processes, their summed RSS in KB).
set -uo pipefail
M=${M:-/Volumes/StorSSD/rattle/scratch/m4-2}
store=$1; shift
cc=${CC1:-$M/stage1/bootstrap}
SB=$M/tree/rattle/tools/arm64-port/W6.3/selfbuild.py
( while :; do
    ps -Ao rss=,command= | awk -v cc="$cc" -v t="$(date +%s)" '$2 == cc { n++; s += $1 } END { print t, n + 0, s + 0 }'
    sleep 5
  done ) >> "$store.rss" &
sampler=$!
trap 'kill $sampler 2>/dev/null' EXIT
start=$(date +%s)
/usr/bin/time -l nice -n 10 python3 "$SB" build --rattle "$M/tree/rattle" --crates "$M/tree.crates" \
  --stage1 "$cc" --store "$store" --compile-target aarch64-macos --jobs "${JOBS:-4}" \
  --slot "${SLOT:-/Volumes/StorSSD/rattle/.buildlock-c}" --slot-poll "${SLOT_POLL:-5}" "$@" > "$store.out" 2> "$store.err"
st=$?
echo "exit $st wall $(( $(date +%s) - start )) s" >> "$store.out"
exit $st
