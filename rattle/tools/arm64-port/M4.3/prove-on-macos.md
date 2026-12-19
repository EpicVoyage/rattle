## Prove and build on macOS

`rattle-prove` proves a program's crates and builds it in one command, with no Bazel. It runs `rattle`'s own
steps in the order that Bazel's rules run them: for each crate, dependencies first, `interface`,
`contracts`, `theorem` and `typing`, and then one `verdict` for the whole program. It needs `rattle`, the
source tree (`library/`, `logic/`, `bazel/`, `antt/` and `../x86-model`, which the logic is made from),
bash, perl and, on macOS, clang (`xcode-select --install`).

A crate is a folder with `src/lib.rt` or `src/main.rt`, and any `specs/`, `lemmas/` and `proofs/`, as in
`docs/GUIDE.md` ("Setting up a crate"). Name each crate with its dependencies, as for
`rattle build`, dependencies first. `core`, `std` and the other crates of `library/` need not be given:

```sh
rattle-prove --rattle path/to/rattle --source path/to/rattle-tree/rattle \
  --output app mylib=mylib,std app=app,mylib,std
./app
```

The program is the last crate. A crate's dependencies are those that it lists, so a program that uses `std`
lists it, and `std` brings `core`, `alloc` and the others below it. If a crate's folder has a `BUILD.bazel`
with a `rattle_library` or `rattle_binary`, its `needs_type_depth`, `sliced`, `unproved`, `axioms`,
`const_eval` and `large` are used as Bazel uses them. `rattle-prove --help` lists the options.

A step that refuses prints `rattle`'s own message, unchanged, and `rattle-prove` exits with 1. For a
crate with a contract and no `proofs/`:

```
rattle-prove: bare: theorem
error: `next` has goals that proofs/ doesn't answer
 --> /tmp/out/work/low.rt:1:11
...
    answer each goal in proofs/, like this:
...
found 1 error
rattle-prove: the theorem step of bare failed (exit 1)
```

### What is cached where

The cache is `--cache DIR`, else `$RATTLE_PROVE_CACHE`, else `$XDG_CACHE_HOME/rattle-prove`, else
`~/.cache/rattle-prove`. Each entry is named by a hash of everything it is made from, so an edit to the
library or a new `rattle` makes a new entry and never reuses a stale one.

| Path | What | Made from |
|---|---|---|
| `logic-KEY/` | the checked logic (`checked/`), the call table and `logic.hashes` | `rattle`, the 42 libraries of the logic |
| `crates/NAME-KEY/` | a library crate's interface, contracts, theorem and typing, and its arm64 object | `rattle`, the crate's files, the steps' words, its dependencies' entries |
| `darwin-KEY/` | the runtime's C half (`shim.o`, `threads.o`) | `compiler/backend/runtime/darwin/*.c` |

Your own crates' outputs go to `--work DIR` (default `OUTPUT.proofs/`), and are reused there while their
files are unchanged. The first build that uses `std` proves the standard library, which takes long (see
below); every later build reuses it, and proves only your crates.

### Memory and time

The steps run one at a time, each with `--threads` threads (default: one per processor). The largest is
core's `theorem`, which needs about **10.3 GiB** with 16 threads on x86-64 (M4.1), and less with fewer
threads. Measured:

| | first build (proves the library) | later builds |
|---|---|---|
| Mac (M3 Pro, `--threads 4`, a busy machine) | 81 minutes, peak 9.05 GiB | 15 s |
| x86-64 Linux, 8 cores | 24 minutes, peak 11.3 GiB | 27 to 31 s |

With `--threads 4` a Mac with 16 GB should be enough (not tried). The cache takes about 6.8 GiB, most of
it core's and std's theorems and contracts; delete the cache folder to get it back.

### What the result guarantees

- **The proofs are at the level of MIR.** A verdict holds when every crate's theorem checks, the crates link,
  and `main`'s contract follows; it is about the MIR of the program, the meaning that the compiler gives the
  source. Axioms that a crate lists are assumed. A module that a crate lists as `unproved` is proved only as
  far as its other modules use it, and a program that needs the rest gets no verdict. This is the same
  check as under Bazel; the driver only orders the steps.
- **On x86-64 Linux, the executable is the verdict's.** The verdict compiles the MIR that it proved, as
  under Bazel; what that trusts is in upstream's `docs/THREAT_MODEL.md`.
- **On macOS (aarch64), the arm64 code is tested, not proved.** The verdict checks the program and writes the
  MIR that it verified to `OUTPUT.mir`. The executable is then compiled from the same sources by the baseline
  arm64 generator and linked with the runtime's C half. That generator is tested (the arm64 ladder, the
  compiler rebuilding itself byte for byte), but no theorem covers its output, and nothing checks that the
  MIR it compiles is the verdict's. The O3 and quick generators emit only x86-64.
- With `--target x86_64-linux` on a Mac, the proofs and the verdict's check run, but the executable needs a
  `rattle` with x86's assembler; `--mir` writes the verified MIR instead.
