# M4.2: the full `rattle` CLI's crates built for aarch64-macos, natively, by the arm64-emitting compiler

Everything ran on the M3 Pro (macOS 26, arm64) on 2026-12-19, natively (no Docker, no Rosetta, no x86 code).
`M = /Volumes/StorSSD/rattle/scratch/m4-2`. Scripts are in this folder.

## Result

- **210 of 210 crates ok** (interface, codegen-interface and `object --baseline` of every crate of
  `compiler/cli/rattle`'s graph, `--compile-target aarch64-macos`), 630 steps, **no failure**, first try.
  The only source change is `#![targets]` in 145 crate roots (no code). No compiler bug was met.
- **Wall 399 s** with 4 processes (`/usr/bin/time`: 399.5 real, 866 user, 24 sys). Summed step CPU 882 s,
  summed step wall 1,538 s. **Critical path 121.8 s** of step wall (88.7 s of CPU), 28 steps, from
  `core.codegen-interface` (21 s) through `std.codegen-interface` (19 s) and interface steps up to
  `rattle.interface` (6 s). List-scheduled makespan from the measured walls: 1,538 / 769 / 396 / 220 s with
  1 / 2 / 4 / 8 processes (the measured 399 s matches the 4-process figure).
- **Peak memory**: one step at most 195 MB (`core.object`); the four processes together at most 459 MB
  (sampled every 5 s, `M/store.rss`); the driver's `/usr/bin/time -l` peak RSS 195 MB.
- **Stretch (link): done. A native `rattle` runs on the Mac.** `M/stage2/rattle`: Mach-O 64-bit executable
  arm64 (`MH_EXECUTE`, PIE, NOUNDEFS), 114,164,160 bytes, sha256
  `5da56f7c9996c94252cd9f5ccade00d9616ee70af63f1884f33bdabcf7bb8e5b`, `codesign -v` ok, links only
  libSystem and libiconv. **`rattle --help`: exit 0**, the full CLI's usage (143 lines: `build`, `bodies`,
  `logic`, `contracts`, `theorem`, `interpret`, ...). And it compiles: core's three steps for aarch64-macos
  by this `rattle` are byte-identical to the bootstrap compiler's (header hash masked).

## The tree (`M/tree`)

```sh
M=/Volumes/StorSSD/rattle/scratch/m4-2
mkdir -p $M/tree && git -C /Volumes/StorSSD/rattle archive HEAD | tar -x -C $M/tree     # HEAD 67451c706
(cd $M/tree && GIT_CEILING_DIRECTORIES=$M git apply /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.5/patch.diff)
mkdir -p $M/tree/rattle/build && ln -s /Volumes/StorSSD/rattle/rattle/build/cargo-mac $M/tree/rattle/build/cargo-mac
gen-crates.sh $M/tree/rattle > $M/tree.crates                                  # 210 crates
add-a64-targets.py $M/tree/rattle $M/tree.crates $M/changed.txt                  # 145 roots
(cd $M/tree/rattle && RATTLE_TARGET=aarch64-macos bash tools/arm64-port/W8.4/generate.sh .)   # as W8.1
gen-crates.sh $M/tree/rattle > $M/tree.crates                                  # again, with the generated roots
```

- **The graph** (`gen-crates.sh`): `crates compiler/cli/rattle` with `bootstrap/steps.sh`'s own `name`, `root`,
  `dependencies` and `crates` (as W8.4's generate.sh evals them), `RATTLE_TARGET=aarch64-macos`, so `assembler`
  is `compiler/backend/arm64/assembler` with its BUILD deps (`core arm64_encode object limits std`), and
  **without `UNPROVED`**: stage 2 is `compile_with_prover`, which keeps W8.5's `# specs only` dependencies (the
  full CLI uses `o3_graph`, `o3_interface`, ... as code). 210 crates: W9.1's 209 with `arm64_encode` added, the
  same set as W9.1's round C (`a64-crates.py`).
- **Targets** (`add-a64-targets.py`): of the 210 roots, 18 name no targets (the edition's default, both), 47
  already list both (W8.5's patch), and **145 said `#![targets("x86_64-linux")]` alone**; each became
  `#![targets("x86_64-linux", "aarch64-macos")]`. The 145 are exactly W9.1's `targets-a64.txt` minus the 46
  that W8.5 already changed (`comm` of the two lists: 145 in common, none only in mine).
  - **W9.1's 48 proof-only crates are among the 145.** The graph needs them: they are BUILD `deps` of code
    crates (no `# specs only` mark outside the stage-1 graph), so selfbuild builds each for the compile target,
    and the compiler refuses a crate that does not list it (`this crate doesn't support aarch64-macos`,
    `compiler/cli/src/messages/compile.rt:113`). Their roots hold no Rattle items, so the attribute changes
    no code. W9.1's README foresaw exactly this ("these 48 lines are to become both targets").
  - Why it is behaviour-preserving: `#![targets]` only says which targets a crate may be built for. For an
    `x86_64-linux` build nothing changes (the list still has it, and the code is the same). For aarch64-macos
    it is what lets the crate be built at all. Which code a crate compiles to is chosen by `cfg(target_*)`
    (none of the 145 roots' crates uses one; the only users in the tree are `syntax/expand`, `resolve`,
    `driver/session.rt`, `cli/arguments.rt`) and by the linked assembler (W8.5's `encoded_target()`).
- **Generated sources**: `table_listings` (antt), `logic_hashes` (`../x86-model`), `compiler_source`, by
  `RATTLE_TARGET=aarch64-macos W8.4/generate.sh`, after the edits. `compiler_source`'s HASH is
  `5e8c5bb8ae6a395b` (`cef64e847e5b73f8` before the targets edits; W8.1's tree had `16b96ddcacc02e5e`,
  before W9.1's 48 roots were in HEAD).
- **Claims**: `claims.py claim --agent M4.2 --task m4-2-targets --kind signature` on the 145 `path:line`s:
  no conflict. `claims.py verify --agent M4.2 --patch` (the 145 files of `patch.diff` that are not W8.5's):
  `145 change(s), 0 outside the claims of M4.2`. Released at the end (see below).

## The build

```sh
build.sh $M/store            # selfbuild.py build --crates $M/tree.crates --stage1 $M/stage1/bootstrap
                             #   --compile-target aarch64-macos --jobs 4 --slot .buildlock-c, nice -n 10
python3 $M/tree/rattle/tools/arm64-port/W6.3/selfbuild.py plan --rattle $M/tree/rattle --crates $M/tree.crates \
  --store $M/store --stage1 $M/stage1/bootstrap --compile-target aarch64-macos --procs 1 2 4 8 [--metric cpu]
table.py $M/tree.crates $M/last-build.build.json $M/store $M/changed.txt     # the table below
```

The compiler is W8.1's `stage2/bootstrap`, copied (`shasum -a 256`:
`ed04ae30034c7e63659258f3a38b125de4ca09eb57d2631717e1c19b5360d891`, as given) to `M/stage1/bootstrap`.
Nothing was written into `w8-*`.

**The compiler's path.** The first start used `M/compiler/bootstrap`: its `core` steps ran at ~62 % CPU.
`quiet.sh` (running with `PRIO='m4-2/|w8-W8\.1/' FAST=5 MAX_MW=30000`) only lets processes whose command
ends in `antt`, `lean`, `cadical`, `stage1/bootstrap` or `stage1b?/rattle` onto the performance cores, so a
compiler at `compiler/bootstrap` (or W8.1's `stage2/bootstrap`) stays in the background tier. I stopped that
run after 49 s (SIGTERM: selfbuild released the slot, `exit 143`; nothing was stored) and moved the binary to
`M/stage1/bootstrap` (same bytes; selfbuild's key is the binary's hash, not its path). The run above is the
second one.

**Speed against the estimate.** The brief expected ~16 min x 1.5. The measured steps are much faster than
W8.1's and W9.1's: `core.codegen-interface` took 20.6 s wall / 20.3 s user here, against 159-183 s in W8.1
(same binary) and 106 s for W9.1's stage-0-built stage 1. Since W8.1's user time was as large as its wall
time, the difference is CPU speed, not waiting: most likely the performance-core placement above (W8.1's
`stage2/bootstrap` never matched quiet.sh's list) and a less loaded Mac. I did not rerun W8.1's steps to prove
it. So "arm64 steps by this compiler are ~1.5x slower" is not confirmed by this run; on the same core class
the numbers here say nothing about that ratio.

`M/store.out` (the per-crate report), `M/store.err` (every step), `M/store/log.jsonl`, `M/store.rss`,
`M/last-build.build.json` (the build's `last-build.json`, saved before the link rerun overwrote it),
`M/plan-wall.txt`, `M/plan-cpu.txt`.

    ok 210 / 210; ran 630 steps; adopted 0 crates from selfbuild-2; linked: None
    exit 0 wall 399 s
          399,51 real       866,37 user        23,97 sys
           195084288  maximum resident set size

| step | steps | summed wall | summed CPU |
|---|---|---|---|
| interface | 210 | 644 s | 409 s |
| codegen-interface | 210 | 390 s | 181 s |
| object (`--baseline`) | 210 | 504 s | 292 s |

Longest steps: `core.codegen-interface` 20.6 s (186 MB), `proof_terms.object` 20.1 s (175 MB),
`std.codegen-interface` 18.6 s, `std.object` 17.6 s, `std.interface` 16.6 s.

### Per crate

All 210 rows (`targets`: M4.2 = changed here, both (W8.5) = already listed aarch64-macos, default = names
none; seconds are step wall times):

| crate | L | folder | targets | interface s | codegen-interface s | object s | verdict |
|---|---|---|---|---|---|---|---|
| core | 0 | `library/core` | default | 16.2 | 20.6 | 15.0 | ok |
| os | 1 | `library/os` | default | 2.2 | 1.9 | 1.3 | ok |
| access | 2 | `library/access` | default | 2.0 | 1.1 | 0.8 | ok |
| global | 1 | `library/global` | default | 2.0 | 1.8 | 1.0 | ok |
| alloc | 2 | `library/alloc` | default | 2.6 | 3.5 | 3.0 | ok |
| heap | 3 | `library/heap` | default | 2.6 | 2.0 | 1.8 | ok |
| std | 4 | `library/std` | default | 16.6 | 18.6 | 17.6 | ok |
| accepted | 5 | `compiler/antt/accepted` | default | 2.4 | 0.6 | 1.2 | ok |
| std_lemmas | 5 | `compiler/lemmas/std` | default | 3.9 | 0.7 | 1.5 | ok |
| goal_lemmas | 6 | `compiler/lemmas/goals` | default | 2.2 | 1.1 | 1.5 | ok |
| limits | 7 | `compiler/limits` | both (W8.5) | 2.1 | 1.0 | 1.3 | ok |
| base | 8 | `compiler/base` | both (W8.5) | 2.1 | 1.1 | 0.9 | ok |
| encoding | 9 | `compiler/encoding` | both (W8.5) | 2.1 | 3.1 | 1.9 | ok |
| pool | 8 | `compiler/pool` | both (W8.5) | 3.2 | 2.0 | 1.7 | ok |
| parallel | 9 | `compiler/pool/parallel` | both (W8.5) | 3.3 | 1.1 | 1.0 | ok |
| antt | 10 | `compiler/antt` | M4.2 | 3.3 | 1.6 | 3.5 | ok |
| stack | 8 | `compiler/base/stack` | both (W8.5) | 3.2 | 1.4 | 1.4 | ok |
| mir | 10 | `compiler/mir` | both (W8.5) | 3.7 | 1.6 | 2.5 | ok |
| memo | 7 | `compiler/base/memo` | both (W8.5) | 2.8 | 1.0 | 1.3 | ok |
| walk | 9 | `compiler/base/walk` | both (W8.5) | 7.9 | 1.1 | 1.9 | ok |
| types | 10 | `compiler/types` | both (W8.5) | 3.6 | 3.0 | 6.0 | ok |
| foreign | 11 | `compiler/backend/abi/ffi/foreign` | both (W8.5) | 3.3 | 1.4 | 2.5 | ok |
| layout | 11 | `compiler/backend/abi/layout` | both (W8.5) | 6.3 | 1.1 | 2.7 | ok |
| object | 10 | `compiler/backend/object` | both (W8.5) | 3.2 | 1.2 | 2.7 | ok |
| arm64_encode | 5 | `compiler/backend/arm64/encode` | both (W8.5) | 4.0 | 2.9 | 2.0 | ok |
| assembler | 11 | `compiler/backend/arm64/assembler` | both (W8.5) | 2.1 | 0.8 | 2.5 | ok |
| adapters | 12 | `compiler/backend/abi/ffi/adapters` | both (W8.5) | 3.6 | 1.2 | 2.2 | ok |
| runtime | 12 | `compiler/backend/runtime` | both (W8.5) | 3.2 | 1.2 | 3.4 | ok |
| hosted | 13 | `compiler/backend/abi/ffi/hosted` | both (W8.5) | 4.3 | 2.3 | 2.5 | ok |
| table_listings | 12 | `build/compiler/backend/abi/tables/listings` | both (W8.5) | 4.4 | 3.4 | 4.6 | ok |
| table_linking | 12 | `compiler/backend/abi/tables/linking` | M4.2 | 6.1 | 1.4 | 1.4 | ok |
| recipes | 13 | `compiler/backend/abi/tables/recipes` | both (W8.5) | 3.6 | 1.5 | 2.4 | ok |
| tables | 14 | `compiler/backend/abi/tables` | both (W8.5) | 1.6 | 2.3 | 1.3 | ok |
| x64_refinement | 12 | `compiler/backend/codegen/baseline/refinement` | M4.2 | 3.3 | 1.1 | 1.7 | ok |
| x64_backend | 14 | `compiler/backend/codegen/baseline` | both (W8.5) | 3.7 | 1.1 | 3.3 | ok |
| wide_run | 5 | `compiler/backend/codegen/optimizing/run` | default | 3.2 | 0.8 | 0.6 | ok |
| machine | 6 | `compiler/backend/x86/machine` | M4.2 | 2.2 | 1.3 | 1.7 | ok |
| x64 | 7 | `compiler/backend/x86/inst` | M4.2 | 2.0 | 2.1 | 0.9 | ok |
| x64_support | 8 | `compiler/backend/x86/support` | M4.2 | 2.9 | 2.1 | 1.6 | ok |
| parts | 9 | `compiler/backend/x86/encode/parts` | M4.2 | 3.1 | 0.4 | 1.2 | ok |
| x64_theory | 8 | `compiler/backend/x86/theory/laws` | M4.2 | 2.1 | 0.9 | 1.4 | ok |
| x64_performs | 10 | `compiler/backend/x86/theory/performs` | M4.2 | 4.7 | 1.3 | 1.8 | ok |
| x86_processor | 11 | `compiler/backend/refinement/x86` | M4.2 | 3.2 | 1.0 | 1.1 | ok |
| assembler_theory | 12 | `compiler/backend/x86/assembler/theory` | M4.2 | 3.1 | 1.9 | 1.7 | ok |
| o3_interface | 15 | `compiler/backend/codegen/common/interface` | M4.2 | 1.6 | 0.7 | 1.7 | ok |
| ids | 7 | `compiler/backend/codegen/optimizing/ir/ids` | M4.2 | 2.1 | 1.9 | 1.6 | ok |
| wide_limits | 7 | `compiler/limits/optimizing` | M4.2 | 2.1 | 1.9 | 1.7 | ok |
| mid | 8 | `compiler/backend/codegen/optimizing/ir/mid` | M4.2 | 3.0 | 1.1 | 2.0 | ok |
| o3_graph | 16 | `compiler/backend/codegen/common/graph` | M4.2 | 1.9 | 0.9 | 2.2 | ok |
| link | 11 | `compiler/backend/link` | both (W8.5) | 3.3 | 1.1 | 2.5 | ok |
| linux | 12 | `compiler/backend/refinement/linux` | M4.2 | 3.0 | 1.4 | 1.1 | ok |
| runtime_theory | 13 | `compiler/backend/runtime/theory` | M4.2 | 3.3 | 2.0 | 0.4 | ok |
| x64_linking | 16 | `compiler/backend/codegen/common/linking` | M4.2 | 3.2 | 2.1 | 1.9 | ok |
| codegen | 17 | `compiler/backend/codegen` | both (W8.5) | 3.6 | 2.5 | 4.0 | ok |
| mir_library | 18 | `compiler/backend/bodies` | both (W8.5) | 2.5 | 2.5 | 2.9 | ok |
| beside | 18 | `compiler/backend/build/beside` | M4.2 | 2.0 | 2.8 | 1.4 | ok |
| x64_routines | 13 | `compiler/backend/codegen/common/routines` | M4.2 | 2.0 | 1.0 | 1.5 | ok |
| assembly_theory | 13 | `compiler/backend/refinement/assembly` | M4.2 | 2.1 | 0.7 | 1.3 | ok |
| x64_assembly | 18 | `compiler/backend/codegen/common/assembly` | M4.2 | 4.1 | 1.9 | 2.6 | ok |
| assembled | 19 | `compiler/backend/build/assembled` | M4.2 | 2.2 | 2.2 | 1.4 | ok |
| evidence | 7 | `compiler/backend/passes/common/evidence` | M4.2 | 1.5 | 1.1 | 1.4 | ok |
| lanes | 19 | `compiler/backend/build/lanes` | M4.2 | 2.2 | 1.1 | 1.1 | ok |
| image_theory | 6 | `compiler/backend/codegen/optimizing/theory/back/image` | default | 2.8 | 1.4 | 1.4 | ok |
| x64_asm | 8 | `compiler/backend/codegen/optimizing/x86/asm` | M4.2 | 2.9 | 2.1 | 2.1 | ok |
| x64_assemble_theory | 10 | `compiler/backend/codegen/optimizing/x86/theory/assemble` | M4.2 | 2.7 | 1.0 | 0.7 | ok |
| o3_bytes | 16 | `compiler/backend/codegen/optimizing/emission/bytes` | M4.2 | 2.2 | 0.9 | 0.7 | ok |
| wide_low | 8 | `compiler/backend/codegen/optimizing/ir/low` | M4.2 | 1.9 | 2.0 | 1.9 | ok |
| wide_x64_low | 9 | `compiler/backend/codegen/optimizing/x86/low` | M4.2 | 3.1 | 1.6 | 1.8 | ok |
| cells_theory | 6 | `compiler/backend/codegen/optimizing/theory/cells` | default | 2.1 | 1.7 | 1.5 | ok |
| x64_layout_theory | 10 | `compiler/backend/codegen/optimizing/x86/theory/layout` | M4.2 | 3.2 | 0.7 | 1.5 | ok |
| o3_emission | 17 | `compiler/backend/codegen/optimizing/emission/theory` | M4.2 | 2.0 | 1.9 | 1.4 | ok |
| refusal | 7 | `compiler/backend/codegen/optimizing/ir/refusal` | M4.2 | 2.6 | 1.0 | 1.6 | ok |
| image | 8 | `compiler/backend/codegen/optimizing/ir/image` | M4.2 | 2.7 | 0.8 | 1.4 | ok |
| bits_theory | 7 | `compiler/backend/codegen/optimizing/theory/bits` | M4.2 | 4.0 | 1.0 | 0.9 | ok |
| support | 8 | `compiler/backend/codegen/optimizing/support` | M4.2 | 3.2 | 1.7 | 2.1 | ok |
| low_func | 9 | `compiler/backend/codegen/optimizing/ir/low_func` | M4.2 | 2.8 | 1.0 | 1.9 | ok |
| abi_theory | 8 | `compiler/backend/codegen/optimizing/theory/tables/abi` | M4.2 | 2.1 | 1.3 | 1.1 | ok |
| x64_encode | 10 | `compiler/backend/x86/encode` | M4.2 | 4.0 | 2.0 | 2.1 | ok |
| x64_assemble | 11 | `compiler/backend/codegen/optimizing/x86/assemble` | M4.2 | 2.0 | 2.8 | 1.5 | ok |
| ids_func | 8 | `compiler/backend/codegen/optimizing/ir/ids_func` | M4.2 | 3.9 | 0.9 | 1.7 | ok |
| block_order | 10 | `compiler/backend/codegen/optimizing/passes/order` | M4.2 | 2.1 | 1.0 | 2.1 | ok |
| equation | 9 | `compiler/backend/codegen/optimizing/ir/equation` | M4.2 | 2.9 | 1.1 | 1.3 | ok |
| alloc_theory | 10 | `compiler/backend/codegen/optimizing/theory/back/alloc` | M4.2 | 2.2 | 1.0 | 1.2 | ok |
| low_pairs | 11 | `compiler/backend/codegen/optimizing/ir/low_pairs` | M4.2 | 1.6 | 1.9 | 2.1 | ok |
| x64_convention | 8 | `compiler/backend/codegen/optimizing/x86/convention` | M4.2 | 3.1 | 1.7 | 1.6 | ok |
| x64_machine | 12 | `compiler/backend/codegen/optimizing/x86/target` | M4.2 | 2.0 | 1.1 | 1.7 | ok |
| x64_layout | 13 | `compiler/backend/codegen/optimizing/x86/layout` | M4.2 | 3.1 | 3.1 | 1.6 | ok |
| hooks | 7 | `compiler/backend/hooks` | M4.2 | 2.0 | 1.4 | 0.3 | ok |
| o3_emit | 18 | `compiler/backend/codegen/optimizing/emit` | M4.2 | 2.5 | 2.2 | 2.6 | ok |
| equation_func | 10 | `compiler/backend/codegen/optimizing/ir/equation_func` | M4.2 | 2.1 | 0.7 | 1.8 | ok |
| register_alloc | 10 | `compiler/backend/codegen/optimizing/passes/alloc` | M4.2 | 3.5 | 1.2 | 2.3 | ok |
| lanes_theory | 9 | `compiler/backend/codegen/optimizing/theory/lanes` | M4.2 | 2.9 | 0.9 | 1.4 | ok |
| mid_func | 10 | `compiler/backend/codegen/optimizing/ir/mid_func` | M4.2 | 4.1 | 1.0 | 2.2 | ok |
| mid_flow | 11 | `compiler/backend/codegen/optimizing/ir/mid_flow` | M4.2 | 3.1 | 2.2 | 2.7 | ok |
| simplify_theory | 9 | `compiler/backend/codegen/optimizing/theory/middle/simplify` | M4.2 | 3.5 | 1.4 | 0.7 | ok |
| mid_pairs | 11 | `compiler/backend/codegen/optimizing/ir/mid_pairs` | M4.2 | 3.1 | 2.1 | 2.1 | ok |
| check_rename | 12 | `compiler/backend/codegen/optimizing/passes/check_rename` | M4.2 | 2.3 | 0.4 | 1.9 | ok |
| check_reshape | 12 | `compiler/backend/codegen/optimizing/passes/check_reshape` | M4.2 | 2.2 | 2.1 | 1.8 | ok |
| lower_build | 9 | `compiler/backend/codegen/optimizing/theory/lowering/building` | M4.2 | 2.2 | 0.8 | 1.4 | ok |
| lower_theory | 9 | `compiler/backend/codegen/optimizing/theory/lowering/rules` | M4.2 | 2.8 | 0.9 | 0.3 | ok |
| lower_kit | 10 | `compiler/backend/codegen/optimizing/theory/lowering/kit` | M4.2 | 3.1 | 0.4 | 1.3 | ok |
| lower_ops | 11 | `compiler/backend/codegen/optimizing/theory/lowering/ops` | M4.2 | 3.1 | 1.8 | 0.7 | ok |
| walk_theory | 10 | `compiler/backend/codegen/optimizing/theory/middle/walk` | M4.2 | 3.8 | 1.0 | 1.3 | ok |
| walk_rules | 11 | `compiler/backend/codegen/optimizing/theory/middle/walk_rules` | M4.2 | 3.2 | 1.2 | 1.2 | ok |
| expand_theory | 12 | `compiler/backend/codegen/optimizing/theory/middle/expand` | M4.2 | 3.1 | 2.0 | 1.4 | ok |
| shallow | 9 | `compiler/base/shallow` | M4.2 | 1.6 | 1.0 | 2.1 | ok |
| expand | 13 | `compiler/backend/codegen/optimizing/passes/expand` | M4.2 | 4.3 | 1.1 | 1.1 | ok |
| idle_theory | 10 | `compiler/backend/codegen/optimizing/theory/middle/idle` | M4.2 | 3.0 | 0.8 | 1.5 | ok |
| counted_theory | 11 | `compiler/backend/codegen/optimizing/theory/middle/counted` | M4.2 | 2.1 | 1.0 | 1.7 | ok |
| loops | 12 | `compiler/backend/codegen/optimizing/passes/loops` | M4.2 | 3.0 | 0.6 | 1.0 | ok |
| selected | 12 | `compiler/backend/codegen/optimizing/theory/back/selected` | M4.2 | 2.2 | 1.4 | 1.3 | ok |
| select_base | 13 | `compiler/backend/codegen/optimizing/passes/select_base` | M4.2 | 3.1 | 2.2 | 1.1 | ok |
| lower_wordwise | 12 | `compiler/backend/codegen/optimizing/theory/lowering/wordwise` | M4.2 | 2.0 | 1.1 | 1.0 | ok |
| vector_theory | 13 | `compiler/backend/codegen/optimizing/theory/middle/vector` | M4.2 | 2.2 | 1.2 | 1.4 | ok |
| vector | 14 | `compiler/backend/codegen/optimizing/passes/vector` | M4.2 | 2.6 | 1.4 | 2.7 | ok |
| packs_theory | 13 | `compiler/backend/codegen/optimizing/theory/middle/packs` | M4.2 | 2.1 | 0.8 | 1.7 | ok |
| versions_theory | 11 | `compiler/backend/codegen/optimizing/theory/middle/versions` | M4.2 | 2.1 | 0.9 | 0.5 | ok |
| pipeline_theory | 14 | `compiler/backend/codegen/optimizing/theory/pipeline` | M4.2 | 2.9 | 1.2 | 1.5 | ok |
| simplify | 15 | `compiler/backend/codegen/optimizing/passes/simplify` | M4.2 | 5.1 | 3.5 | 12.0 | ok |
| tails | 13 | `compiler/backend/codegen/optimizing/passes/tails` | M4.2 | 3.1 | 0.9 | 1.8 | ok |
| assumed | 10 | `compiler/backend/codegen/optimizing/assumed` | M4.2 | 2.0 | 1.1 | 0.9 | ok |
| columns_theory | 10 | `compiler/backend/codegen/optimizing/theory/middle/columns` | M4.2 | 4.0 | 0.9 | 0.6 | ok |
| columns | 16 | `compiler/backend/codegen/optimizing/passes/columns` | M4.2 | 2.6 | 1.1 | 1.9 | ok |
| check_alloc | 12 | `compiler/backend/codegen/optimizing/passes/check_alloc` | M4.2 | 1.6 | 1.0 | 2.1 | ok |
| share | 14 | `compiler/backend/codegen/optimizing/passes/share` | M4.2 | 2.3 | 2.9 | 1.1 | ok |
| x64_halves | 8 | `compiler/backend/codegen/optimizing/x86/halves` | M4.2 | 2.0 | 1.1 | 2.0 | ok |
| x64_double_theory | 11 | `compiler/backend/codegen/optimizing/x86/theory/double` | M4.2 | 3.2 | 1.1 | 0.8 | ok |
| x64_double | 13 | `compiler/backend/codegen/optimizing/x86/double` | M4.2 | 2.8 | 1.1 | 2.6 | ok |
| x64_select_theory | 13 | `compiler/backend/codegen/optimizing/x86/theory/select` | M4.2 | 2.2 | 0.6 | 0.8 | ok |
| x64_select | 14 | `compiler/backend/codegen/optimizing/x86/select` | M4.2 | 2.4 | 1.1 | 3.8 | ok |
| o3_passes | 17 | `compiler/backend/codegen/optimizing/passes` | M4.2 | 3.6 | 2.4 | 2.2 | ok |
| o3_given | 18 | `compiler/backend/codegen/optimizing/emission/given` | M4.2 | 1.7 | 1.6 | 1.1 | ok |
| o3_pipeline | 19 | `compiler/backend/codegen/optimizing/pipeline` | M4.2 | 3.1 | 2.0 | 2.2 | ok |
| o3_refinement | 17 | `compiler/backend/codegen/common/refinement` | M4.2 | 2.2 | 1.9 | 2.9 | ok |
| o3_tracking | 16 | `compiler/backend/codegen/common/tracking` | M4.2 | 2.2 | 1.3 | 1.7 | ok |
| o3_rules | 18 | `compiler/backend/codegen/common/rules` | M4.2 | 2.1 | 2.0 | 2.1 | ok |
| o3_lanes | 19 | `compiler/backend/codegen/common/lanes` | M4.2 | 2.0 | 1.6 | 1.8 | ok |
| o3_words | 19 | `compiler/backend/codegen/common/words` | M4.2 | 1.9 | 1.9 | 2.2 | ok |
| o3_homes | 12 | `compiler/backend/codegen/optimizing/homes` | M4.2 | 2.2 | 3.2 | 1.3 | ok |
| to_mid | 20 | `compiler/backend/codegen/optimizing/lowering` | M4.2 | 3.6 | 3.0 | 4.5 | ok |
| fallback | 9 | `compiler/backend/fallback` | M4.2 | 1.6 | 0.7 | 2.5 | ok |
| o3 | 21 | `compiler/backend/codegen/optimizing` | M4.2 | 2.7 | 1.4 | 2.5 | ok |
| profile | 9 | `compiler/backend/profile` | M4.2 | 2.1 | 1.2 | 2.5 | ok |
| o3_worker | 22 | `compiler/backend/codegen/optimizing/worker` | M4.2 | 3.5 | 1.5 | 2.5 | ok |
| flat_ir | 16 | `compiler/backend/codegen/quick/ir` | M4.2 | 4.0 | 1.0 | 1.1 | ok |
| flat_stages | 18 | `compiler/backend/codegen/quick/stages` | M4.2 | 3.8 | 1.7 | 1.2 | ok |
| flat_machine | 17 | `compiler/backend/codegen/quick/machine` | M4.2 | 3.1 | 1.8 | 2.2 | ok |
| flat_rules | 19 | `compiler/backend/codegen/quick/rules` | M4.2 | 1.7 | 1.8 | 1.9 | ok |
| flat_emission | 20 | `compiler/backend/codegen/quick/emission` | M4.2 | 2.8 | 2.0 | 2.0 | ok |
| flat_sweeping | 20 | `compiler/backend/codegen/quick/sweeping` | M4.2 | 2.9 | 0.8 | 1.2 | ok |
| specializer_rules | 5 | `compiler/backend/passes/quick-specialize/rules` | default | 2.1 | 0.7 | 1.3 | ok |
| specializer_passes | 6 | `compiler/backend/passes/quick-specialize/passes` | default | 1.8 | 1.2 | 0.9 | ok |
| resume | 11 | `compiler/backend/passes/common/resume` | M4.2 | 3.2 | 1.1 | 2.3 | ok |
| inlined | 18 | `compiler/backend/passes/common/executable` | M4.2 | 2.2 | 0.9 | 0.8 | ok |
| recursion_outcome | 11 | `compiler/backend/passes/recursion/outcome` | M4.2 | 2.2 | 0.6 | 1.7 | ok |
| recurred | 19 | `compiler/backend/passes/recursion/executable` | M4.2 | 2.2 | 2.1 | 1.8 | ok |
| folded | 20 | `compiler/backend/passes/statics/executable` | M4.2 | 3.4 | 2.2 | 2.1 | ok |
| static_loads | 21 | `compiler/backend/passes/statics/pass` | M4.2 | 2.2 | 2.2 | 2.9 | ok |
| base_slices | 5 | `compiler/base/slices` | default | 2.0 | 1.1 | 0.6 | ok |
| specializer | 22 | `compiler/backend/passes/quick-specialize` | M4.2 | 4.1 | 1.9 | 4.3 | ok |
| flat | 23 | `compiler/backend/codegen/quick` | M4.2 | 4.5 | 3.1 | 6.3 | ok |
| rewrite | 21 | `compiler/backend/passes/optimize/rewrite` | M4.2 | 2.2 | 3.2 | 2.5 | ok |
| apply | 22 | `compiler/backend/passes/optimize/apply` | M4.2 | 3.4 | 0.8 | 1.0 | ok |
| pruned | 19 | `compiler/backend/passes/prune/executable` | M4.2 | 3.2 | 2.5 | 2.1 | ok |
| pruning | 20 | `compiler/backend/passes/prune/pass` | M4.2 | 2.5 | 2.1 | 2.0 | ok |
| specialized | 21 | `compiler/backend/passes/quick-specialize/executable` | M4.2 | 2.0 | 1.9 | 2.2 | ok |
| specializing | 24 | `compiler/backend/build/specializing` | M4.2 | 2.6 | 1.8 | 2.8 | ok |
| one_thread | 20 | `compiler/backend/passes/atomics/executable` | M4.2 | 3.1 | 1.8 | 0.7 | ok |
| rewrite_theory | 22 | `compiler/backend/build/theory` | M4.2 | 4.4 | 2.2 | 0.7 | ok |
| plain_atomics | 21 | `compiler/backend/passes/atomics/pass` | M4.2 | 3.0 | 2.3 | 0.6 | ok |
| mir_optimizer | 22 | `compiler/backend/passes/optimize` | M4.2 | 4.7 | 3.8 | 5.6 | ok |
| recursion | 12 | `compiler/backend/passes/recursion/pass` | M4.2 | 1.5 | 0.8 | 2.1 | ok |
| backend | 25 | `compiler/backend/build` | M4.2 | 4.6 | 2.8 | 3.0 | ok |
| objects | 26 | `compiler/backend/build/objects` | M4.2 | 3.8 | 2.9 | 3.3 | ok |
| field_order | 12 | `compiler/lower/order` | both (W8.5) | 2.4 | 0.8 | 2.5 | ok |
| syntax | 9 | `compiler/syntax` | both (W8.5) | 3.7 | 3.7 | 3.5 | ok |
| expansion | 10 | `compiler/syntax/expand` | both (W8.5) | 2.5 | 1.3 | 3.7 | ok |
| traits | 11 | `compiler/traits` | both (W8.5) | 2.5 | 2.5 | 4.0 | ok |
| resolve | 13 | `compiler/resolve` | both (W8.5) | 4.7 | 3.6 | 11.2 | ok |
| link_versions | 18 | `compiler/backend/link/versions` | both (W8.5) | 2.4 | 1.7 | 2.6 | ok |
| link_prune | 11 | `compiler/backend/link/prune` | both (W8.5) | 3.0 | 1.7 | 2.2 | ok |
| file_header | 7 | `compiler/cli/header` | both (W8.5) | 2.0 | 0.8 | 0.3 | ok |
| compiler_source | 1 | `build/compiler/cli/source-hash` | default | 3.0 | 0.5 | 1.0 | ok |
| sparse_file | 11 | `compiler/cli/sparse` | both (W8.5) | 1.7 | 1.1 | 1.3 | ok |
| body | 11 | `compiler/body` | both (W8.5) | 3.5 | 2.3 | 1.4 | ok |
| known | 12 | `compiler/known` | both (W8.5) | 3.2 | 1.5 | 2.2 | ok |
| borrowck | 13 | `compiler/borrowck` | both (W8.5) | 3.4 | 2.6 | 4.1 | ok |
| files | 9 | `compiler/driver/files` | both (W8.5) | 2.5 | 1.2 | 1.3 | ok |
| held | 12 | `compiler/traits/held` | both (W8.5) | 3.0 | 1.2 | 2.4 | ok |
| typeck | 14 | `compiler/typeck` | both (W8.5) | 4.2 | 2.9 | 4.6 | ok |
| elaborate | 15 | `compiler/elaborate` | both (W8.5) | 4.5 | 3.0 | 6.5 | ok |
| engine | 9 | `compiler/engine` | both (W8.5) | 2.1 | 2.0 | 2.1 | ok |
| interpreter | 12 | `compiler/interpreter` | both (W8.5) | 2.4 | 2.3 | 1.9 | ok |
| lower | 13 | `compiler/lower` | both (W8.5) | 2.4 | 2.2 | 2.9 | ok |
| lang_items | 11 | `compiler/types/lang_items` | both (W8.5) | 2.7 | 2.2 | 2.5 | ok |
| driver | 19 | `compiler/driver` | both (W8.5) | 4.2 | 3.8 | 7.2 | ok |
| cli | 20 | `compiler/cli` | both (W8.5) | 3.1 | 4.0 | 4.8 | ok |
| quote | 11 | `compiler/proving/quote` | M4.2 | 2.8 | 1.9 | 2.5 | ok |
| drafts | 11 | `compiler/proving/drafts` | M4.2 | 3.5 | 2.5 | 2.0 | ok |
| statements | 12 | `compiler/proving/statements` | M4.2 | 4.7 | 4.8 | 12.3 | ok |
| goals | 13 | `compiler/proving/goals` | M4.2 | 3.8 | 2.8 | 2.0 | ok |
| logic_hashes | 1 | `build/compiler/proving/logic-hashes` | default | 2.4 | 1.6 | 0.8 | ok |
| known_logic | 11 | `compiler/proving/known-logic` | M4.2 | 2.3 | 0.9 | 1.9 | ok |
| derivation | 14 | `compiler/proving/derivation` | M4.2 | 3.8 | 1.4 | 2.6 | ok |
| descriptions | 12 | `compiler/proving/descriptions` | M4.2 | 2.2 | 1.7 | 6.4 | ok |
| levels | 13 | `compiler/proving/levels` | M4.2 | 3.0 | 3.3 | 3.7 | ok |
| proof_terms | 15 | `compiler/proving/proof-terms` | M4.2 | 6.5 | 4.5 | 20.1 | ok |
| validation | 13 | `compiler/proving/validation` | M4.2 | 3.5 | 2.8 | 2.2 | ok |
| prover | 18 | `compiler/proving/prover` | M4.2 | 5.9 | 4.3 | 9.3 | ok |
| rattle | 27 | `compiler/cli/rattle` | M4.2 | 5.8 | 2.6 | 3.5 | ok |

## Fixes, failures, blockers

- **Failures: none.** So there was nothing to fix beyond the targets lines: no source issue (no crate that
  assumes x86 at build time, no missing A64 path in a generator) and no compiler bug in the arm64 path
  showed up while compiling 1.04 M lines of Rattle for aarch64-macos.
- **The O3 and quick generators build for aarch64-macos as they are** (all 79 O3 crates, the 7 `flat_*`
  quick crates, the 19 MIR pass crates, `x64_encode`, ...). They are x86 *code generators*, but as Rattle
  programs they are plain code that compiles for any target; none has a `cfg(target_*)` or a
  target-specific item. What stays x86-only is what they *produce*, not whether they build:
  - `object` without `--baseline` runs `bodies::object` (`compiler/cli/rattle/src/main.rt:113-115`) and the
    O3/quick pipelines, whose instruction selection and encoding are x86 (`x64_select`, `x64_layout`,
    `x64_encode`, `flat_*`). For `--target aarch64-macos` the native `rattle` has to use `--baseline` (A7 of
    W9.1, M5/M6). Not run here.
  - `hosted.rt:57` refuses hosted images for anything but `X64Linux` (by design, A5), and `imports` refuses
    aarch64-macos (`compiler/cli/src/steps.rt:188-194`): the Mac form is the hosted Mach-O object below.
  - So the CLI does not need to be built without them: it builds whole, with baseline code only for now.
- **Driver note (not fixed, harmless):** W8.5's `make-patch.py` skips every folder named `build` or `target`,
  which drops 8 crate roots under `compiler/backend/build/*` and `codegen/optimizing/x86/target` from a patch.
  `make-patch.py` here skips them only when they hold no `BUILD.bazel` (W8.5's own patch was not affected: it
  has no file there).

## Stretch: linking the native `rattle` (M4 step 3)

Commands (`M/stage2.log` is the run's output):

```sh
warm-image.sh $M/tree/rattle $M/image/antt.shims.x86-w91     # Cargo deps, .buildlock-i, -j 4: 106 min
link-mac.sh $M/store $M/stage2                                # shims, link, image, --help
smoke-core.sh $M/stage1/rattle $M/store $M/smoke-core         # core's steps by the native rattle
```

| step | command | result |
|---|---|---|
| shims | `bootstrap shims --crate-name antt --target aarch64-macos` + the `--interface`/`--codegen-interface` of antt's 10 dependencies from the store | exit 0, 1 s, 64 MB; `antt.shims` 70,667 bytes, **identical** (`diff`) to W9.1's x86-64 one |
| the program's object | `selfbuild.py build ... --link` (all 630 steps cached; `link --unproved --target aarch64-macos` over the 210 objects) | exit 0, 9.5 s, RSS 435 MB. `steps.rt` took the `link_hosted_mach_object` path: `rattle.o`, Mach-O 64-bit object arm64 (MH_OBJECT), 68,803,576 bytes, defines `_main`, 158 undefined symbols: 141 `_rattle_shim_*` (antt), libSystem (`_pthread_*`, `_mprotect`, `_exit`), the runtime's C half (`_rattle_darwin_*`, `_rattle_linux_call`) and `__mh_execute_header` |
| C halves | `clang -arch arm64 -Wall -Werror -O2 -c` of `runtime/darwin/shim.c` and `threads.c` (as P3.9's link.sh) | ok |
| the image | P4.3's `link-image.sh antt.shims rattle rattle.o shim.o threads.o`, `CARGO_JOBS=4`, slot `.buildlock-i` (Cargo `rustc --release --offline --target aarch64-apple-darwin --bin image`, fat LTO, `-Clink-arg=` for the three objects, then Apple's ld via cc, ad hoc signature) | exit 0, **4,723 s** (78.6 min, nearly all the single-threaded fat-LTO compile of `image`; the dependencies were already built by `warm-image.sh`, 106 min, `antt_elab` alone ~95 min), peak RSS 3.4 GB. The lock check (no crate outside antt's Cargo.lock) passed |
| run | `rattle --help` | **exit 0**, 143 lines of usage, `M/stage2/help.txt` |
| compile | `smoke-core.sh`: `rattle interface` / `codegen-interface` / `object --baseline` of `library/core`, `--target aarch64-macos` (the store's own options) | exit 0 each, 18 / 19 / 20 s; 1,107,265 / 517,518 / 13,566,419 bytes, **each byte-identical** to the bootstrap compiler's output in the store once the header's 16-hex-digit source hash is masked (W8.1's method). The header says `rattle 5e8c5bb8ae6a395b`, the tree's `compiler_source`: so the binary is the full CLI built from this tree. `M/smoke-core.txt` |

Notes:
- `link-image.sh` names only shim.o in its comment (written before threads.c existed); the program also needs
  `threads.o` (`_rattle_darwin_*`), which link-mac.sh passes as a third object. No change to P4.3's script.
- Both Cargo runs went through the user's `sccache` wrapper (from `~/.cargo`, which `env -i` keeps reading)
  and ran in the background QoS tier (quiet.sh fasts only antt/stage-1 processes), so their times are
  E-core times on a Mac at load 16-18.
- Not run: any proof step of the native `rattle` (`logic`, `contracts`, `theorem`, `typing`, `verdict`), a
  `rattle build`, the arm64 ladder with it, a stage 3 (the native `rattle` rebuilding itself), and code
  generation without `--baseline` (O3/quick write x86, see above). Where it stops: after the smoke test; M4
  step 3 (the image) is done for this tree, its remaining work is wiring (a `--link` path for aarch64 in
  selfbuild.py, now that HEAD has P5.1's `link --executable`, which could replace Apple's ld here once it
  links Rust objects too) and the tests above.

## Files

| file | what |
|---|---|
| `README.md` | this |
| `targets.diff` | **the targets lines alone (145 files), against the new HEAD 0458e99d7** (which has W8.5's patch, W8.1's `--mac-link` and P5.1's). `git apply --check` passes there; applied to `git archive 0458e99d7` it leaves no root of the 210-crate graph (`gen-crates.sh`, same graph) with `x86_64-linux` alone. It also applies to 67451c706 + W8.5 |
| `patch.diff` | HEAD (67451c706, the base of this run) -> `M/tree`: 203 files, W8.5's 58 (their hunks byte-identical to `W8.5/patch.diff`) and the 145 targets lines. `git apply --check` passes at the repository root; applied to a fresh `git archive HEAD` (with `GIT_CEILING_DIRECTORIES`) it gives `M/tree`'s `compiler`, `library`, `third_party`, `.github` and `bootstrap/steps.sh` (`diff -r` / `cmp` silent). Generated `build/` files are not in it (run generate.sh) |
| `gen-crates.sh RATTLE [TOP]` | the .crates list of stage 2 (steps.sh's functions, RATTLE_TARGET=aarch64-macos, no UNPROVED) |
| `add-a64-targets.py RATTLE CRATES [LIST]` | `"x86_64-linux"` alone -> both, in the roots of a .crates list |
| `build.sh STORE` | the build (selfbuild, jobs 4, `.buildlock-c`, nice 10, RSS sampler) |
| `warm-image.sh RATTLE SHIMS` | the image's Cargo dependencies for aarch64-apple-darwin, as link-image.sh would build them (`--lib`), under `.buildlock-i` |
| `link-mac.sh STORE OUT` | shims, `link --unproved` (hosted Mach-O object), shim.o/threads.o, P4.3's link-image.sh, `rattle --help` |
| `make-patch.py HEAD TREE OUT` | W8.5's, without dropping crate folders named build/target |
| `table.py` | the per-crate table |
| `smoke-core.sh RATTLE STORE OUT` | core's three steps by the native rattle, compared (masked header) with the store's |

**The base.** The run used HEAD 67451c706 + W8.5's patch.diff. While it ran, `arm64-macos` moved to 0458e99d7,
which contains W8.5's patch, W8.1's `--mac-link` and P5.1's `link --executable`. Nothing was rebuilt for that.
`patch.diff` is against 67451c706 (it does not apply at 0458e99d7: W8.5's half is already there);
`targets.diff` is the part that is new here, against 0458e99d7.

**Claims.** 145 `signature` claims (`M4.2`, task `m4-2-targets`), no conflict; `verify`: 145 changes, 0 outside;
released at the end (`released 145 claim(s) of M4.2`).

**Slots.** `.buildlock-c`: selfbuild (the build, the link rerun), the shims step and smoke-core.sh;
`.buildlock-i`: warm-image.sh and the image step. Each was taken with mkdir and removed on exit (both are
free now). Outside the repository nothing was changed (no rustup or Homebrew change).

Scratch (`M`, not in git): `tree/` (the tree, with `build/cargo` holding the Cargo target folder), `head/` (the
HEAD archive for the patch), `head2/` (0458e99d7 + targets.diff, the check), `stage1/bootstrap` (the
compiler), `stage1/rattle` (a `cp -c` of `stage2/rattle`, for quiet.sh), `store/`, `stage2/` (`antt.shims`,
`rattle.o`, `shim.o`, `threads.o`, `rattle`, the logs), `image/warm.log`, `smoke-core/`.
