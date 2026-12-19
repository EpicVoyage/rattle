# Rattle on native arm64 macOS

A fork of [anthropics/rattle](https://github.com/anthropics/rattle) (Apache 2.0) that ports Rattle
to build and run natively on Apple Silicon Macs: arm64, Mach-O, macOS. No Docker, no Rosetta, no VM.
Branch `arm64-macos`; `main` is upstream unchanged.

Upstream Rattle builds and runs only on x86-64 Linux: the compiler is itself an x86-64 Linux
program, and everything it emits is x86-64 ELF. This fork changes that part by part, with a small
test program for each step. Proofs are skipped for now (unproved builds), so nothing here carries
Rattle's guarantees yet.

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
| Target `aarch64-macos`, `arm64_encode`, arm64 relocations, Mach-O object writer | written; each tested through a C or Python reference against clang and ld; the Rattle code is not type-checked yet |
| A64 assembler for the compiler (x86-shaped API, `compiler/backend/arm64/assembler`) | written; its C reference passes 216k checks and the x86-shaped lowering 440k sequences against an x86 model in a JIT; the Rattle code passes stage0's front end |
| `rattle/tools/x86-oracle` | expected x86 results and flags from the formal x86 model in AnTT: 4,465 vectors, about 30,000 cases a minute |
| `rattle/tools/arm64-ladder` | 1,403 of Rattle's test programs ordered as a ladder, with a runner that builds, runs and compares them |

## Milestones

| | Goal | Estimate |
|---|---|---|
| M1 | a tiny Rattle program compiled on the Mac by stage0 with `BACKEND=backend-a64` runs natively: exit 42, then hello | **done** (2026-12-18) |
| M2 | the whole stage-1 compiler runs natively; `std` programs through the shim | **done** (2026-12-19): stage0 built all 76 crates of stage 1 into a native arm64 executable in 4 h (8.7 GB peak); it compiles `core` and an app and links them (x86 output until M3). 19 of 23 `std` ladder programs pass natively |
| M3 | the compiler targets `aarch64-macos` (baseline code); stage 1 emits arm64 and rebuilds itself | in progress: the native stage 1 builds all 76 of its own crates with itself in about 10 min (`tools/arm64-port/W6.3`, x86 output), and C calls work on Mach-O (W5.B). The arm64-emitting compiler is being made by Rattle alone (W8.4: the native stage 1 builds it as an x86-64 program, which compiles and links the compiler for arm64 on an x86 machine); then it rebuilds itself natively and must reach a byte-identical fixpoint (wave 8). The stage0 route to it (W6.1) worked up to link and was stopped |
| M4 | the full `rattle` (AnTT linked in) builds itself on the Mac | started: C calls on Mach-O arm64 done (W5.B); what the full CLI and the prover need is being mapped (W9.1) |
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
