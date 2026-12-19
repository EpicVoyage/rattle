#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# slot.sh COMMAND [ARGUMENT...]: runs COMMAND while holding one of wave 5's build slots (.buildlock-b,
# -d or -e, whichever is free first; never .buildlock or .buildlock-c), and lets it go on every exit.
set -uo pipefail
slot=
until [ -n "$slot" ]; do
  for s in .buildlock-b .buildlock-d .buildlock-e; do
    mkdir "/Volumes/StorSSD/rattle/$s" 2>/dev/null && slot=/Volumes/StorSSD/rattle/$s && break
  done
  [ -n "$slot" ] || sleep 10
done
trap 'rmdir "$slot" 2>/dev/null' EXIT INT TERM HUP
echo "slot.sh: $slot taken $(date '+%F %T')" >&2
"$@"
status=$?
echo "slot.sh: $slot released $(date '+%F %T'), status $status" >&2
exit $status
