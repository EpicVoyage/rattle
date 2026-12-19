# W6.2: a dependency-aware stage0 build cache

`patch.diff` replaces `rattle/bootstrap/stage0-cache.sh` (same usage, same `sums` format, so old and new WORKs
serve as each other's BASE). `stage0-cache2.sh` here is the same file; run from this folder it uses the
`bootstrap/` of its own tree. Nothing in stage0.sh changes.

## Why the old cache drops so much

stage0.sh numbers item ids globally in crate order (`items_of`/`then_named`, each `Named` has
`count = <first id>`, and its table is a binary trie keyed by id with absolute `id`, `parent`, `crate` fields
inside). So a crate's Part/Imported/Crate steps and its MIR batches (which start at each crate root, see
`cuts` in reference/stage0/src/Lib.antt, and import `Seen_<crate>`) are valid only for the ids that all crates
before it gave. The old script therefore kept only the crates before the first changed `sums` line, in the
order of CRATES, and dropped everything after, Syntax included.

Two facts make more possible:

1. Syntax steps (`parse_pieces [(module path, bytes)]`, no imports) depend only on the crate's own files.
   Their names (`Syntax<100+n>_<crate>`) do not depend on position. They can stay wherever the crate moves.
2. The crate order is free as long as each crate comes after its dependencies, core first, main last. So the
   order can be chosen at run time.

## The scheme (merkle)

* A crate is *fresh* if BASE's `sums` has its exact line (name, root, dependencies, hash of its folder's `.rt`
  files) and all its dependencies, and core, are fresh. This is a Merkle key over the crate graph, computed from
  the lines themselves.
* *Prefix*: the longest run of fresh crates at the start of BASE's order (the main crate may end it only if it
  is the last crate). These keep names and MIR (MIR batches whose end is at most the first id of the first
  crate that is not kept).
* *Order of this run*: prefix, then the other fresh crates in BASE's order, then the changed crates and their
  dependents in the order of CRATES, then main. It is checked to be topological, else nothing is kept.
* Syntax is kept for every crate whose root and own hash are unchanged, wherever it moves.
* Whole-program steps always go (Ends, BuiltIn, Definers, Main, Every, Uncompiled, Whole, assemble.sh's).
* The new WORK's `sums` is in the run order, and `order` is the manifest that stage0.sh got. So after the
  first edit of a crate, it and its dependents are last, and the next edits of them keep everything else.

Rejected: (b) renumbering a moved crate's Crate/MIR steps. Ids are inside the trie's shape and in every
record and MIR reference, so a shift is not a text edit; it would need an AnTT remapping function over
`Named` and `Translated` with a proof that it covers every id. A missed id is silent wrong code.

`PLAN=1` prints the plan (prefix, order, syntax, first, drop lines) and touches nothing; `SUMS=FILE` gives the
new lines; `SCHEME=prefix` is the old rule, for comparisons.

## Results

Scratch: /Volumes/StorSSD/rattle/scratch/w6-W6.2 (clone in tree/, T1 in t1/, T2 in t2/, plans in measure/).

### Correctness, T1: core + a, b, c + app (`t1.sh`, log t1/timeline)

a (core), b (core), c (core a), app (core a b c), main = a + b + (a + 20). BACKEND=backend-a64, JOBS=2;
outputs are native arm64 Mach-O programs, run for their exit code. Clean = stage0.sh in an empty WORK, same
crate order.

| run | what | kept | wall | steps run | exit |
|---|---|---|---|---|---|
| b0 | base from a clone of P0/base-core, a=1, CRATES core a b c app | core | 1104 s | 37 | 32 |
| c1 | cache on b0.work, a=2: order core b a c app | names+MIR: core; syntax: core b c app | 762 s | 34 | 34 |
| k1 | clean, core b a c app, a=2 | - | 1923 s | 664 | 34 |
| | `cmp c1 k1` | **identical** (sha256 e54a3efad191bdca...) | | | |
| c2 | cache on c1.work, a=3 (second edit) | names+MIR: core b; syntax: core b c app | 476 s | 32 | 36 |
| k2 | clean, core b a c app, a=3 | - | 3408 s | 664 | 36 |
| | `cmp c2 k2` | **identical** (816982e880d3ae64...) | | | |
| n1 | negative: c1.work's sums say a is a=3, sources a=3 | everything ("nothing changed") | 395 s | 21 | 34 |
| | `cmp n1 k2` | **DIFFER** at byte 1833: caught | | | |
| n2 | negative: c1.work's a line has a=3's hash but other deps, so names redone, stale a=2 syntax kept | names: core b; syntax 5 | 556 s | 31 | 34 |
| | `cmp n2 k2` | **DIFFER** at byte 1833: caught | | | |

(k2 took longer than k1 because more agents ran then.) T1 ran with the version before the line that makes
core an implicit dependency of every crate; all T1 crates list core, and `PLAN=1` of the final version on
b0.work and c1.work gives the same plans as the runs (checked). T2 ran with the final version.

Fixed costs of a cached run, from mtimes in c1/c2: 242-515 s before the first step (stage0.sh regenerates
reference/mounts and bootstrap/mounts on every run), then 81-108 s re-checking every kept Syntax module
(`parse` runs `antt check` even when the step is kept), then assemble.sh in full.

### Correctness, T2: core + std + w + app (`t2.sh`, log t2/timeline)

From a clone of scratch/base-std (core os access global alloc heap std and an older app). CRATES lists the new
crate w (core) second, before os, as a user might; app (core std w) uses Vec and println!. The old prefix
rule on that manifest keeps only core (results/t2-plan-prefix.txt: 397 of base-std's 939 MIR batches go, and
all of std's names); the merkle plan keeps all 7 std crates and drops 1 MIR batch (results/t2-plan-merkle.txt).

| run | what | kept | wall | steps run | result |
|---|---|---|---|---|---|
| s1 | cache on base-std, w=5: order core os access global alloc heap std w app | names+MIR+syntax of core..std | 836 s | 65 | exit 12, prints "w std" |
| k3 | clean, same order, w=5 | - | 3070 s | 1183 | exit 12, "w std" |
| | `cmp s1 k3` | **identical** (b79e5e1a18361c1b...) | | | |
| s2 | cache on s1.work, w=6 | names+MIR of core..std, syntax of 8 | 555 s | 64 | exit 13 |
| n3 | negative: s2.work's sums say w is w=5, sources w=5 | everything ("nothing changed") | 529 s | 55 | exit 13 |
| | `cmp n3 k3` | **DIFFER** at byte 1833: caught | | | |

### Planner tests (`plan-tests.sh`, log plan-tests.log)

18 PASS on fake BASE folders: edit a leaf (order, prefix, syntax, exact MIR batches and names dropped), the
same edit again, core edited (also a crate not listing core), unchanged but permuted (`same`), a crate added
early in CRATES, a crate removed, main unchanged but another crate changed, front end changed. Two negative
controls FAIL as they must: a wrong expectation, and a mutant without the implicit-core line (it would put
`a` before core).

### Stage 1 (76 crates), from stage1-work's step times (`step-times.py`, `measure.py`)

Plans are real (`PLAN=1 SUMS=...` on /Volumes/StorSSD/rattle/scratch/stage1-work, read only); new sums are
stage1-work's with the edited crates' hashes (and for W6.1 the assembler's root) replaced. Seconds are the
sum of the steps' own wall times from their logs (`/usr/bin/time`), or mtimes where a log has none; syntax
times of the cloned std base are unusable and count as the median 3.8 s. Of 25637 s, 9546 s is assemble.sh
(Survey 4591 s, Piece 4951 s) and 62 s whole-program steps, which every cache redoes, so at most 16029 s
(62.5%) can be kept. "Steady" is the next edit of the same crates on the WORK that the first run leaves
(estimate: each crate's steps, MIR batches by the crate whose first item starts them).

| case | old prefix | merkle, first run | merkle, steady |
|---|---|---|---|
| leaf: link_prune (used by cli, bootstrap) | 7167 s (28.0%) | 8084 s (31.5%) | 15250 s (59.5%; 95% of what can be kept), redo link_prune cli bootstrap |
| x64_backend | 5952 s (23.2%) | 6985 s (27.2%) | 12932 s (50.4%), 66 crates kept |
| core | 0 s | 1681 s (6.6%: syntax of the other 75 crates, 451 batches) | same |
| W6.1: assembler swapped (root and hash) + driver edited | 5453 s (21.3%) | 6587 s (25.7%) | 12514 s (48.8%), 55 crates kept, 21 redone |
| cli (near the end) | 15270 s | 15272 s | same |

Counts (syntax/names/MIR steps kept of 511/151/2694): leaf old 264/105/1489, merkle 510/105/1489, steady
510/148/2664; W6.1 old 187/74/1235, merkle 492/74/1235, steady 492/128/2360. measure/stage1-cases.txt has
all of them.

## What else costs, and is not in this patch

* assemble.sh (37% of stage 1's step time) is redone from scratch on every run: Survey batches read `Whole`,
  and Pieces are laid out at absolute addresses from `Layout`, so a size change anywhere moves them. Keeping
  them needs per-item survey keys that include what `Definers` and `BuiltIn` say about the item, and
  position-independent pieces with a relocation pass; neither exists.
* stage0.sh's per-run fixed cost: mounts regeneration (242-515 s here) and the `antt check` of every kept
  Syntax module (64 modules 81-108 s; 511 for stage 1). Both could be skipped when their inputs are unchanged,
  but that is a change to stage0.sh.

## The native stage 1's own incremental build (compiler/cli/rattle/src/build/)

* `rattle build --incremental` / `--watch` (incremental.rt, kept.rt, sources.rt, stamp.rt) keeps, in one
  long-lived process, a `Kept` per crate: the driver Session (engine::Mode::Incremental), the watched files,
  interfaces, MIR bodies by batch (driver/src/bodies/kept.rt, keyed by the batch's first item), the object and
  the specialized bodies. A file is suspected by its stamp (inode, links, size, mtime, ctime), then read again
  and compared as text (`read_again`: Nothing/Text/Structure). A crate is redone if its modules were edited or
  its dependencies' interfaces are not the ones it imported (`is_edited`: `has_dependencies`,
  `imported.is_shared`), and `keeps_outputs` re-resolves and keeps outputs that would come out the same. So it
  is keyed by content and by dependencies, with early cutoff at interfaces, at module/item/batch grain.
* But all of it is in memory. Nothing persists between processes: a new `rattle build`, or bootstrap.sh's
  `compile` (steps.sh: interface, codegen-interface and object of every crate, every time), starts from zero.
  Prebuilt crates (`.rti` paths) are read from files and watched by stamps only; nothing checks that they are
  current with their sources (link_versions only checks that the files agree with each other).
* Bazel's rules (bazel/proofs.bzl `_run_crate_step`: inputs = srcs + dependency interfaces + contracts) would
  give a content-keyed, dependency-aware action cache with early cutoff on interface files, but that path is
  not used for the native Mac build (not tried here).
* Gap: an on-disk, content-keyed per-crate step cache for the native stage 1: key = hash of the compiler
  binary, step, flags, every file in the crate's folder (not only .rt: specs, include_*), and the dependency
  `.interface`/`.codegen-interface` files (early cutoff); hit = cp -c the stored output. That is a small
  wrapper around steps.sh's `source_step`, and the on-disk twin of what `--incremental` does in memory. Not
  built here.

## Files

* patch.diff: rattle/bootstrap/stage0-cache.sh (git apply --check passes in /Volumes/StorSSD/rattle).
* stage0-cache2.sh: the same script; works from this folder too.
* plan-tests.sh: planner unit tests and mutation control. t1.sh, t2.sh: the stage0 runs above.
* results/: the runs' timelines, the planner log, the stage 1 table, T2's two plans.
* step-times.py, measure.py: step times of a WORK, and what a plan keeps of them.
