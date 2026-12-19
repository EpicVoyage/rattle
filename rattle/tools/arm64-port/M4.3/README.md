# M4.3: proved builds without Bazel (`rattle-prove`)

Goal: a user who has `rattle` and the source tree proves and builds their own crates with one command,
with no Bazel, and core's and std's proofs are made once and kept.

The result is `rattle/tools/prove/rattle-prove` (`patch.diff`, one new file of 671 lines, against
`a46483a4d`). It is bash 3.2 (macOS's `/bin/bash`), awk and perl, and it only orders `rattle`'s own
steps. Everything ran on 2026-12-19 and 20: natively on the M3 Pro with M4.2's arm64 `rattle`
(`5da56f7c…8e5b`), and on Modal's x86-64 Linux with M4.1's `rattle` (`94eab04d…187b`).

```sh
rattle-prove --rattle RATTLE --source TREE/rattle --output app mylib=mylib,std app=app,mylib,std
```

## Answer in short

- **It works, on both hosts, in one command.** A contracted library crate on `std` and a program that
  calls it are proved and built by `rattle-prove --output app mylib=mylib,std app=app,mylib,std`, and
  `app` exits **42**: natively on the Mac (an arm64 Mach-O) and on x86-64 Linux (the verdict's ELF).
- **The library is proved once and reused.** The first run proves core, global, os, access, heap, alloc and
  std: 1,415 s on Modal (8 cores), 4,844 s natively on the loaded Mac with 4 threads. The second run reuses
  the logic and all 7 crates and takes **27 to 31 s** on Modal and **15 s** natively, most of it the verdict.
- **The driver reproduces M4.1 byte for byte** (x86-64, M4.1's binary): all 8 outputs of M4.1's crates
  (`low.interface`, `.contracts`, `.theorem`, `.typing`, `app.contracts`, `.theorem`, `.typing` and the
  program `app`, `d0f581b4…`) are M4.1's, and so are core's `contracts`, `theorem` and `typing`
  (`690fa662…`, `c0491bf7…`, `27001659…`, M4.1's d1) made inside the driver's library run.
- **The three wrong cases are refused with M4.1's messages, byte for byte**, on both hosts: no proofs, a
  broken `requires`, a false `ensures` (exit 1, at the theorem).
- **upstream's `tests/prover/recorded.sh` passes** on x86 with the driver's logic (32.9 s). Natively it
  can't: its verdict writes x86-64 code, and the native `rattle` has only the arm64 assembler.
- **The two provers agree where their outputs can be compared.** The arm64-native prover (M4.2) and the
  x86 one (W9.1) write the **same verified MIR** for both programs (`verdict --mir`: `700b402b…` for M4.1's
  crates, `72fd5b47…` for the std program, which the Mac proved for aarch64-macos and Linux for x86_64-linux).
  The step outputs themselves can't be equal: each one names the compiler that wrote it (`rattle
  <compiler_source>` in its header, and antt's `src-HASH.bid-BUILDID`), and carries hashes of records that
  name it too. With those two names masked, the interface is equal and every other output has the same
  length, with 0.5 to 2.3% of its bytes different, in runs that are hashes where I looked (section 2).
- **Cost: $0.71** of the $2 on Modal (3 runs, `ledger.tsv`); every app is stopped.

What it guarantees is in `prove-on-macos.md`: MIR-level proofs; on x86-64 Linux the verdict's own code; on
macOS, arm64 code from the baseline generator, compiled from the same sources, which is tested and not
proved.

Found on the way (not fixed here, none is in the driver's scope):

- The native `rattle` thinks its host is x86-64 Linux: without `--target`, its steps default to
  `x86_64-linux`: `host_target` (`compiler/cli/src/arguments.rt:913`) reads `std::env::consts`, and
  `library/std/src/env.rt:30-32` has `ARCH = "x86_64"` and `OS = "linux"` for every target (P5.2's
  ground). The driver passes `--target` always, from `uname`.
- The native `rattle` (M4.2's) has no `link --executable`: it was linked before P5.1's change reached the
  tree it was built from (`unknown option --executable`). The driver uses it when `rattle --help` lists it,
  and otherwise P3.9's route (`link` writes a Mach-O object; `cc` with shim.o and threads.o; `codesign -v`).
- A verdict writes x86-64 Linux code whatever `--target` says: with `--target aarch64-macos` the native
  verdict refuses the same way (`assembler can't write code for \`x86_64-linux\``), and `verified` is
  `#![targets("x86_64-linux")]`. So the Mac's executable can't be the verdict's yet; that needs a verdict
  backend for aarch64-macos (M5). `--mir` works on both.
- The Modal path in the task (`rattle/modal-venv`) doesn't exist; `run.sh` uses `/Volumes/StorSSD/modal-venv`
  as M4.1 did. Modal's 8-core containers show 24 processors, so the x86 runs had `--threads 24`.

## 1. Design: a script beside the binary, not `rattle build`

**Chosen: (b), an external script, `tools/prove/rattle-prove`.** The CLI is unchanged (no `compiler/cli`
edit, so nothing to merge with P5.2 or M4.2).

What Bazel does for a proved program, read from `bazel/proofs.bzl`, `bazel/rules.bzl`, `bazel/logic.bzl`
and `bazel/BUILD.bazel`, is mostly not compiling. It is:

1. making the logic: the call table from `../x86-model` (`bootstrap/steps.sh`'s `write_call_table`:
   awk, sed and sha256 over 20 files), `logic.hashes` (`bazel/hash_library.sh` over 42 libraries) and
   the 42 `--logic NAME=FOLDER` words from four `logic()` blocks, then one `logic` step;
2. reading each crate's rule: `needs_type_depth`, `sliced`, `unproved`, `axioms`, `const_eval`, `large`, and
   the library's `deps`, with core added unless `uses_core = False`;
3. naming each `.antt` file as `antt_name` does (`specs/X` as `X`, `lemmas/X` as `Lemmas/X`,
   `proofs/Impls*` as `../proofs/Impls*` for contracts);
4. running, per crate and dependencies first, `interface`, `contracts`, `theorem`, `typing` with the
   right `--interface`, `--codegen-interface`, `--contracts`, `--library-crates`, `--max-type-depth`,
   `--sliced`, `--unproved-module` and `--untracked`; and one `verdict` over the theorems in link order;
5. keeping each output, keyed by what it is made from.

Doing that inside `rattle build` (a) would be much more than "not much bigger":

- **No process spawning in Rattle's std** (`library/std` has no `process::Command`), so `build` would run
  the four proof steps of every crate in one process, one after another. core's `theorem` alone peaks at
  10.3 GiB; in one process its memory would have to be given back before std's starts, and a failure in
  one crate's step would end the whole build without the per-step stderr that users read now.
- **Text work that Rattle code would have to do and prove**: the call table (awk and a perl regex with
  `\b`), hashing 42 libraries' files, reading `BUILD.bazel` and `bazel/BUILD.bazel`. The CLI crate is
  `#![total(derives)]` with `#[never_panics]` functions, so each of these needs its contracts and proofs,
  and the prover runs only on the machine whose `rattle` has it; for that code alone I estimate well over
  1,000 lines of Rattle and AnTT, against 670 lines of bash.
- **Testing it** would need a new x86-64 `rattle` (W9.1's route: 209 crates on the native stage 1, the
  musl image, `link --image`; W9.1's round A alone was 12 minutes plus the image) and a new arm64 one
  (M4.2: 7 minutes of crates plus 78 minutes of the image's LTO) for each change. The script runs with
  M4.1's and M4.2's binaries as they are.
- **The words would still have to come from somewhere.** Upstream keeps them in Starlark. A script that
  reads the same files stays in step with upstream; a Rattle copy of `proofs.bzl` would drift.

So (b) is the smallest thing that works, and it is one tool in practice: `rattle-prove` finds `rattle`
beside itself, the way a release would ship them. If upstream later wants (a), this script is its
specification: the exact words of each step are in `rattle-prove --verbose`.

### What it runs (and how that differs from Bazel)

| Step | Words, as `proofs.bzl` gives them |
|---|---|
| `logic` (once per cache) | `--crate-name core --library-crates core`, the 42 libraries of `linux_logic` |
| `interface` | the direct dependencies' `--interface` and `--codegen-interface`, `--codegen-output NAME.rtc` |
| `contracts` | `--library-crates` = the library's crates below and itself if it is one; `--max-type-depth needs_type_depth`; `--interface` of direct dependencies; `--codegen-interface` if `const_eval`; `--contracts` of the library below and of the direct dependencies; `--antt` specs; `--untracked` for the library |
| `theorem` | the same `--contracts` plus its own; `--unproved-module` each; `--antt` proofs; `--sliced` if sliced; 4 threads for a large crate outside the library |
| `typing` | `--contracts` of every crate below; `--sliced` if sliced |
| `verdict` | every crate's theorem, dependencies first: a sliced crate's `theorem`, any other's `typing` |

Choices where Bazel has no single answer, or where Bazel's would cost more:

- **One logic for every step**, `linux_logic` (all 42 libraries), as M4.1 and `tests/prover/*.sh` do.
  Bazel proves a crate with `checked_logic` and gives the verdict `checked_linux_logic`, which adds one
  library. With one checked logic the cache holds one, and checking it takes 14 s on x86 (116 s on the
  loaded Mac).
- **The program goes the library's way** (`contracts`, `theorem` with its own contracts, `typing`), as
  `tests/prover/linking.sh` and M4.1 do. Bazel's binary rule skips its `contracts` and `typing` and gives
  its `theorem` `--spec` files instead. Both are upstream's; this one has one path for every crate, and
  it reproduces M4.1's outputs.
- **Dependencies are the ones listed**, as for `rattle build`, plus core whenever core is below (Bazel adds
  core to every crate but core; a crate whose dependency was built against core needs core's interface:
  `error: a dependency was built against a `core` that this crate isn't given`, run x1). M4.1's `low` names
  no dependency, so it is proved without core, as M4.1 proved it.
- **The user's crates are tracked** (no `--untracked`) unless `--untracked` is given, so a verdict
  refuses a source that changed after its step (`recorded.sh`'s check). The library is untracked, as under
  Bazel (its cache key still has the tree's path, since the words name it).
- **Not done**: a crate's `NAME.tests` (Bazel proves each crate's `#[test]`s too), foreign code (`--image`,
  `cc_deps`), `--bodies` hints for the verdict's optimizer, features and editions of `.rs` crates, and
  running steps of independent crates side by side.

### The cache

`--cache DIR`, else `$RATTLE_PROVE_CACHE`, else `$XDG_CACHE_HOME/rattle-prove`, else `~/.cache/rattle-prove`:

- `logic-KEY/`: `call-table/`, `logic.hashes`, `sets`, `checked/` (the `logic` step's folder), `done`. KEY
  hashes `rattle`'s sha256, the source path and the 42 libraries' hashes.
- `crates/NAME-KEY/`: `NAME.interface`, `.rtc`, `.contracts` with `.below`, `.layouts`, `.records`, `.theorem`,
  `.typing` (and their `.cache` folders, which antt trusts and the driver empties before each step), the
  arm64 object `NAME.rto`, and the stamps `NAME.done` and `NAME.object.done`. KEY hashes `rattle`'s sha256,
  every word of the four steps (with the entry's own folder left out and the thread counts dropped), the
  bytes of every file of the crate's `src/`, `specs/`, `lemmas/`, `proofs/` and `BUILD.bazel`, and the
  dependencies' keys. An edit anywhere below a crate gives it a new key.
- `darwin-KEY/`: `shim.o`, `threads.o` (clang, `-arch arm64 -O2`), keyed by the C sources.

The user's own crates go to `--work DIR` (default `OUTPUT.proofs/`), flat (`NAME.theorem`, ...), with a
`NAME.done` stamp of the same key. A `mkdir` lock (`CACHE/.lock`) keeps two drivers from writing one entry.

Measured sizes: the library's 7 entries are **6.6 GiB** (core 3.3, std 2.9, alloc 0.26; core's theorem
alone is 881 MB and its contracts 518 MB), the checked logic 157 MiB, the C half 100 KiB. There is no
garbage collection: an entry that no longer matches stays until the cache folder is removed.

## 2. Tests

`tests.sh RATTLE OUT TEST...` takes the binary as its argument, so the same file runs natively and on
Modal. `SRC` is the tree's `rattle/` folder, with the driver at `tools/prove/rattle-prove`. Natively it ran
under build slot b (`slot.sh`: `until mkdir .buildlock-b`, `trap rmdir`, `nice -n 10`), with `--threads 4`,
one step at a time; the cold library run under `/usr/bin/time -l`.

```sh
M=/Volumes/StorSSD/rattle/scratch/m4-3        # tree = git archive a46483a4d + patch.diff
# native (M4.2's arm64 rattle, copied to $M/bin/rattle-arm64, sha256 5da56f7c…8e5b)
cd $M/crates && /usr/bin/time -l $M/slot.sh /bin/bash $M/frozen/rattle-prove-1 --rattle $M/bin/rattle-arm64 \
  --source $M/tree/rattle --cache $M/cache-native --threads 4 --verbose --output $M/out-std/app \
  mylib=mylib,std app=app,mylib,std                                   # n0: the library, cold
SRC=$M/tree/rattle CACHE=$M/cache-native2 THREADS=2 bash tests.sh $M/bin/rattle-arm64 $M/results/n1 same refusals
SRC=$M/tree/rattle CACHE=$M/cache-native THREADS=4 $M/slot.sh bash tests.sh $M/bin/rattle-arm64 $M/results/n2 library recorded
# Modal (M4.1's x86-64 rattle, sha256 94eab04d…187b; image: debian_slim + perl, GNU time; 8 cores, 24 GiB)
./run.sh --tests "same refusals library recorded" --tag x1 --size m --timeout-s 3300
./run.sh --tests "same library" --tag x2 --size m --timeout-s 3000
./run.sh --tests "library" --tag x3 --size m --timeout-s 2700
```

The tested driver and the delivered one (`rattle-prove`, `patch.diff`) differ only in what I tidied
after n2: two unused helpers (`has`, `lines`) removed and one error message's wording ("crates" to
"crate"). `bash -n`, `--help` and a usage error ran with the delivered copy; a full rerun (n3) did
not run, because build slot b was held by another agent's job when I tried and I stopped waiting.

`results/` has the small outputs of each (`steps.tsv`: status, wall, max RSS; `TAG.err`: the driver's and
rattle's stderr; `same.compare`, `library.sha256`, `*.mir.sha256`).

### Results

| test | x86-64 Linux, Modal (x1, x2, x3) | arm64 macOS, native (n0, n1, n2) |
|---|---|---|
| `same`: M4.1's `low` and `app`, one command | proved, verdict holds, `app` exits **42**; **8 of 8 outputs byte-identical** to M4.1 (x2; x1 had 7 of 7, its check of `app` read a file that M4.1 kept only as a hash) | proved (`--target x86_64-linux`), verdict holds, verified MIR = x86's (`700b402b…`); the executable refused: `error: this compiler's assembler can't write code for \`x86_64-linux\`` |
| `refusals`: bare, bad, wrong | 3 of 3 exit 1 at the theorem, stderr = M4.1's `*.theorem.err` byte for byte | the same, 3 of 3 |
| `library`, run 1 (cold library) | x2 1,414.6 s, x3 1,416.1 s, peak RSS 11.3 GiB; `app` exits 42 | n0 4,844 s, peak RSS 9.05 GiB; stopped at `mylib` by the core bug below, so n2's run 1 (library cached: the user crates, the objects, link, cc) 81.8 s; `app` (Mach-O arm64) exits 42 |
| `library`, run 2 (warm) | 27.2 s, 30.9 s; "proved already" for the 7 crates and the user's 2; `app` exits 42 | 15.1 s; the same; `app` exits 42 |
| verified MIR of the std program | `72fd5b47…` (x3) | `72fd5b47…` (n2, aarch64-macos) |
| core's proofs | `690fa662…`, `c0491bf7…`, `27001659…` = M4.1's d1 | (aarch64-macos, so not comparable; `core.typing` is the same 7 bytes) |
| `recorded.sh` | exit 0, 32.9 s (x1) | exit 1: its verdict needs x86's assembler |

Step times of the cold library (s; interface, contracts, theorem, typing):

| crate | x86, 8 cores (`--threads 24`) | arm64 native, 4 threads, load 14-15 |
|---|---|---|
| core | 30, 124, 340, 19 | 395, 1,703, 2,164, 10 |
| os, access, global | 1+10+12+2, 0+10+6+2, 1+8+7+2 | 2+7+7+3, 1+6+4+2, 1+5+5+2 |
| alloc, heap | 2+19+29+4, 1+10+19+3 | 2+12+25+3, 1+5+15+2 |
| std | 25, 111, 357, 39 | 15, 78, 345, 17 |
| the logic | 14 s (M4.1) | 116 s |

The native run averaged 1.4 cores of CPU (6,799 s user over 4,844 s wall) on a Mac at load 14 to 15,
so its times say more about the machine's load than about the native prover; std's steps, which ran later,
took about as long as on x86.

### The comparison with M4.1, natively

`same.compare` (n1): `low.interface` is equal once the header's 16-digit source hash is masked (W8.1's
method). The six proof outputs have the same length once `rattle <hash>` and `src-<sha256>.bid-<id>` are
masked (the Mach-O build id is 32 hex digits, the ELF's 40, which is the whole size difference: 5 of them in
`low.contracts` is 40 bytes), and then differ in 618 (`low.contracts`) to 2,987 (`app.typing`) bytes. The
runs I looked at are antt's records of what a step read: hex sha256s in `"read":[...]`, the 8-byte checksums
after `below`, `layouts` and `records`, and lists of 32-byte digests. Those hash files that name their
compiler, so they differ with it. I did not decode the format, so "only hashes differ" is what I saw, not
something I checked everywhere. What carries no compiler's name is equal: the verified MIR, and every
refusal's text.

### The bug that x1 found

x1's `library` failed at the user's crate: `error: a dependency was built against a \`core\` that this
crate isn't given`. `mylib` listed only `std`, so its interface got only std's. Bazel never meets this,
because `rattle_library` and `rattle_binary` add core to every crate's `deps`. The driver now does the
same for a crate that has core below it (x2, x3 and n2 pass). The native cold run n0 had started with the
earlier script (frozen, so that edits couldn't reach a running bash), and stopped at the same place; the
library's cache entries didn't depend on the fix, so n2 reused them.

## Files

| File | What |
|---|---|
| `patch.diff` | against `a46483a4d`: adds `rattle/tools/prove/rattle-prove` (mode 755). `git apply --check` passes on a `git archive` of `a46483a4d` |
| `rattle-prove` | the same script, for reading |
| `prove-on-macos.md` | the "Prove and build on macOS" section, for the integrator |
| `tests.sh RATTLE OUT TEST...` | the tests (`same`, `refusals`, `library`, `recorded`); takes the binary as its argument, so the same file runs natively and on Modal |
| `crates/` | the `library` test's crates: `mylib` (a contract) and `app` (calls it), each with `src/` and `proofs/Lib.antt` |
| `m43_modal.py`, `run.sh` | the Modal app and one run (MODAL_PROFILE=rattle, ledger guard at $1.80, stops its app) |
| `ledger.tsv` | the cost of each Modal run |
| `results/` | the outputs of the runs (small files only) |
