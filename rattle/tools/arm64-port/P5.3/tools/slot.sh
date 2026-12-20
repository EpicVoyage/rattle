#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# slot.sh COMMAND...: runs COMMAND under nice -n 10 while holding the build slot SLOT (default
# .buildlock-d, at most 4 compiler processes), taken with mkdir and removed on every exit path.
set -uo pipefail
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-d}
waited=0
until mkdir "$SLOT" 2>/dev/null; do sleep 5; waited=$((waited + 5)); done
trap 'rmdir "$SLOT" 2>/dev/null' EXIT
trap 'exit 130' INT TERM HUP
echo "slot: took $SLOT after $waited s at $(date '+%F %T')" >&2
nice -n 10 "$@"
