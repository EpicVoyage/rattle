#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# m1.sh OUT: the M1 ladder (tools/a64-harness/m1/run.sh: t1 t2 t3) of the clone CLONE (default
# scratch/w5-W5.C/tree/rattle, whose backend-a64 is under test) on scratch/P0/base-core (only read), in
# one of wave 5's build slots (slot.sh), JOBS=2, ANTT_CACHE_DIR scratch/w5-W5.C/antt-cache.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
clone=${CLONE:-/Volumes/StorSSD/rattle/scratch/w5-W5.C/tree/rattle}
out=${1:?usage: m1.sh OUT}
rm -rf "$out"
exec "$here/slot.sh" env LOCK=none JOBS=2 \
  ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-/Volumes/StorSSD/rattle/scratch/w5-W5.C/antt-cache} \
  nice -n 10 bash "$clone/tools/a64-harness/m1/run.sh" /Volumes/StorSSD/rattle/scratch/P0/base-core "$out"
