# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# source slot.sh: take_slot waits for a free build slot of wave 5 (.buildlock-b, -d or -e) and
# sets SLOT; release_slot frees it. take_slot also sets traps (EXIT, TERM, INT, HUP), so the slot is freed on every exit path.
SLOTS=/Volumes/StorSSD/rattle
take_slot() {
  SLOT=
  while :; do
    for s in .buildlock-b .buildlock-d .buildlock-e; do
      if mkdir "$SLOTS/$s" 2>/dev/null; then SLOT=$SLOTS/$s; break 2; fi
    done
    sleep 10
  done
  trap 'release_slot' EXIT
  trap 'release_slot; exit 143' TERM
  trap 'release_slot; exit 130' INT
  trap 'release_slot; exit 129' HUP
  echo "$(date '+%F %T') slot $SLOT taken" >&2
}
release_slot() {
  if [ -n "${SLOT:-}" ]; then rmdir "$SLOT" 2>/dev/null; echo "$(date '+%F %T') slot $SLOT released" >&2; SLOT=; fi
  trap - EXIT TERM INT HUP
}
