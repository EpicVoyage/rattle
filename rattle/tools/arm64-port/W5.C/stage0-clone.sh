#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# stage0-clone.sh CRATES OUTPUT: the ladder compiler (tools/arm64-ladder/run.sh -- stage0-clone.sh) for
# W5.C: tools/arm64-ladder/m2/stage0-a64.sh of the clone CLONE (default scratch/w5-W5.C/tree/rattle, whose
# bootstrap/backend-a64 is the one under test; CLONE=/Volumes/StorSSD/rattle/rattle for HEAD's), in one
# of wave 5's build slots (slot.sh), with ANTT_CACHE_DIR scratch/w5-W5.C/antt-cache and JOBS=2.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
clone=${CLONE:-/Volumes/StorSSD/rattle/scratch/w5-W5.C/tree/rattle}
exec "$here/slot.sh" env LOCK=none JOBS=2 \
  ANTT_CACHE_DIR=${ANTT_CACHE_DIR:-/Volumes/StorSSD/rattle/scratch/w5-W5.C/antt-cache} \
  bash "$clone/tools/arm64-ladder/m2/stage0-a64.sh" "$@"
