#!/bin/bash
# two-compilers.sh TAG TREE CRATES NAME=COMPILER...: each COMPILER builds CRATES (aarch64-macos, its own link step
# to a Mach-O object) into TAG-NAME at the same time, with the clone's selfbuild.py, under one hold of the slot
# .buildlock-c, 4 / (number of compilers) processes each.
set -uo pipefail
S=/Volumes/StorSSD/rattle/scratch/speed1
tag=$1 tree=$2 crates=$3; shift 3
jobs=$((4 / $#))
SLOT=/Volumes/StorSSD/rattle/.buildlock-c
until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
pids=()
trap 'kill ${pids[@]:-} 2>/dev/null; rmdir "$SLOT" 2>/dev/null' EXIT
trap 'exit 130' INT TERM
for pair in "$@"; do
  name=${pair%%=*} cc=${pair#*=}
  ( start=$(date +%s)
    /usr/bin/time -l nice -n 10 python3 "$S/tree/rattle/tools/arm64-port/W6.3/selfbuild.py" build --rattle "$tree" \
      --crates "$crates" --stage1 "$cc" --store "$S/$tag-$name" --compile-target aarch64-macos --jobs $jobs --link \
      > "$S/$tag-$name.out" 2> "$S/$tag-$name.err"
    echo "exit $? wall $(( $(date +%s) - start )) s" >> "$S/$tag-$name.out" ) &
  pids+=($!)
done
wait
