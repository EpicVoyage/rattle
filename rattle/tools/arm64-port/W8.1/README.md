# W8.1 = P3.11: stage 1b builds itself natively on the Mac; the fixpoint

Everything here ran on the M3 Pro (macOS 26, arm64), natively: no Docker, no Rosetta, no VM, no x86
emulation, no stage0. Paths are under `/Volumes/StorSSD/rattle/scratch/w8-W8.1/` unless they are absolute.

## Result

**Rattle built by Rattle's own arm64 backend rebuilds itself on the Mac, byte for byte.**

| binary | made by | where | sha256 (executable) | sha256 (linked object) |
|---|---|---|---|---|
| `stage1b/bootstrap` (copy of W8.5's `w85/native5/bootstrap`) | C2d (x86-64 ELF) | Modal, x86-64 Linux, 162 s | `ed04ae30034c7e63659258f3a38b125de4ca09eb57d2631717e1c19b5360d891` | `3c5ab6f745d73fea1bf33c919af05f5b466cabb042b1c0418e8a1ab095a7a0c5` |
| `stage2/bootstrap` | stage 1b | this Mac, native | `ed04ae30034c7e63659258f3a38b125de4ca09eb57d2631717e1c19b5360d891` | `3c5ab6f745d73fea1bf33c919af05f5b466cabb042b1c0418e8a1ab095a7a0c5` |
| `stage3/bootstrap` | stage 2 | this Mac, native | `ed04ae30034c7e63659258f3a38b125de4ca09eb57d2631717e1c19b5360d891` | `3c5ab6f745d73fea1bf33c919af05f5b466cabb042b1c0418e8a1ab095a7a0c5` |

(`sha256.txt` is the `shasum` run.) stage 2 = stage 3, every one of the 174 crate outputs and the linked
object and the signed executable. And stage 2 = stage 1b: the x86-64-hosted cross build and the
arm64-hosted native build give the same bytes, so no difference from the host was found at all (see
"Against stage 1b" for the one place where the host *path* shows, and why it does not reach the binary).

No crash and no wrong result was met, so step (4) found no bug to fix in the compiler's arm64 path, and
`patch.diff` has no compiler change of mine: it is W8.5's `patch.diff` (the tree) plus the `--mac-link`
option of `selfbuild.py`.

## The tree

`tree/` = `git archive HEAD` (cfb560c11c9b8d6e07a145a2bce80f0fa4a27ec6), then `git apply
tools/arm64-port/W8.5/patch.diff` (run with `GIT_CEILING_DIRECTORIES` set to the scratch folder: without
it, `git apply` inside `scratch/` finds the main repository, treats the folder as a subdirectory of it,
silently skips every path outside it and still exits 0; nothing in the repository was touched, `git status`
checked), `build/cargo-mac` linked, then `RATTLE_TARGET=aarch64-macos tools/arm64-port/W8.4/generate.sh`.

Check against W8.5's tree (`scratch/w8-W8.4/w85/tree`, only read): `diff -rq` over `rattle/compiler`,
`rattle/library`, `rattle/third_party`, `rattle/build/compiler` and `rattle/bazel` prints nothing, `cmp`
of `rattle/bootstrap/steps.sh` is silent, and the sha256 of the sorted per-file sha256 list of the four
source roots plus `build/compiler` is `8ccf1a87af6d95f0…` for both. The generated `compiler_source` HASH
is `16b96ddcacc02e5e`, as W8.5's. (Outside those roots W8.5's tree is an older snapshot of tools/docs;
no build reads them.) `make-patch.py` of W8.5 run on HEAD-archive -> `tree/` gives a file identical
(`cmp`) to W8.5's `patch.diff`.

## Step 1: the Mac link step in selfbuild.py

`selfbuild.py build ... --link --compile-target aarch64-macos --mac-link OUT` (diff: `selfbuild-mac-link.diff`,
also the last file of `patch.diff`). After the link step it copies the linked Mach-O object to `OUT.o`
and runs the tree's `tools/arm64-port/P3.9/link.sh OUT.o OUT` (cc -arch arm64 with shim.o and threads.o,
ld signs ad hoc, codesign -v), with `LINK_DIR=OUT.link` and `MACOSX_DEPLOYMENT_TARGET` defaulting to 13.0
as `bootstrap/mac-env.sh` sets it. It is logged as a `mac-link` event; `last-build.json`'s `linked` is
then the executable. A failed Mac link is a PROBLEM and exit 1 (the original link step's failure exit
status is unchanged). `--mac-link` without `--link --compile-target aarch64-macos` is refused.

| test | result |
|---|---|
| x86 path: `W6.3/test/driver_test.py` (fake stage 1, 12 groups) with the changed driver | `0 failed`, exit 0 |
| positive: a copy of W8.5's `native5-core` store, `--link --mac-link maclink-test/app` | `mac link ...: exit 0, 0.4 s`; `./app` exit 42; `codesign -dv`: Mach-O thin (arm64) |
| negative: the same with the store's linked object replaced by text | `PROBLEM app mac-link: error: link.sh: ... is not an arm64 Mach-O object`, `linked: None`, exit 1, no executable |
| negative: `--mac-link` without `--link` | `error: --mac-link needs --link and --compile-target aarch64-macos` |

## Step 2: stage 2 (stage 1b builds the compiler natively)

`build-stage.sh stage1b/bootstrap store2 tree.crates stage2/bootstrap` (selfbuild, 4 processes, slot
`.buildlock-b`, `nice -n 10`). The first run (before `--mac-link` existed) built and linked; a rerun with
`--mac-link` took everything from the store and made the executable (6 s).

    ok 58 / 58; ran 174 steps; ... linked: .../store2/link/ed701718bb53ed1f7ce5/bootstrap
    exit 0 wall 956 s
    955,90 real  2059,97 user  69,68 sys      (/usr/bin/time -l)
    184451072  maximum resident set size       (the largest single compiler process)

| | stage 2 (stage 1b, Mac) | stage 3 (stage 2, Mac) | C2d (Modal) | W6.3's x86-emitting stage 1 (Mac) |
|---|---|---|---|---|
| crates / steps | 58 / 174 + link | 58 / 174 + link | 58 / 174 + link | 76 / 228 + link |
| processes | 4 | 4 | 8 (24 CPUs) | 4 |
| wall | 956 s | 759 s | 162 s | 631 s |
| summed CPU of the steps | 2127 s | 1932 s | 650 s | 1604 s (from its README) |
| link step | 21.0 s, 158 MB | | 6.1 s | 15.6 s |
| peak RSS of one step | 184 MB (core codegen-interface) | 175 MB (core object) | 235 MB | 281 MB |
| core.codegen-interface | 182.8 s | 158.9 s | 46.0 s | 108 s |

The Mac was shared: W8.3, W9.1 and others ran compilers at the same time (load average 9-10 during
stage 2 and 3), so the walls are upper bounds and stage 2 vs stage 3's difference (956 s vs 759 s, the
same binary) is load, not the compiler. The arm64 code Rattle's baseline backend makes runs these steps
about 1.5x slower than the stage0-built native stage 1 (core.codegen-interface 159-183 s vs 108 s), and
summed CPU is about 3x C2d's on Modal. Peak memory is low: at most ~0.7 GB for four processes.

`stage2/bootstrap --help`: exit 1, usage text identical (`cmp`) to stage 1b's (which also exits 1);
`codesign -v` ok; `otool -hv`: MH_EXECUTE ARM64 PIE.

## Step 3: stage 3 and the fixpoint

`build-stage.sh stage2/bootstrap store3 tree.crates stage3/bootstrap`, a fresh store (stage 2's sha256 is
stage 1b's, so its keys are the same: a shared store would have taken everything from cache).

    ok 58 / 58; ran 174 steps; adopted 0 crates from selfbuild-2; linked: .../stage3/bootstrap
    exit 0 wall 759 s

`compare-stores.py store2 store3` (`compare-store2-store3.txt`), exit 0:

    outputs: 174 same, 0 differ, 0 missing
    link object same   (3c5ab6f7..., both)
    link same          (the executables, ed04ae30..., both)

So two runs of the same compiler on the same tree are deterministic (no timestamps, seeds or
addresses in any output), and the compiler reproduces itself.

**Negative control (the comparison can fail).**
- `compare-stores.py store2 run5/store` (C2d's Modal store, `compare-store2-c2d-raw.txt`): exit 1,
  `outputs: 0 same, 174 differ` (every output's header carries the producing compiler's own source hash,
  `rattle 16b96ddcacc02e5e interface` against C2d's `rattle d7eeec6072c0fed1 interface`).
- A changed source: see `negative-control.txt` (below).

The changed source: `tree-neg/` = an APFS copy of `tree/` with one string of
`compiler/cli/bootstrap/src/main.rt` changed (`"error: can't read the arguments as UTF-8"` + `" (negative
control)"`), built by stage 2 on a copy of `store3` (keys do not hash paths, and no output but
`compiler_source.object` holds one, see below; so only the changed crate reruns):

    ok 58 / 58; ran 3 steps; ... linked: .../stageneg/bootstrap      exit 0 wall 75 s
    compare-stores.py store3 storeneg: exit 1
    bootstrap   interface:same codegen-interface:same object:DIFF(29283/29321)
    link object DIFF  (3c5ab6f7... against 5fdb7cfb...)
    link DIFF         (ed04ae30... against 1aa58d3b...)
    outputs: 173 same, 1 differ, 0 missing

and the changed compiler says so: `stageneg/bootstrap $'\xff'` prints `error: can't read the arguments
as UTF-8 (negative control)` (exit 1), `stage3/bootstrap $'\xff'` the original text (exit 1).
(A first try changed the file in `tree/` itself and waited 30 minutes for the build slot, which another
agent's benchmark queue kept taking; it was stopped with SIGTERM before any step ran and the file was put
back: `shasum -c` OK. The copy above replaced it.)

## Against stage 1b (the cross-built one)

stage 1b's linked object and executable equal stage 2's and stage 3's (table above). Per crate, stage 1b's
own outputs (C2d's run on Modal, `run5-store.tar.gz`, unpacked into `run5/`) against stage 2's run here
(`compare-store2-c2d-normalized.txt`, with the 16 hex digits of the header masked): 173 of 174 identical;
the one left, `compiler_source.object`, holds the absolute path of its source file
(`.../build/compiler/cli/source-hash/src/lib.rt`) twice, and Modal built from
`/Volumes/StorSSD/rattle/scratch/w8-W8.4/w85/tree` while this ran from `.../w8-W8.1/tree`: 4 bytes shorter
each, 8 bytes in all (1866 vs 1874 bytes). It is the only crate output with a path in it; the link step
does not carry it into the object (`strings` finds no `/Volumes` in `bootstrap.o`), which is why the
binaries are equal. W8.5's earlier Mac runs from the same path as Modal (`native5-std` store, core..std
+ hello, by stage 1b) against C2d's outputs: all 21 outputs identical after masking the header.

So the only differences between the x86-64-hosted and arm64-hosted compilers are (1) which compiler
wrote the output (the header's source hash, by design) and (2) the build folder's path in
`compiler_source.object`. Neither reaches the linked compiler.

## Step 4: bugs

None was met: all 58 crates' three steps exited 0 under stage 1b and under stage 2, the link exited 0,
and the results compare equal. (The arm64 path was exercised by stage 1b's own run over the compiler:
every crate's interface, codegen-interface and object step, and the link, by code from
compiler/backend/arm64, codegen/baseline's A64 branches, link/macho, runtime macos_arm64 and W8.5's
table fix.) Two driver-level notes, not fixed:

- selfbuild's keys do not hash source paths, but `compiler_source.object` contains its absolute path.
  A store reused from a tree at another path hands back that object with the old path. Harmless for
  the binary (the link drops it), but per-crate byte comparisons across folders see it.
- `git apply` under `scratch/` (inside the main repository's working tree) silently applies nothing:
  use `GIT_CEILING_DIRECTORIES` (as above) or apply from outside the repository.

## Tests of the stage 2 compiler on programs

`queue.sh` (its output: `queue.log`), with W8.5's crate lists pointed at `tree/`, fresh stores:

| test | command | result |
|---|---|---|
| core + app | `run-app.sh stage2/bootstrap t-core-app core-app.crates 42` | 2/2 crates, 6 steps, 178 s; `app: exit 42 (want 42)` |
| core..std + hello | `run-app.sh stage2/bootstrap t-std-hello std-app.crates 0 "hello std"` | 8/8 crates, 24 steps, 694 s (no wait for the slot; the Mac was loaded); `hello: exit 0`, stdout `hello std\n` |
| negative | `run-app.sh stage2/bootstrap t-core-app core-app.crates 43` | `app: exit 42 (want 43)`, exit 1 |

The programs are byte-identical to W8.5's builds by stage 1b: `app` `1ee2da9c...`, `app.o` `0de4ea7e...`,
`hello` `d0e32f1b...`, `hello.o` `5b3b97ae...` both here and in `w85/native5-core`, `w85/native5-std`.
(W8.5's times, 158 s and 282 s, were on a quieter machine.)

## Files

- `patch.diff`: HEAD -> the tree: W8.5's 58 files (identical to W8.5's `patch.diff`) and
  `rattle/tools/arm64-port/W6.3/selfbuild.py` (`--mac-link`). `git apply --check` passes at the
  repository root; applied to a HEAD archive it gives the clone's selfbuild.py (`cmp`).
- `selfbuild-mac-link.diff`: only the selfbuild.py part.
- `build-stage.sh COMPILER STORE CRATES OUT`: one stage (selfbuild, `--mac-link`, timings).
- `run-app.sh COMPILER OUTDIR CRATES STATUS [STDOUT]`: build a program with a compiler, run, check.
- `compare-stores.py A B`: per-crate, per-step sha256 of two stores' last builds, the link objects and
  the linked files; exit 0 only if all are equal.
- `store-stats.py STORE`: steps, summed CPU, peak RSS, longest steps.
- `sha256.txt`, `compare-*.txt`, `negative-control.txt`: the runs' outputs.

Binaries (scratch, not in the repository): stage 1b `scratch/w8-W8.1/stage1b/bootstrap`, stage 2
`scratch/w8-W8.1/stage2/bootstrap`, stage 3 `scratch/w8-W8.1/stage3/bootstrap`, sha256 above.
