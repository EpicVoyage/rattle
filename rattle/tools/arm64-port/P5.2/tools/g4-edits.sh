#!/bin/bash
# Group 4 (files): open, status and directory listing through sys.
set -euo pipefail
P=/Volumes/StorSSD/rattle/scratch/p5-2
cp $P/stage/g4/{darwin,macos,linux}.rt $P/tree/rattle/library/std/src/sys/
cd $P/tree/rattle/library/std/src
E() { python3 $P/tools/edit.py "$@"; }
E fs/file/calls.rt "intrinsics::fstat(self.descriptor, start)" "sys::raw::fstat(self.descriptor, start)"
E fs/file/calls.rt "intrinsics::openat(AT_FDCWD, start, flags, mode, len)" "sys::raw::openat(AT_FDCWD, start, flags, mode, len)"
E fs/file.rt "use crate::os::linux;
" ""
E fs/file.rt "linux::fstat(self.descriptor(), &mut status)" "sys::fstat(self.descriptor(), &mut status)"
E fs/system.rt "use crate::os::linux;" "use crate::sys;"
E fs/system.rt "linux::fstat(file, &mut status)" "sys::fstat(file, &mut status)"
E fs/control.rt "use crate::os::linux;" "use crate::os::linux;
use crate::sys;"
E fs/control.rt "linux::fstat(self.descriptor(), &mut status)" "sys::fstat(self.descriptor(), &mut status)"
E fs/links.rt "use crate::os::linux;" "use crate::os::linux;
use crate::sys;"
E fs/links.rt "linux::lstat(path.as_slice(), &mut status)" "sys::lstat(path.as_slice(), &mut status)"
E fs/metadata.rt "use crate::intrinsics;" "use crate::sys;"
E fs/metadata.rt "intrinsics::newfstatat(AT_FDCWD, start, buffer, 0, len)" "sys::raw::newfstatat(AT_FDCWD, start, buffer, 0, len)"
E fs/file/other_calls.rt "use crate::io::{self, Errno};" "use crate::io::{self, Errno};
use crate::sys;"
E fs/file/other_calls.rt "intrinsics::getdents64(self.descriptor, start, size)" "sys::raw::getdents64(self.descriptor, start, size)"
E fs/tree.rt "use crate::os::linux;" "use crate::os::linux;
use crate::sys;"
E fs/tree.rt "checked(linux::openat(parent," "checked(sys::openat(parent,"
E fs/extended.rt "use crate::os::linux;" "use crate::sys;"
E fs/extended.rt "linux::statx(directory, path, flags, WANTED, &mut status)" "sys::statx(directory, path, flags, WANTED, &mut status)"
E fs/directory.rt "use crate::os::linux;
" ""
E fs/directory.rt "linux::getdents64(self.directory.descriptor," "sys::getdents64(self.directory.descriptor,"
E fs/directory.rt "linux::newfstatat(self.directory.descriptor," "sys::newfstatat(self.directory.descriptor,"
for f in fs/file/calls.rt fs/file.rt fs/system.rt fs/control.rt fs/links.rt fs/metadata.rt fs/file/other_calls.rt fs/tree.rt fs/extended.rt fs/directory.rt; do
  echo "$f: linux:: $(grep -c 'linux::' $f), intrinsics:: $(grep -c 'intrinsics::' $f), imports: $(grep -c '^use crate::os::linux;\|^use crate::intrinsics;' $f)"
done
