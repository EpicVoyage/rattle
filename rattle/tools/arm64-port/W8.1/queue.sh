#!/bin/bash
cd /Volumes/StorSSD/rattle/scratch/w8-W8.1
export SLOT_POLL=2
echo "== negative control"; /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.1/build-stage.sh /Volumes/StorSSD/rattle/scratch/w8-W8.1/stage2/bootstrap /Volumes/StorSSD/rattle/scratch/w8-W8.1/storeneg /Volumes/StorSSD/rattle/scratch/w8-W8.1/tree-neg.crates /Volumes/StorSSD/rattle/scratch/w8-W8.1/stageneg/bootstrap; echo "build exit $?"; tail -2 storeneg.out
python3 /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.1/compare-stores.py store3 storeneg > /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.1/negative-control.txt; echo "compare exit $?"
grep -v "interface:same codegen-interface:same object:same" /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.1/negative-control.txt
echo "strings 'negative control' in stageneg: $(strings stageneg/bootstrap | grep -c 'negative control'), in stage3: $(strings stage3/bootstrap | grep -c 'negative control')"
shasum -a 256 stageneg/bootstrap stageneg/bootstrap.o
echo "== core + app"; /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.1/run-app.sh /Volumes/StorSSD/rattle/scratch/w8-W8.1/stage2/bootstrap /Volumes/StorSSD/rattle/scratch/w8-W8.1/t-core-app /Volumes/StorSSD/rattle/scratch/w8-W8.1/core-app.crates 42; echo "run-app exit $?"
echo "== core..std + hello"; /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.1/run-app.sh /Volumes/StorSSD/rattle/scratch/w8-W8.1/stage2/bootstrap /Volumes/StorSSD/rattle/scratch/w8-W8.1/t-std-hello /Volumes/StorSSD/rattle/scratch/w8-W8.1/std-app.crates 0 "hello std"; echo "run-app exit $?"
echo '== negative: core + app, want 43'; SLOT_POLL=2 /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.1/run-app.sh /Volumes/StorSSD/rattle/scratch/w8-W8.1/stage2/bootstrap /Volumes/StorSSD/rattle/scratch/w8-W8.1/t-core-app /Volumes/StorSSD/rattle/scratch/w8-W8.1/core-app.crates 43; echo "run-app exit $?"
