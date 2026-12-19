# W9.1: the full `rattle` CLI built by the native stage 1 (M4 preparation)

Goal: build `compiler/cli/rattle` (the whole command: prover, `logic`, `contracts`, `theorem`, `typing`,
`verdict`, the interpreter, the O3 and quick generators, the incremental build, the test runner) with
the native Rattle compiler on the Mac, and find what blocks a native `rattle` with the prover.

Everything below ran on the M3 Pro on 2026-12-19, in `scratch/w9-W9.1` (a `git archive` of HEAD
`cfb560c11`, then `tools/arm64-port/W6.3/generate.sh`), with W6.3's native stage 1 (arm64 Mach-O that
emits x86-64 ELF, sha256 `6678f0ef...3829`, copied to `scratch/w9-W9.1/stage1/bootstrap`), slot
`.buildlock-e`, `nice -n 10`, 4 processes.

## Answer in short

- **Upstream builds the full CLI with stage 1.** `bootstrap.sh`'s "Stage 2" is `compile_with_prover
  build/stage1/bootstrap build/stage2`: the bootstrap compiler compiles all of `compiler/cli/rattle`'s
  crates (`interface`, `codegen-interface`, `object --baseline`), writes `antt.shims` (`shims` of
  `compiler/antt`) and `rattle.imports` (`imports` over the objects); Cargo builds the image (antt, the
  facade and musl, `build_image`); then stage 1 links them (`link --unproved --image`). Stage 2 is that
  full compiler, slow because it is baseline code; stage 3 (a dev build) is built by stage 2. The
  bootstrap compiler's own comment says so: "Only the steps that compile, with no optimizer, prover or
  antt. They are enough to build the whole `rattle` command" (`compiler/cli/bootstrap/src/main.rt:4`).
  The steps it refuses (`compiler/cli/src/lib.rt:46`: `theorem`, `logic`, `contracts`, ...) are steps
  the *result* has, not steps needed to *build* it.
- **Our native stage 1 builds stage 2's whole crate set now**: 209 of 209 crates for `x86_64-linux`
  (all three steps), after one source fix in 48 proof-only crates (`patch.diff`). `shims` and
  `imports` work too, Cargo cross-builds the musl image on the Mac, and stage 1 links them: **`stage2/rattle`, the full compiler as an x86-64 Linux ELF** (static-pie, 134,031,120 bytes, sha256
  `94eab04dea98b954...`). It was not run: this Mac runs no x86 code.
- **The same graph also builds with the A64 assembler in place of the x86 one** (round C, W6.1's
  swap applied to the full graph, 210 crates with `arm64_encode`): 210 of 210 ok, and that variant links too.
- **What stage 2 needs that stage 1 lacks** is nothing inside Rattle. Outside it: the image, a Rust
  program (antt + `compiler/antt-facade` + allocator) built by Cargo; on Linux for
  `x86_64-unknown-linux-musl`, on the Mac for `aarch64-apple-darwin` (P4.3's `link-image.sh`).

## 1. The crate graph

`selfbuild.py graph --top compiler/cli/rattle` (BUILD.bazel deps, transitively, as `steps.sh`'s
`crates` does): **209 crates**, against 76 for `compiler/cli/bootstrap`. 75 are shared (all of
bootstrap's but `bootstrap` itself), **134 are new**. Lines are of the `.rt` files under each crate's
`src/` (links into `third_party/` followed) and of the `.antt` files under `specs/` and `proofs/`.

| | crates | `.rt` lines | `.antt` lines (specs, proofs) |
|---|---|---|---|
| shared with bootstrap | 75 | 506,716 | 692,578 |
| new in `rattle` | 134 | 530,167 | 587,024 |
| all | 209 | 1,036,883 | 1,279,602 |

The new crates by part:

| part | crates | `.rt` lines | `.antt` lines | proof-only crates that needed the fix |
|---|---|---|---|---|
| O3 generator (`backend/codegen/optimizing`, `codegen/common`) | 79 | 211,600 | 329,906 | 34 |
| prover (`compiler/proving/*`: prover, proof_terms, statements, descriptions, derivation, goals, levels, quote, validation, drafts, known_logic, logic_hashes) | 12 | 184,336 | 29,905 | 0 |
| MIR passes (`backend/passes`) | 19 | 66,294 | 107,421 | 7 |
| quick generator (`codegen/quick`, the `flat_*` crates) | 7 | 44,593 | 109,728 | 5 |
| optimized build (`backend/build`: backend, objects, assembled, beside, lanes, specializing, rewrite_theory) | 7 | 10,502 | 6,123 | 1 |
| the CLI (`compiler/cli/rattle`: build, incremental and `--watch`, proofs, interpret, expand, test-list) | 1 | 6,431 | 777 | 0 |
| antt binding (`compiler/antt`, `compiler/antt/accepted`) | 2 | 3,835 | 1,077 | 0 |
| others: x64_encode, shallow, fallback, profile, hooks, base_slices, assembly_theory | 7 | 2,576 | 2,087 | 1 |

The interpreter, the engine, `driver` (with the test discovery) and `files` are already in the
bootstrap's graph; the test runner's own step (`test-list`) and the incremental/watch loop are in the
`rattle` crate (`src/testing.rt`, `src/build/incremental.rt`, `src/build/sources.rt`; `--watch` polls
file times in a loop (`wait_for_change`), it uses no inotify).

What the crates need besides Rattle source:

- **cc_deps**: none. `compiler/cli/rattle/BUILD.bazel` has `cc_deps = []`; no other crate of the 209 has
  the attribute.
- **rust_deps**: one, `compiler/antt` -> `//compiler/antt-facade` (7,282 lines of Rust over antt's
  crates). Its `extern "Rust"` block (`compiler/antt/src/facade.rt:11`) is what makes the program need
  an image: the `shims` step writes the Rust side (`antt.shims`, 70,667 bytes here), and the image links
  antt, the facade and the shims.
- **Generated sources**: three genrule/printed crates. `table_listings` (shared; `antt nf` of
  `abi/tables/assembly/src/Print.antt`), `compiler_source` (shared; a hash of every `rattle` crate's
  sources, `hash_compiler`), and the new **`logic_hashes`** (`compiler/proving/logic-hashes`: the
  hashes of the AnTT libraries of `//bazel:compiler_logic`/`stated_logic`, which needs `../x86-model`
  for the call table). `generate.sh` writes all three; it already wrote `logic_hashes` for stage 1
  because `compiler_source` hashes it.
- **Bazel-only rules**: `theorem_test` (198 crates), `verdict_test`, `all_sources`, `filegroup`,
  `exports_files`, and on `rattle_binary` the attributes `o3`, `profile`, `whole_program`, `axioms`,
  `logic`, `proof_megabytes`, `threads`. None of them is read by `interface`/`codegen-interface`/`object`;
  they drive the proof steps and stages 3-5. 200 crates name a `logic` (the AnTT library set their
  specs import), which only the proof steps read.
- **`#![targets]`**: 143 of the 209 crates say `#![targets("x86_64-linux")]`; 66 name none and so take
  the edition's default, which this port widened to both targets
  (`compiler/resolve/src/collect/options.rt:51-55`). 48 of those 66 depend on an x86-only crate, directly (46) or through another of the 66 (2).

`crates.tsv` has one row per crate (name, level, new, folder, `.rt` files and lines, `.antt` lines,
targets, special rules); `graph-rattle.txt` and `graph-bootstrap.txt` are the two graphs.

## 2. Building it with the native stage 1 (`--compile-target x86_64-linux`)

Commands (scripts in this folder; `W=/Volumes/StorSSD/rattle/scratch/w9-W9.1`):

```sh
# the clone
git -C /Volumes/StorSSD/rattle archive HEAD | tar -x -C $W/tree
ln -s /Volumes/StorSSD/rattle/rattle/build/cargo-mac $W/tree/rattle/build/cargo-mac   # antt for generate.sh
(cd $W/tree/rattle && bash tools/arm64-port/W6.3/generate.sh .)
# round A: HEAD's sources
TREE=$W/tree build.sh $W/store-head --max-hours 4
# round B: the fix, in a cp -c copy (tree-fix), generate.sh rerun there, the store seeded from round A
cp -c -R $W/tree $W/tree-fix
add-targets.py $W/tree-fix/rattle $(cat targets-roots.txt); (cd $W/tree-fix/rattle && bash tools/arm64-port/W6.3/generate.sh .)
cp -c -R $W/store-head $W/store; build.sh $W/store --max-hours 4
# the rest of stage 2: shims, imports, the image, link --image
stage2.sh $W/tree-fix $W/store $W/stage2
```

`build.sh` is `selfbuild.py build --top compiler/cli/rattle --compile-target x86_64-linux --jobs 4
--slot .buildlock-e` under `nice -n 10`.

**Round A (HEAD)**: 114 ok, 15 FAIL, 80 blocked; 387 steps, 17:10:37-17:22:31 (11.9 min).
All 45 failed steps (the three steps of 15 crates) print the same error:

    error: this crate supports `aarch64-macos`, but one of its dependencies doesn't
     --> .../compiler/backend/codegen/optimizing/theory/tables/abi/src/lib.rt:1:1

This is W6.3's finding again, in the crates stage 1 lacks: proof-only crates with no `#![targets]` take
the edition's default, `[x86_64-linux, aarch64-macos]` since b21e9598d (wave 1), and depend on
`#![targets("x86_64-linux")]` crates. Stage 0 never made this check. The 15 that failed:
abi_theory, alloc_theory, assembly_theory, bits_theory, inlined, lanes_theory, lower_build,
lower_theory, o3_refinement, o3_tracking, recursion_outcome, simplify_theory, x64_assemble_theory,
x64_layout_theory, x64_routines; 33 more of the same kind were blocked behind them
and would fail the same way (computed as a fixpoint over the graph: a default-target crate with any
x86-only dependency, `targets-fix.txt`).

**The fix (`patch.diff`, 48 files, +2 lines each)**: `#![targets("x86_64-linux")]` after the leading
comment of the 48 crate roots. Each of the 48 roots is at most 6 lines long, only the license and the
crate's `//!` text ("This crate has only specs and proofs", "Only proofs live in this crate", ...):
they have no Rattle items, so their objects hold no code. Why it is behaviour-preserving: the
attribute only says which targets the crate may be built for. It restores what upstream's default was
for them (`x86_64-linux` alone) before the port widened the default, it is what each of their
dependencies already says, and for an `x86_64-linux` build it changes nothing that is compiled (W6.3's
`source-fixes.diff` did the same for 10 crates, already in HEAD). For `aarch64-macos` these 48 lines
are to become `#![targets("x86_64-linux", "aarch64-macos")]` together with their dependencies' (as
W8.4's `patch.diff` does for 47 roots), or be dropped again once every dependency lists both.

**Round B (with `patch.diff`)**: **209 of 209 ok**; 291 steps run (the 95 failed and blocked crates,
plus `compiler_source` and `cli`, whose source hash changes with the patch), 112 cached;
17:23:12-17:28:51 (5.7 min).

Times from the store (627 steps measured, user+sys CPU): work 3,668 s; critical path 411 s (28 steps,
`core.codegen-interface` 106 s, ..., `std.codegen-interface` 89 s, then interface steps up to `prover`
and `rattle`); list-scheduled makespan 3,668 / 1,834 / 984 / 598 s with 1 / 2 / 4 / 8 processes. So
the whole stage-2 crate set is about 16 minutes of wall time with 4 processes on a clean store (12 min
of round A plus 6 of round B here, with the failures in between). The heaviest steps: core
codegen-interface 106 s, std codegen-interface 89 s, proof_terms object 86 s, core interface 84 s, std
interface 77 s; the peak RSS of any step is 267 MB.

**The rest of stage 2** (`stage2.sh`):

| step | result |
|---|---|
| `shims` of `compiler/antt` (`--interface`/`--codegen-interface` of its 10 dependencies) | exit 0, 5.6 s; `antt.shims`, 70,667 bytes of Rust, starting `// Generated by \`rattle shims\`.` |
| `imports` over the 209 objects | exit 0, 19.9 s; `rattle.imports`, ELF 64-bit LSB relocatable, x86-64, 27,920 bytes |
| `link --unproved` without an image (what `selfbuild.py --link` would run) | exit 1, as it must: `error: the program calls foreign code through \`rattle_shim_antt_3a_3afacade_3a_3anew_5fpath_ae60ac048cf10120\`, so it needs an \`--image\`` |
| the image (`build_image` cross-compiled: `cargo rustc --release --offline -j 4 --target x86_64-unknown-linux-musl`, `RUSTC_WRAPPER=for-musl-mac.sh`) | exit 0 on the third try, 3,879 s (65 min; antt_elab and the fat-LTO link of `image` each ran single-threaded on the efficiency cores, where quiet.sh keeps Cargo's processes). ELF 64-bit LSB pie, x86-64, static-pie, 58,835,776 bytes, sha256 `343ff89ca750acbf...`. Its `Cargo.lock` passes `require_same_crates`. The two failed tries are blockers X2 and X3 below |
| `link --unproved --image IMAGE` over the 209 objects | exit 0, 42.9 s, RSS 632 MB: `stage2/rattle`, ELF 64-bit LSB pie, x86-64, static-pie, 134,031,120 bytes, sha256 `94eab04dea98b954ae70ff6ef045d3c500146c768eff7264323b5bdd5325187b`. `llvm-readelf`: the image's segments and the joined program's, 282 `rattle_shim_antt_*` symbols; the usage text of the full CLI is in it (`contracts ROOT`, `test-list ROOT`) |

Not run: the binary itself (x86-64 Linux only, see 4).

**Round C: the same graph with the A64 assembler** (`a64-crates.py`: `assembler` is
`compiler/backend/arm64/assembler`, which depends on the added `arm64_encode`; everything else as in
round B), `--compile-target x86_64-linux`, store seeded from round B: **210 of 210 ok**, 174 steps,
58 crates rebuilt (the assembler and the 56 crates whose interfaces changed above it, with early
cutoff keeping 152), 18:37:30-18:41:56 (4.4 min). So the O3 and quick generators, the passes, the
prover and the CLI all type check and compile against the x86-shaped A64 API, not only the stage-1
graph that W6.1 cut down. Its `imports` came out byte-identical to round B's, so the same image served,
and `link --image` gave `stage2-a64/rattle` (x86-64 ELF, 134,091,024 bytes, sha256 `21849f08...0306`).
It still says `ENCODED_TARGET = X64Linux` (A3), so it is a link check, not yet a full-CLI C2.

The per-crate table (all 209 rows): crate, level, new, folder, lines, HEAD's verdict, the
fix, and the verdict with the patch.

| crate | L | new | folder | .rt lines | .antt lines | HEAD | fix | with patch |
|---|---|---|---|---|---|---|---|---|
| core | 0 |  | `library/core` | 60075 | 190023 | ok |  | ok |
| os | 1 |  | `library/os` | 756 | 14172 | ok |  | ok |
| access | 2 |  | `library/access` | 120 | 1529 | ok |  | ok |
| global | 1 |  | `library/global` | 49 | 99 | ok |  | ok |
| alloc | 2 |  | `library/alloc` | 6107 | 21421 | ok |  | ok |
| heap | 3 |  | `library/heap` | 5025 | 36416 | ok |  | ok |
| std | 4 |  | `library/std` | 67736 | 149017 | ok |  | ok |
| accepted | 5 | yes | `compiler/antt/accepted` | 5 | 17 | ok |  | ok |
| std_lemmas | 5 |  | `compiler/lemmas/std` | 4 | 197 | ok |  | ok |
| goal_lemmas | 6 |  | `compiler/lemmas/goals` | 4 | 891 | ok |  | ok |
| limits | 7 |  | `compiler/limits` | 1171 | 99 | ok |  | ok |
| base | 8 |  | `compiler/base` | 2304 | 1522 | ok |  | ok |
| encoding | 9 |  | `compiler/encoding` | 3314 | 3743 | ok |  | ok |
| pool | 8 |  | `compiler/pool` | 1391 | 842 | ok |  | ok |
| parallel | 9 |  | `compiler/pool/parallel` | 826 | 583 | ok |  | ok |
| antt | 10 | yes | `compiler/antt` (rust_deps) | 3830 | 1060 | ok |  | ok |
| stack | 8 |  | `compiler/base/stack` | 259 | 498 | ok |  | ok |
| mir | 10 |  | `compiler/mir` | 4037 | 8629 | ok |  | ok |
| memo | 7 |  | `compiler/base/memo` | 61 | 23 | ok |  | ok |
| walk | 9 |  | `compiler/base/walk` | 1089 | 813 | ok |  | ok |
| types | 10 |  | `compiler/types` | 30774 | 26714 | ok |  | ok |
| foreign | 11 |  | `compiler/backend/abi/ffi/foreign` | 1048 | 223 | ok |  | ok |
| layout | 11 |  | `compiler/backend/abi/layout` | 6920 | 9946 | ok |  | ok |
| object | 10 |  | `compiler/backend/object` | 3502 | 3531 | ok |  | ok |
| assembler | 11 |  | `compiler/backend/x86/assembler` | 1321 | 2631 | ok |  | ok |
| adapters | 12 |  | `compiler/backend/abi/ffi/adapters` | 2333 | 462 | ok |  | ok |
| runtime | 12 |  | `compiler/backend/runtime` | 3562 | 2019 | ok |  | ok |
| hosted | 13 |  | `compiler/backend/abi/ffi/hosted` | 2381 | 821 | ok |  | ok |
| table_listings | 12 |  | `compiler/backend/abi/tables/listings` (printed_crate,generated-root) | 46 | 25 | ok |  | ok |
| table_linking | 12 |  | `compiler/backend/abi/tables/linking` | 6 | 535 | ok |  | ok |
| recipes | 13 |  | `compiler/backend/abi/tables/recipes` | 5975 | 5436 | ok |  | ok |
| tables | 14 |  | `compiler/backend/abi/tables` | 594 | 962 | ok |  | ok |
| x64_refinement | 12 |  | `compiler/backend/codegen/baseline/refinement` | 8 | 8214 | ok |  | ok |
| x64_backend | 14 |  | `compiler/backend/codegen/baseline` | 20355 | 12113 | ok |  | ok |
| wide_run | 5 |  | `compiler/backend/codegen/optimizing/run` | 4 | 1320 | ok |  | ok |
| machine | 6 |  | `compiler/backend/x86/machine` | 63 | 158 | ok |  | ok |
| x64 | 7 |  | `compiler/backend/x86/inst` | 590 | 2643 | ok |  | ok |
| x64_support | 8 |  | `compiler/backend/x86/support` | 275 | 238 | ok |  | ok |
| parts | 9 |  | `compiler/backend/x86/encode/parts` | 67 | 1269 | ok |  | ok |
| x64_theory | 8 |  | `compiler/backend/x86/theory/laws` | 6 | 2389 | ok |  | ok |
| x64_performs | 10 |  | `compiler/backend/x86/theory/performs` | 6 | 86 | ok |  | ok |
| x86_processor | 11 |  | `compiler/backend/refinement/x86` | 6 | 979 | ok |  | ok |
| assembler_theory | 12 |  | `compiler/backend/x86/assembler/theory` | 7 | 281 | ok |  | ok |
| o3_interface | 15 |  | `compiler/backend/codegen/common/interface` | 6 | 1229 | ok |  | ok |
| ids | 7 |  | `compiler/backend/codegen/optimizing/ir/ids` | 100 | 116 | ok |  | ok |
| wide_limits | 7 |  | `compiler/limits/optimizing` | 68 | 30 | ok |  | ok |
| mid | 8 |  | `compiler/backend/codegen/optimizing/ir/mid` | 516 | 2460 | ok |  | ok |
| o3_graph | 16 |  | `compiler/backend/codegen/common/graph` | 100 | 192 | ok |  | ok |
| link | 11 |  | `compiler/backend/link` | 5714 | 5128 | ok |  | ok |
| linux | 12 |  | `compiler/backend/refinement/linux` | 6 | 3337 | ok |  | ok |
| runtime_theory | 13 |  | `compiler/backend/runtime/theory` | 7 | 416 | ok |  | ok |
| x64_linking | 16 |  | `compiler/backend/codegen/common/linking` | 8 | 494 | ok |  | ok |
| codegen | 17 |  | `compiler/backend/codegen` | 8387 | 8692 | ok |  | ok |
| mir_library | 18 |  | `compiler/backend/bodies` | 4053 | 3335 | ok |  | ok |
| beside | 18 | yes | `compiler/backend/build/beside` | 60 | 292 | ok |  | ok |
| x64_routines | 13 | yes | `compiler/backend/codegen/common/routines` | 6 | 132 | FAIL (targets) | `#![targets]` | ok |
| assembly_theory | 13 | yes | `compiler/backend/refinement/assembly` | 5 | 818 | FAIL (targets) | `#![targets]` | ok |
| x64_assembly | 18 | yes | `compiler/backend/codegen/common/assembly` | 48 | 138 | blocked |  | ok |
| assembled | 19 | yes | `compiler/backend/build/assembled` | 24 | 326 | blocked |  | ok |
| evidence | 7 | yes | `compiler/backend/passes/common/evidence` | 56 | 22 | ok |  | ok |
| lanes | 19 | yes | `compiler/backend/build/lanes` | 501 | 162 | ok |  | ok |
| image_theory | 6 | yes | `compiler/backend/codegen/optimizing/theory/back/image` | 4 | 114 | ok |  | ok |
| x64_asm | 8 | yes | `compiler/backend/codegen/optimizing/x86/asm` | 47 | 161 | ok |  | ok |
| x64_assemble_theory | 10 | yes | `compiler/backend/codegen/optimizing/x86/theory/assemble` | 4 | 114 | FAIL (targets) | `#![targets]` | ok |
| o3_bytes | 16 | yes | `compiler/backend/codegen/optimizing/emission/bytes` | 6 | 347 | blocked | `#![targets]` | ok |
| wide_low | 8 | yes | `compiler/backend/codegen/optimizing/ir/low` | 105 | 760 | ok |  | ok |
| wide_x64_low | 9 | yes | `compiler/backend/codegen/optimizing/x86/low` | 27 | 107 | ok |  | ok |
| cells_theory | 6 | yes | `compiler/backend/codegen/optimizing/theory/cells` | 4 | 75 | ok |  | ok |
| x64_layout_theory | 10 | yes | `compiler/backend/codegen/optimizing/x86/theory/layout` | 4 | 1017 | FAIL (targets) | `#![targets]` | ok |
| o3_emission | 17 | yes | `compiler/backend/codegen/optimizing/emission/theory` | 6 | 1195 | blocked | `#![targets]` | ok |
| refusal | 7 | yes | `compiler/backend/codegen/optimizing/ir/refusal` | 35 | 22 | ok |  | ok |
| image | 8 | yes | `compiler/backend/codegen/optimizing/ir/image` | 61 | 163 | ok |  | ok |
| bits_theory | 7 | yes | `compiler/backend/codegen/optimizing/theory/bits` | 4 | 309 | FAIL (targets) | `#![targets]` | ok |
| support | 8 | yes | `compiler/backend/codegen/optimizing/support` | 297 | 330 | blocked |  | ok |
| low_func | 9 | yes | `compiler/backend/codegen/optimizing/ir/low_func` | 758 | 511 | blocked |  | ok |
| abi_theory | 8 | yes | `compiler/backend/codegen/optimizing/theory/tables/abi` | 4 | 84 | FAIL (targets) | `#![targets]` | ok |
| x64_encode | 10 | yes | `compiler/backend/x86/encode` | 2023 | 695 | ok |  | ok |
| x64_assemble | 11 | yes | `compiler/backend/codegen/optimizing/x86/assemble` | 382 | 423 | blocked |  | ok |
| ids_func | 8 | yes | `compiler/backend/codegen/optimizing/ir/ids_func` | 29 | 154 | ok |  | ok |
| block_order | 10 | yes | `compiler/backend/codegen/optimizing/passes/order` | 819 | 1084 | blocked |  | ok |
| equation | 9 | yes | `compiler/backend/codegen/optimizing/ir/equation` | 35 | 41 | ok |  | ok |
| alloc_theory | 10 | yes | `compiler/backend/codegen/optimizing/theory/back/alloc` | 4 | 438 | FAIL (targets) | `#![targets]` | ok |
| low_pairs | 11 | yes | `compiler/backend/codegen/optimizing/ir/low_pairs` | 108 | 127 | blocked |  | ok |
| x64_convention | 8 | yes | `compiler/backend/codegen/optimizing/x86/convention` | 22 | 27 | ok |  | ok |
| x64_machine | 12 | yes | `compiler/backend/codegen/optimizing/x86/target` | 2351 | 3357 | blocked |  | ok |
| x64_layout | 13 | yes | `compiler/backend/codegen/optimizing/x86/layout` | 3369 | 4157 | blocked |  | ok |
| hooks | 7 | yes | `compiler/backend/hooks` | 60 | 22 | ok |  | ok |
| o3_emit | 18 | yes | `compiler/backend/codegen/optimizing/emit` | 3636 | 3005 | blocked |  | ok |
| equation_func | 10 | yes | `compiler/backend/codegen/optimizing/ir/equation_func` | 1817 | 2000 | blocked |  | ok |
| register_alloc | 10 | yes | `compiler/backend/codegen/optimizing/passes/alloc` | 8065 | 4845 | blocked |  | ok |
| lanes_theory | 9 | yes | `compiler/backend/codegen/optimizing/theory/lanes` | 4 | 6241 | FAIL (targets) | `#![targets]` | ok |
| mid_func | 10 | yes | `compiler/backend/codegen/optimizing/ir/mid_func` | 1278 | 2113 | blocked |  | ok |
| mid_flow | 11 | yes | `compiler/backend/codegen/optimizing/ir/mid_flow` | 2375 | 10276 | blocked |  | ok |
| simplify_theory | 9 | yes | `compiler/backend/codegen/optimizing/theory/middle/simplify` | 4 | 2206 | FAIL (targets) | `#![targets]` | ok |
| mid_pairs | 11 | yes | `compiler/backend/codegen/optimizing/ir/mid_pairs` | 552 | 358 | blocked |  | ok |
| check_rename | 12 | yes | `compiler/backend/codegen/optimizing/passes/check_rename` | 972 | 1649 | blocked |  | ok |
| check_reshape | 12 | yes | `compiler/backend/codegen/optimizing/passes/check_reshape` | 1054 | 1242 | blocked |  | ok |
| lower_build | 9 | yes | `compiler/backend/codegen/optimizing/theory/lowering/building` | 4 | 753 | FAIL (targets) | `#![targets]` | ok |
| lower_theory | 9 | yes | `compiler/backend/codegen/optimizing/theory/lowering/rules` | 4 | 41 | FAIL (targets) | `#![targets]` | ok |
| lower_kit | 10 | yes | `compiler/backend/codegen/optimizing/theory/lowering/kit` | 4 | 112 | blocked | `#![targets]` | ok |
| lower_ops | 11 | yes | `compiler/backend/codegen/optimizing/theory/lowering/ops` | 4 | 244 | blocked | `#![targets]` | ok |
| walk_theory | 10 | yes | `compiler/backend/codegen/optimizing/theory/middle/walk` | 4 | 2407 | blocked | `#![targets]` | ok |
| walk_rules | 11 | yes | `compiler/backend/codegen/optimizing/theory/middle/walk_rules` | 5 | 4402 | blocked | `#![targets]` | ok |
| expand_theory | 12 | yes | `compiler/backend/codegen/optimizing/theory/middle/expand` | 4 | 7967 | blocked | `#![targets]` | ok |
| shallow | 9 | yes | `compiler/base/shallow` | 235 | 492 | ok |  | ok |
| expand | 13 | yes | `compiler/backend/codegen/optimizing/passes/expand` | 6751 | 7829 | blocked |  | ok |
| idle_theory | 10 | yes | `compiler/backend/codegen/optimizing/theory/middle/idle` | 4 | 97 | blocked | `#![targets]` | ok |
| counted_theory | 11 | yes | `compiler/backend/codegen/optimizing/theory/middle/counted` | 4 | 114 | blocked | `#![targets]` | ok |
| loops | 12 | yes | `compiler/backend/codegen/optimizing/passes/loops` | 794 | 1575 | blocked |  | ok |
| selected | 12 | yes | `compiler/backend/codegen/optimizing/theory/back/selected` | 4 | 6528 | blocked | `#![targets]` | ok |
| select_base | 13 | yes | `compiler/backend/codegen/optimizing/passes/select_base` | 2541 | 6274 | blocked |  | ok |
| lower_wordwise | 12 | yes | `compiler/backend/codegen/optimizing/theory/lowering/wordwise` | 4 | 202 | blocked | `#![targets]` | ok |
| vector_theory | 13 | yes | `compiler/backend/codegen/optimizing/theory/middle/vector` | 4 | 6069 | blocked | `#![targets]` | ok |
| vector | 14 | yes | `compiler/backend/codegen/optimizing/passes/vector` | 18339 | 35917 | blocked |  | ok |
| packs_theory | 13 | yes | `compiler/backend/codegen/optimizing/theory/middle/packs` | 4 | 256 | blocked | `#![targets]` | ok |
| versions_theory | 11 | yes | `compiler/backend/codegen/optimizing/theory/middle/versions` | 4 | 1634 | blocked | `#![targets]` | ok |
| pipeline_theory | 14 | yes | `compiler/backend/codegen/optimizing/theory/pipeline` | 4 | 72 | blocked | `#![targets]` | ok |
| simplify | 15 | yes | `compiler/backend/codegen/optimizing/passes/simplify` | 102020 | 112018 | blocked |  | ok |
| tails | 13 | yes | `compiler/backend/codegen/optimizing/passes/tails` | 817 | 602 | blocked |  | ok |
| assumed | 10 | yes | `compiler/backend/codegen/optimizing/assumed` | 4 | 25 | blocked | `#![targets]` | ok |
| columns_theory | 10 | yes | `compiler/backend/codegen/optimizing/theory/middle/columns` | 4 | 121 | blocked | `#![targets]` | ok |
| columns | 16 | yes | `compiler/backend/codegen/optimizing/passes/columns` | 655 | 944 | blocked |  | ok |
| check_alloc | 12 | yes | `compiler/backend/codegen/optimizing/passes/check_alloc` | 868 | 2103 | blocked |  | ok |
| share | 14 | yes | `compiler/backend/codegen/optimizing/passes/share` | 147 | 69 | blocked |  | ok |
| x64_halves | 8 | yes | `compiler/backend/codegen/optimizing/x86/halves` | 91 | 22 | ok |  | ok |
| x64_double_theory | 11 | yes | `compiler/backend/codegen/optimizing/x86/theory/double` | 5 | 869 | blocked | `#![targets]` | ok |
| x64_double | 13 | yes | `compiler/backend/codegen/optimizing/x86/double` | 6474 | 3514 | blocked |  | ok |
| x64_select_theory | 13 | yes | `compiler/backend/codegen/optimizing/x86/theory/select` | 4 | 11094 | blocked | `#![targets]` | ok |
| x64_select | 14 | yes | `compiler/backend/codegen/optimizing/x86/select` | 8208 | 14342 | blocked |  | ok |
| o3_passes | 17 | yes | `compiler/backend/codegen/optimizing/passes` | 2198 | 2057 | blocked |  | ok |
| o3_given | 18 | yes | `compiler/backend/codegen/optimizing/emission/given` | 6 | 13 | blocked | `#![targets]` | ok |
| o3_pipeline | 19 | yes | `compiler/backend/codegen/optimizing/pipeline` | 84 | 73 | blocked |  | ok |
| o3_refinement | 17 | yes | `compiler/backend/codegen/common/refinement` | 4 | 21 | FAIL (targets) | `#![targets]` | ok |
| o3_tracking | 16 | yes | `compiler/backend/codegen/common/tracking` | 4 | 7188 | FAIL (targets) | `#![targets]` | ok |
| o3_rules | 18 | yes | `compiler/backend/codegen/common/rules` | 4 | 29 | blocked | `#![targets]` | ok |
| o3_lanes | 19 | yes | `compiler/backend/codegen/common/lanes` | 4 | 220 | blocked | `#![targets]` | ok |
| o3_words | 19 | yes | `compiler/backend/codegen/common/words` | 108 | 1010 | blocked |  | ok |
| o3_homes | 12 | yes | `compiler/backend/codegen/optimizing/homes` | 3145 | 1475 | ok |  | ok |
| to_mid | 20 | yes | `compiler/backend/codegen/optimizing/lowering` | 29282 | 38007 | blocked |  | ok |
| fallback | 9 | yes | `compiler/backend/fallback` | 127 | 25 | ok |  | ok |
| o3 | 21 | yes | `compiler/backend/codegen/optimizing` | 308 | 192 | blocked |  | ok |
| profile | 9 | yes | `compiler/backend/profile` | 120 | 23 | ok |  | ok |
| o3_worker | 22 | yes | `compiler/backend/codegen/optimizing/worker` | 374 | 2083 | blocked |  | ok |
| flat_ir | 16 | yes | `compiler/backend/codegen/quick/ir` | 629 | 1749 | ok |  | ok |
| flat_stages | 18 | yes | `compiler/backend/codegen/quick/stages` | 4 | 311 | blocked | `#![targets]` | ok |
| flat_machine | 17 | yes | `compiler/backend/codegen/quick/machine` | 4 | 1328 | blocked | `#![targets]` | ok |
| flat_rules | 19 | yes | `compiler/backend/codegen/quick/rules` | 4 | 2460 | blocked | `#![targets]` | ok |
| flat_emission | 20 | yes | `compiler/backend/codegen/quick/emission` | 4 | 237 | blocked | `#![targets]` | ok |
| flat_sweeping | 20 | yes | `compiler/backend/codegen/quick/sweeping` | 4 | 1180 | blocked | `#![targets]` | ok |
| specializer_rules | 5 | yes | `compiler/backend/passes/quick-specialize/rules` | 4 | 3824 | ok |  | ok |
| specializer_passes | 6 | yes | `compiler/backend/passes/quick-specialize/passes` | 4 | 1999 | ok |  | ok |
| resume | 11 | yes | `compiler/backend/passes/common/resume` | 1004 | 1111 | ok |  | ok |
| inlined | 18 | yes | `compiler/backend/passes/common/executable` | 4 | 71 | FAIL (targets) | `#![targets]` | ok |
| recursion_outcome | 11 | yes | `compiler/backend/passes/recursion/outcome` | 4 | 23 | FAIL (targets) | `#![targets]` | ok |
| recurred | 19 | yes | `compiler/backend/passes/recursion/executable` | 4 | 67 | blocked | `#![targets]` | ok |
| folded | 20 | yes | `compiler/backend/passes/statics/executable` | 4 | 83 | blocked | `#![targets]` | ok |
| static_loads | 21 | yes | `compiler/backend/passes/statics/pass` | 1626 | 1474 | blocked |  | ok |
| base_slices | 5 | yes | `compiler/base/slices` | 6 | 12 | ok |  | ok |
| specializer | 22 | yes | `compiler/backend/passes/quick-specialize` | 25373 | 52185 | blocked |  | ok |
| flat | 23 | yes | `compiler/backend/codegen/quick` | 43944 | 102463 | blocked |  | ok |
| rewrite | 21 | yes | `compiler/backend/passes/optimize/rewrite` | 148 | 203 | blocked |  | ok |
| apply | 22 | yes | `compiler/backend/passes/optimize/apply` | 369 | 750 | blocked |  | ok |
| pruned | 19 | yes | `compiler/backend/passes/prune/executable` | 4 | 224 | blocked | `#![targets]` | ok |
| pruning | 20 | yes | `compiler/backend/passes/prune/pass` | 1725 | 2730 | blocked |  | ok |
| specialized | 21 | yes | `compiler/backend/passes/quick-specialize/executable` | 4 | 490 | blocked | `#![targets]` | ok |
| specializing | 24 | yes | `compiler/backend/build/specializing` | 4063 | 3728 | blocked |  | ok |
| one_thread | 20 | yes | `compiler/backend/passes/atomics/executable` | 4 | 133 | blocked | `#![targets]` | ok |
| rewrite_theory | 22 | yes | `compiler/backend/build/theory` | 4 | 13 | blocked | `#![targets]` | ok |
| plain_atomics | 21 | yes | `compiler/backend/passes/atomics/pass` | 606 | 1295 | blocked |  | ok |
| mir_optimizer | 22 | yes | `compiler/backend/passes/optimize` | 33917 | 38817 | blocked |  | ok |
| recursion | 12 | yes | `compiler/backend/passes/recursion/pass` | 1434 | 1920 | blocked |  | ok |
| backend | 25 | yes | `compiler/backend/build` | 2022 | 626 | blocked |  | ok |
| objects | 26 | yes | `compiler/backend/build/objects` | 3828 | 976 | blocked |  | ok |
| field_order | 12 |  | `compiler/lower/order` | 798 | 155 | ok |  | ok |
| syntax | 9 |  | `compiler/syntax` | 13817 | 14920 | ok |  | ok |
| expansion | 10 |  | `compiler/syntax/expand` | 9773 | 1591 | ok |  | ok |
| traits | 11 |  | `compiler/traits` | 17562 | 8874 | ok |  | ok |
| resolve | 13 |  | `compiler/resolve` | 58132 | 22574 | ok |  | ok |
| link_versions | 18 |  | `compiler/backend/link/versions` | 198 | 24 | ok |  | ok |
| link_prune | 11 |  | `compiler/backend/link/prune` | 983 | 137 | ok |  | ok |
| file_header | 7 |  | `compiler/cli/header` | 54 | 24 | ok |  | ok |
| compiler_source | 1 |  | `compiler/cli/source-hash` (genrule,generated-root) | 2 | 18 | ok |  | ok |
| sparse_file | 11 |  | `compiler/cli/sparse` | 134 | 352 | ok |  | ok |
| body | 11 |  | `compiler/body` | 6981 | 12723 | ok |  | ok |
| known | 12 |  | `compiler/known` | 2400 | 2748 | ok |  | ok |
| borrowck | 13 |  | `compiler/borrowck` | 28787 | 15353 | ok |  | ok |
| files | 9 |  | `compiler/driver/files` | 149 | 147 | ok |  | ok |
| held | 12 |  | `compiler/traits/held` | 1422 | 415 | ok |  | ok |
| typeck | 14 |  | `compiler/typeck` | 28442 | 8952 | ok |  | ok |
| elaborate | 15 |  | `compiler/elaborate` | 38375 | 21492 | ok |  | ok |
| engine | 9 |  | `compiler/engine` | 1730 | 2971 | ok |  | ok |
| interpreter | 12 |  | `compiler/interpreter` | 9787 | 3375 | ok |  | ok |
| lower | 13 |  | `compiler/lower` | 11008 | 32302 | ok |  | ok |
| lang_items | 11 |  | `compiler/types/lang_items` | 502 | 119 | ok |  | ok |
| driver | 19 |  | `compiler/driver` | 18871 | 4055 | ok |  | ok |
| cli | 20 |  | `compiler/cli` (genrule) | 3667 | 316 | ok |  | ok |
| quote | 11 | yes | `compiler/proving/quote` | 1251 | 811 | ok |  | ok |
| drafts | 11 | yes | `compiler/proving/drafts` | 645 | 52 | ok |  | ok |
| statements | 12 | yes | `compiler/proving/statements` | 39985 | 5473 | ok |  | ok |
| goals | 13 | yes | `compiler/proving/goals` | 5941 | 650 | ok |  | ok |
| logic_hashes | 1 | yes | `compiler/proving/logic-hashes` (genrule,generated-root) | 39 | 18 | ok |  | ok |
| known_logic | 11 | yes | `compiler/proving/known-logic` | 226 | 52 | ok |  | ok |
| derivation | 14 | yes | `compiler/proving/derivation` | 9057 | 5364 | ok |  | ok |
| descriptions | 12 | yes | `compiler/proving/descriptions` | 16777 | 2845 | ok |  | ok |
| levels | 13 | yes | `compiler/proving/levels` | 2551 | 422 | ok |  | ok |
| proof_terms | 15 | yes | `compiler/proving/proof-terms` | 80472 | 8103 | ok |  | ok |
| validation | 13 | yes | `compiler/proving/validation` | 758 | 223 | ok |  | ok |
| prover | 18 | yes | `compiler/proving/prover` | 26634 | 5892 | ok |  | ok |
| rattle | 27 | yes | `compiler/cli/rattle` (binary) | 6431 | 777 | blocked |  | ok |

## 3. Blockers (file:line)

### For the x86-64 Linux `rattle` (stage 2) built on the Mac

| # | blocker | where | state |
|---|---|---|---|
| X1 | 48 proof-only crates with no `#![targets]` take the widened default and fail `this crate supports aarch64-macos, but one of its dependencies doesn't` | the default: `compiler/resolve/src/collect/options.rt:51-55`; the 48 roots: `targets-roots.txt` | **fixed** by `patch.diff` |
| X2 | `for-musl.sh` makes build scripts musl programs too ("Cargo runs its compiler through this. It builds even build scripts for musl"); on the Mac they can't run: `build_script_build: cannot execute binary file` (exit 126) for libc, serde_core, num-traits, zmij | `bootstrap/for-musl.sh:8` | worked around outside the tree: `for-musl-mac.sh` leaves build scripts (rustc without `--target`) to the Mac's own rustc and linker |
| X3 | the pinned nightly's `rust-lld` (aarch64-apple-darwin) can't load its LLVM: `dyld: Library not loaded: @rpath/libLLVM.dylib ... tried .../lib/rustlib/aarch64-apple-darwin/bin/../lib/libLLVM.dylib (no such file)`; the library is in the toolchain's `lib/` | rustup's packaging of `nightly-2026-08-15`, not the repo | worked around: `for-musl-mac.sh` sets `DYLD_FALLBACK_LIBRARY_PATH` (from Homebrew's bash, since macOS drops `DYLD_*` for protected binaries such as `/bin/bash`) |
| X4 | `rustup target add x86_64-unknown-linux-musl --toolchain nightly-2026-08-15` was missing (`rust-std` for musl); added for this run | `~/.rustup` | done (a download, no repo change) |
| X5 | `steps.sh` has no image build for a Mac host: `build_image` is the musl one, and on Darwin `RUSTC_WRAPPER` is never set | `bootstrap/steps.sh:15`, `:249-258` | `stage2.sh` does it here; for aarch64 P4.3's `tools/arm64-port/P4.3/link-image.sh` is the Darwin form |
| X6 | the result is an x86-64 Linux program: nothing on this Mac can run it | | needs an x86-64 Linux runner (see 4) |

### For a native `rattle` on `aarch64-macos`

| # | blocker | where | size |
|---|---|---|---|
| A1 | an arm64-emitting stage 1: the one used here encodes x86 only, so its `object` steps can't write A64 | `compiler/driver/src/session.rt:41-43` (`ENCODED_TARGET = X64Linux`), `:197-199` (`can_encode`) | **exists now**: `W8.4/READY` (W8.5's `native5`, 18:20); not used by this package (see 4, step 3) |
| A2 | 191 of the 209 roots (with patch.diff) say `#![targets("x86_64-linux")]` alone; every one has to list `aarch64-macos` too. W8.4's patch does 43 of them (the stage-1 graph); 148 more are the full CLI's | `targets-a64.txt` (file:line for each) | S: mechanical, as `add-targets.py`/W8.4's patch |
| A3 | `ENCODED_TARGET` is a constant; with the A64 assembler linked in it has to say `Arm64Macos` | `compiler/driver/src/session.rt:43`; W6.1's `patch.diff` (not in HEAD) replaces it with `Instruction::WRITES_A64` | S |
| A4 | the graph: `assembler` is the x86 one in every BUILD file; the arm64 build swaps in `compiler/backend/arm64/assembler` (+ `arm64_encode`). W6.1/W8.4 also dropped the proof-only crates from the stage-1 graph, which the full CLI can't do: O3 and quick use `o3_graph`, `o3_interface`, `x64`, `machine` ... as code | `compiler/backend/codegen/BUILD.bazel` and the other BUILD files naming `//compiler/backend/x86/assembler` | S: **checked by round C**: the 210 crates build against the A64 assembler as they are (the proof-only crates included); only the crate list changes |
| A5 | `imports` and `--image` are refused for `aarch64-macos` by design; the full CLI (antt behind `extern "Rust"`) is linked as a hosted Mach-O object (`link_hosted_mach_object`, W5.B's Apple adapters) and then Apple's `ld` links the image around it | `compiler/cli/src/steps.rt:188-194`, `:226-231`, `:237-238` | M: the route exists in code; the antt shims through the Apple adapters have not been linked at this size (W5.B tested C calls). `selfbuild.py --link` stops at the object for aarch64 (W6.3 README) |
| A6 | the image for the Mac: Cargo for `aarch64-apple-darwin` around the object, `antt.shims` and `runtime/darwin/shim.c` | `tools/arm64-port/P4.3/link-image.sh` (stub-tested by P4.3, never with antt and a real object) | S-M |
| A7 | dev and O3 code are x86 only: `object` without `--baseline` runs the O3 pipeline, whose instruction selection and encoding are x86 (`x64_*`, `flat_*`) | `compiler/cli/rattle/src/main.rt:113`, `compiler/cli/rattle/src/build/jobs.rt:149-156` | M5/M6: a native `rattle` for aarch64 uses `--baseline` until then |
| A8 | `rattle build` never proves: "It checks no proof, so it gives no verdict" and `--unproved` "build and link require this". Proofs are the per-crate steps `logic` -> `contracts` -> `theorem` -> `typing`, then `verdict`, which Bazel drives (`bazel/proofs.bzl:248-291`); the port runs no Bazel on the Mac | `compiler/cli/rattle/src/build.rt:4`, `compiler/cli/src/arguments.rt:38` | M: a driver for those steps (selfbuild.py keyed on content is the natural place) |
| A9 | a verdict's theorem is about the x86 code (`bazel/proofs.bzl`, the x86 refinement crates, `--processor x86-64-v4...` notes in `compiler/cli/rattle/src/proofs.rt:625-639`); for A64 code there is no refinement proof | | M7. Contracts and theorems of the source (the part that does not mention the machine) do not wait for it |
| A10 | memory of proof steps: Bazel reserves 4.4 GB per `theorem` step, 7.9-12.5 GB for large and compiler crates, 21.5 GB for `rattle` itself (`proof_megabytes`) | `bazel/proofs.bzl:47-63`, `compiler/cli/rattle/BUILD.bazel` | fits the 36 GB Mac one large step at a time |


## 4. The shortest path to a native `rattle` with the prover on the Mac

"`rattle build` with proofs on" is, in Rattle's terms, a `rattle` whose `logic`, `contracts`,
`theorem` and `typing` steps run on the Mac (A8), on a native `rattle` built for `aarch64-macos`. The
verdict over A64 code waits for M7 (A9). Sizes: S = hours, M = one or two days, L = weeks. The order
puts first what needs no arm64 compiler, so it can run while wave 8 finishes.

1. **Take `patch.diff`** (S, done here; 48 lines, no code). Stage 2's crate set then builds with the
   native stage 1: 209/209 for x86_64-linux.
2. **Run this stage-2 `rattle` on x86-64 Linux** (S; x86 Linux only). A workflow like
   `stage1-x86.yml` on `ubuntu-latest`, with the binary from `stage2.sh` as a release asset (sha256
   pinned): `rattle` usage, then on a small crate `logic`, `contracts`, `theorem`, `typing` and a
   `build --unproved`, and `bootstrap/recheck` if it fits the runner's time. This is the first run of a
   full `rattle` made by the port's own compiler, and it gives reference outputs (theorem files,
   objects) to compare the Mac's against later.
3. **The arm64-emitting compiler** (A1): `W8.4/READY` appeared while this ran (written 18:20, seen by
   this package only at its end, 18:45, after round C): `scratch/w8-W8.4/w85/native5/bootstrap`
   (sha256 `ed04ae30...d891`), built by Rattle alone, 58/58 crates on Modal, and it builds core..std
   and runs them natively. It was not used here. Its tree is HEAD + `W8.5/patch.diff` (58 files,
   including A3's `session.rt` change and the retargeting of the stage-1 graph's roots), so step 4
   starts from that patch. What is left of wave 8 is the native fixpoint.
4. **Retarget the full graph** (S-M): `aarch64-macos` in the 191 roots of `targets-a64.txt` (A2), W6.1's
   `ENCODED_TARGET` change (A3), and the assembler swap as a crate list (`a64-crates.py`, A4).
   Round C showed the swap compiles over the whole graph. With the x86-emitting stage 1 the `interface` and `codegen-interface` steps can already be run
   for `--compile-target aarch64-macos` once the roots list it (objects need step 3): that checks the
   cfg- and target-dependent parts of the 210 crates now. Not run here: it edits 143 more roots, and
   `claims.py claim` refused three of them with sure conflicts against W5.B's open claims
   (`compiler/backend/abi/ffi/adapters/src/lib.rt`, `compiler/backend/codegen/src/lib.rt`, and
   `compiler/cli/rattle/src/main.rt` through `build/schedule.rt`), so that needs W5.B's claims released
   or an agreement first.
5. **Build the 210 crates with the arm64 stage 1 for `aarch64-macos`** (M): `selfbuild.py build --stage1
   .../native5/bootstrap --crates a64.crates --compile-target aarch64-macos --jobs 4` on a clone with
   `W8.5/patch.diff`, this `patch.diff` turned into both targets, and the rest of `targets-a64.txt`; about 16 minutes of wall time if A64 steps cost
   what x86 ones do (measured above: 3,668 s of CPU, critical path 411 s). Fix what fails.
6. **Link the native `rattle`** (M, A5/A6): `shims` for aarch64-macos, `link --unproved` (hosted
   Mach-O object, Apple adapters), then P4.3's `link-image.sh` with the real `antt.shims`, the object
   and `shim.c`; add it as `selfbuild.py --link` for aarch64. Smoke test: `rattle` usage, then the
   arm64 ladder with the native `rattle build --unproved --baseline` in place of stage 1.
7. **A proof driver on the Mac** (M, A8): `logic` (the AnTT libraries of `bazel/BUILD.bazel`'s logic
   sets, with the call table from `../x86-model`), then per crate `contracts` -> `theorem` -> `typing`,
   as `bazel/proofs.bzl` orders them, as content-keyed steps in `selfbuild.py`. Start with the library
   crates and W5.D's assembler and baseline crates (its REVIEW lists the goals to check); compare the
   theorem files with step 2's from Linux.
8. **Self-build with proofs** (L, M4 in full): the native `rattle` rebuilds itself (stage 3 is a dev
   build, which needs A7, so baseline first) and proves its crates (A10: up to 21.5 GB for `rattle`);
   the verdict over A64 code is M7 (A9).

**Checked only on x86-64 Linux for now** (this Mac runs no x86 code, by the port's rule): that the stage-2
`rattle` built here runs at all, its proof steps and their outputs, the musl image as upstream builds it
(build scripts as musl programs, `--build-id`), and upstream's stages 3-5 (dev and O3 builds by stage 2,
the stage 4/5 byte-for-byte check). GitHub's `ubuntu-latest` runner runs x86-64 output, as
`.github/workflows/stage1-x86.yml` already does for stage 1's fixtures.

## Files

| File | What |
|---|---|
| `README.md` | this |
| `patch.diff` | the source fix against HEAD (`git apply` at the repository root; `git apply --check` passes there, at cfb560c11 and again at 70e39e30d): `#![targets("x86_64-linux")]` in 48 proof-only crate roots. `claims.py verify --patch` : 48 changes, 0 outside W9.1's claims |
| `build.sh` | `selfbuild.py build --top compiler/cli/rattle --compile-target x86_64-linux --jobs 4 --slot .buildlock-e` under nice 10 (`TREE=` picks the clone) |
| `stage2.sh` | the rest of bootstrap.sh's stage 2 on the Mac: `shims`, `imports`, a control link without the image, the musl image by Cargo, `link --unproved --image` |
| `for-musl-mac.sh` | `bootstrap/for-musl.sh` for a Mac host: build scripts for the Mac, `DYLD_FALLBACK_LIBRARY_PATH` for the nightly's rust-lld (X2, X3) |
| `graph-info.py` | `crates.tsv` from the two `selfbuild.py graph` outputs: per crate level, new, folder, lines, targets, special rules |
| `add-targets.py` | puts `#![targets("x86_64-linux")]` after a root's leading comment (what made `patch.diff`) |
| `make-patch.sh` | writes `patch.diff` from the clone and its fixed copy |
| `table.py` | the per-crate table above, from `crates.tsv` and the two runs' `last-build.json` |
| `a64-crates.py` | round C's crate list: the full graph with the A64 assembler and `arm64_encode` |
| `crates.tsv`, `graph-rattle.txt`, `graph-bootstrap.txt` | the graph data (209 and 76 crates) |
| `targets-roots.txt` | the 48 roots `patch.diff` changes |
| `targets-a64.txt` | the 191 roots (file:line) that say `#![targets("x86_64-linux")]` alone with the patch, i.e. A2's list |

Scratch (not in git): `scratch/w9-W9.1/` has the clone (`tree`, `tree-fix`), the stores (`store-head`
round A, `store` round B, `store-a64` round C, each with `log.jsonl` and `last-build.json`), the logs
(`runA.saved.log`, `runB.log`, `runC.log`, `stage2.log`, `stage2/*.log`) and the binaries
(`stage2/rattle`, `stage2/antt.shims`, `stage2/rattle.imports`, the image under `stage2/cargo/target`,
`stage2-a64/rattle`).

Outside the repository this changed `~/.rustup`: `rustup target add x86_64-unknown-linux-musl
--toolchain nightly-2026-08-15` (the musl `rust-std`, for the image).
