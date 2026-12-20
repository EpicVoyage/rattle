# STDPROOF: std proves again, for aarch64-macos and x86_64-linux

Base: `c45c24890` (branch arm64-macos). `patch.diff` (here) applies with `git apply` to that commit. It has
two parts:

- `library/std/src/sys.rs` and `os.rs`, 46 lines;
- `tools/prove/rattle-prove`, 138 lines: `--feature std/linux-calls` for aarch64-macos, and `--key-source`.

Results, in short:

| what | result |
|---|---|
| std on aarch64-macos at c45c24890 | refused: 86 errors, "uses `std::sys::darwin::openat`, which is foreign and unsafe" |
| std on aarch64-macos with the patch, native | proved; M4.3's example: the verdict holds, `app` exits 42 |
| M4.3's core proofs reused | core, os, access, global, alloc, heap: "proved already" from a copy of `scratch/m4-3/cache-native` |
| three wrong cases on std, aarch64-macos | all refused at their theorem step (exit 1) |
| x86_64-linux with the patch, Modal | `same`, `refusals`, `library` and `recorded` pass, failures: 0; $0.2679 |
| x86_64-linux std interface / codegen-interface | byte-identical, base and patch, and std.object too; P5.3's 15 x86 probe and example binaries are identical |
| aarch64-macos unproved builds | P5.3's 12 probes run as at base (same binaries, byte for byte); std's macOS interface, codegen-interface and object identical; `tests/rattle-mac/run.sh`: 9 of 9 PASS |

## The cause

P5.2 (`f8e938d45`) and P5.3 (`e37fa4bad`) moved std's OS calls on macOS from Linux's `#[system_call]`
intrinsics, which the runtime's C shim answered, to libSystem directly.

- The calls go through 87 `extern "C"` imports:
  - `sys/darwin.rt`: 16;
  - `sys/macos/files.rt`: 28;
  - `net.rt`: 14;
  - `signals.rt`: 5;
  - `identity.rt`: 4;
  - `threads.rt`: 3;
  - `pipes.rt` and `random.rt`: 1 each;
  - `os/darwin/process.rt`: 15.
- None of them has a `requires`.
- The prover's gate refuses them: `lacks_requires` in `compiler/proving/goals/src/callee.rt`, checked by
  `find_uncallable` in `compiler/proving/prover/src/select.rt`.

Run at c45c24890 (run `r0-head`, 533 s):

```
error: a proved function uses `std::sys::darwin::openat`, which is foreign and unsafe
  --> /Volumes/StorSSD/rattle/scratch/stdproof/base/rattle/library/std/src/sys/darwin.rt:39:5
   |
39 |     pub(crate) fn openat(directory: i32, path: *const u8, flags: i32, variadic: (), mode: u32) -> i32;
   |     ^
    declare it in a `.rt` file, with a `requires` that says when it may be called
    mark it `safe` only if it is safe at any arguments, since proofs then assume that
...
found 86 errors
rattle-prove: the theorem step of std failed (exit 1)
```

Of the 86 errors, 30 are in `std::sys::darwin` and 56 in `std::sys::macos::*`. x86_64-linux was never
affected, because there `sys.rs` still picks the Linux layer.

## Why contracts on the imports do not work: they would not give the libSystem layer Linux's standing

I tried the brief's design first: contracts on the `extern "C"` declarations, and the conversion code in
`macos.rt` proved. Four facts stand in the way under the current logic and prover.

1. **The system-call log is the only thing std's contracts speak of.** std has 72 `always io` / `ensures io`
   clauses outside `os/linux.rt`, for example in `fs/file/calls.rt`, `io/filling.rt`, `time/clock.rt` and
   `io/vectored.rt`. They speak of the log of Linux system calls (`specs.linux.Appends`, `Made`, `Gave`,
   `AreFilled` in `specs/System/Linux.antt`).
   - Only a `#[system_call]` step adds to that log. Its meaning comes from the logic's table,
     `logic/linux/signatures/src/Shapes.antt`, through `IsAnswer` and `FitsBuffers` in
     `logic/specs/src/SystemCalls.antt`.
   - A foreign call adds nothing to it. An import with a raw pointer and no starred clause "touches nothing
     there".
   - So an import's contract would have to be about IO to stand for what `read(2)` does, and then point 2
     applies.
2. **Foreign IO contracts are refused.** `refusal()` in `compiler/proving/prover/src/theorem/foreign.rt`
   turns down an import "whose contract is about IO or locks, or takes a level". With no `requires`, an import
   is refused for a different reason: "it is unsafe, and no `requires` says when it may be called".
   - A verdict that takes foreign contracts as axioms is a conditional verdict (`--image`, `hosted.rt`).
   - It exists only for x86_64-linux.
3. **The by-hand proofs step through system calls.** There are 15 files under `library/std/proofs/System/`
   (`Fs`, `Io`, `Vectored`), about 7,000 lines, and they take their steps with `makes_system_call "read"`
   and `performing ... by_intrinsic`. A libSystem call is not such a step.
4. **The experiment.** Run `e1-requires` gives every one of the 87 imports a trivial `requires { ⊤ }`
   (`$S/tools/add-requires.py`, an experiment only, not in the patch), so the gate passes. The theorem step of std
   then fails with `found 277 errors` (2063 s). The 100 top-level error headings are:
   - 43 "no rule proves this statement: this makes or follows a raw pointer": the conversion code itself, in
     `os/darwin/process.rt` (19), `sys/macos.rt` (6), `sys/macos/signals.rt` (6), `net.rt` (5),
     `threads.rt` (4), `files.rt` (2) and `sys/darwin.rt` (1).
   - 29 "expected type `none ≡ some (of_the_host 6 SupportsSystemCalls)`" in the by-hand proofs, at
     `host_calls (fact (of_the_host 6 SupportsSystemCalls) refl)`, across 11 files of
     `proofs/System/Fs`, `Io` and `Vectored`. They are written for a host that makes system calls.
   - 23 "`...` has goals that proofs/ doesn't answer": new functions of the libSystem layer, such as
     `sys-macos-net-address_from_linux`, `sys-darwin-errno` and `os-darwin-process-impl-Child-wait`.
   - 5 "`record {...}` has no field ...", in `proofs/System/Io/Answers.antt` (2) and `Time.antt` (3). There
     the `read` and `clock_gettime` steps have no IO contract to take apart.

Giving the libSystem layer the same standing as Linux's therefore needs new logic. One form is a Darwin host
model: a libSystem table like `Shapes.antt`, with the log events those calls add, and the by-hand proofs
written against it. The other is a verdict that accepts IO axioms on aarch64-macos. Either one is a change
to the prover's design and to roughly 7,000 lines of proofs, far beyond the smallest faithful change.
Contracts added on the imports alone are refused, or they are trusted while meaning nothing to std's
proofs.

## The design: a proved std on aarch64-macos makes Linux's system calls, as before P5.2

The patch adds nothing new to the trusted base.

- **`library/std/src/sys.rs`** picks the Linux layer under
  `#[cfg(any(target_os = "linux", feature = "linux-calls"))]`. It picks `darwin`/`macos` only under
  `all(target_os = "macos", not(feature = "linux-calls"))`. **`os.rs`** does the same for `pub mod darwin`.
  - With the feature, std on aarch64-macos is the same Linux layer that x86_64-linux proves, as it was
    before P5.2. The runtime's shim (`compiler/backend/runtime/darwin/shim.c`, `rattle_linux_call`) answers its
    system calls.
  - The shim is still in the runtime: P5.3 kept it as the path for `std::os::linux`.
- **`tools/prove/rattle-prove`** has `feature_words()`. It adds `--feature std/linux-calls` to std's
  interface, contracts, theorem and object steps, and only when std is a library crate and the target is
  aarch64-macos. Programs above std need no change.
  - The object step gets the same words, so the executable is compiled from the sources the verdict holds for.
  - On x86_64-linux no step's words change, so no x86 key or output changes.
- **Unproved builds are as at c45c24890.** The feature is off unless the driver sets it, so selfbuild,
  `tools/rattle-mac/build.sh`, P5.3's probes and released binaries keep P5.3's direct libSystem layer.
- **`--key-source DIR`** (or `RATTLE_PROVE_KEY_SOURCE`) is a driver option that the reuse of M4.3's cache
  needed.
  - Cache keys hash each step's words, and the words name the source's path.
  - `--key-source` hashes DIR in its place, as `--key-cache` already does for the cache's path.
  - The steps still read the source that was given.
  - With `--key-cache scratch/m4-3/cache-native --key-source scratch/m4-3/tree/rattle`, a copy of M4.3's
    cache served the logic and all six crates below std.

The patch leaves two things out:

- **Proofs of the libSystem layer.** In a proved build that layer is not compiled, so nothing that was proved
  depends on it. The cost is that a proved macOS program runs its calls through the shim (one more C hop and
  a Linux-to-Darwin translation), as every proved macOS program did before P5.2.
- **Bazel.** Its rules are unchanged and were not run. On x86_64-linux nothing changes for them. A Bazel
  proof of std for aarch64-macos, if one is added, would need the same `--feature std/linux-calls`.

## What a proved std trusts, on each target

Both targets trust the same base, which is the brief's "no more" than Linux:

1. **What each Linux system call may write and answer**: its row of `logic/linux/signatures/src/Shapes.antt`.
   This is the same table, trusted in the same way, on x86_64-linux and aarch64-macos.
2. **What carries the call out.**
   - On Linux it is the kernel.
   - On macOS it is the runtime's shim, unproved C like the rest of the runtime, together with libSystem. The
     shim turns each Linux call into libSystem calls, converts structures such as `stat`, `dirent64`,
     `sockaddr` and `timespec`, and maps Darwin's errno to Linux's.
   - Before P5.2, every proved macOS build trusted the shim in exactly this way.

The 87 `extern "C"` declarations of the libSystem layer are **trusted by no proof**: a proved build leaves
them out. Their sources are libSystem's headers in the macOS SDK and the man pages (read(2), openat(2),
posix_spawn(2) and the others).

The table below lists every item of `sys` that a proved std uses. Each row gives the system call it makes,
its contract (its row in `Shapes.antt`) and the shim's handler on macOS.

- On macOS a name's number goes through `RATTLE_LINUX_CALLS` in `shim.h` to `handlers[]` in `shim.c`.
- Only `signalfd4` has no handler. On macOS it answers ENOSYS (-38), which its row allows: `IsAnswer` in
  `logic/specs/src/SystemCalls.antt` allows any error from -1 to -4095 for every `returns_number` row.
- `$S/tools/trusted-list.py` (below: `$S` is `/Volumes/StorSSD/rattle/scratch/stdproof`) generated the table from the patched tree.

The 124 items:

| item of `sys` | system call | the logic's signature (Shapes.antt) | shim on macOS |
|---|---|---|---|
| `intrinsics::close` | `close` | `returns_number [ takes_u32 ] test (some 1)` | 3, `sys_close` |
| `intrinsics::fstat` | `fstat` | `returns_number [ takes_u32, fills_struct 144 ] test (some 1)` | 5, `sys_fstat` |
| `intrinsics::getdents64` | `getdents64` | `returns_number [ takes_u32, fills_items (next_u32 1) true ] test none` | 217, `sys_getdents64` |
| `intrinsics::newfstatat` | `newfstatat` | `returns_number [ takes_u32, sends_string, fills_struct 144, takes_u32 ] test (some 1)` | 262, `sys_newfstatat` |
| `intrinsics::openat` | `openat` | `returns_number [ takes_u32, sends_string, takes_u32, takes_u32 ] test (some 2147483648)` | 257, `sys_openat` |
| `intrinsics::read` | `read` | `returns_number [ takes_u32, fills_bytes ] test none` | 0, `sys_read` |
| `intrinsics::write` | `write` | `returns_number [ takes_u32, sends_bytes ] test none` | 1, `sys_write` |
| `intrinsics::fdatasync` | `fdatasync` | `returns_number [ takes_u32 ] test (some 1)` | 75, `sys_fdatasync` |
| `intrinsics::fsync` | `fsync` | `returns_number [ takes_u32 ] test (some 1)` | 74, `sys_fsync` |
| `intrinsics::ftruncate` | `ftruncate` | `returns_number [ takes_u32, takes_usize ] test (some 1)` | 77, `sys_ftruncate` |
| `intrinsics::lseek` | `lseek` | `returns_word [ takes_u32, takes_usize, takes_u32 ] test` | 8, `sys_lseek` |
| `intrinsics::mkdirat` | `mkdirat` | `returns_number [ takes_u32, sends_string, takes_u32 ] test (some 1)` | 258, `sys_mkdirat` |
| `intrinsics::preadv` | `preadv` | `takes_buffers true at_offset` | 295, `sys_preadv` |
| `intrinsics::preadv2` | `preadv2` | `takes_buffers true with_flags` | 327, `sys_preadv2` |
| `intrinsics::pread64` | `pread64` | `returns_number [ takes_u32, fills_bytes, takes_usize ] test none` | 17, `sys_pread64` |
| `intrinsics::pwritev` | `pwritev` | `takes_buffers false at_offset` | 296, `sys_pwritev` |
| `intrinsics::pwritev2` | `pwritev2` | `takes_buffers false with_flags` | 328, `sys_pwritev2` |
| `intrinsics::pwrite64` | `pwrite64` | `returns_number [ takes_u32, sends_bytes, takes_usize ] test none` | 18, `sys_pwrite64` |
| `intrinsics::readv` | `readv` | `takes_buffers true at_cursor` | 19, `sys_readv` |
| `intrinsics::renameat2` | `renameat2` | `returns_number [ takes_u32, sends_string, takes_u32, sends_string, takes_u32 ] test (some 1)` | 316, `sys_renameat2` |
| `intrinsics::unlinkat` | `unlinkat` | `returns_number [ takes_u32, sends_string, takes_u32 ] test (some 1)` | 263, `sys_unlinkat` |
| `intrinsics::writev` | `writev` | `takes_buffers false at_cursor` | 20, `sys_writev` |
| `os::linux::clock_gettime` | `clock_gettime` | `returns_number [ takes_u32, fills_struct 16 ] test (some 1)` | 228, `sys_clock_gettime` |
| `os::linux::close` | `close` | `returns_number [ takes_u32 ] test (some 1)` | 3, `sys_close` |
| `os::linux::exit_group` | `exit_group` | `stops_program` | 231, `sys_exit_group` |
| `os::linux::fstat` | `fstat` | `returns_number [ takes_u32, fills_struct 144 ] test (some 1)` | 5, `sys_fstat` |
| `os::linux::getdents64` | `getdents64` | `returns_number [ takes_u32, fills_items (next_u32 1) true ] test none` | 217, `sys_getdents64` |
| `os::linux::lstat` | `lstat` | `returns_number [ sends_string, fills_struct 144 ] test (some 1)` | 6, `sys_lstat` |
| `os::linux::newfstatat` | `newfstatat` | `returns_number [ takes_u32, sends_string, fills_struct 144, takes_u32 ] test (some 1)` | 262, `sys_newfstatat` |
| `os::linux::openat` | `openat` | `returns_number [ takes_u32, sends_string, takes_u32, takes_u32 ] test (some 2147483648)` | 257, `sys_openat` |
| `os::linux::read` | `read` | `returns_number [ takes_u32, fills_bytes ] test none` | 0, `sys_read` |
| `os::linux::statx` | `statx` | `returns_number [ takes_u32, sends_string, takes_u32, takes_u32, fills_struct 256 ] test (some 1)` | 332, `sys_statx` |
| `os::linux::write` | `write` | `returns_number [ takes_u32, sends_bytes ] test none` | 1, `sys_write` |
| `os::linux::nanosleep` | `nanosleep` | `returns_number [ sends_items (fixed_size 16), fills_items (fixed_size 16) false ] test (some 1)` | 35, `sys_nanosleep` |
| `os::linux::sched_getaffinity` | `sched_getaffinity` | `returns_number [ takes_u32, fills_items (previous_u32 1) true ] test none` | 204, `sys_sched_getaffinity` |
| `os::linux::accept4` | `accept4` | `returns_number [ takes_u32, fills_items (fixed_size 128) false, updates_size 128, takes_u32 ] test (some 2147483648)` | 288, `sys_accept4` |
| `os::linux::bind` | `bind` | `returns_number [ takes_u32, sends_items (next_u32 1) ] test (some 1)` | 49, `sys_bind` |
| `os::linux::connect` | `connect` | `returns_number [ takes_u32, sends_items (next_u32 1) ] test (some 1)` | 42, `sys_connect` |
| `os::linux::getpeername` | `getpeername` | `returns_number [ takes_u32, fills_items (fixed_size 128) false, updates_size 128 ] test (some 1)` | 52, `sys_getpeername` |
| `os::linux::getsockname` | `getsockname` | `returns_number [ takes_u32, fills_items (fixed_size 128) false, updates_size 128 ] test (some 1)` | 51, `sys_getsockname` |
| `os::linux::getsockopt_broadcast` | `getsockopt_broadcast` | `returns_number [ takes_u32, takes_u32, takes_u32, fills_items (fixed_size 128) false, updates_size 128 ] test (some 1)` | 55, `sys_getsockopt` |
| `os::linux::getsockopt_error` | `getsockopt_error` | `returns_number [ takes_u32, takes_u32, takes_u32, fills_items (fixed_size 128) false, updates_size 128 ] test (some 1)` | 55, `sys_getsockopt` |
| `os::linux::getsockopt_ip_multicast_loop` | `getsockopt_ip_multicast_loop` | `returns_number [ takes_u32, takes_u32, takes_u32, fills_items (fixed_size 128) false, updates_size 128 ] test (some 1)` | 55, `sys_getsockopt` |
| `os::linux::getsockopt_ip_multicast_ttl` | `getsockopt_ip_multicast_ttl` | `returns_number [ takes_u32, takes_u32, takes_u32, fills_items (fixed_size 128) false, updates_size 128 ] test (some 1)` | 55, `sys_getsockopt` |
| `os::linux::getsockopt_ip_ttl` | `getsockopt_ip_ttl` | `returns_number [ takes_u32, takes_u32, takes_u32, fills_items (fixed_size 128) false, updates_size 128 ] test (some 1)` | 55, `sys_getsockopt` |
| `os::linux::getsockopt_ipv6_multicast_loop` | `getsockopt_ipv6_multicast_loop` | `returns_number [ takes_u32, takes_u32, takes_u32, fills_items (fixed_size 128) false, updates_size 128 ] test (some 1)` | 55, `sys_getsockopt` |
| `os::linux::getsockopt_nodelay` | `getsockopt_nodelay` | `returns_number [ takes_u32, takes_u32, takes_u32, fills_items (fixed_size 128) false, updates_size 128 ] test (some 1)` | 55, `sys_getsockopt` |
| `os::linux::getsockopt_rcvtimeo` | `getsockopt_rcvtimeo` | `returns_number [ takes_u32, takes_u32, takes_u32, fills_items (fixed_size 128) false, updates_size 128 ] test (some 1)` | 55, `sys_getsockopt` |
| `os::linux::getsockopt_sndtimeo` | `getsockopt_sndtimeo` | `returns_number [ takes_u32, takes_u32, takes_u32, fills_items (fixed_size 128) false, updates_size 128 ] test (some 1)` | 55, `sys_getsockopt` |
| `os::linux::ioctl_fionbio` | `ioctl_fionbio` | `returns_number [ takes_u32, takes_u32, sends_items (fixed_size 4) ] test (some 1)` | 16, `sys_ioctl` |
| `os::linux::listen` | `listen` | `returns_number [ takes_u32, takes_u32 ] test (some 1)` | 50, `sys_listen` |
| `os::linux::poll` | `poll` | `returns_number [ updates_entries, takes_u32 ] test (some 2147483648)` | 7, `sys_poll` |
| `os::linux::recvfrom` | `recvfrom` | `returns_number [ takes_u32, fills_bytes, takes_u32, fills_items (fixed_size 128) false, updates_size 128 ] test none` | 45, `sys_recvfrom` |
| `os::linux::recvfrom_no_address` | `recvfrom_no_address` | `returns_number [ takes_u32, fills_bytes, takes_u32, takes_usize ] test none` | 45, `sys_recvfrom` |
| `os::linux::sendto` | `sendto` | `returns_number [ takes_u32, sends_bytes, takes_u32, sends_items (next_u32 1) ] test none` | 44, `sys_sendto` |
| `os::linux::setsockopt_broadcast` | `setsockopt_broadcast` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::setsockopt_ip_add_membership` | `setsockopt_ip_add_membership` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::setsockopt_ip_drop_membership` | `setsockopt_ip_drop_membership` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::setsockopt_ip_multicast_loop` | `setsockopt_ip_multicast_loop` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::setsockopt_ip_multicast_ttl` | `setsockopt_ip_multicast_ttl` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::setsockopt_ip_ttl` | `setsockopt_ip_ttl` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::setsockopt_ipv6_add_membership` | `setsockopt_ipv6_add_membership` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::setsockopt_ipv6_drop_membership` | `setsockopt_ipv6_drop_membership` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::setsockopt_ipv6_multicast_loop` | `setsockopt_ipv6_multicast_loop` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::setsockopt_nodelay` | `setsockopt_nodelay` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::setsockopt_rcvtimeo` | `setsockopt_rcvtimeo` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::setsockopt_reuseaddr` | `setsockopt_reuseaddr` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::setsockopt_sndtimeo` | `setsockopt_sndtimeo` | `returns_number [ takes_u32, takes_u32, takes_u32, sends_items (next_u32 1) ] test (some 1)` | 54, `sys_setsockopt` |
| `os::linux::shutdown` | `shutdown` | `returns_number [ takes_u32, takes_u32 ] test (some 1)` | 48, `sys_shutdown` |
| `os::linux::socket` | `socket` | `returns_number [ takes_u32, takes_u32, takes_u32 ] test (some 2147483648)` | 41, `sys_socket` |
| `os::linux::socketpair` | `socketpair` | `returns_number [ takes_u32, takes_u32, takes_u32, fills_struct 8 ] test (some 1)` | 53, `sys_socketpair` |
| `os::linux::pipe2` | `pipe2` | `returns_number [ fills_struct 8, takes_u32 ] test (some 1)` | 293, `sys_pipe2` |
| `os::linux::chdir` | `chdir` | `returns_number [ sends_string ] test (some 1)` | 80, `sys_chdir` |
| `os::linux::getcwd` | `getcwd` | `returns_number [ fills_bytes ] test (some 2147483648)` | 79, `sys_getcwd` |
| `os::linux::getpid` | `getpid` | `returns_number [] test (some 2147483648)` | 39, `sys_getpid` |
| `os::linux::getuid` | `getuid` | `returns_number [] test (some 4294967296)` | 102, `sys_getuid` |
| `io::read` | `read (io::read)` | `returns_number [ takes_u32, fills_bytes ] test none` | 0, `sys_read` |
| `os::linux::rt_sigprocmask_block` | `rt_sigprocmask_block` | `returns_number [ takes_u32, sends_items (fixed_size 8), takes_usize, takes_usize ] test (some 1)` | 14, `sys_rt_sigprocmask` |
| `os::linux::signalfd4` | `signalfd4` | `returns_number [ takes_u32, sends_items (fixed_size 8), takes_usize, takes_u32 ] test (some 2147483648)` | 289: no handler, ENOSYS |
| `os::linux::getrandom` | `getrandom` | `returns_number [ fills_bytes, takes_u32 ] test none` | 318, `sys_getrandom` |
| `os::linux::chmod` | `chmod` | `returns_number [ sends_string, takes_u32 ] test (some 1)` | 90, `sys_chmod` |
| `os::linux::chown` | `chown` | `returns_number [ sends_string, takes_u32, takes_u32 ] test (some 1)` | 92, `sys_chown` |
| `os::linux::copy_file_range` | `copy_file_range` | `returns_word [ takes_u32, updates_struct 8, takes_u32, updates_struct 8, takes_usize, takes_u32 ] test` | 326, `sys_copy_file_range` |
| `os::linux::fchmod` | `fchmod` | `returns_number [ takes_u32, takes_u32 ] test (some 1)` | 91, `sys_fchmod` |
| `os::linux::fchown` | `fchown` | `returns_number [ takes_u32, takes_u32, takes_u32 ] test (some 1)` | 93, `sys_fchown` |
| `os::linux::fcntl_dupfd_cloexec` | `fcntl_dupfd_cloexec` | `returns_number [ takes_u32, takes_u32, takes_u32 ] test (some 2147483648)` | 72, `sys_fcntl` |
| `os::linux::fdatasync` | `fdatasync` | `returns_number [ takes_u32 ] test (some 1)` | 75, `sys_fdatasync` |
| `os::linux::flock` | `flock` | `returns_number [ takes_u32, takes_u32 ] test (some 1)` | 73, `sys_flock` |
| `os::linux::fsync` | `fsync` | `returns_number [ takes_u32 ] test (some 1)` | 74, `sys_fsync` |
| `os::linux::ftruncate` | `ftruncate` | `returns_number [ takes_u32, takes_usize ] test (some 1)` | 77, `sys_ftruncate` |
| `os::linux::ioctl_tcgets` | `ioctl_tcgets` | `returns_number [ takes_u32, takes_u32, fills_struct 36 ] test (some 1)` | 16, `sys_ioctl` |
| `os::linux::lchown` | `lchown` | `returns_number [ sends_string, takes_u32, takes_u32 ] test (some 1)` | 94, `sys_lchown` |
| `os::linux::linkat` | `linkat` | `returns_number [ takes_u32, sends_string, takes_u32, sends_string, takes_u32 ] test (some 1)` | 265, `sys_linkat` |
| `os::linux::lseek` | `lseek` | `returns_word [ takes_u32, takes_usize, takes_u32 ] test` | 8, `sys_lseek` |
| `os::linux::mkdir` | `mkdir` | `returns_number [ sends_string, takes_u32 ] test (some 1)` | 83, `sys_mkdir` |
| `os::linux::pread64` | `pread64` | `returns_number [ takes_u32, fills_bytes, takes_usize ] test none` | 17, `sys_pread64` |
| `os::linux::pwrite64` | `pwrite64` | `returns_number [ takes_u32, sends_bytes, takes_usize ] test none` | 18, `sys_pwrite64` |
| `os::linux::readlink` | `readlink` | `returns_number [ sends_string, fills_items (next_u32 1) true ] test none` | 89, `sys_readlink` |
| `os::linux::rmdir` | `rmdir` | `returns_number [ sends_string ] test (some 1)` | 84, `sys_rmdir` |
| `os::linux::symlink` | `symlink` | `returns_number [ sends_string, sends_string ] test (some 1)` | 88, `sys_symlink` |
| `os::linux::unlinkat` | `unlinkat` | `returns_number [ takes_u32, sends_string, takes_u32 ] test (some 1)` | 263, `sys_unlinkat` |
| `os::linux::utimensat` | `utimensat` | `returns_number [ takes_u32, sends_string, sends_items (fixed_size 32), takes_u32 ] test (some 1)` | 280, `sys_utimensat` |
| `intrinsics::close` | `close` | `returns_number [ takes_u32 ] test (some 1)` | 3, `sys_close` |
| `intrinsics::fstat` | `fstat` | `returns_number [ takes_u32, fills_struct 144 ] test (some 1)` | 5, `sys_fstat` |
| `intrinsics::getdents64` | `getdents64` | `returns_number [ takes_u32, fills_items (next_u32 1) true ] test none` | 217, `sys_getdents64` |
| `intrinsics::newfstatat` | `newfstatat` | `returns_number [ takes_u32, sends_string, fills_struct 144, takes_u32 ] test (some 1)` | 262, `sys_newfstatat` |
| `intrinsics::openat` | `openat` | `returns_number [ takes_u32, sends_string, takes_u32, takes_u32 ] test (some 2147483648)` | 257, `sys_openat` |
| `intrinsics::read` | `read` | `returns_number [ takes_u32, fills_bytes ] test none` | 0, `sys_read` |
| `intrinsics::write` | `write` | `returns_number [ takes_u32, sends_bytes ] test none` | 1, `sys_write` |
| `intrinsics::fdatasync` | `fdatasync` | `returns_number [ takes_u32 ] test (some 1)` | 75, `sys_fdatasync` |
| `intrinsics::fsync` | `fsync` | `returns_number [ takes_u32 ] test (some 1)` | 74, `sys_fsync` |
| `intrinsics::ftruncate` | `ftruncate` | `returns_number [ takes_u32, takes_usize ] test (some 1)` | 77, `sys_ftruncate` |
| `intrinsics::lseek` | `lseek` | `returns_word [ takes_u32, takes_usize, takes_u32 ] test` | 8, `sys_lseek` |
| `intrinsics::mkdirat` | `mkdirat` | `returns_number [ takes_u32, sends_string, takes_u32 ] test (some 1)` | 258, `sys_mkdirat` |
| `intrinsics::preadv` | `preadv` | `takes_buffers true at_offset` | 295, `sys_preadv` |
| `intrinsics::preadv2` | `preadv2` | `takes_buffers true with_flags` | 327, `sys_preadv2` |
| `intrinsics::pread64` | `pread64` | `returns_number [ takes_u32, fills_bytes, takes_usize ] test none` | 17, `sys_pread64` |
| `intrinsics::pwritev` | `pwritev` | `takes_buffers false at_offset` | 296, `sys_pwritev` |
| `intrinsics::pwritev2` | `pwritev2` | `takes_buffers false with_flags` | 328, `sys_pwritev2` |
| `intrinsics::pwrite64` | `pwrite64` | `returns_number [ takes_u32, sends_bytes, takes_usize ] test none` | 18, `sys_pwrite64` |
| `intrinsics::readv` | `readv` | `takes_buffers true at_cursor` | 19, `sys_readv` |
| `intrinsics::renameat2` | `renameat2` | `returns_number [ takes_u32, sends_string, takes_u32, sends_string, takes_u32 ] test (some 1)` | 316, `sys_renameat2` |
| `intrinsics::unlinkat` | `unlinkat` | `returns_number [ takes_u32, sends_string, takes_u32 ] test (some 1)` | 263, `sys_unlinkat` |
| `intrinsics::writev` | `writev` | `takes_buffers false at_cursor` | 20, `sys_writev` |

The libSystem layer's 87 imports. A proved build leaves them out, and an unproved build uses them as at
c45c24890:

| file | imports |
|---|---|
| `sys/darwin.rt` (16) | read write close exit_now clock_gettime clock_gettime_into openat fcntl_get fcntl_set lseek fstat fstatat stat lstat getdirentries64 errno_location |
| `sys/macos/files.rt` (28) | readv writev preadv pwritev pread pwrite darwin_fsync darwin_ftruncate darwin_mkdirat darwin_unlinkat renameat renameatx_np darwin_mkdir darwin_rmdir darwin_symlink darwin_linkat darwin_readlink executable_path darwin_realpath darwin_chmod darwin_fchmod darwin_chown darwin_lchown darwin_fchown darwin_utimensat futimens darwin_flock tcgetattr |
| `sys/macos/identity.rt` (4) | darwin_getpid darwin_getuid darwin_getcwd darwin_chdir |
| `sys/macos/net.rt` (14) | darwin_socket darwin_socketpair darwin_bind darwin_connect darwin_listen darwin_accept darwin_shutdown darwin_getsockname darwin_getpeername darwin_sendto darwin_recvfrom darwin_setsockopt darwin_getsockopt darwin_poll |
| `sys/macos/pipes.rt` (1) | darwin_pipe |
| `sys/macos/random.rt` (1) | getentropy |
| `sys/macos/signals.rt` (5) | kqueue kevent pthread_sigmask sigpending sigwait |
| `sys/macos/threads.rt` (3) | darwin_nanosleep sysctlbyname darwin_getpid |
| `os/darwin/process.rt` (15) | posix_spawnp posix_spawn_file_actions_init posix_spawn_file_actions_destroy posix_spawn_file_actions_adddup2 posix_spawn_file_actions_addinherit_np posix_spawn_file_actions_addopen posix_spawn_file_actions_addchdir_np posix_spawnattr_init posix_spawnattr_destroy posix_spawnattr_setflags posix_spawnattr_setsigdefault posix_spawnattr_setsigmask waitpid kill pipe |

## Proof times

All native runs were on this Mac (Apple silicon), with a copy of `scratch/m4-2/stage2/rattle` (sha256
`5da56f7c9996c94252cd9f5ccade00d9616ee70af63f1884f33bdabcf7bb8e5b`), `--threads 4`, under `nice -n 10`, in
build slot b. Times are the driver's, per step.

| run | crates | result | time |
|---|---|---|---|
| `t1-tree`: patch, cold std | core..heap from M4.3's cache; std; mylib; app | verdict holds, exit 42 | std: interface 13 s, contracts 357 s, theorem 1406 s, typing 16 s; mylib 15 s; app 21 s (verdict 7 s); objects 31 s, link 1 s. About 31 min; max RSS 9.1 GiB |
| `t2-warm`: patch, warm | all below app from the cache | verdict holds, exit 42 | 54.9 s wall |
| `w-bare` | bare on std | refused, theorem of bare | 26.0 s |
| `w-bad` | mylib, bad on std | refused, theorem of bad | 41.2 s |
| `w-wrong` | wrong on std | refused, theorem of wrong | 15.1 s |
| `r0-head`: c45c24890 | std | refused, 86 errors | 532.7 s |
| `e1-requires`: experiment | std | refused, 277 errors | 2063.1 s |
| Modal `s1`: x86_64-linux, patch | M4.3's tests | failures: 0 | 1630.6 s on 8 CPU; std: interface 27 s, contracts 123 s, theorem 406 s, typing 40 s |

`t1-tree`'s `time -l` says 12275 s real. It started at 04:36:32 and waited for the slot until 07:29:47 (see
Notes). Proving took 07:29:47 to 08:01:07.

The verified MIR has sha256 `72fd5b4798071ebf2e6afe4c572dd965e2efa32700cf51ce930b60c0506bc54c` in
`t1-tree`, `t2-warm` and Modal's `library.mir` (x86_64-linux). The two native executables are byte-identical:
`0aa920843e3880a3f30cc8f72162aec92483282766808a25142b3c004bff801c`, a Mach-O arm64 that links only
`/usr/lib/libSystem.B.dylib`.

## Commands and outputs

All scratch lives in `/Volumes/StorSSD/rattle/scratch/stdproof/` (below: `$S`).

- `$S/base` is `git archive c45c24890`.
- `$S/tree` is the same with `patch.diff`'s std part.
- `$S/bin/rattle` is a copy of `scratch/m4-2/stage2/rattle`.
- `$S/cache` is a `cp -Rc` copy of `scratch/m4-3/cache-native`.
- The driver is `$S/tools/rattle-prove-linuxcalls`, which is `patch.diff`'s driver part applied to HEAD's
  `tools/prove/rattle-prove`. `r0-head` and `e1-requires` ran `$S/tools/rattle-prove-keyonly`, the same
  driver with `feature_words` switched off, so they prove HEAD's std as HEAD's driver would.
- Each run is `$S/prove.sh TAG SOURCE TARGET [ARGS]` from `$S/crates`. Its words are in
  `$S/runs/TAG/cmd.txt` and its output in `$S/runs/TAG/err.txt`. It runs:

```
/usr/bin/time -l $S/slot.sh /bin/bash $DRIVER --rattle $S/bin/rattle --source SOURCE \
  --cache $S/cache --key-cache /Volumes/StorSSD/rattle/scratch/m4-3/cache-native \
  --key-source /Volumes/StorSSD/rattle/scratch/m4-3/tree/rattle \
  --threads 4 --verbose --target aarch64-macos ARGS
# slot.sh: until mkdir /Volumes/StorSSD/rattle/.buildlock-b; do sleep 5; done; trap 'rmdir ...' EXIT;
#          TMPDIR=$S/tmp/ nice -n 10 "$@"
```

**The proved example** (`t1-tree`; ARGS `--output $S/runs/t1-tree/app mylib=mylib,std app=app,mylib,std`;
`crates/` holds M4.3's `tools/arm64-port/M4.3/crates`):

```
rattle-prove: core: proved already (/Volumes/StorSSD/rattle/scratch/stdproof/cache/crates/core-59c01b250716eecd574c)
rattle-prove: os: proved already (.../os-3833fb79c93365045998)
rattle-prove: access: proved already (.../access-b7bb58e5607a0564b534)
rattle-prove: global: proved already (.../global-968eeb9edb3c6f70dc58)
rattle-prove: alloc: proved already (.../alloc-210067ef873ab39f8363)
rattle-prove: heap: proved already (.../heap-715399f9998723411bfc)
rattle-prove: std: interface
rattle-prove:   interface of std: 13 s
rattle-prove: std: contracts
rattle-prove:   contracts of std: 357 s
rattle-prove: std: theorem
rattle-prove:   theorem of std: 1406 s
rattle-prove: std: typing
rattle-prove:   typing of std: 16 s
  ... mylib and app: interface, contracts, theorem, typing ...
rattle-prove: app: verdict
rattle-prove:   verdict of app: 7 s
rattle-prove: app: the verdict holds; wrote the MIR that it verified to /Volumes/StorSSD/rattle/scratch/stdproof/runs/t1-tree/app.mir
rattle-prove: runtime: clang shim.c
rattle-prove: runtime: clang threads.c
rattle-prove: std: object
rattle-prove:   object of std: 30 s
  ...
rattle-prove: app: wrote /Volumes/StorSSD/rattle/scratch/stdproof/runs/t1-tree/app, compiled for aarch64-macos by the baseline generator from the sources that the verdict holds for
$ $S/runs/t1-tree/app; echo "exit $?"
exit 42
$ file app; otool -L app
app: Mach-O 64-bit executable arm64
app:
	/usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1359.40.3)
```

The run `t2-warm`, the same again on the warm cache, printed `std: proved already
(.../std-1ad2833a3295cd854c59)`, and its `app` also exits 42.

**The three wrong cases** on std, aarch64-macos. The crates are in `$S/crates`. Each is M4.1's case moved
onto std: `bare` has no proofs, `bad`'s main calls `next(200)`, and `wrong` ensures `result < 5`.

```
# w-bare: --prove-only --work $S/runs/w-bare/work bare=bare,std            -> exit 1
error: `next` has goals that proofs/ doesn't answer
 --> /Volumes/StorSSD/rattle/scratch/stdproof/crates/bare/src/lib.rt:3:1
    goal overflow_add-result, line 3 : (args.n + 1) < (2 ^ 8)
    goal returns, line 3 : ⟦result ≤ 42⟧ where result = args.n + 1
found 1 error
rattle-prove: the theorem step of bare failed (exit 1)

# w-bad: --output $S/runs/w-bad/bad mylib=mylib,std bad=bad,mylib,std      -> exit 1
error: change the statement, or bring in a hypothesis that rules out the values shown — `grind_qf`: the goal does not follow.
 --> /Volumes/StorSSD/rattle/scratch/stdproof/crates/bad/proofs/Lib.antt:5:28
      The hypotheses hold, and the goal fails, where it asks for `next-requires-as-written {𝓁} record {} known.this-call 200`, at `known.this-call.lock_limit` = `4294967296`
found 1 error
rattle-prove: the theorem step of bad failed (exit 1)

# w-wrong: --prove-only --work $S/runs/w-wrong/work wrong=wrong,std        -> exit 1
error: change the statement, or bring in a hypothesis that rules out the values shown — `grind_qf`: the goal does not follow.
 --> /Volumes/StorSSD/rattle/scratch/stdproof/crates/wrong/proofs/Lib.antt:8:22
      The hypotheses hold, and the goal fails, where it asks for `next-ensures-as-written {𝓁} record {} known.this-call known.args.n (known.args.n + 1)`, at `known.args.n` = `4`
found 1 error
rattle-prove: the theorem step of wrong failed (exit 1)
```

These are M4.1's messages, moved to the new crates. M4.1's own three cases, on core and global, were also run
on x86_64-linux (next item) and matched M4.1 byte for byte.

**x86_64-linux on Modal** (M4.1's x86 binary `94eab04d…`, M4.3's `m43_modal.py`, `tests.sh` and `run.sh`).
These are copied to `$S/modal`. The source is the patched tree with the patched driver, in
`$S/up/src.tar.gz`.

```
cd $S/modal && MODAL_PROFILE=rattle M43_UP=$S/up nice -n 10 ./run.sh \
  --tests "same refusals library recorded" --tag s1 --size m --timeout-s 3300
...
CHECK ok: one command proves low and app, and the verdict holds (MIR)
CHECK ok: the second command reuses every step and writes the executable
CHECK ok: the verdict's program exits 42
CHECK ok: all 8 outputs are M4.1's, byte for byte
CHECK ok: bare: refused (exit 1) at its theorem, with M4.1's message byte for byte
CHECK ok: bad: refused (exit 1) at its theorem, with M4.1's message byte for byte
CHECK ok: wrong: refused (exit 1) at its theorem, with M4.1's message byte for byte
CHECK ok: run 1: one command proves the crate graph and builds app
CHECK ok: run 1: app exits 42
CHECK ok: run 2: one command proves the crate graph and builds app
CHECK ok: run 2: app exits 42
CHECK ok: run 2 reuses the logic and the 7 crates of the library
CHECK ok: tests/prover/recorded.sh exits 0
failures: 0
status 0 wall 1630.6 s, estimate $0.2679
```

Modal ran `tests/prover/recorded.sh` with the driver's logic (`upstream-recorded`, 39 s, exit 0). It needs an
x86_64-linux rattle, so it was not run natively. Full outputs are in `$S/results/s1/`. The ledger is
`$S/modal/ledger.tsv`:

```
when	tag	tests	cpu	mem_mib	run_s	local_wall_s	status	dollars
2026-12-20 05:40:44	s1	same refusals library recorded	8.0	24576	1630.6	3088.5	0	0.2679
```

**Unproved builds: x86_64-linux byte identity and aarch64-macos programs.** The script is `$S/chain2.sh`.
Each command ran under `slot.sh`, on `cp -Rc` copies of `scratch/p5-3/store-x86` and `store-base`.
`$S/bin/x86stage1` and `$S/bin/native` are copies of P5.3's compilers.

```
TARGET=x86_64-linux X86=$S/bin/x86stage1 P5.3/tools/probes.sh $S/{base,tree} $S/store-x86-{base,tree} $S/checks/x86-{base,tree} \
  env thread sync tcp udp dns process signal rand io fsmore clock
TARGET=x86_64-linux X86=$S/bin/x86stage1 TESTS=P5.3/examples P5.3/tools/probes.sh ... linecount httpd workers
COMPILER=$S/bin/native P5.3/tools/probes.sh $S/{base,tree} $S/store-mac-{base,tree} $S/checks/mac-{base,tree}
RATTLE_BIN=$S/bin/native RATTLE_LIB=none STORE=$S/store-rattlemac $S/tree/rattle/tests/rattle-mac/run.sh $S/checks/rattle-mac
```

x86_64-linux. std was built from each tree, base key `a303780adc886ac2d3b9` and patched key
`18be8e9af8d454a7423d`. The keys differ only because the source differs. The outputs are identical:

```
6130d706129a564defec31cf0b0676d355f315becd378f4dd947e0db592e96e9  std.interface          (base = patched)
c010608384ec824d4b3d527d972d308f164779bb0974d76c4a8a34582fd1eef1  std.codegen-interface  (base = patched)
970cb87290eda6f88dfaf66a71e3162fb9dadc5caf8d67c927ffb63de84d8a8e  std.object             (base = patched)
$ diff checks/x86-base.log checks/x86-tree.log && echo "x86 probe binaries: all 15 identical"
x86 probe binaries: all 15 identical
```

On Modal, the x86 proof outputs of `same` (M4.1's `low` and `app`) were M4.1's, byte for byte ("all 8 outputs
are M4.1's").

aarch64-macos, the patched tree (`checks/mac-tree.log`; base's is the same line for line, apart from build
times):

```
env: exit 0, 12 lines, built in 39 s; shim calls:
thread: exit 0, 7 lines, built in 7 s; shim calls:
sync: exit 0, 7 lines, built in 4 s; shim calls:
tcp: exit 0, 22 lines, built in 4 s; shim calls:
udp: exit 0, 18 lines, built in 7 s; shim calls:
dns: exit 0, 4 lines, built in 7 s; shim calls:
process: exit 3, 2 lines, built in 5 s; shim calls:
signal: exit 0, 5 lines, built in 9 s; shim calls:
rand: exit 0, 4 lines, built in 6 s; shim calls:
io: exit 0, 9 lines, built in 7 s; shim calls:
fsmore: exit 0, 9 lines, built in 6 s; shim calls:
clock: exit 0, 3 lines, built in 8 s; shim calls:
```

- `process`'s exit status 3 is the one it asks for, as in P5.3's table.
- No probe reached the shim, as at base: an unproved build still uses the libSystem layer.
- All 12 binaries are byte-identical between base and the patch.
- The 12 outputs match except `rand`'s random hash and `clock`'s ns-per-read figures, which differ from run
  to run.
- std's macOS store entry (base `aa7e39a0bfc882b7d9ad`, patched `f5f5b87e3fed659dc053`) has an identical
  `std.interface`, `std.codegen-interface` and `std.object`.

`tests/rattle-mac/run.sh` (exit 0):

```
handles            PASS  status 42 (wanted 42), stdout same, build 44 s
ffi-rust           PASS  status 0 (wanted 0), stdout same, build 57 s
adler2             PASS  status 0 (wanted 0), stdout same, build 16 s
zlib               PASS  status 0 (wanted 0), stdout same, build 18 s
dialect-patterns   PASS  status 0 (wanted 0), stdout same, build 8 s; rustc: agree	rattle status 0, rustc status 0, stdout same (197 bytes)
dialect-boxes      PASS  status 0 (wanted 0), stdout same, build 11 s; rustc: agree	rattle status 0, rustc status 0, stdout same (134 bytes)
dialect-downcasts  PASS  status 0 (wanted 0), stdout same, build 9 s; rustc: agree	rattle status 0, rustc status 0, stdout same (151 bytes)
dialect-moves      PASS  status 0 (wanted 0), stdout same, build 8 s; rustc: agree	rattle status 0, rustc status 0, stdout same (113 bytes)
dialect-objects    PASS  status 0 (wanted 0), stdout same, build 10 s; rustc: agree	rattle status 0, rustc status 0, stdout same (130 bytes)
```

**Not run.**

- Bazel's proofs. No Bazel was used. x86_64-linux was proved with the driver on Modal instead.
- P5.3's ladder matrix (`tools/matrix.sh`, 324 programs). The brief asked for the 12 probes and
  `tests/rattle-mac`.

## Notes

- **Build slot b.** It was held by `/Volumes/StorSSD/rattle/.buildlock-b`, dated 01:04, and no running process
  held it. My run waited behind it from 04:36 to 07:29, and then I removed it with `rmdir`. Every run of mine
  took and released the slot through `slot.sh` (until-mkdir, trap rmdir). I did not touch the fan guard.
- **`tools/rattle-mac/build.sh --prove`** runs the driver and then builds the program separately with
  selfbuild, unproved. Since P5.2 that separate build uses the libSystem layer, so with or without this patch
  its executable is not the code that was proved. It never was: selfbuild is not the baseline generator. The
  driver's own `--output` is the proved executable. build.sh is unchanged. If build.sh should ship the proved
  binary, it should take the driver's output.
- **Claims.** `mod:library/std/src/sys.rs` and `mod:library/std/src/os.rs` are claimed as STDPROOF.
  `mod:tools/prove/rattle-prove` is claimed by CARGO1, so I did not edit it in the clone. Its part of
  `patch.diff` was made from a copy in scratch (`tools/rattle-prove-linuxcalls`) and needs CARGO1's agreement
  before it lands.
- **Modal.** All calls had `MODAL_PROFILE=rattle`. Ledger: one run, `s1`, $0.2679, so $0.27 of the $1 was spent.
- **No git state was changed.**
