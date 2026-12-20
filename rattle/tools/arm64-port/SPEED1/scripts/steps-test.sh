#!/opt/homebrew/bin/bash
# steps-test.sh ROUTE COMPILER OUT TOP: runs bootstrap/steps.sh's compile on TOP's closure with COMPILER into OUT,
# with HEAD's steps.sh (ROUTE old) or the clone's (ROUTE new), in the clone's tree, for aarch64-macos (the host).
# The caller holds the build slot.
set -euo pipefail
S=/Volumes/StorSSD/rattle/scratch/speed1
route=$1 cc=$2 out=$3 top=$4
cd $S/tree/rattle
case $route in old) src=$S/base/rattle/bootstrap/steps.sh ;; new) src=$S/tree/rattle/bootstrap/steps.sh ;; esac
source "$src"
export RATTLE_TARGET=aarch64-macos UNPROVED=1
rm -rf "$out"; mkdir -p "$out"
start=$(date +%s)
compile "$cc" "$out" "$top"
echo "steps.sh $route: compile $top: exit $? wall $(( $(date +%s) - start )) s"
