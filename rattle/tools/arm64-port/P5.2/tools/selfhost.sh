#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# selfhost.sh: P5.2's fixpoint check with W8.1's build-stage.sh. Stage A: the native compiler (ed04ae30) builds
# the 58 crates of P5.2's tree into stageA/bootstrap. Stage B: stageA/bootstrap builds them again, in a fresh
# store, into stageB/bootstrap. compare-stores.py says whether every output and the link are the same bytes.
set -uo pipefail
P=/Volumes/StorSSD/rattle/scratch/p5-2
cd $P/selfhost || exit 1
export SB=$P/tree/rattle/tools/arm64-port/W6.3/selfbuild.py SLOT=/Volumes/StorSSD/rattle/.buildlock-h JOBS=4
mkdir -p stageA stageB
$P/tools/build-stage.sh $P/bin/native $P/selfhost/storeA $P/tree.crates $P/selfhost/stageA/bootstrap
echo "stage A: exit $?; $(tail -n 2 storeA.out | tr '\n' ' ')"
[ -x stageA/bootstrap ] || exit 1
$P/tools/build-stage.sh $P/selfhost/stageA/bootstrap $P/selfhost/storeB $P/tree.crates $P/selfhost/stageB/bootstrap
echo "stage B: exit $?; $(tail -n 2 storeB.out | tr '\n' ' ')"
shasum -a 256 $P/bin/native stageA/bootstrap stageB/bootstrap
cmp stageA/bootstrap stageB/bootstrap && echo "stageA/bootstrap = stageB/bootstrap"
python3 $P/tools/compare-stores.py storeA storeB > compare-A-B.txt; echo "compare-stores: exit $?"; tail -n 3 compare-A-B.txt
