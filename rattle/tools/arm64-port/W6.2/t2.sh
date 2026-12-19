#!/opt/homebrew/bin/bash
# W6.2 correctness test with std: core os access global alloc heap std + w (core) + app (core std w), from a
# clone of scratch/base-std (core..std and an older app), with CRATES listing w second, as a user might.
# The prefix scheme (the first stage0-cache.sh) would keep only core; the Merkle order runs w after std.
#   S1 cache  base-std(clone), O3, w=5       -> s1  exit 12, prints "w std"
#   K3 clean  stage0.sh on S1's order, w=5   -> k3  s1 == k3
#   S2 cache  s1.work, w=6                   -> s2  exit 13 (a second edit; T1 byte-compares that case)
#   N3 neg    s2.work with w's hash forged to w=5's, sources w=5: the cache keeps w=6's steps -> n3 != k3
# (A clean std build takes about an hour here, so there is one, K3.)
# Holds /Volumes/StorSSD/rattle/.buildlock-f only while a stage0 run goes.
set -uo pipefail
S=/Volumes/StorSSD/rattle/scratch/w6-W6.2 T=$S/t2 R=$S/tree/rattle O=$S/t2/out
slot=/Volumes/StorSSD/rattle/.buildlock-f held=
mkdir -p $O
take() { sleep 30; until mkdir $slot 2>/dev/null; do sleep 10; done; held=1; log "slot taken"; }
give() { if [ "$held" ]; then rmdir $slot; held=; log "slot released"; fi; }
trap give EXIT
trap 'exit 130' INT TERM
log() { echo "$(date '+%F %T') $*" | tee -a $T/timeline; }
cd $R
source bootstrap/mac-env.sh
export JOBS=2 BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 TIME="/usr/bin/time -l"
unset MAX_TYPE_DEPTH SEARCH_DEPTH MAX_MACRO_DEPTH SOURCE_BYTES SKIPPED UNCOMPILED

version() { cp $T/versions/w$1.rt $T/src/w/lib.rt; }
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
  local exit_code=- printed=
  [ ! -x $O/$tag ] || { printed=$($O/$tag); exit_code=$?; }
  log "$tag: status $st wall $(( $(date +%s) - s )) s, steps run $ran, program exit $exit_code, stdout '$printed', $(file -b $O/$tag 2>/dev/null | cut -c1-40)"
  grep '^stage0-cache:' $O/$tag.err | cut -c1-400 | sed "s/^/  $tag: /" | tee -a $T/timeline
  return $st
}
same() {
  if cmp -s $O/$1 $O/$2; then log "cmp $1 $2: identical ($(shasum -a 256 < $O/$1 | cut -c1-16))"
  else log "cmp $1 $2: DIFFER ($(cmp $O/$1 $O/$2 | head -1))"; fi
}
cache() { WORK=$O/$1.work nice -n 10 bash bootstrap/stage0-cache.sh "$2" "$3" $O/$1; }
clean() { WORK=$O/$1.work nice -n 10 bash reference/stage0/stage0.sh --unproved "$2" $O/$1; }

for r in ${@:-S1 K3 S2 N3}; do
  case $r in
    S1) rm -rf $O/base-std; /bin/cp -cR /Volumes/StorSSD/rattle/scratch/base-std $O/base-std
        version 1; go s1 cache s1 $O/base-std $T/O3.crates; cp $O/s1.work/order $T/order.crates ;;
    K3) version 1; go k3 clean k3 $T/order.crates; same s1 k3 ;;
    S2) version 2; go s2 cache s2 $O/s1.work $T/O3.crates ;;
    N3) version 1; rm -rf $O/n3.base; /bin/cp -cR $O/s2.work $O/n3.base
        h=$(cd $T/src/w && find . -name '*.rt' -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-64)
        sed -i -E "s|^(crate w .*) [0-9a-f]{64}$|\1 $h|" $O/n3.base/sums
        go n3 cache n3 $O/n3.base $T/O3.crates; same n3 k3 ;;
  esac
done
