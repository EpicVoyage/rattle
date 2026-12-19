#!/bin/bash
# Group 3 (time): std's clocks through sys.
set -euo pipefail
P=/Volumes/StorSSD/rattle/scratch/p5-2
cp $P/stage/g3/{darwin,macos,linux}.rt $P/tree/rattle/library/std/src/sys/
cd $P/tree/rattle/library/std/src
E() { python3 $P/tools/edit.py "$@"; }
E time/clock.rt "use crate::os::linux;

const CLOCK_REALTIME: u32 = 0;
const CLOCK_MONOTONIC: u32 = 1;
" "use crate::sys::{self, CLOCK_MONOTONIC, CLOCK_REALTIME};
"
E time/clock.rt "linux::clock_gettime(" "sys::clock_gettime(" 4
E time/clock.rt "//! Linux's clocks, and its forms of a time." "//! The system's clocks (\`sys\` picks Linux's or Darwin's), and Linux's forms of a time."
