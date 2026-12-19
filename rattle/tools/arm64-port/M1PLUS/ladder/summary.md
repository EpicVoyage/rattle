# Ladder results: /Volumes/StorSSD/rattle/scratch/m1plus/run3

## By rung

| rung | all | PASS | FAIL | TIMEOUT | BUILD-FAIL | BUILD-TIMEOUT | SKIP |
|---|---|---|---|---|---|---|---|
| m2.1 | 230 | 216 | 9 | 1 | 2 | 2 | 0 |
| m2.2 | 372 | 301 | 2 | 0 | 69 | 0 | 0 |
| m2.3 | 73 | 71 | 0 | 0 | 2 | 0 | 0 |
| m2.4 | 16 | 13 | 3 | 0 | 0 | 0 | 0 |
| m2.5 | 23 | 19 | 4 | 0 | 0 | 0 | 0 |
| m2.6 | 123 | 112 | 9 | 1 | 1 | 0 | 0 |
| m2.7 | 89 | 56 | 0 | 0 | 33 | 0 | 0 |
| m2.8 | 25 | 18 | 7 | 0 | 0 | 0 | 0 |
| m2.9 | 85 | 49 | 10 | 0 | 26 | 0 | 0 |
| m3.1 | 204 | 0 | 0 | 0 | 204 | 0 | 0 |
| m3.2 | 7 | 0 | 0 | 0 | 0 | 0 | 7 |
| **all** | 1247 | 855 | 44 | 2 | 337 | 2 | 7 |

## By feature (the catalog's `needs`; a program counts under each it has)

| feature | all | PASS | FAIL | TIMEOUT | BUILD-FAIL | BUILD-TIMEOUT | SKIP |
|---|---|---|---|---|---|---|---|
| (none) | 682 | 465 | 10 | 0 | 207 | 0 | 0 |
| asm | 14 | 14 | 0 | 0 | 0 | 0 | 0 |
| async | 90 | 56 | 0 | 0 | 34 | 0 | 0 |
| atomics | 100 | 50 | 1 | 1 | 48 | 0 | 0 |
| env | 80 | 22 | 2 | 0 | 52 | 0 | 4 |
| ffi | 59 | 18 | 10 | 0 | 24 | 0 | 7 |
| floats | 162 | 100 | 4 | 0 | 58 | 0 | 0 |
| fs | 77 | 22 | 5 | 0 | 50 | 0 | 0 |
| linux | 12 | 5 | 7 | 0 | 0 | 0 | 0 |
| net | 19 | 14 | 5 | 0 | 0 | 0 | 0 |
| panics | 47 | 39 | 5 | 0 | 3 | 0 | 0 |
| processor | 4 | 4 | 0 | 0 | 0 | 0 | 0 |
| signals | 13 | 6 | 2 | 0 | 5 | 0 | 0 |
| simd | 71 | 18 | 0 | 0 | 53 | 0 | 0 |
| stdin | 10 | 7 | 3 | 0 | 0 | 0 | 0 |
| threads | 131 | 102 | 12 | 1 | 9 | 0 | 7 |
| tls | 49 | 46 | 0 | 0 | 3 | 0 | 0 |
| wide_int | 111 | 51 | 0 | 0 | 58 | 2 | 0 |
| **all** | 1247 | 855 | 44 | 2 | 337 | 2 | 7 |

## Causes of the programs that did not pass

| class | cause | programs |
|---|---|---|
| x86-only | crate supports only x86_64-linux | 204 |
| stage0-only | reference/tests are stage 0's (run.sh builds them with stage0.sh); the compiler refuses helper `declared` (`add<level l>`) | 105 |
| macos | ulimit beyond macOS's limits (stack hard limit 64 MiB; no RLIMIT_AS) | 25 |
| harness | FFI: the hook links no foreign code - neither cc_deps nor the `shims` step's generated Rust (bazel/foreign.bzl compile_shims), so ld misses _rattle_shim_*/C symbols | 22 |
| harness | the catalog/hook carries no crate_features, crate_env, crate_edition, debug_assertions or cc_deps (Bazel's --cfg feature, --env, --edition, the test's own C objects), so the build differs from Bazel's | 4 |
| compiler-a64 | Mach-O object writer: a section with relocations must stay under 2 GiB (link/src/macho/object.rt:69, format.rt:83); the message (cli/src/messages.rt:106) names MAX_IMAGE_BYTES instead | 3 |
| shim | shim: signalfd4 is not given (shim.c:77 `N signalfd4`), so Signals::new fails | 2 |
| compiler-a64 | the A64 FFI adapter caps a frame and each side's stack arguments at 1 GiB (abi/ffi/adapters/src/code.rt:520 MAX_FRAME_BYTES, checked at :607) so offsets fit 32 bits; x86 allows MAX_TYPE_BYTES. The test passes 2.2 GB by value (manual; also needs -s unlimited) | 1 |
| harness | its input and output come from a genrule, which the catalog doesn't run | 1 |
| harness | reads library/std/tests/system/ls/listed from the workspace root (Bazel's runfiles); the ladder runs it in a scratch folder (ladder.pl:234) | 1 |
| harness | the catalog drops crate `released`'s debug_assertions = False, so its debug_assert! fires | 1 |
| load | slow under load: no exit in 60 s at load ~15 on the efficiency cores; passed on rerun with -t 600 (7.65 s) | 1 |
| load | slow under load: no exit in 60 s at load ~15 on the efficiency cores; passed on rerun with -t 600 (7.81 s) | 1 |
| macos | /dev/null's device number: Linux 1:3 (259), macOS 3:2 (770, which the shim encodes rightly) | 1 |
| macos | APFS refuses a file name that is not UTF-8 (b"\xff", tree.rt:39): EILSEQ (84) | 1 |
| macos | IPv4 multicast from a socket bound to 127.0.0.1: macOS's sendto to 239.1.2.3 gives EADDRNOTAVAIL (checked in C, before and after the join; Linux sends it over lo), so group_v4() fails | 1 |
| macos | Linux-only TCP options (TCP_QUICKACK 12, TCP_USER_TIMEOUT 18, TCP_RTO_MAX_MS 44, TCP_RTO_MIN_US 45, TCP_INFO 11): the shim answers ENOPROTOOPT (-92) | 1 |
| macos | shim: tee and splice are not given (shim.c:44 `N splice tee`), status 1 = moves_between_pipes; the test asks for Linux's raw calls, which macOS has no counterpart of | 1 |
| port-link | image larger than the room below dyld's shared region | 1 |
| shim | is_dense() is false: the heap's 512 KiB parts are not mostly adjacent. Linux's mmap hands out neighbouring regions top-down, macOS's doesn't (not traced further; a shim mmap hint could match it) | 1 |
| shim | shim: nanosleep(NULL, NULL) dereferences the null pointer (shim.c:1607 memcpy) where Linux gives EFAULT; SIGSEGV after `hi` | 1 |
| shim | shim: pwritev2 with RWF_APPEND is refused (shim.c:598, flags beyond HIPRI|DSYNC|SYNC give EOPNOTSUPP) | 1 |
| shim | shim: readv/writev (and preadv/pwritev/...2) with 0 buffers; Linux returns 0, macOS gives EINVAL (runtime/darwin/shim.c:564 vector_count passes 0 on) | 1 |
| shim | shim: recvmsg/sendmsg with 0 buffers; Linux takes it, macOS gives EMSGSIZE (checked: recvmsg(0 iov, MSG_DONTWAIT) = -1 errno 40), so has_nothing() sees no EAGAIN | 1 |
| shim | socket options: a boolean option set to 1 reads back 512 (macOS's getsockopt gives the flag bit, SO_REUSEPORT 0x200; the shim should give 0/1), and Linux's defaults differ (buffer sizes, 9 vs 8, 64 vs 65535) | 1 |
| too-large | manual test (BUILD.bazel: over 2 GiB of code, run only when named): interface 1151 s + codegen-interface 1093 s, object unfinished at the 3600 s build limit (load ~15); its __text would also pass the Mach-O object's 2 GiB section limit, as large_data | 1 |
| too-large | manual test (BUILD.bazel: over 2 GiB of code, run only when named): unfinished at the 3600 s build limit (load ~15); its __text would also pass the Mach-O object's 2 GiB section limit, as large_data | 1 |

## The programs that did not pass, by class

| class | programs |
|---|---|
| x86-only | 204 |
| stage0-only | 105 |
| macos | 30 |
| harness | 29 |
| shim | 8 |
| compiler-a64 | 4 |
| too-large | 2 |
| load | 2 |
| port-link | 1 |

## By feature and class (programs that did not pass)

| feature | compiler-a64 | harness | load | macos | port-link | shim | stage0-only | too-large | x86-only |
|---|---|---|---|---|---|---|---|---|---|
| (none) | 2 | 3 | 0 | 8 | 1 | 0 | 66 | 0 | 137 |
| async | 0 | 0 | 0 | 0 | 0 | 0 | 33 | 0 | 1 |
| atomics | 0 | 1 | 1 | 1 | 0 | 0 | 1 | 0 | 46 |
| env | 0 | 2 | 0 | 2 | 0 | 0 | 0 | 0 | 50 |
| ffi | 2 | 23 | 0 | 9 | 0 | 0 | 0 | 0 | 0 |
| floats | 0 | 7 | 0 | 2 | 0 | 1 | 2 | 0 | 50 |
| fs | 0 | 1 | 0 | 3 | 0 | 1 | 0 | 0 | 50 |
| linux | 0 | 0 | 0 | 3 | 0 | 4 | 0 | 0 | 0 |
| net | 0 | 0 | 0 | 3 | 0 | 2 | 0 | 0 | 0 |
| panics | 0 | 4 | 0 | 4 | 0 | 0 | 0 | 0 | 0 |
| signals | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 5 |
| simd | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 51 |
| stdin | 0 | 1 | 0 | 0 | 0 | 2 | 0 | 0 | 0 |
| threads | 1 | 6 | 1 | 9 | 0 | 2 | 1 | 0 | 2 |
| tls | 0 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| wide_int | 0 | 1 | 0 | 0 | 0 | 0 | 1 | 2 | 56 |

## Build times (programs that built; hook wall time: selfbuild, link, Mac link)

| rung | programs | median s | max s | sum s |
|---|---|---|---|---|
| m2.1 | 226 | 31.0 | 95.7 | 7260 |
| m2.2 | 303 | 33.4 | 139.0 | 9844 |
| m2.3 | 71 | 23.7 | 41.3 | 1745 |
| m2.4 | 16 | 25.9 | 36.6 | 417 |
| m2.5 | 23 | 23.6 | 424.8 | 955 |
| m2.6 | 122 | 23.4 | 423.9 | 3202 |
| m2.7 | 56 | 17.6 | 42.9 | 1087 |
| m2.8 | 25 | 20.9 | 37.3 | 534 |
| m2.9 | 59 | 24.5 | 75.0 | 1544 |

All builds, failed ones included: 1240, sum 35885 s, median 24.4 s, max 3600.9 s.
