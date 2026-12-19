#!/bin/bash
set -euo pipefail
cd /Volumes/StorSSD/rattle/scratch/p5-2/tree/rattle/library/std/src
E() { python3 /Volumes/StorSSD/rattle/scratch/p5-2/tools/edit.py "$@"; }
E io/session.rt "use crate::io::{self, Errno, decode};" "use crate::io::{self, Errno, decode};
use crate::sys;"
E io/session.rt "intrinsics::write(1, start, len)" "sys::raw::write(1, start, len)"
E io/session.rt "intrinsics::read(0, start, len)" "sys::raw::read(0, start, len)"
E io/filling.rt "use crate::intrinsics;" "use crate::intrinsics;
use crate::sys;"
E io/filling.rt "intrinsics::read(file, start, room)" "sys::raw::read(file, start, room)"
E fs/file/calls.rt "use crate::io::{self, Errno};" "use crate::io::{self, Errno};
use crate::sys;"
E fs/file/calls.rt "intrinsics::read(self.descriptor, start, len)" "sys::raw::read(self.descriptor, start, len)"
E fs/file/calls.rt "intrinsics::write(self.descriptor, start, len)" "sys::raw::write(self.descriptor, start, len)"
E fs/file/calls.rt "intrinsics::close(descriptor)" "sys::raw::close(descriptor)"
E io.rt "use crate::os::linux;" "use crate::os::linux;
use crate::sys;"
E io.rt "decode(linux::read(file, buffer))" "decode(sys::read(file, buffer))"
E io.rt "decode(linux::write(file, bytes))" "decode(sys::write(file, bytes))"
E signal.rt "use crate::os::linux;" "use crate::os::linux;
use crate::sys;"
E signal.rt "unsafe { linux::close(descriptor) }" "unsafe { sys::close(descriptor) }"
E signal.rt "unsafe { linux::close(kept.0.descriptor) }" "unsafe { sys::close(kept.0.descriptor) }"
E os/fd/owned.rt "use crate::os::linux;" "use crate::os::linux;
use crate::sys;"
E os/fd/owned.rt "unsafe { linux::close(self.descriptor) }" "unsafe { sys::close(self.descriptor) }"
E fs/file.rt "use crate::string::String;" "use crate::string::String;
use crate::sys;"
E fs/file.rt "unsafe { intrinsics::close(self.descriptor) }" "unsafe { sys::raw::close(self.descriptor) }"
E fs/directory.rt "use crate::sync::Arc;" "use crate::sync::Arc;
use crate::sys;"
E fs/directory.rt "intrinsics::close(directory)" "sys::raw::close(directory)"
E process.rt "use crate::os::linux;" "use crate::sys;"
E process.rt "linux::exit_group((code" "sys::exit_group((code"
for f in io/session.rt io/filling.rt fs/file/calls.rt io.rt signal.rt os/fd/owned.rt fs/file.rt fs/directory.rt process.rt; do echo "$f intrinsics:$(grep -c 'intrinsics::' $f) linux:$(grep -c 'linux::' $f)"; done
