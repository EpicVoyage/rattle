# P5.2: std calls Darwin's libSystem directly, and the Linux-over-libSystem shim shrinks

Branch arm64-macos. `patch.diff` holds only P5.2's changes (27 files, +783 -345). It is against
**0458e99d7**, the HEAD that already contains W8.5's patch, W8.1's `--mac-link` and P5.1's patch:
`git apply` takes it there, and so does it take `groups/g1.diff` to `g4.diff` in order. The same bytes also apply
on the older base the work was built and tested on, 67451c706 plus W8.5's `patch.diff`, because P5.1 and the
rest of 67451c706..0458e99d7 change nothing in `rattle/library` or `runtime/darwin`
(`git diff --stat 67451c706 0458e99d7 -- rattle/library rattle/compiler/backend/runtime/darwin` is empty). P5.2
touches no CLI file. At the end, `git apply --check patch.diff` also passed on the newer HEAD 68b8f5ec (no
change under those two paths since 0458e99d7). The changes come in four groups, each a commit-sized patch with its
own test:

| group | patch | what moves | its test |
|---|---|---|---|
| G1 | `groups/g1.diff` (16 files) | std's read, write, close and exit_group go to libSystem; the runtime's `report` makes one write(2) | `tests/io`; trap 0,1,3,231 |
| G2 | `groups/g2.diff` (3 files) | memory: already direct, in threads.c. The shim loses its dead mmap, munmap, madvise, mremap and futex handlers and its unused `rattle_linux_syscall` entry | shim C tests (with ASan/UBSan), `tests/memory`; trap 9,11,13,24,25,28,56,60,97,99,202 |
| G3 | `groups/g3.diff` (4 files) | time: std's clock_gettime | `tests/time`; trap 228 |
| G4 | `groups/g4.diff` (13 files) | files: openat, fstat, newfstatat, lstat, statx, and getdents64 over `__getdirentries64` | `tests/files`; trap 257,2,5,4,6,262,332,217 |

The results, in short:
- **Same output.** All four test programs print the same bytes and exit with the same status on
  HEAD's std (through the shim) and on P5.2's std (direct), after every group.
- **The shim isn't reached.** With a trap in front of the shim, none of the moved calls reaches it.
  On HEAD's std the same trap fires at the first one, as a negative control.
- **x86_64-linux:** the four x86-64 executables are byte-identical to base's. std's interface and codegen-interface are identical, and its object differs only in two constants' names.
- **The shim is smaller.** It goes from 2695 to 2496 lines, from 162 to 157 handled numbers, and
  from 5 to 4 exported entry points. Its object goes from 91216 to 86168 bytes, its `__text` from
  33540 to 30664.
- **Self-host:** run. The compiler built with P5.2's std rebuilds itself byte for byte: stage A = stage B = `a60bbcf8…`, 58 of 58 crates.

## Design

### Why libSystem and not `svc`

On macOS the system-call numbers and the trap ABI are private to Apple and change between releases;
the only supported interface is libSystem. So "Darwin directly" means C calls from Rattle into
libSystem through Rattle's C FFI (`unsafe extern "C"`, linked through Apple's arm64 adapters by the
hosted Mach-O link; ld binds each to `_name` in libSystem.dylib). It does not mean `svc #0x80`.

### How std selects its OS layer: `std::sys`, picked by `cfg(target_os)`

**Before P5.2, std had one OS layer.** Every call was a `#[system_call = "name"]` declaration:
- in `std/src/intrinsics.rt`, with raw pointers;
- or in the generated `std/src/os/linux.rt`, with slices and contracts.

The compiler makes each into a `system_call(number)` routine:
- on x86_64-linux, that is `syscall`;
- on aarch64-macos, the routine (`runtime/src/macos_arm64/routines.rt`) branches to the C shim's
  `rattle_linux_call`, which emulates Linux over libSystem.

**P5.2 adds a target-selected layer, with no compiler change.** It rests on three facts:
- A `.rt` file may only test `cfg(test)`, but a `.rs` file may test any condition.
- The driver sets `target_os` from `--target` ("linux" or "macos"), and selfbuild passes it to
  every step.
- A `.rs` module's `.rt` children are plain Rattle again.

So the selector is one small `.rs` file:

```
library/std/src/lib.rt        + mod sys;
library/std/src/sys.rs        #[cfg(target_os = "linux")] mod linux;   #[cfg(target_os = "linux")] pub(crate) use linux::*;
                              #[cfg(target_os = "macos")] pub(crate) mod darwin;
                              #[cfg(target_os = "macos")] mod macos;   #[cfg(target_os = "macos")] pub(crate) use macos::*;
library/std/src/sys/linux.rt  x86_64-linux: `use`s of the very items std called before (18 lines)
library/std/src/sys/macos.rt  aarch64-macos: the same names and signatures, over libSystem (439 lines)
library/std/src/sys/darwin.rt aarch64-macos: libSystem's functions, Darwin's constants, errno and layouts (210 lines)
```

`#[path]` can't be used: "a `#[path]` can't lead to a `.rt` file", because a macro could lose a
module's contracts (the driver's `modules.rt`). The default file, `sys/NAME.rt`, works.

**`os::linux` is untouched, and x86_64-linux doesn't change.**
- `sys::linux` is only `pub(crate) use crate::intrinsics::{..}` and
  `pub(crate) use crate::os::linux::{..}`, plus Linux's two clock numbers (the same values that
  `time/clock.rt` declared itself).
- A call site that said `intrinsics::write(..)` now says `sys::raw::write(..)`, and one that said
  `linux::fstat(..)` says `sys::fstat(..)`. Each resolves to the same item.
- So the code and the proof obligations are the same. The x86 check below tests this by comparing
  the executables.

**`sys::darwin` is the proposed `os::darwin`.**
- It declares the libSystem functions std needs: `read`, `write`, `close`, `_exit`, `__error`,
  `clock_gettime`, `openat`, `fcntl`, `lseek`, `fstat`, `fstatat`, `stat`, `lstat` and
  `__getdirentries64`.
- It has Darwin's own constants: O_*, AT_*, F_GETFD, F_NOCACHE, SEEK_*, CLOCK_* and errno.
- It has Darwin's own layouts: `#[repr(C)] Timespec` (16 bytes), `#[repr(C)] Stat` (144 bytes, with
  explicit padding) and the offsets of `struct dirent`.
- A variadic C function (`openat`, `fcntl`) is declared with a `()` parameter where its variadic
  arguments start, because Apple's arm64 convention passes those on the stack.
- `tests/darwin/check-darwin.py` compares each of its 33 constants and both struct layouts with the
  SDK's headers: "35 constants and layouts checked, 0 differ". As a negative control, with O_CREAT
  set to 0x201 it says `O_CREAT: darwin.rt 513, SDK 512` and exits 1.
- It is `pub(crate)` for now. A public `std::os::darwin` needs `os.rt` (a `.rt` file, so it can't
  hold a `cfg(target_os)` child) to become a `.rs` selector like `sys.rs`. That is a follow-up;
  nothing outside std needs it yet.
- It has no `sockaddr` yet, because no network call moved.

**`sys::macos` adapts.** It answers as Linux does: the result, or minus Linux's errno. So
`io::decode`, `io::Error`, `raw_os_error()` and every caller stay as they are. What std still passes
in Linux's terms is converted here, in Rattle:
- **Open flags, AT_FDCWD (-100 → -2) and AT_ flags.** This is ported from the shim's
  `open_flags_from_lx`, including O_PATH → O_SYMLINK|O_RDONLY, O_DIRECT → F_NOCACHE and
  O_TMPFILE → EOPNOTSUPP.
- **The 144-byte x86-64 `struct stat` that `fs` reads.** `status()` repacks Darwin's `Stat` into it,
  with the device in glibc's makedev form, as the shim's `stat_to_lx` does.
- **`linux_dirent64` records for `fs::directory`.** These are repacked in place from
  `__getdirentries64`'s `struct dirent`s, as the shim did, with the shim's guards: the descriptor
  check, the EFAULT check, the size-0 case, the 2048-byte probe and the macOS 15 workaround.
- **errno.** A 108-entry Darwin → Linux table, generated from the shim's own `rattle_linux_errno`
  (`tools/errno-table.c`), so that an error reads the same either way. `tests/files` prints
  `raw_os_error()` for ENOENT, EEXIST, ELOOP, ENAMETOOLONG and ENOTDIR: 2, 17, 40, 36 and 20, on
  both.
- **Clocks.** Where the constant is chosen at the call site (`sys::CLOCK_MONOTONIC`), `sys::macos`
  gives Darwin's own value, CLOCK_UPTIME_RAW, and passes it through unchanged. Like Linux's
  MONOTONIC (and the shim's mapping), CLOCK_UPTIME_RAW stops while the machine sleeps.
- **statx** answers ENOSYS (-38) without a call, as the shim did. std then falls back on
  newfstatat, which is now direct.

**The shim stays the fallback.**
- Any call that is not in `sys` yet is still a `#[system_call]` in `os::linux` or `intrinsics`, and
  the routine sends it to `rattle_linux_call` as before.
- `std::os::linux`'s public wrappers also stay on the shim on macOS. A program may call them, and
  they are Linux's API by definition.
- So each group moves on its own, and nothing that is not moved changes.

**What a later step needs** to remove the remaining Linux terms on macOS (each touches std's proofs
or its public API, so none is done here):
- compute open flags, AT_ flags and clock ids from `sys`'s constants at the call site;
- read `Metadata` from a target-neutral `sys::Status` instead of the x86-64 `struct stat` bytes;
- let `ReadDir` keep a `DIR *` and use `fdopendir`/`readdir`, the public API, instead of
  `__getdirentries64`;
- give `io::Error` a target-selected errno table, so that `raw_os_error()` is Darwin's number on
  macOS, as in Rust's std.

### The call table

The columns:
- **std**: whether std's own modules call the call. "rt" means only the runtime makes it, and the
  macOS runtime makes it in `threads.c`, not through the shim.
- **Darwin**: how the call maps onto Darwin.
  - **D**: direct. libSystem has the same call with the same argument types; only errno is
    converted.
  - **L**: the call needs a layout, flag or constant conversion.
  - **N**: no Darwin equivalent, so it is emulated by another call.
- **P5.2**: where the call stands now.
  - **moved**: std now calls libSystem.
  - **removed**: the shim's handler is gone (G2).
  - **shim**: the call still goes through the shim.

| group | call (Linux) | std | Darwin | how, on Darwin | P5.2 |
|---|---|---|---|---|---|
| I/O | read, write | yes | D | read(2), write(2) | moved (G1) |
| | close | yes | D | close(2); EINTR counts as closed, as on Linux | moved (G1) |
| | readv, writev | yes | D | readv, writev (the same iovec) | shim |
| | pread64, pwrite64, preadv, pwritev | yes | D | pread, pwrite, preadv, pwritev | shim |
| | preadv2, pwritev2 | yes | N | offset -1 is readv/writev, otherwise preadv/pwritev; of the RWF_ flags only HIPRI, DSYNC and SYNC | shim; the runtime's `report` (a pwritev2) is now one write(2) in threads.c (G1) |
| | lseek | yes | D | lseek | shim |
| | pipe2 | yes | L | pipe, then fcntl for CLOEXEC/NONBLOCK (not atomic) | shim |
| | poll, select | yes | D / L | poll (the same pollfd); select (fd_set, timeval) | shim |
| | ioctl TCGETS, FIONBIO | yes | L / D | tcgetattr (termios differs); FIONBIO | shim |
| | splice | yes | N | none: ENOSYS, std falls back | shim |
| | copy_file_range | yes | N | a read/write loop (or fcopyfile) | shim |
| | fcntl DUPFD_CLOEXEC, flock | yes | L / D | F_DUPFD_CLOEXEC is 67; flock | shim |
| | fsync, fdatasync | yes | D | fsync, fdatasync | shim |
| files | openat, open | yes | L | openat (mode is variadic); O_ flags and AT_FDCWD converted | moved (G4) |
| | fstat, lstat, newfstatat (and stat) | yes | L | fstat, lstat, fstatat; Darwin's `struct stat` repacked as x86-64's 144 bytes | moved (G4) |
| | statx | yes | N | none: ENOSYS, std falls back on newfstatat | moved (G4), answered in Rattle |
| | getdents64 | yes | L | `__getdirentries64`, its `struct dirent`s repacked as `linux_dirent64` (fdopendir/readdir is the public way, see above) | moved (G4) |
| | mkdirat, mkdir, rmdir, symlink, linkat, readlink | yes | D / L | the same calls; AT_ flags converted | shim |
| | unlinkat | yes | L | unlinkat; AT_REMOVEDIR 0x200 → 0x80 | shim |
| | renameat2 | yes | L | renameatx_np (RENAME_EXCL, RENAME_SWAP) | shim |
| | utimensat | yes | L | utimensat; AT_ flags, and UTIME_NOW/UTIME_OMIT differ | shim |
| | chmod, fchmod, chown, fchown, lchown, truncate, ftruncate, access, getcwd, chdir | yes | D | the same calls | shim |
| memory | mmap, munmap | rt | D | mmap/munmap in threads.c (`rattle_darwin_map_pages`, `rattle_darwin_unmap_pages`) | removed from the shim (G2) |
| | mremap | rt | N | none: the macOS `remap_pages` routine maps and copies | removed (G2) |
| | madvise | rt | L | Darwin's MADV_DONTNEED doesn't zero (the shim zero-filled); unused | removed (G2) |
| | mprotect | no | D | mprotect; not in the runtime's `CALLS`, so no program can make it | never in the shim |
| time | clock_gettime | yes | L | clock_gettime; MONOTONIC → CLOCK_UPTIME_RAW (the same timespec) | moved (G3) |
| | nanosleep | yes | D | nanosleep | shim |
| threads, futex | futex | rt | N | `__ulock_wait`/`__ulock_wake` in threads.c (or os_sync_wait_on_address, macOS 14.4+) | removed from the shim (G2) |
| | clone | rt | N | pthread_create, in threads.c | shim; unreached (trap), can go |
| | exit (one thread) | rt | N | pthread_exit | shim; unreached, can go |
| | sched_yield | rt | D | sched_yield | shim; unreached, can go |
| | sched_getaffinity | yes | N | sysctl hw.activecpu | shim |
| process | exit_group | yes | D | `_exit` | moved (G1) |
| | getpid, getuid | yes | D | the same | shim |
| | getrandom | yes | N | getentropy, 256 bytes at a time | shim |
| | getrlimit, sysinfo | rt | L / N | getrlimit (RLIMIT_ numbers differ); sysctl | shim; unreached, can go |
| network | socket, socketpair | yes | L | AF_INET6 is 10 → 30; SOCK_CLOEXEC/NONBLOCK become fcntl | shim |
| | bind, connect, accept, accept4, getsockname, getpeername | yes | L | sockaddr (Darwin's starts with a length byte, and its AF numbers differ); accept4 is accept + fcntl | shim |
| | listen, shutdown | yes | D | the same | shim |
| | sendto, recvfrom, sendmsg, recvmsg | yes | L | sockaddr; MSG_ flags differ; msghdr's iovlen is an int | shim |
| | setsockopt, getsockopt (19 wrappers in std) | yes | L | SOL_SOCKET 1 → 0xffff; option numbers differ | shim |
| | epoll_* | no | N | kqueue (EVFILT_READ/EVFILT_WRITE) | ENOSYS in the shim |
| signals | rt_sigprocmask | yes | L | pthread_sigmask; Linux's 64-bit mask → Darwin's 32-bit sigset | shim |
| | signalfd4 | yes | N | kqueue EVFILT_SIGNAL | ENOSYS in the shim |
| | rt_sigaction | rt | L | sigaction (the struct differs); only SIG_DFL and SIG_IGN | shim; unreached, can go |

"std" was found by searching std's sources for calls to each wrapper of `os/linux.rt` and
`intrinsics.rt`. The `RATTLE_SHIM_LOG=2` counts below show which calls a run makes.

### Which shim parts can go, by group

The shim must keep a handler while anything on macOS can still reach it. After P5.2,
`std::os::linux`'s public wrappers (read, write, openat, fstat and so on) still can.

- **Memory and futex (G2): gone now.** No Rattle program can reach these through the shim: std has
  none of them, and the runtime makes its own in threads.c. G2 removed:
  - their handlers (shim.c is 199 lines shorter, with the page-rounding helper and comments);
  - `rattle_linux_syscall`, the kernel-convention entry that nothing called;
  - their C tests, replaced by a test that they answer ENOSYS.
- **The other runtime-only handlers can go the same way:** clone, exit, sched_yield, getrlimit,
  sysinfo and rt_sigaction, 89 lines. The trap test shows they are unreached. P5.2 leaves them so
  that G2 is only the memory group.
- **I/O (G1) and files (G4)** can go once `std::os::linux` stops being built on macOS, or becomes
  a re-export of `sys` there. That would remove:
  - the read, write, close and openat handlers;
  - `open_flags_from_lx` and `open_at`;
  - `stat_to_lx` and `status_answer`;
  - the getdents64 repack with its macOS 15 workaround (60 lines);
  - the statx ENOSYS.

  The rest of the files group (unlinkat, mkdir, symlink, rename, utimensat and so on) moves the
  way G4 did. Once it has, the files sections of the shim go with it.
- **Time (G3).** Once nanosleep has moved too, `clock_from_lx` and the clock handlers can go.
- **Process, network and signals** come next. Network needs `sockaddr` and `msghdr` in
  `sys::darwin`. Its part of the shim goes with it: the sockets section, shim.c lines 1879-2420,
  about 540 lines.
- **Last**, once std has no `#[system_call]` left on macOS:
  - the `system_call` routine's macOS branch (`routines.rt`) and `rattle_linux_call` go;
  - so do the name and support tables (`rattle_linux_call_name`, `rattle_linux_call_support`);
  - and so does `rattle_linux_errno`, which threads.c uses only for `report`'s answer.

## Results

### Builds and runs (aarch64-macos, native)

- **Compiler.** `scratch/w8-W8.1/stage2/bootstrap`, copied to `p5-2/bin/native`, sha256
  `ed04ae30…d891` (checked).
- **Build command.** W6.3's `selfbuild.py build --compile-target aarch64-macos --link --mac-link`,
  4 processes, `nice -n 10`, in the slot `.buildlock-h` (`tools/build-run.sh`). Each test is built
  on core..std plus one app crate (`tools/run-tests.sh`).
- **Trees.**
  - base: `git archive HEAD`, plus W8.1's patch.diff (W8.5's patch plus selfbuild's `--mac-link`)
    applied with `GIT_CEILING_DIRECTORIES` set, then generated with
    `RATTLE_TARGET=aarch64-macos tools/arm64-port/W8.4/generate.sh`;
  - tree: base plus P5.2.

```
tools/run-tests.sh base runs/base/store runs/base            # HEAD's std: everything through the shim
io: exit 7,        4 lines; shim calls: write 7, read 4, openat 2, close 2, unlinkat 1, lseek 1, fstat 1,
memory: exit 0,        4 lines; shim calls: write 4,
time: exit 0,        5 lines; shim calls: clock_gettime 1003, write 9, nanosleep 1,
files: exit 0,       15 lines; shim calls: openat 610, write 335, close 304, unlinkat 302, getdents64 12, statx 8, newfstatat 4, lstat 3, read 2, fstat 2, symlink 1, mkdir 1, lseek 1, clock_gettime 1,

tools/run-tests.sh tree runs/base/store runs/g1              # after G1
io: exit 7,        4 lines; shim calls: openat 2, unlinkat 1, lseek 1, fstat 1,
memory: exit 0,        4 lines; shim calls:
time: exit 0,        5 lines; shim calls: clock_gettime 1003, nanosleep 1,
files: exit 0,       15 lines; shim calls: openat 610, unlinkat 302, getdents64 12, statx 8, newfstatat 4, lstat 3, fstat 2, symlink 1, mkdir 1, lseek 1, clock_gettime 1,

tools/run-tests.sh tree runs/base/store runs/g3              # after G2 and G3
io: exit 7,        4 lines; shim calls: openat 2, unlinkat 1, lseek 1, fstat 1,
memory: exit 0,        4 lines; shim calls:
time: exit 0,        5 lines; shim calls: nanosleep 1,
files: exit 0,       15 lines; shim calls: openat 610, unlinkat 302, getdents64 12, statx 8, newfstatat 4, lstat 3, fstat 2, symlink 1, mkdir 1, lseek 1,

tools/run-tests.sh tree runs/base/store runs/g4              # after G4: P5.2's tree
io: exit 7,        4 lines; shim calls: unlinkat 1, lseek 1,
memory: exit 0,        4 lines; shim calls:
time: exit 0,        5 lines; shim calls: nanosleep 1,
files: exit 0,       15 lines; shim calls: unlinkat 302, symlink 1, mkdir 1, lseek 1,
```

- **Shim counts.** The counts come from a second run with `RATTLE_SHIM_LOG=2`, which logs every
  call that reaches the shim.
- **Same results.** After each group, `cmp` of each test's `result` (exit status, then stdout)
  against base's said the same for io, memory, time and files.
- **Build times.** std's interface and object steps ran in parallel and took 179-254 s of wall time
  per tree.
- **Fixes along the way.**
  - The first G1 build failed with "a `#[path]` can't lead to a `.rt` file". The fix was to drop
    the `#[path]` attributes from sys.rs, as described in the design.
  - G3 and G4 built at the first try.
  - The memory test is the G2 test on the Rattle side: G2 changes no Rattle code.

base's results:

```
exit 7                                   (tests/io)
io: println
io: write_all to stdout
io: read back 16 bytes: 0123456789abcdef
io: stdin 14 bytes, 3 lines
exit 0                                   (tests/memory)
memory: 4194304 words, sum 26388272775168
memory: 100000 boxes, total 4999950000
memory: a string of 38890 bytes
memory: the thread gave 7340032
exit 0                                   (tests/time)
time: 1000 readings, 0 went back
time: at least 20 ms passed: true
time: under 10 s passed: true
time: after 2026-01-01: true
time: before 2100-01-01: true
exit 0                                   (tests/files)
files: 300 entries, first entry-1000-, last entry-1299-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx, hash 687622020583499520
files: metadata: len 1 file true dir false
files: fstat: len 1 file true
files: the directory is a directory: true
files: the same inode by stat, fstat and the listing: true
files: the same device: true, links 1, kind and permissions 100644
files: modified within the hour: true, changed within the hour: true
files: content 7
files: lstat: symlink true; followed: len 1
files: missing: NotFound Some(2)
files: create_new: AlreadyExists Some(17)
files: nofollow: Some(40)
files: long name: Some(36)
files: not a directory: Some(20)
files: removed: true
```

(The io test's exit 7 is `process::exit(7)`, through exit_group.)

### The moved calls no longer go through the shim

`tests/trap/make-trap.sh` builds a test shim:
- it compiles shim.c with `-Drattle_linux_call=rattle_linux_call_inner`;
- it joins that with `trap.c` (`ld -r`). trap.c's `rattle_linux_call` looks up the Linux number in
  `RATTLE_SHIM_TRAP`, and if it is listed, ends the process with SIGABRT.

`tools/trap-run.sh` relinks a test's Mach-O object with that shim (P3.9's `link.sh`, `SHIM_O=`) and
runs it with the same stdin. It then compares the exit status and stdout with the run without the
trap.

```
# G1: read 0, write 1, close 3, exit_group 231
tools/trap-run.sh tree runs/g1 io 0,1,3,231
io with RATTLE_SHIM_TRAP=0,1,3,231: exit 7, result same as without the trap;
tools/trap-run.sh base runs/base io 0,1,3,231                               (negative control)
io with RATTLE_SHIM_TRAP=0,1,3,231: exit 134, result DIFFERS as without the trap; p52-trap: write (1) reached the shim

# G2: the runtime-only numbers (mmap 9, munmap 11, rt_sigaction 13, sched_yield 24, mremap 25, madvise 28,
# clone 56, exit 60, getrlimit 97, sysinfo 99, futex 202), with G2's shim.c behind the trap
tools/trap-run.sh tree runs/g1 TEST 9,11,13,24,25,28,56,60,97,99,202        for TEST in io memory time files
io ...: exit 7, result same as without the trap;
memory ...: exit 0, result same as without the trap;
time ...: exit 0, result same as without the trap;
files ...: exit 0, result same as without the trap;

# G3: + clock_gettime 228
tools/trap-run.sh tree runs/g3 TEST 0,1,3,231,228                           for TEST in io memory time files
io ...: exit 7, result same ...; memory ...: exit 0, result same ...; time ...: exit 0, result same ...; files ...: exit 0, result same ...
tools/trap-run.sh base runs/base time 228                                   (negative control)
time with RATTLE_SHIM_TRAP=228: exit 134, result DIFFERS as without the trap; p52-trap: clock_gettime (228) reached the shim

# G4: + openat 257, open 2, fstat 5, stat 4, lstat 6, newfstatat 262, statx 332, getdents64 217
tools/trap-run.sh tree runs/g4 TEST 0,1,3,231,228,257,2,5,4,6,262,332,217   for TEST in io memory time files
io ...: exit 7, result same ...; memory ...: exit 0, result same ...; time ...: exit 0, result same ...; files ...: exit 0, result same ...
tools/trap-run.sh base runs/base files 257,2,5,4,6,262,332,217              (negative control)
files with RATTLE_SHIM_TRAP=257,2,5,4,6,262,332,217: exit 134, result DIFFERS as without the trap; p52-trap: statx (332) reached the shim
```

G2's own C tests (`compiler/backend/runtime/darwin/tests`) also pass:

```
bash tests/run.sh c/shim-tests-final           2342 checks, 0 failed     (HEAD's shim: 2360 checks, 0 failed)
bash tests/run_threads.sh c/threads-tests-final 71 checks, 0 failed
clang -arch arm64 -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=undefined test_shim.c shim.c
                                               2342 checks, 0 failed
```

There are 18 fewer checks because the memory and futex tests are gone. `test_gone` replaces them:
it checks that futex, mmap, munmap, madvise and mremap answer ENOSYS and that
`rattle_linux_call_support` says 0 for them. The coverage test still passes, because the numbers
stay in the name table.

### x86_64-linux is unchanged

The same four programs were built for x86_64-linux, from base and from P5.2's tree. The compiler was
W8.4's x86-emitting stage 1, `scratch/w8-W8.4/x86stage1/stage1/bootstrap`, copied to `p5-2/bin/x86stage1`
(sha256 `6678f0ef…3829`). The build was the same selfbuild run with `--compile-target x86_64-linux --link`,
which type-checks each crate (the interface step) and compiles it. It was built only: this Mac can't run an
x86-64 ELF. The tree's run used base's store, so core..heap, which P5.2 doesn't change, were reused, and std
and the four apps were built again.

```
TARGET=x86_64-linux tools/run-tests.sh base runs/x86-base/store runs/x86-base
io: built ELF 64-bit LSB pie executable, x86-64; sha256 da7450ca612cae09
memory: built ELF 64-bit LSB pie executable, x86-64; sha256 25d40473418cb833
time: built ELF 64-bit LSB pie executable, x86-64; sha256 b9ac9bd27f2a10bc
files: built ELF 64-bit LSB pie executable, x86-64; sha256 c434157498f75581
TARGET=x86_64-linux tools/run-tests.sh tree runs/x86-base/store runs/x86-tree
io: built ELF 64-bit LSB pie executable, x86-64; sha256 da7450ca612cae09
memory: built ELF 64-bit LSB pie executable, x86-64; sha256 25d40473418cb833
time: built ELF 64-bit LSB pie executable, x86-64; sha256 b9ac9bd27f2a10bc
files: built ELF 64-bit LSB pie executable, x86-64; sha256 c434157498f75581
cmp runs/x86-base/$t/p52_$t runs/x86-tree/$t/p52_$t        (no output for any of the four: identical)
```

std's own outputs in that store, base's key b7fb8a26… against the tree's b489bc45…:

| step | base | P5.2 |
|---|---|---|
| std.interface | 956215 bytes, sha256 6130d706129a564d | the same |
| std.codegen-interface | 292454 bytes, sha256 c010608384ec824d | the same |
| std.object | 10476094 bytes, sha256 3a5d55204aecafb0 | 10476086 bytes, sha256 62904131052db630 |

The object differs only in the names of two constants. Linux's clock numbers moved from `time/clock.rt`
to `sys/linux.rt`: `strings` shows `std::time::clock::CLOCK_REALTIME` and `std::time::clock::CLOCK_MONOTONIC`
(4 times each) replaced by `std::sys::linux::CLOCK_REALTIME` and `std::sys::linux::CLOCK_MONOTONIC`. No
other string differs. Those names don't reach the linked executable, which is the same bytes. Keeping the
two constants in `time/clock.rt` on Linux would make the object identical too. It wasn't done, because it
needs another 30-minute x86 build at this machine's load.

The interface step ran at a load average of 14-17, from other agents' builds, so its walls are long: 1791 s
for base's std interface, 1415 s for the tree's std codegen-interface.

### The shim, before and after

Measured with `tools/measure-shim.sh` (clang -O2, arm64):

| | HEAD (+W8.5) | P5.2 |
|---|---|---|
| shim.c lines | 2695 | 2496 |
| shim.h lines | 116 | 109 |
| handled numbers (`ENTRY`) | 162 | 157 |
| exported entry points | 5: `rattle_linux_call`, `rattle_linux_call_name`, `rattle_linux_call_support`, `rattle_linux_errno`, `rattle_linux_syscall` | 4 (no `rattle_linux_syscall`) |
| `__TEXT,__text` | 33540 bytes | 30664 bytes |
| shim.o | 91216 bytes | 86168 bytes |

The handlers for the calls std moved stay in the shipped shim: read, write, close, exit_group,
clock_gettime, openat, the stats, statx and getdents64. `std::os::linux`'s public wrappers still
reach them on macOS (see "Which shim parts can go"). The trap test above is what shows that std no
longer uses them.

### Micro benchmark: through the shim vs directly

**In C, the shim alone** (`tests/bench/shim_bench.c`, linked with HEAD's shim.o). This measures 1M calls,
best of 5 rounds, through `rattle_linux_call` with Linux's numbers and layouts, against the same libSystem
call made directly. The first run was at a quiet moment:

```
clock_gettime: shim 13.7 ns, direct 11.1 ns
write 1 byte to /dev/null: shim 390.9 ns, direct 382.6 ns
```

So the shim's own cost is about 2.6 ns on a clock read (clock-id mapping and repacking the timespec) and a
few ns on a write: noise next to the system call itself. Two more runs, made while a std build was
running, gave 55.0/42.4 ns and 66.8/49.0 ns (clock), and 2627/2838 ns and 2635/2756 ns (write). They are in
`results/shim-bench.txt` and are not comparable.

**Through std** (`tests/bench/main.rt`: 1M `Instant::now()` and 1M one-byte `File::write`s to /dev/null,
best of 5 rounds). The same program was built on base's std (through the shim) and on P5.2's (direct),
and the two were run alternately. The machine was never quiet: other agents' builds kept the load average
at 14-17, and P5.2's own self-host build was running.

```
runs/bench-base/bench/p52_bench, runs/bench-tree/bench/p52_bench, alternately (results/bench-rattle.txt, results/pipeline.log)
base: clock read 1099.3 ns, write 4607.4 ns        tree: clock read 1993.2 ns, write 4891.7 ns
base: clock read   54.0 ns, write  406.4 ns        tree: clock read 2950.8 ns, write 6412.6 ns
base: clock read 1220.8 ns, write 6345.2 ns        tree: clock read 2726.4 ns, write 6727.4 ns
base: clock read  792.5 ns, write 6485.7 ns        tree: clock read 2685.1 ns, write 6935.5 ns
```

The spread (base's clock read from 54 to 1221 ns) shows that most of this is scheduling, not the call.
But the tree never got below about 2 µs per clock read, where base did, so P5.2's direct clock path is
slower as it stands. `/usr/bin/sample` on the tree's bench (`results/sample-tree.txt`) shows why. Of 169
samples in `std::sys::macos::clock_gettime`:
- `put8` took 117. It writes the timespec into Linux's 16 bytes one bounds-checked byte at a time.
- The libSystem call took 49: 35 in `clock_gettime`/`clock_gettime_nsec_np`, and about 4 in the FFI
  adapter's own frame.

So the C FFI adapter is cheap. What costs is the Linux-shaped repacking that `sys::macos` still does for
std's callers. The follow-up is to give `time::clock` a `Timespec` (or the two words) instead of 16 bytes,
or at least to copy with `copy_from_slice`. It isn't done here: the tree was being read by the self-host
build when this was found. The same applies, less sharply, to the 144-byte stat repack in `status()`. The
write path has no repacking, so its difference here is within the noise.

### Self-host

The self-host was run: `tools/selfhost.sh` drives W8.1's `build-stage.sh`. It uses selfbuild from P5.2's tree,
4 processes, `nice -n 10`, and the slot `.buildlock-h`, which selfbuild takes with `--slot` only while it builds.
The 58 crates are W8.1's `tree.crates`, with the paths rewritten to P5.2's tree (`p5-2/tree.crates`).

The two rounds:
- **Stage A.** The native compiler `ed04ae30…` (built on HEAD's std) builds the bootstrap compiler with P5.2's
  std, giving `stageA/bootstrap`.
- **Stage B.** `stageA/bootstrap`, a compiler whose own reads, writes, opens, stats, directory listings and
  clock reads now go straight to libSystem, builds the same 58 crates again, in a fresh store, giving
  `stageB/bootstrap`.

```
build-stage.sh bin/native selfhost/storeA tree.crates selfhost/stageA/bootstrap
stage A: exit 0; ok 58 / 58; ran 174 steps; adopted 0 crates from selfbuild-2; linked: .../selfhost/stageA/bootstrap exit 0 wall 1829 s
         1829,11 real  2171,48 user  105,17 sys    196280320  maximum resident set size
build-stage.sh selfhost/stageA/bootstrap selfhost/storeB tree.crates selfhost/stageB/bootstrap
stage B: exit 0; ok 58 / 58; ran 174 steps; adopted 0 crates from selfbuild-2; linked: .../selfhost/stageB/bootstrap exit 0 wall 1285 s
         1285,15 real  2145,62 user   54,25 sys    197902336  maximum resident set size

shasum -a 256 bin/native selfhost/stageA/bootstrap selfhost/stageB/bootstrap
ed04ae30034c7e63659258f3a38b125de4ca09eb57d2631717e1c19b5360d891  bin/native
a60bbcf8c97f78c7fecda2c4ac486759fccc585367f062d68c940c78784cf92d  stageA/bootstrap
a60bbcf8c97f78c7fecda2c4ac486759fccc585367f062d68c940c78784cf92d  stageB/bootstrap
cmp stageA/bootstrap stageB/bootstrap                  -> same (stageA/bootstrap = stageB/bootstrap)
```

**Two rounds, same bytes: the executable is a fixpoint.**

W8.1's `compare-stores.py storeA storeB` exits 1, with "outputs: 0 same, 174 differ" and "link same". Each
of the 174 per-crate outputs is the same size in both stores. They differ only in their first line,
`rattle HASH STEP`, which names the source hash of the compiler that wrote the output:
- in storeA, `16b96ddcacc02e5e`, the sources ed04ae30 was built from (W8.1's);
- in storeB, `cef64e847e5b73f8`, the sources of this tree (HEAD's generated hash).

`tools/compare-bodies.py`, the same comparison with that first line left out, says:

```
headers (A hash, B hash): [('16b96ddcacc02e5e', 'cef64e847e5b73f8')]
outputs with the header left out: 174 same, 0 differ
```

W8.1 compared two stores written by compilers of the same sources, which is why its stores matched whole.
Here a third round, built by `stageB/bootstrap`, would match storeB whole. It was not run, because it
can't differ: `stageB/bootstrap` is the same file as `stageA/bootstrap`, which wrote storeB.

The walls are long because other agents' builds kept the load average at 14-17. W8.1's stages took
956 s and 759 s.

## Files

- **`patch.diff`**: all of P5.2, against 0458e99d7. The same bytes apply on 67451c706 plus W8.5's patch (see
  the top).
- **`groups/g1.diff` .. `g4.diff`**: the four commit-sized patches, each against the one before.
- **`tests/`**:
  - `io`, `memory`, `time`, `files` and `bench`: the Rattle test programs (`main.rt`), each built on
    core..std plus itself;
  - `trap/`: the trap shim (`trap.c`, `make-trap.sh`);
  - `darwin/`: the check of darwin.rt against the SDK (`darwin-check.c`, `check-darwin.py`);
  - `bench/shim_bench.c`: the C benchmark.
- **`tools/`**:
  - `build-run.sh`, `run-tests.sh` and `trap-run.sh`: build, run and trap;
  - `measure-shim.sh`;
  - `group-diff.py`, which made the patches;
  - `g1-edits.sh`, `g3-edits.sh`, `g4-edits.sh` and `edit.py`: the call-site edits, as they were applied
    (G2's shim edits are in `groups/g2.diff`);
  - `errno-table.c`, which prints the shim's errno map that darwin.rt's table was generated from;
  - `selfhost.sh` with W8.1's `build-stage.sh` and `compare-stores.py`, plus `compare-bodies.py`;
  - `pipeline.sh`, which ran the x86 builds, the bench and the self-host in sequence.

  The scripts name their scratch paths (`/Volumes/StorSSD/rattle/scratch/p5-2`) as they were run.
- **`results/`**:
  - each test's `result` and `shim-calls`, per tree (`base`, `g1`, `g3`, `g4`);
  - the run logs;
  - `darwin-sdk.txt`;
  - the bench outputs and the profile;
  - `selfhost.log` and `compare-A-B.txt`;
  - `tree.crates`.

## Notes

- **Not changed: git state and other agents' scratch.** The tree was made with `git archive`, and every
  build and output is in `scratch/p5-2`.
- **Claims.** The edited files were claimed with `claims.py`, as agent P5.2, task p5-2-darwin, and
  released at the end.
- **Small slips, and how they were caught:**
  - `run-tests.sh` was edited once (`NOLOG`) while an earlier copy of it was still running. That run's
    last line was a syntax error, printed after all four of its builds had finished (it is in
    `results/pipeline.log`).
  - `build-run.sh` first failed on x86 under macOS's bash 3.2, with an empty array under `set -u`. The
    fix was `${mac[@]+...}`, and the builds were rerun.
- **Comment fix after the G4 runs.** One shim comment, about mmap's page rounding, was removed after the
  G4 runs. It is a comment only, and the shim's C tests were run again after it (2342 checks, 0 failed).
