# W8.2: the M1 ladder on the native arm64-emitting compiler (no stage0)

Everything here ran on the M3 Pro (macOS 26, arm64), natively: no Docker, no Rosetta, no VM, no stage0.
Work folder: `/Volumes/StorSSD/rattle/scratch/w8-W8.2/` (called `$W` below).

## Result

**All 156 programs of rung M1 (m1.1, m1.2, m1.4; m1.3 is empty) pass, built by Rattle's own arm64 backend
and run natively.** stage0 (`BACKEND=backend-a64`, GitHub run 50473600055) passed 85 of the same 156.

| | stage0 + backend-a64 (run 50473600055) | native compiler, cold store (`m1-run3`) |
|---|---|---|
| PASS | 85 | **156** |
| FAIL | 23 | 0 |
| BUILD-FAIL | 43 | 0 |
| BUILD-TIMEOUT | 5 (3600 s each) | 0 |
| where | 8 GitHub arm64 runners | one Mac, load average 12 to 14 from the other agents |
| sum of build times | 28,559 s (longest shard: 9,348 s) | 2,125 s, core's three steps included |
| whole rung, wall | about 4 h (from the task; I did not time it) | **2,233 s** (37 min), cold: core built in it |
| build per program | median 90.6 s, p90 131.5 s | median 10.5 s, p90 18.6 s, max 33 s (213 s for the first, which builds core) |

A second, warm run (`m1-run2`: core was in the store, less load) gave a median of 8.6 s and a sum of
1,453 s. It passed 154. The other two were harness or catalog problems, now fixed (see triage). Rows per
program, with stage0's verdict and build time next to the native ones: `results/m1-compare-stage0.tsv`.

The compiler is `$W/compiler/bootstrap`, a copy of `scratch/w8-W8.4/w85/native5/bootstrap` (sha256
`ed04ae30034c7e63659258f3a38b125de4ca09eb57d2631717e1c19b5360d891`, checked after the copy, `codesign -v`
ok). W8.1 shows that this file is also stage 2 and stage 3 (the fixpoint), so these results hold for
stage1b. `COMPILER=` picks any other compiler.

## What is here

| file | what |
|---|---|
| `native-a64.sh` | run.sh's compiler hook. (1) `W6.3/selfbuild.py build --compile-target aarch64-macos` runs interface, codegen-interface and object of every crate in the program's CRATES list into one shared, content-keyed STORE. The library crates are built once per rung, the program crate each time. (2) `COMPILER link --unproved --target aarch64-macos [--table-space/--stack-size/--foreign-stack from the catalog's flags]` over every object, in steps.sh's `*.object` order. (3) `P3.9/link.sh` (cc -arch arm64 with shim.o and threads.o, built once per store; ld signs ad hoc; `codesign -v`). It logs each phase's wall time. |
| `run-rung.sh` | builds the native catalog and runs `tools/arm64-ladder/run.sh` on M1 (a later `-r` picks other rungs). It holds `.buildlock-d` for the whole rung and gives the hook `SLOT=none`. |
| `native-catalog.py` | catalog.json for a Rattle compiler: the five `stage0_cannot` programs are runnable again, and programs whose staged files all lie under their root's folder are not staged. A .rs root stays a .rs root (see triage). |
| `compare.py`, `timing.py` | join results.tsv files by id (native against stage0); per-program phases and the slowest crate steps |
| `patch.diff` | adds the five scripts above as `rattle/tools/arm64-ladder/native/` (new files only). `git apply --check` at `/Volumes/StorSSD/rattle`: ok. That copy's `run-rung.sh` defaults TREE to its own repository. Tested: applied with `patch -p1` in the clone, it ran 3 programs, all PASS (`$W/patched-test`). |
| `results/` | the runs' results.tsv files, stage0's (all 8 shards), the comparison, the timing, the M2 sample, the negative controls |

The tree is `$W/tree` = `git archive HEAD` (cfb560c11) plus `build/compiler` from `W6.3/generate.sh`.
Note: `git apply W8.5/patch.diff` inside `scratch/` printed nothing and exited 0, but it applied nothing.
git found the main repository, treated the folder as an ignored subdirectory of it and skipped every path
(W8.1 found the same: set `GIT_CEILING_DIRECTORIES`). This does not matter here. Each of the 58 files
in W8.5's patch was compared with `cmp`: none is a ladder input (no library, test, runtime/darwin or
P3.9 file), and `library/` is byte for byte W8.5's tree (`diff -rq`). The compiler is prebuilt.

## How to run

```sh
tools/arm64-port/W8.2/run-rung.sh $W/m1-run3                          # M1, slot .buildlock-d
STORE=$W/store-new tools/arm64-port/W8.2/run-rung.sh WORK             # a cold store
COMPILER=/path/to/stage1b tools/arm64-port/W8.2/run-rung.sh WORK      # another compiler (its own store)
tools/arm64-port/W8.2/run-rung.sh WORK -r m2.1,m2.2 -n 60             # other rungs
python3 tools/arm64-port/W8.2/compare.py WORK/results.tsv STAGE0/ladder-*/results.tsv
```

## Triage

### Front-end and backend limits of stage0 that the real compiler does not have: 71 programs now pass

stage0 → native: BUILD-FAIL → PASS 43, FAIL → PASS 23, BUILD-TIMEOUT → PASS 5, PASS → PASS 85, and nothing
went from PASS to a failure. Among the 23 FAILs are the 14 `tests/dialect/panics:*` programs (stage0
gave 0, 1, 128 or 255 instead of SIGILL 132; native gives 132), the `maybe_nan`, `refined` and `items`
programs (stage0 gave 133), dyn_methods, function_names, discriminants/proved, macros/rules and
too_nested (stage0 232, native 133, the runtime's nesting abort). The 5 BUILD-TIMEOUTs are the
polymorphic-recursion programs (tables_fit, tables_overflow, deep_part, too_deep), which need runtime
type tables, and dialect/skipped. So W7.0's failure groups belong to stage0 and backend-a64, not to the
compiler's arm64 path.

### Bugs in the compiler's arm64 path: none found in M1

No program crashed, gave a wrong status or wrong stdout, or failed to build for a codegen reason. M1
exercises panics (SIGILL), integer-overflow traps, floats, u128, atomics, runtime type tables (the W8.5
table fix: deep_part, too_deep, too_nested and tables_fit all pass), alloc/bump/arena and multi-crate
links. I had nothing to fix in the compiler, so `patch.diff` has no compiler change.

### Test, catalog and harness problems (fixed in the hook or the catalog)

1. **tests/config:tables_overflow** wants exit 133 (the table space overflows) with `table_space = 1/8 MiB`.
   Bazel passes that to the link step (`bazel/rules.bzl` `_runtime_options`: `--table-space`,
   `--stack-size`, `--foreign-stack`). The first hook did not pass it, so the default 256 MiB fit and the
   program exited 0 (run2: FAIL). The hook now passes the program's `flags` sizes to the link: PASS (`fix1`, run3).
2. **tests/dialect/skipped**: `stage` copied `main.rs` to `staged/main.rt` and added `#![dialect(Rust)]`
   (a stage0 workaround). The compiler refuses `#![formatter::skip::macros(pair)]` in that .rt file
   ("expected `]`" at the `::`), but takes it in a .rs file: `compiler/driver/src/modules.rt:271`
   `Place::extension` picks `Extension::Rs` only by the .rs name. With the root in place (.rs) it builds
   and exits 0. native-catalog.py now leaves a program unstaged when all its staged files lie under its
   root's folder (648 programs over all rungs; stages that bring files from elsewhere, such as
   reference/tests/helpers, are kept). Whether a .rt file with `#![dialect(Rust)]` should read tool
   attribute paths like a .rs file is a front-end question, not an arm64 one.
3. **Optimisation flags are not exercised.** `flags.o3` (compiler/backend/tests/exposed:exposed.o3),
   `optimize_too` and `const_eval` mean Bazel also builds an -O3 or const-eval variant. The hook builds
   `--baseline` only, as selfbuild.py does, since O3 for arm64 is M6. So these passes cover baseline code.

## Per-program build time (cold run, `results/m1-native-cold.timing.tsv`)

- Phases summed over 156 programs: selfbuild steps 1,691 s, the compiler's link 49.6 s, the Mac link (cc + codesign) 121.4 s.
- core (first program): object 147 s, interface 163 s, codegen-interface 201 s (in parallel, 3 jobs; under load).
- A program crate's `interface` step takes about 5 s even for a 10-line program (addresses: interface 4.8 s,
  codegen-interface 0.5 s, object 0.5 s). It is most of a program's build time. My guess is the cost of
  reading core's interface; I did not profile it. A lead for W8.3.
- The slowest program crates: interface steps of 15 to 20 s (type_ids, bounded_defaults, projected_members,
  deep, held_impls). In m1.4, bare also builds global/alloc/bump (about 15 s each step).

## Negative controls (`results/negative-controls.txt`)

1. The same program (typeck/tests/addresses, exit 47) against a catalog that wants 48: **FAIL** "status 47,
   wanted 48". The comparison of status can fail.
2. `COMPILER=` W6.3's x86-emitting stage 1 (sha256 6678f0ef...): its object step for core exits 1 in 1 s
   with "error: this compiler's assembler can't write code for `aarch64-macos`". The verdict was
   BUILD-TIMEOUT (900 s), because selfbuild.py waits for the sibling steps, and core's interface took 693 s
   under load. No executable came out.
3. `P3.9/link.sh` with an x86-64 ELF object and an x86-64 Mach-O object: both refused, exit 1 ("is not an
   arm64 Mach-O object"). So nothing but an arm64 MH_OBJECT reaches cc.
4. Before and after for the two harness fixes: run2 FAIL/BUILD-FAIL, fix1 and run3 PASS (above).

## Beyond M1: a sample of M2 (60 programs, m2.1; `results/m2-sample60.results.tsv`)

52 of 60 pass (51 in the run, plus tests/language/linked/mains, whose BUILD-FAIL I caused by editing the
hook while it ran; rerun: PASS). std's steps took 327 to 336 s each, under load. No stage0 results for
these were at hand, so there is no comparison.
- 7 x FAIL status 125 "the shell refused: ulimit ...": `ulimit -s unlimited` or above 64 MiB (macOS's hard
  stack limit) and `ulimit -v` (not supported on macOS). A test/catalog problem of the platform:
  in_main_has_a_huge_limit, in_main_has_no_limit, in_main_retries_with_less,
  in_main_retries_with_the_default, many_readers, deeper_finishes, deeper_fits_the_default.
- tests/arrays/large: exit 134. dyld: "dyld cache '(null)' not loaded: syscall to map cache into shared
  region failed". Its statics make `__DATA` 0xe2010000 bytes (3.5 GiB) at 0x100030000, over the arm64
  shared region at 0x180000000. A C program with a 3 GiB static, built by clang, fails the same way
  (exit 134; `-image_base` is ignored for PIE, `-no_pie` too). So this is a platform limit, not a codegen
  bug. A fix would be to allocate very large zero statics at run time or to place them elsewhere (finding for W8.1).

## Notes for others

- W8.1's `--mac-link` (selfbuild-mac-link.diff) sits on selfbuild's `--link`, which links only a top crate
  whose root ends in `/main.rt`. 32 of M1's programs have other root names (divide.rt, tables.rt, .rs
  roots). That is why this hook links on its own. A `--link-crate NAME` (or "the last crate of --crates")
  would let the ladder use W8.1's step.
- selfbuild.py does not stop a crate's sibling steps when one of them fails (negative control 2: 693 s of
  wasted interface step).
- The hook holds `STORE.lock` (mkdir) while selfbuild runs and `last-build.json` is read. If it is killed
  with SIGKILL, remove the lock by hand.
- A build slot that is free for a moment between programs gets taken by W8.3's queue (its slot.sh tries
  `-d` first). That cost the first run 20 minutes of waiting. Hence run-rung.sh holds the slot for the whole rung.

## What did not run

- No separate "stage1b" binary: the task's stage1b is this compiler (same sha256), and W8.1's stage 2 and 3
  have that sha256 too. `COMPILER=` is the parameter for any other one.
- No full M2 rungs (only the 60-program sample above). No O3 or const-eval variants (see triage 3).
- W8.1's link step was not used (see the notes); the cc step is P3.9/link.sh, as W8.4/W8.5 do it.
