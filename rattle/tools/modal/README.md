# stage0 on Modal

Runs stage0 (`reference/stage0/stage0.sh`, `BACKEND=backend-a64`) on Modal's Linux machines, to see
whether a many-core machine makes the arm64 port's stage0 builds faster than the Mac, and at what cost.
stage0's results (the WORK steps and the flat image `executable` that `bootstrap/assemble.sh` writes) are
pure data, so they can be made anywhere; only the link (`bootstrap/backend-a64/container/link.sh`:
clang -arch arm64, Apple's ld, codesign) and running the program need the Mac.

## Files

- `stage0_modal.py`: the Modal app. The image is Debian slim (Python 3.12), apt's GNU tools, rustup,
  the public repository cloned at `RATTLE_COMMIT` (default d95e3d8), and `antt --release` built in a
  layer of its own (so once per commit; antt's `rust-toolchain.toml` picks the nightly). A wrapper named
  `antt`, first on the PATH, runs the real one under `/usr/bin/time` and logs every antt process (start,
  end, status, wall, user, sys, max RSS, step). In the container `container/link.sh` is replaced by a
  copy, so the output is the flat image; everything else is the repository's own scripts, run as CI's
  `bases.sh` runs them (`bootstrap/stage0-cache.sh`, which has stage0.sh generate the mounts; the core-j4
  run also ran `bootstrap/mounts/generate.sh` once before, as CI does, which cost 102 s and was dropped).
- `run.sh`: one run, under the Modal profile `rattle`. It refuses to start once `ledger.tsv`'s estimate
  reaches `STOP_AT` (12 dollars), and afterwards stops any `rattle-stage0` app still running.
- `compare.py A.hashes.json B.hashes.json`: compares two WORK folders file by file (sha256).
- `ledger.tsv`: the cost estimate of every container, as cores x seconds x rate + GiB x seconds x rate,
  each the greater of request and use, plus 30 s for start-up.
- `results/TAG/`: per run `result.json` (times, CPU, peaks, phases, resources, cost), `cold.steps.tsv`
  (every antt process), `cold.phases.tsv` (stage0's own progress lines with times), `samples.tsv`
  (every 2 s: antt processes running, their RSS), `cold.flat` (the flat image), `cold.hashes.json`, and the
  same for `then.*`, the incremental run.

## Running it

```sh
cd rattle/tools/modal
./run.sh --jobs 8 --crates core --then addresses --tag core-j8
```

`--crates`: `core` (core and `tools/arm64-ladder/ci/base-core`, as `bases.sh` makes `base-core`), `std`
(`bases.sh`'s std base), `stage1` (`compile_with_antt`'s list for `compiler/cli/bootstrap`, after
`generate_sources`, with `bootstrap/skipped` and `bootstrap/uncompiled`), or `addresses` (core and the
m1.1 ladder program `compiler/typeck/tests/addresses`, which exits 47). `--then SET` builds SET next from
the first run's WORK with `stage0-cache.sh`, as the ladder does from a base. The container gets
`max(JOBS, 2)` physical cores (2 vCPU each) and `2 x JOBS + 2` GiB requested, `4 x JOBS + 8` GiB limit
(std and stage1: more, see `resources()`). Every function has a timeout (`--timeout`, default 3600 s)
and `retries=0`. `--scratch /dev/shm` puts WORK and antt's cache in memory instead of the container's disk.

To link a flat image on the Mac and run it:

```sh
source rattle/bootstrap/mac-env.sh
bash rattle/bootstrap/backend-a64/container/link.sh results/core-j8/cold.flat /tmp/core-app
/tmp/core-app; echo $?    # 42
```

`analyze.py results/TAG [cold|then]` splits a run's time by phase and by how many antt ran at once.

## Measurements (d95e3d8, 2026-12-19)

Cold `base-core` build (core plus `ci/base-core/main.rt`, stage0 only, no link), a fresh WORK and
`ANTT_CACHE_DIR` each, `bootstrap/stage0-cache.sh` as `bases.sh` runs it. Wall and CPU are those of the
stage0-cache.sh process tree. CPU is user + sys of all its processes. Peak RSS: the largest antt process,
and the largest sum of all antt's RSS at once (sampled every 2 s). $ is the cold build alone at the
container's request (cores x s x $0.0473/h + GiB x s x $0.008/h). The container's own total, with the
incremental build and start-up, is in the ledger.

| JOBS | cores (vCPU) | wall | CPU (user + sys) | peak RSS: one / all | $ |
|---:|---:|---:|---:|---:|---:|
| 4 | 4 (8) | 978 s | 2984 s (1896 + 1088) | 4.0 / 4.0 GiB | 0.073 |
| 8 | 8 (16) | 881 s | 4184 s (1970 + 2214) | 4.0 / 7.2 GiB | 0.128 |
| 16 | 16 (32) | 888 s | 7230 s (2112 + 5118) | 4.0 / 14.1 GiB | 0.254 |
| 16, WORK and cache in /dev/shm | 16 (32) | 833 s | 6444 s | 4.0 / 14.0 GiB | 0.247 |
| 32 | not run: no gain past 8 | | | | |

For comparison: the M3 Pro does core plus a tiny app at JOBS=4 in 422 s (scratch/P0, x86 backend, same
front end), and GitHub's macos-15 M1 runner at JOBS=3 in 1031 s. The incremental build of the
`addresses` app from the base (`--then addresses`: syntax again, names of the app, the last MIR batch, the
whole assembly) takes 179–187 s at every JOBS.

The wrapper that logs each antt process costs about 0.5 s a process here (bash, date, mktemp, time in
gVisor), so the walls above are some 20–80 s too long. That doesn't change the picture.

### Where the time goes (the critical path)

From `cold.steps.tsv` (`analyze.py`), the same at every JOBS:

| | JOBS=4 | JOBS=8 | JOBS=16 |
|---|---:|---:|---:|
| set-up before the first antt: stage0.sh's `reference/mounts/generate.sh --check` and `bootstrap/mounts/generate.sh` (Bash over many small files) | ~105 s | ~105 s | ~105 s |
| syntax (61 batches, parallel) | 74 s | 68 s | 67 s |
| **names of core: 26 antt processes, one at a time** | **368 s** | **363 s** | **384 s** |
| MIR (543 batches, parallel) | 384 s | 281 s | 265 s |
| survey and pieces (assemble.sh) | ~30 s | ~31 s | ~35 s |
| time with no antt running | 30 s | 31 s | 32 s |

- **The names phase is serial.** stage0.sh names one crate at a time, each in a chain of `Part*_core`,
  `Imported_core`, `Crate_core` processes. For core that's 340–360 s with exactly one antt running, 37–43%
  of the wall at every JOBS. Nothing that adds cores shortens it. A Modal core is also about 2.1x slower at
  it than the M3 Pro: `Crate_core` takes 61 s against 30 s, `Imported_core` 52 s against 27 s, both
  nearly all user time.
- **MIR doesn't scale past about 8 jobs in one container, and the reason is gVisor, not cores.** Over the
  543 MIR processes, user CPU stays flat (911, 913, 960 s at JOBS 4, 8, 16), but sys time grows
  superlinearly (328, 1116, 3286 s). A batch takes 2.2 s at JOBS=4, 3.4 s at 8 and 7.0 s at 16. Every
  process in a Modal container shares one gVisor kernel (the Sentry), and antt touches about 1 GB of fresh
  memory per step. Moving WORK and antt's cache to tmpfs (/dev/shm) barely helps (sys 2823 s, wall 833 s),
  so this is memory management, not file I/O. In M3 Pro core-seconds of MIR done per wall second, one
  container gives 1.6 (JOBS=4), 2.2 (8), 2.3–2.5 (16).
- So a cold base-core is ~880 s at best on Modal, about the GitHub M1 runner and twice the M3 Pro.
  JOBS=16 is 1.10x faster than JOBS=4, against the 3x the stage-1 run needed.

## Correctness: the bytes are the same

- **Modal against the Mac.** No local base-core was built from `ci/base-core/main.rt` itself. But the
  ladder's m1.1 WORK `scratch/w3-P2.3/ladder/m1.1/0009-compiler_typeck_tests_addresses_addresses/work`
  (core plus `compiler/typeck/tests/addresses`, made on the Mac on 2026-12-19 04:19, after backend-a64's
  last change) has the same inputs as d95e3d8: front-end hash 310778cc, core ae6f3096, app e7cdbafc,
  equal to the tree's. The Modal runs built the same crate set (`--then addresses`).
  - The flat image (`executable`, which link.sh splits into text.bin and data.bin) is **byte-identical**:
    sha256 3f2717ede9aa7567…, 163840 bytes, from all three JOBS on Modal and from the Mac.
  - Of the 2435 data files that both WORKs have, 2425 are identical, including `Layout`, `Ends`, `items`,
    `statics`, `stubs`, `Crate_core` and every MIR batch. The 10 that differ:
    - `Survey_1000_*` and its `_1000_*` splits: assemble.sh splits the survey by JOBS (2 on the Mac, 4
      here), and the union of their lines is the same (`items` is identical).
    - `src/Lib.antt`: the order the modules were made in.
    - `Uncompiled`: `[]` here, an empty file in the Mac's WORK. It is a report written after the image,
      and the derived `uncompiled` list is identical (empty).
  - In the cold core runs, all 539 of core's own steps (`Syntax*_core`, `Part*_core`, `Imported_core`,
    `Crate_core`, the pieces) are identical to the Mac's, and 542 of the 543 MIR batches. The one that
    differs is the last, which holds the app's items, and the apps differ.
- **Across JOBS on Modal.** The base-core image is sha256 7d9e868814888622… at JOBS 4, 8 and 16, on disk or
  in /dev/shm.
- **Linked and run on the Mac.** `bootstrap/backend-a64/container/link.sh` on the Modal images: the
  base-core app **exits 42**, and `addresses` exits 47, the ladder's expected status.

## Stage 1 (76 crates): an estimate, not run

The rule was to run it only if the estimate is under $5, JOBS=16 is at least 3x faster than JOBS=4, and
the budget allows. JOBS=16 was 1.10x faster, so it wasn't run.

The estimate is built from the Mac's per-step times of the P2.4 build (`scratch/stage1-work`, every step
timed by `/usr/bin/time -l`; incremental from base-std, whose own steps are in `scratch/base-std`) and the
Modal/Mac ratios measured above. Mac process time for a cold stage 1:
- names, serial: 1670 s + 750 s (base-std) = 2420 s;
- MIR: 11732 + 1993 = 13725 s;
- survey and pieces: 9542 + 83 = 9625 s;
- syntax and the Bash between steps: about 1900 s of the P2.4 wall.

On Modal, names take 2.15x as long, and the parallel part runs at 1.6 / 2.2 / 2.3 M3 Pro cores at
JOBS 4 / 8 / 16. Bash, syntax and set-up are assumed to take about 2x (core measured 2.5x).

| JOBS | names (serial) | MIR, survey, pieces | rest | wall | $ (request: cores, GiB) |
|---:|---:|---:|---:|---:|---:|
| 4 | 5200 s | 14600 s | ~3500 s | ~23300 s (6.5 h) | ~2.5 (4, 24) |
| 8 | 5200 s | 10700 s | ~3500 s | ~19400 s (5.4 h) | ~3.1 (8, 24) |
| 16 | 5200 s | 10100 s | ~3500 s | ~18800 s (5.2 h) | ~5.9 (16, 48) |

The M3 Pro did P2.4's stage 1 in 14282 s from base-std at JOBS=2. A cold one, base-std included, is about
4.8 h, for nothing. In one Modal container, stage 1 would be no faster than the Mac, and would cost $3–6.

## Cost ledger

`ledger.tsv` is the estimate (each the greater of request and use, plus 30 s a container). The real cost is
from `modal billing report --for today --json`, by app (description `rattle-stage0`).

| run | container wall | estimate | real (billing) |
|---|---:|---:|---:|
| image build (Debian, rustup, clone, antt fat-LTO 646 s; the first run's app, which failed at the wrapper layer) | ~700 s | 0.100 | 0.0552 |
| core-j4 (+ addresses) | 1261 s | 0.0965 | 0.0978 |
| core-j8 (+ addresses) | 1070 s | 0.1596 | 0.1566 |
| core-j16 (+ addresses) | 1075 s | 0.3158 | 0.3086 |
| core-j16-shm | 834 s | 0.2469 | 0.2399 |
| **total** | | **0.919** | **0.858** |

The budget was $15, with a stop at $12. Nothing is left running (`modal app list`: every `rattle-stage0`
app stopped).

## Recommendation

Don't move the next big stage0 builds (stage1b prep, the std bases) to Modal as they are. A Modal Function
container does stage0 at about half the M3 Pro's speed. The serial names phase is 2.1x slower per core,
and the parallel MIR, survey and piece steps top out at about 2.3 M3 Pro cores in one container, whatever
its size, because of gVisor's sys overhead. The result is the same bytes, but it comes later.

What could pay off is a split that plays to each side: the Mac does the serial names phase (fast single
thread), and many small Modal containers (JOBS=4 to 8 each, where gVisor still scales) each translate a
slice of the MIR batches, or of a survey round, or of the pieces, and send back their step files. The
steps are pure data, as this check shows. That needs a driver that ships WORK (several GB for stage 1)
out and the `Mir*` / `Piece*` files back. For stage 1 it would cut the ~23000 Mac-seconds of parallel
work to minutes of wall, leaving the ~2400 s names chain and the Bash between steps (~1–1.5 h in all
against ~4.8 h). That's a project of its own, not something stage0.sh does today.
