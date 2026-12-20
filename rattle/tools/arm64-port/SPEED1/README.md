# SPEED1: three speed changes that leave the outputs the same

Base: f8e938d45 (branch arm64-macos). Work clone: `S=/Volumes/StorSSD/rattle/scratch/speed1`. `base/` there is
`git archive f8e938d45`. `tree/` is a copy with changes 1 and 3. `tree2/` is `tree/` plus change 2.

| file | what | lines added / removed |
|---|---|---|
| `1.diff` | one compiler process per crate for both interface files (selfbuild.py, bootstrap/steps.sh) | +109 / −74 |
| `2.diff` | libSystem's SHA-256 for the Mach-O code signature and UUID | +50 / −2 |
| `3.diff` | Darwin's mmap/madvise numbers in the proved kernel's store | +29 / −5 |
| `patch.diff` | the three together | +188 / −81 |

The diffs are against f8e938d45, for `git apply` at the repository root. On a fresh `git archive f8e938d45`,
`git apply --check -v patch.diff` passes, and the files it writes match the clone byte for byte. (Run it with
`GIT_CEILING_DIRECTORIES` set if the archive lies inside this repository: otherwise git applies nothing and
says nothing.) `scripts/make-diffs.sh` writes the diffs, and `scripts/` holds every script below.
`results/` holds the main outputs.

All builds ran under `nice -n 10` with the build slot `.buildlock-c` (`scripts/slot.sh`: until-mkdir, with
rmdir on exit), using at most 4 processes. Rust builds used `-j 2`. The machine was shared with other jobs and
`quiet.sh` moves processes between performance and efficiency cores, so wall times are noisy. Where it
matters, the instructions retired (from `/usr/bin/time -l`) are given too; they do not depend on the core.

## 1. `interface --codegen-output`: one process for both interface files

### Design

Before, selfbuild.py started three compiler processes per crate: `interface`, `codegen-interface` and
`object`. The first two parse and check the same crate again. The `interface` step can also write the codegen
interface with `--codegen-output FILE` (that option wants the name `.rtc`). bazel/rules.bzl already runs it
that way. Every compiler involved has the option: ed04ae30 (W8.1 stage 2), 6678f0ef (the x86-emitting
stage 1) and stage1b. stage0 is an AnTT script (reference/stage0/stage0.sh) and runs no CLI steps. So no path
needs the old route, and the driver no longer has it.

- **selfbuild.py.** A crate still has three outputs (`STEPS`), each with its own state, store file, record and
  log event. `JOB` maps each output to the process that makes it (`interface` makes both interface files), and
  `FILE` gives its file name in the tmp folder. The scheduler picks (crate, job) pairs. `launch` starts one
  process for the job's outputs that are not stored yet. `finish` moves each output into the store. The first
  output's record gets the process's times, and the other gets 0, so the sums stay right. A failure marks
  every output of the job as failed and keeps the tmp folder once, under the job's name.
  - Keys, `VERSION` (`selfbuild-3`) and the store layout (`crates/NAME/KEY/NAME.{interface,codegen-interface,object}`,
    meta.json, log.jsonl) are unchanged, since the bytes are the same. Each step record has a new `job` field.
  - The `--steps` option is kept and still names outputs: `--steps codegen-interface` alone runs the
    `interface` job and keeps only the `.rtc`.
- **bootstrap/steps.sh `compile`.** It runs one `interface --codegen-output NAME.rtc` per crate and renames
  the `.rtc` to `NAME.codegen-interface`. The object job still starts in the background first.
- **Tests and README.** test/fake-stage1.py handles `--codegen-output`. driver_test.py now expects
  `["interface+codegen-interface"] * 76 + ["object"] * 76` processes. W6.3/README.md describes the two
  processes.

Left unchanged to keep the edit narrow: other scripts that still run `codegen-interface` as its own step
(W8.4/selfbuild.py, a copy; M4.2/build.sh; W9.1/stage2.sh and others). Their outputs are the same bytes, so
mixing the two routes in a store is harmless. The driver's summary line `ran 174 steps` counts outputs, not
processes (116 processes for 58 crates).

### Byte identity

The tree is HEAD's (f8e938d45) with W8.1's crate list (`tree.crates`: W8.1's list with paths changed to the
clone, the same as gen-crates.sh with UNPROVED=1). The sources were generated with
`RATTLE_TARGET=aarch64-macos tools/arm64-port/W8.4/generate.sh` (compiler_source HASH 5e3b42218c71695b). The
compiler is a copy of W8.1's stage 2 (`x0/stage1/bootstrap`, ed04ae30…d891). The tree is not W8.1's, so the
linked executable is not ed04ae30; old and new are compared on the same tree instead.

    scripts/pair.sh t0 $S/x0/stage1/bootstrap $S/tree/rattle $S/tree.crates     # old and new at once, 2 jobs each, --link --mac-link
    python3 tools/arm64-port/W8.1/compare-stores.py $S/t0-old $S/t0-new $S/t0-old.exe/bootstrap $S/t0-new.exe/bootstrap

    link object A 38064f57885c873fccd426963498ae76db609b8bb4d1780b9ca8d8f9be6e9584 t0-old/link/0f2e27ffba3c22bf40d5/bootstrap
    link object B 38064f57885c873fccd426963498ae76db609b8bb4d1780b9ca8d8f9be6e9584 t0-new/link/0f2e27ffba3c22bf40d5/bootstrap
    link object same
    link A 89edd347ce8e3fe9db7d513ee38b19492967af59b940211ced32858a996b9663 .../t0-old.exe/bootstrap
    link B 89edd347ce8e3fe9db7d513ee38b19492967af59b940211ced32858a996b9663 .../t0-new.exe/bootstrap
    link same
    outputs: 174 same, 0 differ, 0 missing

A second pair (t0b) gave the same: 174 same, the link object the same, and t0b-new equal to t0-new.

- **Store compatibility** (results/compat.txt). Both stores have the same 58 keys. The new driver run over a
  copy of the old store ran 0 steps, the old driver over the new store ran 0 steps, and
  `selfbuild.py verify` on t0-new reported `2724 dependency inputs checked, 0 bad`.
- **steps.sh.** `compile` was run on the whole closure (compiler/cli/bootstrap) with HEAD's and with the new
  steps.sh, through `scripts/steps-test.sh`. `scripts/limit.sh` is the RUN_UNDER: it allows 4 processes and
  adds `--target aarch64-macos`, because steps.sh passes no target and the compiler defaults to x86_64-linux.
  The old and new outputs are equal for all 174 files. Against the selfbuild store, 173 of 174 are equal. The
  exception, compiler_source.object, records a relative rather than an absolute source path; that comes from
  how the two scripts name the source and is the same before and after the change.
- **driver_test.py** (W6.3/test, fake compiler, 76 crates): 32 PASS, 0 failed (results/driver_test.txt).

### Times (same tree, same compiler, old and new running at the same time)

| | wall | user + sys (driver's rusage) | CPU summed over the store's records |
|---|---|---|---|
| old, t0 | 272.6 s | 398.8 + 8.6 s | 397.6 s (interface 152.5, codegen-interface 100.0, object 145.1) |
| new, t0 | 179.8 s | 247.7 + 5.9 s | 244.8 s (interface + codegen-interface 110.4, object 134.4) |
| old, t0b | 263.4 s | 405.5 + 8.5 s | |
| new, t0b | 178.5 s | 261.9 + 5.8 s | |

That is about 38% less CPU and about 33% less wall time at 2 jobs. Removing a crate's second parse also
shortens the critical path. From `selfbuild.py plan --metric cpu`:

| | total work | critical path | makespan at 1 / 2 / 4 / 8 jobs |
|---|---|---|---|
| old | 397.6 s | 79.8 s | 397.6 / 198.8 / 113.9 / 82.6 s |
| new | 244.8 s | 62.8 s | 244.8 / 125.3 / 83.0 / 63.7 s |

steps.sh `compile` on the closure, at 4 processes: old 192.7 s wall, 409.5 + 12.7 s CPU; new 140.9 s wall,
285.8 + 8.2 s CPU.

## 2. libSystem's SHA-256 for the Mach-O signature

### Design

`link --executable` hashes every 4 KiB page for the code directory, and the whole list of page hashes for
LC_UUID. Both used `sign::sha256_into`, a plain Rattle SHA-256. The simplest fast option that works on every
macOS host is libSystem's `CC_SHA256` (CommonCrypto). It is always there, the executable already links
libSystem, and on Apple silicon it uses the SHA-2 instructions. Writing ARMv8 SHA code in Rattle would have
needed assembler and ISA-table work, and threads would only spread the slow code over more cores.

- New `macho/sign/digest.rs`, a selector: `#[cfg(target_os = "macos")]` takes `digest/libsystem.rt`, and
  everything else re-exports `super::sha256_into` as `sha256`. That fallback is what x86-64 Linux
  cross-linking uses.
- `digest/libsystem.rt` declares `CC_SHA256` (`#[partial]`, `#[link_name]`). Input over 4 GiB, past
  CC_SHA256's 32-bit length, falls back to `sha256_into`.
- sign.rt: `hash_page` calls `digest::sha256` (and is `#[partial]` because of the foreign call).
  executable.rt: the UUID digest calls `sign::digest::sha256`. The 12-byte requirements blob keeps
  `sha256_into`.

### Byte identity

`c-old` is the compiler built from HEAD's tree (t0-new.exe, 89edd347…, linked by cc). `c-new` is the same
build of tree2 (e5020da8…, which imports `_CC_SHA256`). Each built tree2 into its own store (s2-old, s2-new,
`scripts/two-compilers.sh`), because `link` refuses objects stamped by another compiler.
`P5.1/compare-stamped.py s2-old s2-new`: 174 same past the stamp. The Mach-O object of the link step,
47c6a3e2…, is the same from x0, c-old and c-new.

- **The signature bytes.** `scripts/time-sign.sh` alternates c-old's and c-new's `link --executable` over
  their stores, 4 rounds (results/time-sign-s2.txt). All 8 executables are equal,
  `d662a147474753b91647ddcf3a0a3491a6d983fd7e51c0ab95f610905ae84963`, and `codesign -v -v` reports
  `valid on disk` and `satisfies its Designated Requirement`.
- **Self-reproduction.** This is the current tree's equivalent of 60e6c24d…44c0. E = c-new's
  `--executable` output (d662a147…). E built tree2 into a fresh store, s3 (`ok 58 / 58; ran 174 steps`; s3
  vs s2-new: `174 same past the stamp`, compare-stores `174 same`). E then linked itself with
  `P5.1/link-exec.sh`:

      d662a147474753b91647ddcf3a0a3491a6d983fd7e51c0ab95f610905ae84963  e2/stage1/bootstrap
      d662a147474753b91647ddcf3a0a3491a6d983fd7e51c0ab95f610905ae84963  e3/bootstrap
      FIXPOINT        (cmp equal; codesign -v -v: valid on disk, satisfies its Designated Requirement)

- **P5.1's tests.**
  - test 2: the writer alone (P5.1's `macho-exec` driver, built from HEAD's and from tree2's sign.rt) gives
    the same output as P5.1's `ref/macho_exec.py` (hashlib) on the compiler's link object, in all 10 runs.
    This was run on the compiler only, not on the small apps or the C test.
  - test 3: one flipped byte at 0x4fff of the app gives `tampered exit 137`, `invalid signature (code or
    signature have been modified)`; the original gives `ok exit 42`.
  - test 5: `run-apps.sh` with E and with c-old (app lists adapted to the clone, `.buildlock-c`) gives
    `app exit 42`, `hello exit 0 stdout "hello std"` and `threads exit 42 stdout "threads 49999500000
    159998400000"`, all `ok`. The three executables are byte-equal between the two compilers, and their
    signatures are valid.
  - test 6: the fixpoint above.
- **The x86-64 Linux fallback.** With a copy of the 6678f0ef x86 stage 1, `link` and its 14 dependencies
  were built with `--compile-target x86_64-linux`, from tree and then tree2, into one store
  (`selfbuild.py build --target link`). tree2 reran only link's 3 outputs, and they are byte-equal to tree's:
  interface 4029cfc812f1752b…, codegen-interface 2230229df0cae0af…, object 2dbfb82f613cbc93…. The object has
  no reference to `CC_SHA256`. So the cfg picks the Rattle fallback there, and it compiles to the same code
  as before.

### Times

From `link --executable` over the 58 objects of the compiler (26.3 MB executable), 4 rounds alternating,
results/time-sign-s2.txt:

| | link --executable | of which link to an object | signing and writing the executable |
|---|---|---|---|
| old | 4.36 / 6.08 / 5.31 / 5.35 s, 53.88 G instructions | 34.05 G | ≈ 19.8 G instructions |
| new | 5.17 / 5.21 / 4.99 / 4.15 s, 36.87 G instructions | 34.04 G | ≈ 2.8 G instructions |

The executable writer alone (`scripts/time-writer.sh`: P5.1's macho-exec from HEAD's and from tree2's
sign.rt, built by the same compiler, 5 rounds alternating, results/time-writer.txt):

- old: 4.94–9.95 s wall, 5.9–12.3 s CPU, 20.0 G instructions;
- new: 1.31–2.22 s wall, 1.0–2.0 s CPU, 2.91 G instructions;
- Python reference (hashlib): 1.87 s, 4.72 G instructions.

The work of signing goes down about 7×, and the `--executable` link takes 32% fewer instructions. Its wall
time went from 5.28 s to 4.88 s (mean of 4); the link to an object, which this change does not touch, now
takes most of it.

## 3. Darwin's numbers in the proved kernel's store (antt/kernels/proved/store/src/raw.rs)

### Design

raw.rs passed Linux's numbers to mmap and madvise. On Darwin, `0x4022` means MAP_RESILIENT_MEDIA | MAP_RENAME
| MAP_PRIVATE, with no MAP_ANON, so mmap fails (with fd −1: "Bad file descriptor"). The store reports that as
"the process could not allocate more memory" at the first built-in item. A private `mod os` now holds the
three numbers, one copy per system:

| | Linux (unchanged) | Darwin (SDK sys/mman.h) |
|---|---|---|
| map flags | 0x4022 = MAP_PRIVATE \| MAP_ANONYMOUS \| MAP_NORESERVE | 0x1042 = MAP_PRIVATE \| MAP_ANON \| MAP_NORESERVE |
| large pages | MADV_HUGEPAGE (14) | none: Darwin has no such advice, so the call is skipped |
| giving pages back on reset | MADV_DONTNEED (4) | MADV_FREE (5): Darwin's MADV_DONTNEED keeps the pages |

Nothing reads the given-back pages as zero. Cells are written when a node is made (closed_node writes −3..0),
and under Miri madvise does nothing, so MADV_FREE's "contents undefined" is safe. The cfg is on
`target_os = "macos"`, so every other system keeps Linux's numbers, as before.

### Checks

- **The flags on this Mac** (`scripts/mmap-check.c`, results/mmap-check.txt):

      mmap flags 0x4022 (Linux's MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE): Bad file descriptor
      mmap flags 0x1042 (Darwin's MAP_PRIVATE|MAP_ANON|MAP_NORESERVE): ok
        madvise 14 (Linux MADV_HUGEPAGE): Invalid argument
        madvise 5 (MADV_FREE): ok

- **The store's and the kernel's tests, native** (`scripts/antt-native.sh`; `cargo test -j 2 --offline
  --no-fail-fast -p antt-proved-store -p antt-proved`, pinned nightly-2026-08-15, before = base, after =
  tree):

  | test binary | before (base) | after (tree) |
  |---|---|---|
  | antt-proved tests/far.rs | 0 passed, 8 failed | 8 passed |
  | antt-proved tests/sessions.rs | 0 passed, 6 failed | 6 passed |
  | antt-proved tests/threads.rs | 0 passed, 5 failed | 5 passed |
  | antt-proved-store lib (raw::tests, life::tests) | 1 passed, 11 failed | 11 passed, 1 failed |
  | antt-proved tests/ulimit.rs | 0 passed, 2 failed | 0 passed, 2 failed |

  The 3 tests that still fail on macOS are `heaps_take_what_they_need_and_give_it_back`,
  `a_door_with_no_room_answers_the_limit` and `lists_of_far_variables_that_find_no_room_answer_the_limit`.
  Each one reruns itself under `sh -c "ulimit -v 1048576 && ..."` (then `-d`). Darwin refuses both
  (`ulimit: virtual memory: cannot modify limit: Invalid argument`), so these tests cannot run on macOS at
  all; that has nothing to do with this change. Before the change, every test that maps an arena failed.

  Note on the toolchain: Homebrew's rustc 1.97.1 comes first on this machine's PATH, and cargo picks it up
  even through rustup's cargo. The script therefore sets `RUSTC=~/.cargo/bin/rustc` (the rustup proxy, which
  follows rust-toolchain.toml to nightly-2026-08-15; checked with `rustc -V` in the antt folder) and
  `RUSTC_WRAPPER=`. A first run built with Homebrew's 1.97.1 by mistake gave the same pass/fail pattern.

- **A run with `--kernel proved`.** antt-core refuses `--kernel proved` off Linux
  (crates/antt-core/src/lib.rs: "the proved kernel runs on Linux alone"). Changing that is a separate decision
  and is not part of 3.diff. For this test only, copies `gate-fix` (tree's antt) and `gate-base` (base's
  antt) had that test widened to Linux or macOS. antt's own `lib` (85 modules) was checked into an empty
  cache by `antt check lib`, and each antt-core rechecked the cache:

      lib/antt-project.json: 1 library checked together: 85 module(s), 2178 declaration(s) admitted, 0 not
      gate-fix  --kernel new    libcache: exit 0: passed
      gate-fix  --kernel proved libcache: exit 0: passed
      gate-fix  --kernel both   libcache: exit 0: passed
      gate-base --kernel new    libcache: exit 0: passed
      gate-base --kernel proved libcache: exit 3: antt-core: a built-in text: "Prim.Unit": 8:8: ResourceLimit:
                                the process could not allocate more memory (...)
      gate-base --kernel both   libcache: exit 3: (the same)

  With the fix, `antt-core --kernel proved --show std.Nat.add_comm libcache` reports `85 modules checked`
  and `checked: 6343 items`. In the first build (the one made with Homebrew's rustc), seven core texts also
  passed `--kernel proved`: bench/workload List, GroupoidLaws and UnstableTower, bench heavy-cap, nat-rec and
  memo-shared, and third_party/cubical HLevels (results/antt-core-runs.txt). Base's proved kernel failed the
  same way on List.core.antt (the only one tried with it).

- **Linux unchanged.** The store crate was built for x86_64-unknown-linux-musl (release and dev) in one
  folder, first with HEAD's raw.rs and then with the new one, so that paths and crate hashes match. In the dev
  build, 23 of 30 codegen units are byte-equal. In all 30, the disassembly is equal once LLVM's private
  `.llvm.NNN` name suffixes are taken out (sha256 of the whole listing c207ce3f10b7d5e3 for both, with 6
  `$0x4022` immediates in each). The only data that differs are words 24 larger: the line numbers of panic
  locations below the new `mod os` (`scripts/ar-members.py`, `scripts/word-deltas.py`).

## Notes and what was not done

- Change 3 makes the store work on macOS but does not lift antt-core's "Linux alone" gate (above).
- Change 1: log.jsonl still has one start event per process and one end event per output (3 per crate).
  `store-stats` and `plan` sum correctly, because the codegen-interface record carries 0 time.
- Change 2 was not tested on a Linux host cross-linking for macOS. Only the x86_64-linux build of the link
  crate above shows that the fallback is selected and compiles.
