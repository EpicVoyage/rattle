# Rattle on native arm64 macOS

A fork of [anthropics/rattle](https://github.com/anthropics/rattle) (Apache 2.0) that ports Rattle
to Apple Silicon Macs: arm64, Mach-O, macOS. No Docker, no Rosetta, no VM. Branch `arm64-macos`;
`main` is upstream unchanged.

Upstream Rattle builds and runs only on x86-64 Linux. On this branch, **Rattle compiles itself on a
Mac into a native arm64 compiler, and that compiler reproduces itself exactly.**

## Results (2026-12-19)

| What | Measured | Where |
|---|---|---|
| Self-hosting fixpoint | stage 1b = stage 2 = stage 3, byte for byte: 174 crate outputs, the linked object and the signed executable (`ed04ae30…d891`) | `tools/arm64-port/W8.1` |
| Host independence | stage 1b, cross-built on x86-64 Linux, equals stage 2, built natively on the Mac | `W8.1` |
| Diverse double-compiling | the arm64-emitting compiler built by stage0 (the AnTT reference) and by Rattle: 174 of 174 outputs identical | `W8.4` |
| Self-build time | 58 crates, 174 steps, natively in 13-16 min on an M3 Pro, under 0.7 GB | `W8.1` |
| Against the reference route | stage0, the reference route, needed about 4 h and 8.7 GB to build the 76-crate stage 1 | `W6.1`, M2 |
| The full toolchain | all 209 crates of the full `rattle` (prover, O3 and quick generators) build on the Mac; 210 against the arm64 assembler | `W9.1` |
| Programs | `std` programs run natively (`hello std`); a ladder test program builds in 7-9 s | `W8.5`, `W8.2` |
| Prebuilt | release [`stage1b-arm64-macos-2026-12-19`](https://github.com/punnerud/rattle/releases/tag/stage1b-arm64-macos-2026-12-19), sha256-checked | |

What this does **not** give yet, so that nothing above is read as more than it is:

- **No proofs for arm64 code.** Rattle's backend proofs are about x86-64. The arm64 path is tested
  (C references against clang and ld, an x86 model in a JIT, Rattle's own test programs, and the
  self-build itself), not proved. Programs built here are unproved builds without Rattle's
  end-to-end guarantee (milestone M7).
- **No prover on the Mac yet.** The full `rattle` compiles here, but it has not been linked and
  run natively, so `theorem` and `verdict` do not run on the Mac (milestone M4, in progress).
- **Linux system calls through a shim.** `std` still makes Linux system calls, which a C shim
  answers over libSystem, and programs link through the system `cc`.

## One build for Apple M1 and newer

One version of the port runs on every Apple Silicon Mac. Its baseline is **Apple M1**: ARMv8.4-A
plus the ARMv8.5 parts that M1 has (no BTI), FP and AdvSIMD (128-bit NEON), LSE, LSE2, LRCPC,
LRCPC2, FlagM, FlagM2, DotProd, RDM, FP16, FHM, FCMA, JSCVT, FRINTTS, CRC32 and the AES, PMULL and
SHA1/2/3/512 crypto extensions. That is LLVM's and Apple clang's `apple-m1`.

The rules:
- **Nothing outside that set.** No code that Rattle writes, and no C that it links, uses an
  instruction outside it: no SVE or SVE2, no SME, BF16, I8MM, BTI, MTE, WFxT, CSSC, and nothing that
  only M2 or later have.
- **Enforced in two places.**
  - The A64 encoders can only produce M1 encodings (the audit in tools/arm64-port/M1PLUS/README.md, 1.2). A new
    encoder function must name its feature in its doc comment, and it must be in the set.
  - `tools/arm64-port/M1PLUS/isa-check.py` checks the code ranges of the compiler and of every
    program built in CI. The `arm64-m1` workflow runs the compiler and those programs on GitHub's
    M1 runners.
- **The C half** (`runtime/darwin/shim.c`, `threads.c`) is compiled for `apple-m1`. That is clang's
  default for `-arch arm64`, and it should be pinned with `-mcpu=apple-m1`.
- **The deployment target** stays macOS 13 (`MACOSX_DEPLOYMENT_TARGET=13.0`).

**Faster paths for newer chips.**
- **Now: none.** There is one code path. No per-chip build, `--processor` value or fat binary.
- **Later, only by runtime detection, and only with an overwhelming, measured gain.** That means a
  whole-kernel gain that M1's NEON cannot reach, measured on real programs (section 4 of
  tools/arm64-port/M1PLUS/README.md).
- **How such a path is built.**
  - The M1 path stays, and it is the reference. The fast path is chosen at run time from
    `sysctlbyname("hw.optional.arm.FEAT_...")`, read once at start-up into a static.
  - It is never chosen by build flags, by the chip's name, or by `hw.cpufamily`.
  - It follows the pattern of x86's `asm fn` with `--processor`: the function's body is the M1
    path, and the machine code is the fast one. The choice is made at run time, not at build time.
  - Both paths must give bit-identical results. Tests run both on the same inputs: the M1 path on
    every runner, the fast path where the feature exists.
  - Streaming-mode code (SME) must also be a leaf region entered and left by the runtime
    (`smstart`/`smstop`). It must save and restore what the AAPCS64 SME rules require, and no
    NEON may run inside it.
- **A path that cannot be tested on an M1 runner** (all of them, today) needs a runner with that chip
  before it is merged. This is the cost that the gain has to beat.

## How

- **Stage 0/1 on the Mac.** AnTT, the proof checker in Rust, builds natively. The bootstrap runs
  the reference compiler in AnTT, so a new AnTT backend for A64 and Mach-O
  (`rattle/bootstrap/backend-a64`) lets stage 1 produce native programs without any x86 machine.
- **The compiler's own backend.** All three code generators (baseline, quick, O3) emit through one
  x86-shaped instruction layer (`compiler/backend/x86/assembler`). An A64 assembler with the same
  API (`compiler/backend/arm64/assembler`) lowers each instruction to A64, so the generators can stay
  as they are at first. Flags are tracked to match x86 semantics.
- **The OS.** Rattle's standard library makes Linux system calls. A C shim
  (`compiler/backend/runtime/darwin/shim.c`) answers them over libSystem with Linux numbers, flags,
  errno values and struct layouts, so `std` stays unchanged for now.
- **Linking.** Rattle writes Mach-O relocatable objects, and Apple's `ld` links them with libSystem
  and signs the result.

## Status

| Part | State |
|---|---|
| AnTT on macOS | builds and runs natively; its cache reads the build id from Mach-O LC_UUID |
| Bootstrap scripts (`rattle/bootstrap/mac-env.sh`, `stage0-cache.sh`) | stage0 runs on the Mac with the native AnTT: core plus a tiny app in 7 min, 55 s on a cached base (x86 output so far) |
| `rattle/bootstrap/backend-a64` | **M1 reached**: stage0 compiles Rattle programs on the Mac to signed arm64 Mach-O that run natively (exit code, a 9-argument call and recursion, hello through a system call). Floats and atomics done (202 harness cases). `std` programs run natively: `println!`, a `Vec`, an exit code |
| Linux-over-libSystem shim | 212 Linux calls; 2,359 C checks pass, also under ASan and UBSan |
| Target `aarch64-macos`, `arm64_encode`, arm64 relocations, Mach-O object writer | done: compiled by the native compiler and used by every arm64 build here; tested against clang and ld; Mach-O fixes for recipe relocations (W6.1, W8.4) |
| A64 assembler for the compiler (x86-shaped API, `compiler/backend/arm64/assembler`) | done: the compiler's own arm64 code comes from it; its C reference passes 216k checks and the x86-shaped lowering 440k sequences against an x86 model in a JIT; the table runtime keeps a virtual x86 stack on A64 (W8.5) |
| `rattle/tools/x86-oracle` | expected x86 results and flags from the formal x86 model in AnTT: 4,465 vectors, about 30,000 cases a minute |
| `rattle/tools/arm64-ladder` | 1,403 of Rattle's test programs ordered as a ladder, with a runner that builds, runs and compares them |

## Milestones

| | Goal | Estimate |
|---|---|---|
| M1 | a tiny Rattle program compiled on the Mac by stage0 with `BACKEND=backend-a64` runs natively: exit 42, then hello | **done** (2026-12-18) |
| M2 | the whole stage-1 compiler runs natively; `std` programs through the shim | **done** (2026-12-19): stage0 built all 76 crates of stage 1 into a native arm64 executable in 4 h (8.7 GB peak); it compiles `core` and an app and links them (x86 output until M3). 19 of 23 `std` ladder programs pass natively |
| M3 | the compiler targets `aarch64-macos` (baseline code); stage 1 emits arm64 and rebuilds itself | **done** (2026-12-19): the arm64-emitting compiler, built by Rattle alone (W8.4/W8.5: the native stage 1 built it as an x86-64 program, which compiled it for arm64), rebuilds itself natively to a byte-for-byte fixpoint, stage 1b = stage 2 = stage 3 (`tools/arm64-port/W8.1`); release `stage1b-arm64-macos-2026-12-19` |
| M4 | the full `rattle` (AnTT linked in) builds itself on the Mac | in progress: all 209 crates of the full CLI build on the Mac (W9.1), also against the A64 assembler; next: build them for aarch64-macos with the native compiler, link with the AnTT image, drive the proof steps |
| M5 | dev-speed code (quick) on arm64 | later |
| M6, M7 | O3 and proofs for arm64 | later |

The estimates are rough. The build times measured so far are much shorter than first assumed.

## On a Mac

```sh
brew install bash coreutils findutils gnu-sed grep gawk
(cd antt && cargo build --release -p antt --target-dir ../rattle/build/cargo-mac)
cd rattle && source bootstrap/mac-env.sh   # GNU tools first on PATH, JOBS
```

A program on `core`, compiled by stage0 into a native arm64 executable:

```sh
cat > /tmp/t1.crates <<EOT
core $PWD/library/core/src/lib.rt
app /path/to/main.rt core
EOT
BACKEND=backend-a64 reference/stage0/stage0.sh --unproved /tmp/t1.crates t1
./t1; echo $?
```

The programs need macOS 13 or later on Apple silicon (mac-env.sh sets
`MACOSX_DEPLOYMENT_TARGET=13.0`). Building works with Xcode 16 (macOS 15) and Xcode 26; with
Xcode 16, `link.sh` falls back to `-ld_classic`, as its ld writes a broken `__PAGEZERO` for the
pinned segments. CI (`.github/workflows/arm64-macos.yml`) builds and runs on GitHub's arm64 Macs.

The first run takes about 7 minutes; with `bootstrap/stage0-cache.sh` and a cached base, about a
minute.

`tools/arm64-port/` has the reference tests and notes of each work package, and
`tools/arm64-ladder/run.sh` runs the test ladder against a compiler command.

Rattle is not security audited, and this port adds unverified code on top. Do not use it for
anything that matters; see the upstream README.
