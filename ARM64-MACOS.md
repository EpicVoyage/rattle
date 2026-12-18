# Rattle on native arm64 macOS (work in progress)

A fork of [anthropics/rattle](https://github.com/anthropics/rattle) (Apache 2.0) that ports
Rattle to build and run natively on Apple Silicon Macs: arm64, Mach-O, macOS. No Docker, no
Rosetta, no VM. Proofs are skipped for now (unproved builds). Branch `arm64-macos`; `main` is
upstream unchanged.

## Status

| Part | State |
|---|---|
| AnTT on macOS | builds and runs natively; cache via the Mach-O LC_UUID |
| Bootstrap scripts on macOS (`rattle/bootstrap/mac-env.sh`) | stage0 runs with the native antt (x86 output so far) |
| `rattle/bootstrap/backend-a64` | A64 encoder done (217 words match clang); the rest of the backend in progress |
| Linux-over-libSystem shim (`rattle/compiler/backend/runtime/darwin`) | 212 calls, 2359 C checks pass |
| Compiler target `aarch64-macos`, `arm64_encode`, arm64 relocations, Mach-O object writer | written and tested through C/Python references; not type-checked by Rattle yet |
| `rattle/tools/x86-oracle` | expected x86 results from the AnTT x86 model (4465 vectors) |
| `rattle/tools/arm64-ladder` | 1403 test programs ordered as a ladder, with a runner |

First milestone: a tiny Rattle program compiled on the Mac by stage0 with `BACKEND=backend-a64`
that runs natively (exit 42, then hello).

## On a Mac

```sh
brew install bash coreutils findutils gnu-sed grep gawk
(cd antt && cargo build --release -p antt --target-dir ../rattle/build/cargo-mac)
cd rattle && source bootstrap/mac-env.sh   # GNU tools first on PATH, JOBS
```

Rattle is not security audited; see the upstream README.
