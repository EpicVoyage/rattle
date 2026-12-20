#!/bin/bash
# slot.sh CMD...: runs CMD under nice -n 10 while holding the build slot .buildlock-c (mkdir), released on every exit.
SLOT=/Volumes/StorSSD/rattle/.buildlock-c
until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
trap 'rmdir "$SLOT" 2>/dev/null' EXIT
trap 'exit 130' INT TERM
nice -n 10 "$@"
