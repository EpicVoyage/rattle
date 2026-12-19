#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# compile.sh CRATES OUTPUT: the ladder's compiler for W5.A. It waits for a build slot (slot.sh), then runs
# tools/arm64-ladder/m2/stage0-a64.sh of this tree (so this tree's front end) on W5.A's bases, which
# bases.sh made with that front end, and frees the slot when stage0 ends:
#     tools/arm64-ladder/run.sh -c tools/arm64-port/W5.A/catalog.json -r w5.a -- tools/arm64-port/W5.A/compile.sh
# Variables: OUT (default /Volumes/StorSSD/rattle/scratch/w5-W5.A), and BASE_STD, BASE_CORE, ANTT_CACHE_DIR,
# JOBS, as stage0-a64.sh takes them.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${OUT:-/Volumes/StorSSD/rattle/scratch/w5-W5.A}
source "$here/slot.sh"
take_slot
LOCK=none BASE_STD=${BASE_STD:-$out/base-std} BASE_CORE=${BASE_CORE:-$out/base-core} \
  ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-$out/antt-cache} "$here/../../arm64-ladder/m2/stage0-a64.sh" "$@"
status=$?
release_slot
exit $status
