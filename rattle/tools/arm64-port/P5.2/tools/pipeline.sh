#!/bin/bash
# The rest of P5.2's runs, one after another (each takes the build slot itself, only while building).
P=/Volumes/StorSSD/rattle/scratch/p5-2
cd $P
while kill -0 3286 2>/dev/null; do sleep 10; done
echo "== x86 base"; cat runs-x86-base.log
TARGET=x86_64-linux tools/run-tests.sh tree runs/x86-base/store runs/x86-tree > runs-x86-tree.log 2>&1
echo "== x86 tree"; cat runs-x86-tree.log
NOLOG=1 tools/run-tests.sh base runs/base/store runs/bench-base bench > runs-bench-base.log 2>&1
NOLOG=1 tools/run-tests.sh tree runs/base/store runs/bench-tree bench > runs-bench-tree.log 2>&1
echo "== bench"; cat runs-bench-base.log runs-bench-tree.log
echo "== selfhost start $(date)"
tools/selfhost.sh > selfhost.log 2>&1
echo "== selfhost end $(date)"; cat selfhost.log
