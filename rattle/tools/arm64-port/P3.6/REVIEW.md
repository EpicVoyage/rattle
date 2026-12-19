# P3.6: aarch64 hooks in the baseline generator

The baseline (`x64_backend`) still writes x86-shaped `assembler::Instruction`s, and the build links
either the x86 or the A64 `assembler` crate. Both have the same names. Where the targets need other
instructions, the baseline calls an associated function of `Instruction` that both crates have, or
asks `Instruction::WRITES_A64`. P3.1's driver refuses a session target that the linked assembler
can't encode, so this constant tells the code the session's target.

x86 stays byte-identical because x86's `Instruction` enum, its `encode.rt` and the generated AnTT
mounts don't change. Each x86 helper returns the instructions the baseline emitted before, in the
same order.

## Design note: why the x86 enum gets no new variants

The first version added `LoadAcquire`, `StoreRelease`, `Fence`, `OpenFrame` and `CloseFrame` to
both enums. stage0 then stopped at once, because `reference/mounts/generate.sh --check` builds AnTT
types from `x86/assembler/src/instruction.rt` and they no longer matched the checked-in
`reference/mounts/assembler_types/src/Lib.antt` ("Run reference/mounts/generate.sh.").
`bootstrap/mounts/sources` feeds the same file to `build/mounts/assembler`. Regenerating would have
meant editing files outside the task. It would also have made the x86 specs (`Encoding.antt`'s
`encode`) non-exhaustive.

So x86 gets only an `impl Instruction` block. The A64 crate gets the five variants, which only it
encodes.

That first version sat in the shared tree from about 23:2x to 23:35. During that window, stage0 runs
by other agents also failed on the same mounts check:
- P2.3 ladder rungs `args` and `read_file` (23:26)
- P4.1 `runs/app.err` and `check.err` (23:29–23:30)
- P3.8 `s0-words` (23:31)

Their logs show the same "Run reference/mounts/generate.sh." line. They should be rerun. The check
passes again now (`bash reference/mounts/generate.sh --check` prints nothing and exits 0).

## Edits

| File | Edit |
|---|---|
| `compiler/backend/x86/assembler/src/instruction.rt` | New `impl Instruction` with `WRITES_A64 = false`. `load_acquire` returns `Load`. `store_release` returns `Store`. `fence(at)` returns `[Mov(Rax, Imm(0)), Locked(Add, Bits8, at, Rax)]`. `open_frame()` returns `[Store(Bits64, [rsp-8], Rbp), Lea(Rbp, [rsp-8])]`. `close_frame()` returns `[Lea(Rsp, [rbp+8]), Mov(Rbp, Mem([rbp]))]`. The enum is unchanged, and so is `encode.rt`. |
| `compiler/backend/arm64/assembler/src/instruction.rt` | Five A64-only variants: `LoadAcquire`, `StoreRelease`, `Fence(Address)`, `PushFrame`, `PopFrame`. The same `impl` functions with `WRITES_A64 = true`. `fence` is `[Mov(Rax, 0), Fence]`, keeping x86's clobber of rax. `open_frame` is `[PushFrame, Lea(Rbp, [rsp+0])]`. `close_frame` is `[Lea(Rsp, [rbp+0]), PopFrame]`. |
| `compiler/backend/arm64/assembler/src/encode.rt` | Arms for the five variants. `ldar` and `stlr` go through `machine::address` (both orders take no offset), plus `dmb ish`. `stp x29, x30, [sp, #-16]!` and `ldp x29, x30, [sp], #16`. Imports `PairIndex`, `FP` and `LR`. The header names x30. |
| `codegen/baseline/src/target.rt` (new) | `is_a64()` and `emit_pair(asm, [Instruction; 2])`. |
| `codegen/baseline/src/lib.rt` | `mod target;` and the crate doc. |
| `codegen/baseline/src/prologue.rt` | `open_frame` emits `Instruction::open_frame()`. |
| `codegen/baseline/src/call/results.rt` | `leave` emits `close_frame()` and then `Ret`. |
| `codegen/baseline/src/thunks.rt` | `open_frame` and `leave` use the same helpers. `thunks/short.rt` needs no edit: it only calls these, and its tail jump comes after `leave`'s frame restore. |
| `codegen/baseline/src/statics/main_thunk.rt` | On A64, `start_and_jump_a64` runs `open_frame`, then `cmp rsp, r15; jl Overflow`, then `start_all`, then `close_frame`, then jumps to main. x30 lives in the frame across the `bl`s, and sp stays 16-aligned. x86 is unchanged. |
| `codegen/baseline/src/statement/cases.rt` | `jump_entry_size()` is 4 on A64 (`b`) and 5 on x86 (`jmp rel32`). It feeds `Imul(Rax, Imm(..))`. |
| `abi/ffi/adapters/src/code.rt` | `JUMP_BYTES` becomes `jump_bytes()`, which is 4 or 5. On A64, `Relative(LoadAddress(r11), 4)` is `adr x8, #8`, which skips the one `b`. |
| `codegen/baseline/src/long/division.rt` | This path is a symlink. The real file is `third_party/compiler-builtins/compiler/backend/codegen/baseline/src/long/division.rt`, and `git status` shows the change there. New `divide_wide(divisor)` emits `Div(divisor)` on x86. On A64 it emits a bit-serial 128/64 loop of 64 turns: `add rax,rax; adc rdx,rdx; jb take; cmp rdx,d; jb next; take: sub rdx,d; or rax,1; next: sub rcx,1; jne turn`. rcx is kept at `[rsp-8]`. It replaces the second `div r8` in `by_one_word` and the `div r9` in `guess_quotient`. The first `div r8` stays, because rdx = 0 there and the A64 assembler's 64/64 `Div` covers it. |
| `codegen/baseline/src/memory/routines.rt` | On A64, `align()` returns at once, so a long run has no aligning narrow steps. `compare_routine` leaves out `pass_many` (EqualWide/SignsWide), so it uses blocks of four words. x86 is unchanged. |
| `codegen/baseline/src/intrinsic.rt` | AtomicLoad uses `Instruction::load_acquire`. AtomicStore(AcquireRelease) uses `store_release`. Fence uses `emit_pair(fence(TABLES))`. The unused `Width` import is gone. |
| `tools/arm64-port/P3.6/*` (new) | `twin.c`, `golden.txt` and `run.sh` are the C twins and tests. `run-stage0.sh` plus `crates-x86` and `crates-a64` run the front-end check. `app/main.rt` is a stub app. |

## Tests

### Front end: stage0's reference front end (`run-stage0.sh`, lock held, JOBS=2, nice 10, unproved)

stage0 type-checks and lowers every item of every listed crate to MIR. A function it can't take
shows up as a `skipped <id> <item>: <reason>` line.

| Run | Crates | Base | Result |
|---|---|---|---|
| `x86` | `crates-x86`: x86 `assembler`, `x64_backend`, `adapters` and their dependencies, plus a stub app | `scratch/base-std` (7 kept) | status 0, 2661 s. 146 skips, all in core/std/alloc. None in an edited crate. |
| `a64` | `crates-a64`: `arm64_encode`, A64 `assembler`, `x64_backend`, `adapters` | `x86.work` (17 kept) | status 0, 1001 s. The same 146 skips as `x86` (`diff` of the sorted lists is empty). None in an edited crate. |
| `neg` | `crates-x86` with `x64_backend` from a copy (`cp -RL`) where `is_a64` returns `WRITES_A64 + 1u32` | `x86.work` | status 0, 2189 s. 147 skips: the 146 plus `x64_backend::target::is_a64: mismatched types`. |

So a type error in an edited crate shows up as a skip, and the real runs have none.

stage0 exits 0 even when it skips items. The pass criterion is therefore "no skips in the edited
crates", not the exit status.

Two runs failed and are not counted:
- The first `x86` run failed in 139 s on the mounts check, as the design note above describes.
- A first `neg` attempt was stopped by hand. Its `cp -R` copy kept the relative symlinks
  (`long/division.rt`, `number/*.rt`), which broke inside the copy.

`bash reference/mounts/generate.sh --check` (run with `bootstrap/mac-env.sh`) prints nothing and
exits 0 with the final tree.

Not run: the proofs (SKIP_BACKEND_PROOF=1, as the rules say), and any byte comparison of x86 output
against HEAD. x86 identity rests on the enum and `encode.rt` being unchanged and on each helper
returning the old instruction list.

### C twins: `tools/arm64-port/P3.6/run.sh`, native, -fsanitize=undefined

The twin is built on tools/x86-oracle/replay/lower.c, which is the twin of the A64 `encode.rt`, and
P3.2's ref.c encoder.

Results: `PASS: 0 failures`. Per test:
- **Words.** 15 cases match clang/otool: open_frame, close_frame, fence, and ldar/stlr in every
  width with addresses that need materializing.
- **Frame.** 1000 calls run through `OpenFrame`/`CloseFrame` glue on the real machine.
- **Atomics.** 1000 calls.
- **divide_wide.** 200605 cases against `__int128` (the quotient, the remainder, and that rcx is
  kept).
- **divide_naturals.** 312168 cases, with the whole 128/128 algorithm in both paths.
- **Memory routines.** 180000 cases each for the A64 choice and for the x86-shaped one, against
  memmove, memset and memcmp.

Negative controls (scratch mutants in `/Volumes/StorSSD/rattle/scratch/w3-P3.6/mut`, all exit 1):
1. Dropping `jb take` in divide_wide prints FAIL lines.
2. Breaking a compare offset prints FAIL lines.
3. `PAIR_UP` = 4 crashes the frame test with a stack overflow under UBSan.
4. Dropping rcx's restore prints FAIL lines.

Timing (`run.sh time`, ns per call, a64 choice vs. x86-shaped on A64):

| n | copy | fill | compare |
|---|---|---|---|
| 64 | 16.0 vs 17.8 | 15.9 vs 22.4 | 23.0 vs 30.2 |
| 4096 | 231 vs 609 | 229 vs 395 | 701 vs 1075 |
| 65536 | 5739 vs 12482 | 3745 vs 7863 | 11706 vs 20830 |

Code bytes: copy 644 vs 892, fill 188 vs 288, compare 400 vs 688.

These timings are of the C twin's emulated encodings, not of compiled Rattle output.

## Risks and follow-ups

- **`[rsp-8]` spill in `divide_wide`.** It relies on nothing running below sp: no signal handler
  on this stack, the same assumption as INTERFACES 0.2's temporaries. macOS arm64 has no red zone
  guarantee for signal delivery unless sigaltstack is in use. If the runtime does not install an
  alternate signal stack, this should become a real slot in the frame.
- **The loop costs about 64 × 6 instructions** per 128/64 step. A `udiv`-based normalized
  long division (Knuth D with 32-bit halves) would be much faster.
- **The adapters crate has its own frame code** (`open_frame`/`finish`, which store and load rbp
  directly). On A64 it does not save x30. The task named only JUMP_BYTES in the adapters. The
  AAPCS64 adapters are P4.1's. P4.1 also saved originals of `code.rt` at 23:08 and may edit it, so
  merge carefully.
- **Specs.** `codegen/baseline/refinement/specs` say what the baseline emits: `OpenFrameOf`,
  `ByOneWord`, `GuessQuotient`, the intrinsics and the routines. On x86 the emitted lists are equal
  to the old ones, but the proofs (skipped here) now go through `Instruction::open_frame()` and
  friends and need unfolding lemmas. The A64 branches have no specs.
- **`is_a64()` is a compile-time constant of the linked crate, not a session value.** That is
  correct as long as P3.1's refusal stays.
- **The `third_party` file's "Modified by Anthropic" date** was left as it was.

## Review notes (2026-12-19, after commit)

- A code review found x86 output unchanged on every helper path, and the A64 encodings, frames and
  sp alignment right (words compared with clang).
- `divide_wide`'s spill at `[rsp-8]`: Apple's arm64 ABI has a 128-byte red zone below sp, so the
  spill is safe on macOS; the note above assumes none. Still worth a real frame slot (W5.C replaces
  the routine with a udiv-based one).
- For P4.1's Apple adapter: the A64 `_enter` contract passes the continuation in r11 = x8, which is
  also the indirect-result register (large struct results) in Apple's C convention; the adapter must
  save x8 before it sets it. Not reachable yet (`check_mach_calls_no_c`).
