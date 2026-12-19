# W5.D: specs and lemmas for P3.6's target hooks

P3.6 (386b5cd) made the baseline generator ask the linked `assembler` for the instructions that
differ between x86-64 and A64 (`impl Instruction { WRITES_A64, load_acquire, store_release, fence,
open_frame, close_frame }`) and gave the baseline A64 branches. Its open item: the helpers had no
`ensures`, so every proof that went through them lost what it knew. The A64 branches had no specs.

W5.D adds:
- specs for the helpers, in both assembler crates;
- contracts on the new baseline functions;
- target-generic fragments for the A64 branches;
- the x86 lemmas that tie those fragments back to the old ones.

No emitted code changes. Only `.antt` files and clause text in `.rt` files changed.

## The proof checker is not on this Mac

The command that checks a crate's proofs is the Rattle prover's `theorem` step (`bazel/proofs.bzl`,
`prove_crate`). It is reached through:

    bazel test //compiler/backend/x86/assembler:assembler_test
    bazel test //compiler/backend/codegen/baseline:x64_backend_test
    bazel run  //compiler/backend/codegen/baseline:x64_backend.dev   # open goals, while working

That step is part of the full `rattle` command, which links AnTT. This machine has none:
- There is no `rattle/build/rattle`.
- Upstream builds `rattle` only as an x86-64 Linux program, and this port allows no emulation.
- The stage-1 compiler that P2.4 is building (`compiler/cli/bootstrap`) is "only the steps that
  compile, with no optimizer, prover or antt". A native build of it now exists
  (`build/stage1/bootstrap`, Mach-O arm64, 11:26). Its usage lists `contracts` and `theorem`, but
  `bootstrap theorem --crate-name assembler --output OUT compiler/backend/x86/assembler/src/lib.rt`
  and `bootstrap logic ...` both print `error: the bootstrap compiler doesn't have this step` and
  exit 1 (tried in the restart, 11:5x). `stage0.sh` without `--unproved` refuses to run ("no contract
  is proved of the MIR").
- A native full `rattle` is milestone M4.

So **the crates' proofs were not run.** Nothing here claims they pass.

`SKIP_BACKEND_PROOF=1` skips something else: `bootstrap/proof/src/Theorem.antt`. That is the proof
of the AnTT bootstrap backend, not of these Rattle crates. Its inputs are `build/mounts`, and
`run.sh` step 1 shows that W5.D leaves them unchanged:
- The x86 assembler's AnTT types, made from `src/instruction.rt`, are identical to HEAD's.
- The new modules are in no mounts list.
- `build/mounts` generated from the edited tree, with the shared `bootstrap/mounts/{sources,modules}`,
  was `diff -r`-identical to the shared `build/mounts`.

That proof's result therefore can't have changed, and it was not rerun.

What plain antt can check, `run.sh` checks:
- the new spec modules, with their lemmas;
- `check/src/Shadow.antt`, which states each new clause over plain values and shows that it follows
  from its body's steps, in the order the body takes them, from what the callees ensure.

The shadow check is not the prover. The prover writes the goals from the bodies, and only it can say
whether these clauses close them with the default tactic or need the answers listed below.

## Files

| File | What |
|---|---|
| `compiler/backend/x86/assembler/specs/Targets.antt` (new; `pub mod Targets` in `specs/Lib.antt`) | `writes_a64 = false`, `load_acquire`, `store_release`, `fence`, `open_frame`, `close_frame`: the x86 forms, which are exactly the old instructions. `Pair pair = Is pair[0] ▹ Is pair[1]` is what `emit_pair` appends. Lemmas: `pair_then` (a pair followed by more, regrouped as a spec writes `Is a ▹ Is b ▹ rest`), `as_pair`, and `pair_of_elements` (from the facts `get_elem? pair 0/1 ≡ some ..` of `emit_pair`'s two `emit`s) |
| `compiler/backend/x86/assembler/src/instruction.rt` | `ghost { use Rattle.assembler.specs.Targets as targets }`. `ensures { result ≡ targets.X .. }` on each of the five helpers |
| `compiler/backend/arm64/assembler/specs/Targets.antt`, `specs/Lib.antt` (new) | The same names with A64's forms: `writes_a64 = true`, `LoadAcquire`, `StoreRelease`, `[Mov Rax 0, Fence at]`, `[PushFrame, Lea Rbp [rsp+0]]`, `[Lea Rsp [rbp+0], PopFrame]`. Checked against the A64 enum's AnTT type, which `bootstrap/mounts/types.awk` makes from its `instruction.rt` |
| `compiler/backend/arm64/assembler/src/instruction.rt` | The same ghost line and `ensures` as x86. The crate is `proved = False`, so nothing checks them yet |
| `compiler/backend/codegen/baseline/specs/Targets.antt` (new; `pub mod Targets` in `specs/Lib.antt`) | The fragments for either target: `OpenFrameOn`, `OpensFrameOn`, `LeaveOn`, `StartupCodeA64`, `StartupCodeOn`, `jump_entry_size`, `JumpToEntryOn`, `AlignOn`, `CompareRoutineOn`, `AtomicLoadOn`, `ReleaseStoreOn`, `FenceOn`. Then one lemma per helper that on x86 it gives the old instructions (`open_frame_x86`, `close_frame_x86`, `fence_x86`, `load_acquire_x86`, `store_release_x86`, `writes_x86`, `entry_size_x86`), the fragments that are equal as they stand (`startup_x86`, `jump_to_entry_x86`, `align_x86`, `compare_routine_x86`, `fence_on_x86`, all `refl`), and the `Appends` lemmas for those that a `Pair` groups differently (`opens_x86`, `closes_x86`, `open_frame_on_x86`, `leave_on_x86`, `opens_frame_on_x86`) |
| `codegen/baseline/src/target.rt` | `is_a64`: `ensures { result ≡ targets.writes_a64 }`. `emit_pair`: `ensures appends { Appends asm.old asm.new (targets.Pair pair) }`, `labels { Settles .. }`, `size { AddsAtMost .. 30 }` (two `emit`s of at most 15 bytes) |
| `codegen/baseline/src/statement/cases.rt` | `jump_entry_size`: `ensures { result ≡ targets.jump_entry_size }`. `jump_to_entry` ensures `targets.JumpToEntryOn`, which is `spec.JumpToEntry` on x86 by `refl` |
| `codegen/baseline/src/statics/main_thunk.rt` | `start_and_jump` ensures `targets.StartupCodeOn` (`spec.StartupCode` on x86 by `refl`). `start_and_jump_a64` gets `appends { .. targets.StartupCodeA64 .. }` and `settles` |
| `codegen/baseline/src/memory/routines.rt` | `compare_routine` ensures `Meets result targets.CompareRoutineOn`, and `align` ensures `targets.AlignOn (way_of way)`. Both are the old fragments on x86 by `refl` |
| `tools/arm64-port/W5.D/` | `run.sh`, `check/src/Shadow.antt`, `run-stage0.sh`, this file, `patch.diff` (the 12 files above against 45fa2b2. It applies cleanly to 45fa2b2, checked with `git apply --check` on an export of HEAD. It is already in the shared tree: `git apply --check -R` passes there) |

One rule decided which clauses changed. Where the target-generic fragment is the old one on x86 by
`refl` (the `cond writes_a64 ..` ones), the function's clause now states it, so the clause holds on
both targets and callers see the same type. Where it is not (`Pair ▹ ..` groups the first two
instructions apart), the x86 clause stays as it was. The generic fragment and its x86 lemma are
ready for the switch, which is only worth making once the A64 crate has an `Appends` (see M7 below).

Not touched: `long/division.rt` (`divide_wide`, which is W5.C's), and the crates of W5.B
(`abi/ffi/adapters`, `hosted`, `runtime`), which use `WRITES_A64` too (see hand-offs).

## Checks that ran

### `run.sh OUT` (plain antt, light, no slot)

Rerun in the restart from the shared tree (`run.sh /Volumes/StorSSD/rattle/scratch/w5-W5.D/run-shared2`,
11:46-11:56, under a load average of 15-20): `run.sh: PASS`, the same verdicts as below. Times then:
x86 `Targets` 11.46 s, baseline `Targets` 11.01 s, A64 `Targets` 0.92 s, `Shadow` 1.46 s, the four
controls 1.31 / 2.36 / 1.70 / 1.81 s, each refused (status 1) with the same counts as below.
`bootstrap/mounts/generate.sh` in the snapshot took most of the 9.5 minutes.

The first run, from the shared tree after the edits (`run.sh /Volumes/StorSSD/rattle/scratch/w5-W5.D/run-shared`):
`run.sh: PASS`. The cache was new, so each check also elaborated its imports. Each check ran with
antt `-j 1` under nice 10.

| Check | Status | Time | antt's verdict |
|---|---|---|---|
| `reference/mounts/generate.sh --check` | 0 | <1 s | (prints nothing) |
| x86 assembler AnTT types from `instruction.rt`, HEAD vs now | same | | |
| A64 enum = x86's + the 5 variants | yes | | |
| `x86/assembler/specs/Targets.antt` | 0 | 3.75 s | 10 admitted, 0 rejected, 0 with holes |
| `codegen/baseline/specs/Targets.antt` | 0 | 3.98 s | 29 admitted, 0 rejected, 0 with holes |
| `arm64/assembler/specs/Targets.antt` | 0 | 0.30 s | 6 admitted, 0 rejected, 0 with holes |
| `check/src/Shadow.antt` | 0 | 0.55 s | 13 admitted, 0 rejected, 0 with holes |
| `Shadow.antt` again with `--no-cache` (all 153 modules it reaches) | 0 | 9.9 s | 13 admitted |
| neg `entry-size`: `jump_entry_size ≡ pos 4` on x86 | 1 | 0.67 s | 28 admitted, 1 rejected |
| neg `frame-offset`: the x86 helper's store at `rsp - 16` | 1 | 0.83 s | 25 admitted, 4 rejected (`open_frame_x86` and the lemmas on it) |
| neg `compare-routine`: `pass_many` on A64 instead of x86 | 1 | 0.58 s | 28 admitted, 1 rejected |
| neg `startup-order`: `StartupCodeA64` with the frame closed before `StartAll` | 1 | 0.65 s | 12 of `Shadow` admitted, 1 rejected (`start_and_jump_a64-appends`) |

No axiom was declared or reached, and there is no hole.

The first version of the `frame-offset` control checked the x86 file itself, which holds no lemma
about the baseline, so it passed. It now checks the baseline module, which has the lemma, and is
refused there. That first run (`run1`) is not counted.

### `run-stage0.sh` (stage0's front end, one wave-5 build slot, JOBS=2, nice 10, `TREE=scratch/w5-W5.D/tree/rattle`, whose edited files are byte-identical to the shared tree's)

stage0 reads a clause as text. This run therefore shows only that the edited crates still go
through the front end, with their clauses' braces balanced. It cannot see a clause's meaning.

| Run | Crates | Base | Result |
|---|---|---|---|
| `x86` | P3.6's `crates-x86` up to `x64_backend`, with the edited x86 `assembler` and `x64_backend`, plus P3.6's stub app | P3.6's `scratch/w3-P3.6/s0/x86.work` (17 crates kept) | status 0, 2115 s. 146 skips, the same list as P3.6's `x86` run (`diff` is empty). None in `assembler` or `x64_backend`. 20 code pieces written |
| `a64` (restart, slot .buildlock-d, 11:45-12:33, load 15-20) | P3.6's `crates-a64`, with the edited A64 `assembler` and `x64_backend` | P3.6's `scratch/w3-P3.6/s0/a64.work` (18 crates kept; rebuilt app, assembler, recipes, table_linking, x64_backend, x64_refinement) | status 0, 2895 s. 146 skips: `diff` against this run's `x86` list and against P3.6's `a64.err` list is empty. None in `assembler` or `x64_backend`. The output `s0/a64` is a Mach-O arm64 executable; run natively it exits 0, as P3.6's stub `main` returns |
| `neg-a64` (restart, slot .buildlock-b, 12:53-13:16) | `crates-a64`, with `x64_backend` from a copy (`cp -RL`) where `is_a64` returns `WRITES_A64 + 1u32` | this run's `s0/a64.work` (22 kept; rebuilt app, x64_backend) | status 0, 1363 s. 147 skips, 1 in an edited crate: `diff a64.skips neg-a64.skips` is exactly `> x64_backend::target::is_a64: mismatched types`. So the check sees a broken body in the edited crate on the A64 path. P3.6's `neg` run is the same control on x86 (147 skips, the same extra line) |

No emitted code changes: `git diff -U0 45fa2b2` of the six `.rt` files has only `ghost { use .. }`
lines, `ensures` lines, and a signature's `{` moved to its own line after them. No body line
changed. The binaries were not used as an oracle. `s0/a64` and `s0/x86` differ from P3.6's
(19013 bytes for a64, and the UUID). But P3.6 built from 386b5cd, and the crates outside W5.D's
changed after that, so the two builds can't be compared.

The restart changed `run-stage0.sh` in three ways:
- It takes only wave 5's slots (`.buildlock-b`, `-d`, `-e`).
- It traps TERM, INT and HUP, so a killed run still frees its slot.
- It adds `neg-a64`, and makes the mutation with `perl -pi`. The script's `sed -i` was BSD sed's, and
  it failed with "invalid command code S" before it took a slot.

## What the x86 proof needs (to do where the prover runs)

These are the goals that P3.6 changed. For each, the place to start is given; nothing below was run.
Goal names follow `compiler/proving/derivation/README.md`: `MODULE-FN-returns-clause-NAME`, and
`returns` for a first, unnamed clause.

1. **Assembler helpers** (`assembler_test`): `instruction-impl-Instruction-load_acquire-returns`
   and the four others. The body's value is the spec's by `refl`, so the default tactic.
2. **`target-is_a64-returns`**: the body reads `WRITES_A64`, whose `-value` computes to `false`,
   which is `targets.writes_a64`. The default tactic.
3. **`target-emit_pair-returns-clause-appends`**: if the tactic leaves it, the answer is
   `pair_of_elements` applied to the two element facts (`get_elem? pair 0 ≡ some ..`) and the two
   `emit`s' `ensures.appends`, as `Shadow.emit_pair-appends` does. `labels` and `size` are like any
   two `emit`s.
4. **`prologue-impl-Codegen-a-open_frame-returns-clause-opens`**,
   **`call-results-impl-Codegen-a-leave-returns`**, **`thunks-open_frame-returns-clause-appends`**,
   **`thunks-leave-returns-clause-appends`**: the default tactic (`usual`) knows `◌▸◌` but not the
   regrouping. Try `grind (usual, appending, opens_x86)` (or `closes_x86`, plus `given` for
   `OpensFrame`). `Shadow.open_frame-appends`, `leave-appends` and `thunk_open_frame-appends` are
   these proofs over plain drafts. In the prologue the clause is `Adds` over a `Codegen`, through the
   borrow `&mut self.asm`.
5. **`statics-main_thunk-start_and_jump-returns-clause-appends`**: the early `return` is in an arm
   where `is_a64`'s result is `true` and also `≡ writes_a64 ≡ false`, so the arm is impossible.
   The other arm is the old proof. `start_and_jump_a64`'s own goals: `Shadow.start_and_jump_a64-
   appends` shows the chain. Its `CheckStack` is two steps, as in `start_and_jump`.
6. **`statement-cases-jump_entry_size-returns`** and **`jump_to_entry`**: the default tactic.
   `small 5` is `Imm (pos 5)`.
7. **`memory-routines-align-*`**: the new early `return` adds a goal in an impossible arm (as in 5).
   The existing answers for the other two returns should keep their names, since a return adds its
   arm, but this is not checked.
8. **`memory-routines-compare_routine-returns`**: its hand-written answer (proofs/Answers/Memory/
   Routines.antt) chains `known.pass_many.ensures.appends`. `pass_many` is now inside
   `if !is_a64()`, so that link becomes an `elim` of the join's `branch` (`known.if-not-is_a64`, by
   the naming rules): in the arm where `is_a64` is false it is `pass_many`'s fact, as in
   `Shadow.pass_many-appends`, and the other arm is impossible. The `bind`s are numbered as before,
   since none is inside the `if`. This answer is the one sure edit, and it is not made here, because
   its step names can only be read from the prover's output. A draft, by the naming rules
   (`known.if-not-X.branch` as in `statics-sort-returns`), for line 82 of
   `proofs/Answers/Memory/Routines.antt`; unchecked, and the `inr` arm's field names are a guess:

       ▸ elim known.if-not-is_a64.branch [
           | inl way ↦ way.pass_many.ensures.appends        -- `is_a64()` is false: x86's arm
           | inr way ↦ ⊥-elim (rw known.is_a64.ensures.value at way.is)  -- true ≡ writes_a64 ≡ false
         ]

   `CompareRoutine` on line 64 may stay: `compare_routine_x86 : CompareRoutineOn ≡ CompareRoutine`
   is `refl`, as `When true PassMany` computes to `PassMany`.
9. **`intrinsic-impl-Codegen-a-operate-returns`**: per arm, `grind (usual, appending)` as now. The
   facts mention `targets.load_acquire ..` and `targets.Pair (targets.fence TABLES)`. Both are
   `abbrev`s, which the tactic sees through, and `TABLES`'s value is `tables_home`.

## A64: what is stated, and what M7 needs

Stated now:
- Each A64 helper's result (`arm64/assembler/specs/Targets.antt`).
- For every A64 branch, the fragment that its code appends, written with the vocabulary of the
  linked `assembler` (`Rattle.assembler.specs.Assembler`, `.Targets`): `StartupCodeA64`,
  `OpenFrameOn`, `OpensFrameOn`, `LeaveOn`, `JumpToEntryOn`, `AlignOn`, `CompareRoutineOn`,
  `AtomicLoadOn`, `ReleaseStoreOn` and `FenceOn`.

The baseline compiled against the A64 crate resolves those names in that crate, as the code does.
Placeholders added: **none**. No `axiom`, no hole, no `proved = False`, no `unproved`.

Not stated, because there is nothing to state it against:
1. **The A64 assembler's emission spec.** `Is i` means "the bytes of `encode i`". The A64 crate needs:
   - its own `specs/Instructions.antt` and `Assembler.antt` (Draft, Appends, Is, ◌▹◌, Fragment);
   - `Labels.antt` (Settles), and `Encoding.antt`: the A64 `encode` as a function from an instruction
     to its words (the C twin is `tools/x86-oracle/replay/lower.c`);
   - the lemmas of `x86/assembler/lemmas/Appends.antt`, and proofs of `assembler.rt`, `encode.rt`,
     `machine.rt` and `flags.rt` against them (`proved = True`).

   `Pair`, `pair_then`, `as_pair` and `pair_of_elements` are the same text on both targets, and
   move into a shared module then. After that, the A64 helpers' `ensures` and the baseline's
   A64-branch clauses can be proved. The baseline's frame and atomic clauses can then switch to the
   `*On` fragments, with x86 callers going through `open_frame_on_x86`, `leave_on_x86` and
   `opens_frame_on_x86`.
2. **What A64 code does (M7).** `x64_refinement` proves that the x86 fragments refine MIR on the x86
   machine (`x86/assembler/specs/{Machine,Running}.antt`, the x86 model). For A64 that needs:
   - **(a)** An AArch64 ISA model in AnTT, for the instructions that `encode.rt` writes:
     - movz/movk/movn;
     - add, sub, adds, subs, adc, sbc;
     - logical and shifts;
     - mul, umulh, smulh, udiv, sdiv, msub;
     - ldr/str/ldur/ldp/stp of every width;
     - ldar, stlr, dmb ish;
     - adr/adrp;
     - b, bl, b.cond, cbz, br, blr, ret;
     - csel/cset;
     - the LSE atomics ldaddal, swpal, casal;
     - the FP and SIMD ops that it uses.
   - **(b)** A simulation between the x86-shaped meaning of each `Instruction` (`Machine.antt`) and
     its A64 words. It needs:
     - the register map of `machine.rt` (rax↔x6, ..., rsp↔sp, r15↔x27);
     - the flag polarity that `flags.rt` tracks, as part of the relation;
     - x9 to x17 as clobbered scratch;
     - the frame: x30 in `[rbp+8]` after `PushFrame`, where x86 has the return address pushed by
       `call`.
   - **(c)** A memory-model argument. x86 is TSO, AArch64 is weaker. `LoadAcquire`/`StoreRelease`/
     `Fence` and the LSE ops must give what the MIR's orderings promise (Rattle's threads model,
     `compiler/backend/refinement/threads`). Plain accesses then need data-race freedom.
   - **(d)** A64's runtime, Mach-O and link specs, which take the place of `Rattle.link`'s ELF
     specs. The startup argument (`StartupThunk`) has to cover `start_and_jump_a64`'s frame, held
     across the `bl`s.
   - **(e)** `divide_wide`'s spill at `[rsp-8]` (W5.C), which relies on nothing below `sp`.

## Hand-offs

- **W5.C (`long/division.rt`)**: `is_a64()` now ensures `result ≡ targets.writes_a64`. The x86
  proofs of `by_one_word` and `guess_quotient` need `divide_wide` to ensure `Is (Div divisor)` on
  x86, for example `cond targets.writes_a64 (A64's loop) (Is (Div divisor))`.
- **W5.B (adapters, hosted, runtime; all proved crates)**: `adapters::code::jump_bytes`, `hosted`'s
  own `emit_pair`/`open_frame`/`close_frame` uses, and `runtime`'s `if Instruction::WRITES_A64` need
  the same:
  - a clause on each new function (`jump_bytes`: `result ≡ cond targets.writes_a64 4 5`);
  - their x86 fragments, through `Rattle.assembler.specs.Targets` and the lemmas in
    `x64_backend.specs.Targets`, or copies of them.

  A bare read of `WRITES_A64` in a body is fine: its value computes.
- **Integrator**: the edits change the hashes of the `assembler` (both) and `x64_backend` crates. A
  stage0 base that kept them rebuilds from `assembler` on.
