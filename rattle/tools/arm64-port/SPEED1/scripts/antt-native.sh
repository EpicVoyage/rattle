#!/bin/bash
# antt-native.sh: change 3 on this Mac with the pinned toolchain. The store's tests before (base) and after (tree);
# then antt-core (with a test-only lift of its Linux gate) and antt, and the proved kernel rechecking antt's lib.
set -uo pipefail
S=/Volumes/StorSSD/rattle/scratch/speed1
export RUSTC=$HOME/.cargo/bin/rustc RUSTC_WRAPPER= CARGO_BUILD_JOBS=2
cargo=$HOME/.cargo/bin/cargo
$RUSTC -V
for t in base tree; do
  (cd $S/$t/antt && $S/bin/slot.sh $cargo test -j 2 --offline --no-fail-fast -p antt-proved-store -p antt-proved \
     --target-dir $S/$t/rattle/build/cargo-mac > $S/antt-test-$t.log 2>&1)
  echo "tests $t exit $?"; grep -E "Running|test result" $S/antt-test-$t.log | sed 's/ (.*)//'
  grep -E "^    [a-z_:]+$" $S/antt-test-$t.log | sort -u | sed 's/^/  failed: /'
done
for g in gate-fix gate-base; do
  (cd $S/$g/antt && $S/bin/slot.sh $cargo build -j 2 --offline -p antt-core -p antt --target-dir $S/$g/target > $S/antt-core-$g.log 2>&1)
  echo "build $g exit $?"
done
rm -rf $S/libcache && mkdir $S/libcache
(cd $S/gate-fix/antt && ANTT_CACHE_DIR=$S/libcache $S/bin/slot.sh $S/gate-fix/target/debug/antt check lib 2>&1 | tail -1)
for g in gate-fix gate-base; do for k in new proved both; do
  out=$($S/bin/slot.sh $S/$g/target/debug/antt-core --kernel $k $S/libcache 2>&1); st=$?
  echo "$g --kernel $k libcache: exit $st: $(echo "$out" | grep -v '^kernel' | tail -1 | cut -c1-150)"
done; done
$S/gate-fix/target/debug/antt-core --kernel proved --show std.Nat.add_comm $S/libcache 2>&1 | head -4
