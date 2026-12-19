# W7.3: the two "suspected wrong code" programs of the M1 ladder

Triage guessed A64 wrong code for `tests/language/tags/discriminants/proved` (status 132, wants 0) and
`tests/dialect/function_names` (status 1, wants 0). Both diagnoses are wrong: in both programs the MIR,
which stage0's front end makes and both backends share, already gives the wrong answer. The A64 code
does what the MIR says.

## tests/language/tags/discriminants/proved: stage0 did not expand `mem::discriminant` (fixed here)

`core::mem::discriminant` has the body `abort()` ("The compiler reads the variant at each call, so this
never runs", library/core/src/mem/discriminant.rt). The real compiler replaces each call
(compiler/elaborate/src/walk/variants.rt: `reads_variant`, `discriminant_with`, `bits_behind`). stage0's
front end (reference/) did not, so every call ran core's body: `call 1088` (abort, `Mir.user_abort`),
then `unreachable`, which traps: status 132 (SIGILL) on A64, and the same MIR on x86.

Evidence (the M1 build reproduced locally, runs/orig in scratch/w7-W7.3): the app's MIR batch
`work/src/Mir18059.antt` calls `M.function 3859` with one argument at every `discriminant(..)`, and
`work/seen` lists `function_item (callee 3859 (... (C.witness_of 3858 ...)))`, 3858 being the
`IsEnum` impl. Item 3859's body (`work/src/Mir3834.antt`) is `M.call 3 (M.function 1088 []) []`, then
`M.unreachable`.

The fix (patch.diff, `reference/src/Elaboration/Calls.antt` only): `call_item` checks whether the
callee is the one function with an `IsEnum` bound (`reads_variant`, as in the compiler), and if so
elaborates the call as the compiler does: the place behind the reference, its discriminant as a `u64`
in two's complement (`discriminant_as`, the code that `#[derive(Hash)]` already uses: a cast of
`variant_of` when the discriminants are 0, 1, 2..., else a `switch`), and a `Discriminant { bits, of:
PhantomData }` built in place (`aggregate`), which is what `core::patterns::discriminant_with` returns.
No other call changes, and core has no call of `mem::discriminant`, so core's MIR is unchanged.

Not covered (left as they were): `discriminant` as a function value (`map(discriminant)`, `let pointer:
fn(&T) -> Discriminant<T> = discriminant;`) and in a `const` initializer; tests/language/tags/discriminants
(m2.2, std) uses both, so it needs more front-end work.

## tests/dialect/function_names: stage0 has no zero-sized function-item type (not fixed: front end)

Status 1 is check 1, `width_of(&one) == 0`. stage0's front end types a function's name as a function
pointer: `RattleReference.Types.Head` has `of_function` (a pointer) and no head for a function item,
and `Typing/Calls.antt signature` gives a path to a function `function_type ...`. So `size_of` of it
is 8. The MIR shows it: `work/seen` has `width::<T>` (18062) and `width_of::<T>` (18063) instantiated
with `C.scalar M.non_null` (a pointer), not a zero-sized type. Checks 2 (`!(&one).is_pointer()`, method
lookup on the item type) and the first half of 5 need the same type. That is stage0 front-end work
(Types, typing of paths, coercion to `fn` pointers incl. the two-branch `if` case, `Fn*` impls for
items, layout and MIR encoding of the item type) and belongs on the stage0 front-end list, the same with
x86. The checks that don't need it pass on A64 (variants/fnames_rest).

## Files

- `patch.diff`: the fix, against git HEAD (applies with `git apply` in /Volumes/StorSSD/rattle).
- `slot-a64.sh`: the ladder's compiler for this package (a free wave-7 slot, TREE, BASE_CORE).
- `make-base.sh`: a core base WORK with the fixed front end (it builds variants/disc_one).
- `catalog.json`, `variants/`: cut-down programs and negative controls (status = first failing check).

## What ran (native arm64 runs, the ladder's own comparison; results/*.tsv)

All builds: `tools/arm64-ladder/run.sh` of the clone, compiler `slot-a64.sh` (stage0-a64.sh, backend-a64,
unproved, JOBS=2, nice 10, one wave-7 slot). HEAD = scratch/w7-W7.3/tree on scratch/P0/base-core; fix =
scratch/w7-W7.3/fix (and fix2, a clone of it, for a parallel run) on base-core-fix (make-base.sh).

| run | program | status | verdict |
|---|---|---|---|
| HEAD, results/orig.tsv | tests/language/tags/discriminants/proved | 132 | FAIL (reproduces M1) |
| HEAD, results/orig.tsv | tests/dialect/function_names | 1 | FAIL (reproduces M1) |
| HEAD, variants-head.tsv | variants/disc_one (one `discriminant` call) | 132 | FAIL |
| HEAD, variants-head.tsv | variants/fn_width (status = `size_of` of `one`'s type) | 8 | FAIL (Rust: 0) |
| HEAD, variants-head.tsv | variants/fnames_rest (function_names without the item-type checks) | 0 | PASS |
| HEAD, variants-head.tsv | variants/fnames_rest_neg (negative control) | 6 | FAIL, as meant |
| fix, make-base.sh | variants/disc_one (base-core-fix.program) | 0 | was 132 |
| fix, fix-orig.tsv | **tests/language/tags/discriminants/proved** | 0 | **PASS** |
| fix, fix-variants.tsv | variants/disc_bits (the bits: -3 in repr(i8) is 0xffff_ffff_ffff_fffd, ...) | 0 | PASS |
| fix, fix-variants.tsv | variants/disc_bits_neg (negative control) | 6 | FAIL, as meant |
| fix, fix-variants.tsv | variants/disc_match (same enums by `match` and `as`, no `discriminant`) | 0 | PASS |
| fix, fix-variants.tsv | variants/disc_match_neg (negative control) | 7 | FAIL, as meant |
| fix, fix-regress.tsv | tests/programs/operations, tests/language/patterns/linear_alternatives, library/core/tests/closures, tests/dialect/default_methods, tests/language/held_impls, tests/dialect/closure_bounds (all PASS in M1) | as wanted | 6 of 6 PASS |

Also: all 542 core MIR batches (`src/Mir*.antt`) of base-core-fix are byte-identical to those of
scratch/P0/base-core (only the app's batch, Mir18059, differs, as the app does). The fixed disc_one MIR has
no call of item 3859; it has `M.switch` over the variant into `u64` constants (18446744073709551615 for
`Below = -1`, 0 for `Level`) and `M.construct` of the `Discriminant`. disc_match has no `discriminant` call,
so the fix doesn't change its MIR (it ran in the fix tree only): its passing shows that the A64 tag reads and
compares of the negative repr(i8) discriminants were right; the 132 was core's `abort()`.

Not run: x86 builds (the MIR is shared and was already wrong before any backend; x86 output can't run here),
tests/language/tags/discriminants (m2.2, a std program: it needs a std base with this front end, and it
also uses `discriminant` as a value and in a `const`, which this fix does not expand), and tests/dialect/
function_names in the fix tree (it has no `discriminant` call, so its MIR is unchanged).

Tooling note: two stage0 runs in one tree at once race in bootstrap/mounts/generate.sh
(`build/x86-model.new`: "rm: cannot remove ... Directory not empty", "ApicRules.antt: No such file"), so
each concurrent ladder needs its own tree.
