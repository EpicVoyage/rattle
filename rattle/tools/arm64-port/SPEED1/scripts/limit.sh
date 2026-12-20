#!/bin/bash
# limit.sh CMD...: steps.sh's RUN_UNDER for the test: runs CMD once one of 4 tokens is free, so that at most
# 4 compiler processes run at once (steps.sh's compile starts every object in the background). It also gives
# the step `--target aarch64-macos` (CMD is COMPILER STEP ARG...): without it the compiler takes x86_64-linux.
D=/Volumes/StorSSD/rattle/scratch/speed1/tokens
mkdir -p "$D"
while :; do
  for i in 1 2 3 4; do
    if mkdir "$D/$i" 2>/dev/null; then
      trap 'rmdir "$D/$i"' EXIT
      "$1" "$2" --target aarch64-macos "${@:3}"
      exit $?
    fi
  done
  sleep 0.2
done
