#!/opt/homebrew/bin/bash
# W6.2 correctness test on core + three small crates + app, with the new bootstrap/stage0-cache.sh of the
# W6.2 clone (= tools/arm64-port/W6.2/stage0-cache2.sh). Each cached result is byte-compared with a clean
# stage0.sh build (empty WORK) of the same crates in the same order; two negative controls forge a base's
# sums so that the cache keeps a changed crate, and the same comparison has to fail.
#
#   crates: a (core), b (core), c (core a), app (core a b c); main = a + b + c, a in {1,2,3}, b = 10, c = a + 20
#   R0 base   stage0-cache.sh P0/base-core(clone) O1 (core a b c app), a=1    -> b0      exit 32
#   R1 cache  stage0-cache.sh R0.work, a=2: order core b a c app            -> c1      exit 34
#   R2 clean  stage0.sh O2 (core b a c app), a=2                             -> k1      c1 == k1
#   R3 cache  stage0-cache.sh R1.work, a=3: prefix core b                    -> c2      exit 36
#   R4 clean  stage0.sh O2, a=3                                              -> k2      c2 == k2
#   R5 neg    R1.work with a's hash forged to a=3's: cache thinks a is fresh -> n1      n1 != k2
#   R6 neg    R1.work with a's own hash forged and its dependencies changed:
#             names are redone but the stale syntax (a=2) is kept            -> n2      n2 != k2
# Holds /Volumes/StorSSD/rattle/.buildlock-f only while a stage0 run goes.
#   t1.sh [R0 R1 ...]
set -uo pipefail
S=/Volumes/StorSSD/rattle/scratch/w6-W6.2 T=$S/t1 R=$S/tree/rattle O=$S/t1/out
slot=/Volumes/StorSSD/rattle/.buildlock-f held=
mkdir -p $O
take() { until mkdir $slot 2>/dev/null; do sleep 10; done; held=1; log "slot taken"; }
give() { if [ "$held" ]; then rmdir $slot; held=; log "slot released"; fi; }
trap give EXIT
trap 'exit 130' INT TERM
log() { echo "$(date '+%F %T') $*" | tee -a $T/timeline; }
cd $R
source bootstrap/mac-env.sh
export JOBS=2 BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 TIME="/usr/bin/time -l"
unset MAX_TYPE_DEPTH SEARCH_DEPTH MAX_MACRO_DEPTH SOURCE_BYTES SKIPPED UNCOMPILED

version() { cp $T/versions/a$1.rt $T/src/a/lib.rt; }
# go TAG COMMAND...: one stage0 run, with its time, how many steps ran, and the program's exit.
go() {
  local tag=$1; shift
  rm -rf $O/$tag $O/$tag.work
  take
  touch $O/$tag.start
  local s=$(date +%s)
  "$@" > $O/$tag.out 2> $O/$tag.err
  local st=$?
  give
  local ran=$(find $O/$tag.work/src -name 'Step*.antt' -newer $O/$tag.start 2>/dev/null | wc -l)
  local exit_code=-
  [ ! -x $O/$tag ] || { $O/$tag; exit_code=$?; }
  log "$tag: status $st wall $(( $(date +%s) - s )) s, steps run $ran, program exit $exit_code, $(file -b $O/$tag 2>/dev/null | cut -c1-40)"
  grep '^stage0-cache:' $O/$tag.err | cut -c1-400 | sed "s/^/  $tag: /" | tee -a $T/timeline
  return $st
}
same() {
  if cmp -s $O/$1 $O/$2; then log "cmp $1 $2: identical ($(shasum -a 256 < $O/$1 | cut -c1-16))"
  else log "cmp $1 $2: DIFFER ($(cmp $O/$1 $O/$2 | head -1))"; fi
}
cache() { WORK=$O/$1.work nice -n 10 bash bootstrap/stage0-cache.sh "$2" "$3" $O/$1; }
clean() { WORK=$O/$1.work nice -n 10 bash reference/stage0/stage0.sh --unproved "$2" $O/$1; }
forged() { rm -rf $O/$1.base; /bin/cp -cR $O/c1.work $O/$1.base; }

for r in ${@:-R0 R1 R2 R3 R4 R5 R6}; do
  case $r in
    R0) rm -rf $O/base-core; /bin/cp -cR /Volumes/StorSSD/rattle/scratch/P0/base-core $O/base-core
        version 1; go b0 cache b0 $O/base-core $T/O1.crates ;;
    R1) version 2; go c1 cache c1 $O/b0.work $T/O1.crates ;;
    R2) version 2; go k1 clean k1 $T/O2.crates; same c1 k1 ;;
    R3) version 3; go c2 cache c2 $O/c1.work $T/O1.crates ;;
    R4) version 3; go k2 clean k2 $T/O2.crates; same c2 k2 ;;
    R5) version 3; forged n1; h=$(cd $T/src/a && find . -name '*.rt' -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-64)
        sed -i -E "s|^(crate a .*) [0-9a-f]{64}$|\1 $h|" $O/n1.base/sums
        go n1 cache n1 $O/n1.base $T/O2.crates; same n1 k2 ;;
    R6) version 3; forged n2; h=$(cd $T/src/a && find . -name '*.rt' -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-64)
        sed -i -E "s|^crate a ([^ ]*) core [0-9a-f]{64}$|crate a \1 core b $h|" $O/n2.base/sums
        grep '^crate a ' $O/n2.base/sums | tee -a $T/timeline
        go n2 cache n2 $O/n2.base $T/O2.crates; same n2 k2 ;;
  esac
done
