#!/opt/homebrew/bin/bash
# P2.4 acceptance: run the natively built stage-1 compiler (arm64 Mach-O, emits x86) on library/core and a
# core-only app, the way bootstrap/steps.sh's step/source_step/link call it. Holds .buildlock (each step is
# one core for minutes). Each command's time, RSS and exit go to test/log.
#   test.sh [STEP...]   steps: help core-interface core-codegen-interface core-object app link
set -uo pipefail
S=/Volumes/StorSSD/rattle/scratch/w3-P2.4 lock=/Volumes/StorSSD/rattle/.buildlock
B=${BOOTSTRAP:-$S/root/rattle/build/stage1/bootstrap} T=$S/test R=/Volumes/StorSSD/rattle/rattle
APP=/Volumes/StorSSD/rattle/scratch/P0/t1/app/main.rt
mkdir -p $T
until mkdir "$lock" 2>/dev/null; do sleep 5; done
trap 'rmdir "$lock"' EXIT
export RATTLE_SHIM_LOG=${RATTLE_SHIM_LOG:-1}
libs=(--library-crates core,os,access,heap,global,alloc,std)
run() {
  local tag=$1; shift
  echo "$(date '+%F %T') start $tag: $*" >> $T/log
  local s=$(date +%s)
  ( cd $T && nice -n 10 /usr/bin/time -l "$@" > $T/$tag.out 2> $T/$tag.err )
  local st=$?
  echo "$(date '+%F %T') end $tag: status $st wall $(( $(date +%s) - s )) s, $(grep 'maximum resident' $T/$tag.err | awk '{printf "max RSS %.2f GB", $1/1073741824}')" >> $T/log
  return $st
}
core=$R/library/core/src/lib.rt
for s in "${@:-help core-interface core-codegen-interface core-object app link}"; do for step in $s; do
  case $step in
    help) run help $B --help ;;
    core-interface) run core-interface $B interface "${libs[@]}" --crate-name core --output $T/core.interface $core || exit 1 ;;
    core-codegen-interface) run core-codegen-interface $B codegen-interface "${libs[@]}" --crate-name core --output $T/core.codegen-interface $core || exit 1 ;;
    core-object) run core-object $B object "${libs[@]}" --crate-name core --output $T/core.object --baseline $core || exit 1 ;;
    app)
      dep=(--interface $T/core.interface --codegen-interface $T/core.codegen-interface)
      run app-interface $B interface "${libs[@]}" --crate-name app --output $T/app.interface "${dep[@]}" $APP || exit 1
      run app-object $B object "${libs[@]}" --crate-name app --output $T/app.object "${dep[@]}" --baseline $APP || exit 1 ;;
    link)
      run link $B link "${libs[@]}" --crate-name app --output $T/t1.link --unproved $T/core.object $T/app.object || exit 1
      file $T/t1.link >> $T/log ;;
  esac
done; done
