#!/opt/homebrew/bin/bash
# P2.4: stage 1 (compiler/cli/bootstrap) built by stage0 with BACKEND=backend-a64, as compile_with_antt does,
# from the HEAD snapshot in root/ (manifest.sh decides which crates use the shared repo's identical paths).
# First run: stage0-cache.sh on the std base WORK; WORK exists: resume with stage0.sh itself, which skips
# every step whose result is there. Holds .buildlock the whole time and releases it on any exit.
#
#   resume: /Volumes/StorSSD/rattle/scratch/w3-P2.4/run.sh   (same command; it picks the resume path)
set -uo pipefail
S=/Volumes/StorSSD/rattle/scratch/w3-P2.4 lock=/Volumes/StorSSD/rattle/.buildlock
R=$S/root/rattle WORK=/Volumes/StorSSD/rattle/scratch/stage1-work BASE=/Volumes/StorSSD/rattle/scratch/base-std
OUT=$R/build/stage1/bootstrap
log() { echo "$(date '+%F %T') $*" >> $S/timeline; }
log "waiting for lock"
until mkdir "$lock" 2>/dev/null; do sleep 5; done
sampler=
trap '[ -n "$sampler" ] && kill $sampler 2>/dev/null; rmdir "$lock"; log "lock released"' EXIT
log "lock taken"
$S/progress.sh >> $S/progress.log 2>&1 &
sampler=$!
mkdir -p $R/build/stage1
cd $R
export PATH=$R/build/cargo-mac/release:$PATH
export JOBS=2 BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=$S/antt-cache TIME="/usr/bin/time -l" \
  SKIPPED=$R/bootstrap/skipped UNCOMPILED=$R/bootstrap/uncompiled WORK
unset MAX_TYPE_DEPTH SEARCH_DEPTH MAX_MACRO_DEPTH SOURCE_BYTES ANTT
start=$(date +%s)
run=$(ls $S/run*.err 2>/dev/null | wc -l); run=$((run + 1))
if [ ! -e "$WORK" ]; then
  $S/manifest.sh
  cp $S/stage1.crates $OUT.crates
  log "run $run: stage0-cache.sh $BASE $OUT.crates $OUT (WORK=$WORK)"
  nice -n 10 /usr/bin/time -l /opt/homebrew/bin/bash bootstrap/stage0-cache.sh $BASE $OUT.crates $OUT \
    > $S/run$run.out 2> $S/run$run.err
  status=$?
else
  log "run $run: resume, stage0.sh --unproved $OUT.crates $OUT (WORK=$WORK)"
  nice -n 10 /usr/bin/time -l /opt/homebrew/bin/bash reference/stage0/stage0.sh --unproved $OUT.crates $OUT \
    > $S/run$run.out 2> $S/run$run.err
  status=$?
  # stage0-cache.sh writes sums only on success; a resumed run that succeeds does the same.
  if [ $status = 0 ] && [ -e $OUT.sums.new ]; then mv $OUT.sums.new $WORK/sums; fi
fi
log "run $run: status $status wall $(( $(date +%s) - start )) s"
exit $status
