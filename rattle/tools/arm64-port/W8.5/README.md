# W8.5: the table runtime on A64, and a working native arm64-emitting compiler

**Status (2026-12-19 18:20).** The blocker that W8.4 found is fixed, and the native compiler works:
- `--help` prints the usage text, byte-identical to the x86-emitting stage 1's.
- It builds core plus an app (interface, codegen-interface and object of each crate, then its link
  step), the Mac link step makes the program, and the program exits 42.
- It builds core to std plus a std app, which prints `hello std` and exits 0.

`tools/arm64-port/W8.4/READY` is written: compiler path and sha256, tree, link step, one line per test.

The compiler is `scratch/w8-W8.4/w85/native5/bootstrap`, sha256
`ed04ae30034c7e63659258f3a38b125de4ca09eb57d2631717e1c19b5360d891`. It was built only with Rattle:
- W6.3's native x86-emitting stage 1 builds C2d, an x86-64 ELF of the arm64-emitting compiler;
- C2d on x86-64 Linux (Modal) compiles the 58 crates for `aarch64-macos`;
- `cc` on the Mac links the result.

## The bugs, and the fixes

Both are in `compiler/backend/abi/tables/src/line.rt`, which assembles the table runtime's listings.
`routine.rt` tells it which kind of listing each one is. Line numbers are those of the W8.5 tree.

**1. Calls and the stack (W8.4's blocker).**

What the listings assume. They are x86 code (`assembly/src/Compile.antt`):
- every frame lies just below `rsp`;
- a caller writes its callee's arguments below its own `rsp`;
- the callee finds them past the return address that `call` pushed;
- `attempt` keeps the callee's `rsp` in `rdx`;
- `unwind` (`mov rsp, rdx; mov rax, 0; ret`) returns from that call, which can be several frames up.

What went wrong. The A64 assembler lowers `Call` to `bl`, which pushes nothing, so `_table_114` read
`[sp - 8]`, which nobody had written.

The fix, at `line.rt:195-330`, applies only when `Instruction::WRITES_A64` holds:
- **rbp (x29) is a virtual stack pointer.** It plays `rsp` for entrances and procedures: `with_stack`
  (`:307`) puts `rbp` for each `rsp` an instruction names, so every x86 offset stays.
- **Entrance from compiled code** (`enter_a64`, `:195`; listings 0-4):
  - `open_frame` (`stp x29, x30, [sp, #-16]!; mov x29, sp`);
  - `rbp` = x29 - 8, a word that no listing reads or writes;
  - `sp -= stack_reserve()` (4112 bytes), so that sp lies below all the stack that the runtime uses.
  - Its `ret` (`ret_a64`, `:257`) is `rbp += 8; close_frame; ret`.
- **`Call`** (`call_a64`, `:231`): `sub x29, x29, #8; adr x7, 1f; str x7, [x29]; b _table_N; 1:`. That
  is x86's push of the return address.
- **`Ret` in a procedure**: `ldr x7, [x29]; add x29, x29, #8; br x7`. That is x86's pop.
- **Leaves** (`_table_read_variant`, `_table_write_tag`) name no stack and call nothing, so they stay as
  they were.

Where this differs from the brief's (a):
- **The call pushes the return address of the call, not the caller's x30.** With the caller's x30
  pushed and `ret` through x30, `unwind` would return into the frame that unwinds, not to the call that
  the `attempt` made. Pushing the return address of the call keeps x86's meaning exactly: `unwind`'s
  `mov rsp, rdx` then `ret` lands after the attempt's call. This is checked by hand in
  `disasm-tables-app.txt` (`_table_109` attempts, `_table_24` unwinds).
- **The register is x29, not one of x9-x15.**
  - The listings are lines of the shared `Instruction` set, which can only name x86 registers. x9-x15
    are unmapped in `encode.number`, and the runtime's own encoder (`runtime/src/macos_arm64/routines.rt`
    header) uses x9-x17 as temporaries. Naming x9 would need new API in both assembler crates.
  - `rbp` and `r10` (x7) are the only mapped registers that no listing names (`check-listings.py`
    checks this). `rbp` is saved by `open_frame`, and `r10` may be changed by any routine (`Routine`'s
    contract: rdi, rsi, rdx, rcx, r8-r11).
  - So neither assembler crate changes, and x86's code cannot change.
  - The cost: inside table code, x29 is not a frame record, so a backtrace that walks frame pointers
    from there is wrong. `_overflow` on A64 is `brk #0` and walks nothing.

**2. Load ordering, and unaligned words.**
- x86 orders every load (TSO). The runtime publishes cache words with `lock cmpxchg` (casal on A64)
  and reads them with plain `mov`. On A64 a plain `ldr` may be satisfied before an earlier one, so each
  `mov r, [base + off]` whose base is not `rsp` gets a `dmb ish` after it (`emit_a64`, `:240-252`).
  Without it, two words of a cache entry could be read out of order across threads.
- The first try, C2c, used `ldar` and died with SIGBUS (`EXC_ARM_DA_ALIGN` in `_table_35`).
  - The cause: recipes are 2-byte aligned in `__text`, and the runtime reads 8-byte words from them.
    x86 allows that, and A64's `ldr` does too, but `ldar` does not (here it crossed a 16-byte line).
  - That is the second x86-only assumption. Plain `ldr` plus `dmb ish` handles both.
- No test can show the ordering bug. The fence is a judgement: this is what makes the runtime run at
  all, and it costs one `dmb` per table word read. I found no other test that shows it.

**Other x86-only assumptions.** `check-listings.py` checked these on all 120 listings, and none is a bug:
- **Flags:** every `JumpIf` and `Cmov` directly follows a `Cmp`. A64's `sub` of x29 sets flags where
  `rsp`'s did not, which nothing reads.
- **Division:** every `Div` follows `mov rdx, 0`, which A64's `udiv` + `msub` lowering needs. The
  divisor is never 0, since `Meaning.antt` requires `0 < b`, and one site also tests it first.
- **Absent from the listings:** no `Idiv`, `Mul`, `Cqo`, shifts by `cl`, string instructions,
  `syscall` or indirect calls.
- **Atomics:** the only locked form is 64-bit `CompareSwap` (casal, FEAT_LSE).
- **The stack:**
  - `rsp` moves only by add or sub of a constant, `mov rsp, rdx` (followed by `ret`) and calls;
  - it is back at its entry value at every `ret`;
  - nothing is accessed at or above an entry `rsp`;
  - the deepest access below an entrance is 3712 bytes, which leaves 392 bytes above A64's sp.

## Tests

| test | command | result |
|---|---|---|
| listings | `check-listings.py .../tree/rattle/build/compiler/backend/abi/tables/listings/src/lib.rt` | all checks hold |
| tables-app, C2b (W8.4's C2; negative control) | Modal `tapp2-c2b`, `link-app.sh`, run | exit 139 (SIGSEGV in `_table_114` from `_table_0` from `main`) |
| tables-app, C2c (`ldar`) | Modal `tapp2-c2c`, `link-app.sh`, run | exit 138 (SIGBUS, `ldar` of an unaligned recipe word in `_table_35`) |
| tables-app, C2d (final) | Modal `tapp3-c2d`, `link-app.sh`, run | **exit 42** |
| disassembly | `otool -tV` of `_table_0`, `_table_109`, `_table_24`, `_table_read_variant` in that app (`disasm-tables-app.txt`) | checked by hand: entrance, push/pop, attempt, unwind, leaf as designed |
| x86 unchanged | `build-dump-x86.sh new` / `old` (W6.3's stage 1, `--compile-target x86_64-linux`, x86 assembler, C2's x86-only sources, only the tables crate differs), run on Modal (`ENTRY=run`) | both print 98942 bytes, sha256 `4e9c65a1...545a`: **byte-identical** (123 definitions, 368 relocations; `x86-tables-dump.txt`) |
| 58 crates | Modal `run5`: C2d, `--compile-target aarch64-macos --jobs 8 --link` | 58/58 ok, 162 s, link exit 0 |
| Mac link | `link-app.sh run5-store.tar.gz native5 bootstrap` | signed arm64 executable, `codesign -v` ok |
| `--help` | `native5/bootstrap --help` | exit 1; the usage text is the same as the x86-emitting stage 1's, which also exits 1 |
| core + app | `run-native.sh native5/bootstrap native5-core core-app.crates 42` | 6 steps, link, Mac link, **exit 42** (158 s) |
| core..std + hello | `run-native.sh native5/bootstrap native5-std std-app.crates 0` | 8/8 crates, 24 steps, **exit 0, `hello std`** (282 s) |
| tables-app, native | `run-native.sh native5/bootstrap native5-tapp tapp-native.crates 42` | **exit 42**: table code that the native compiler's own `tables` crate wrote (6 steps, 160 s) |

`tables-app/main.rt` is a core-only app that goes through the table runtime:
- generic functions over two types (their slots, `Routine::Start`);
- a generic `Option`;
- a `dyn` call;
- a generic struct.

Its status is 42 only if every part computes right. C2b's crash shows that it enters `_table_0`.

## How to run it

All paths are under `/Volumes/StorSSD/rattle`. `X = scratch/w8-W8.4/w85` is W8.5's work folder: APFS
clones of W8.4's `c2src`, `tree` and `c2store`, then changed. W8.4's own outputs are untouched.

```sh
cd rattle/tools/arm64-port/W8.5
# the fix, in both trees, then compiler_source
cp $X/tree/rattle/compiler/backend/abi/tables/src/{line,routine}.rt $X/c2src/rattle/compiler/backend/abi/tables/src/
./source-hash.sh $X/c2src/rattle; ./source-hash.sh $X/tree/rattle
OUT=c2d ./build-c2.sh                                   # 9 steps, 35 s, .buildlock-i
ENTRY=main ./run-modal.sh run5 --c2 $X/c2d/c2-arm64-emitting-x86_64-linux --tree $X/tree-upload.tar.gz \
  --crates $X/tree.crates --out $X/modal/run5-store.tar.gz --jobs 8 --tree-parent $X/tree
./link-app.sh $X/modal/run5-store.tar.gz $X/native5 bootstrap
SLOT=/Volumes/StorSSD/rattle/.buildlock-i ./run-native.sh $X/native5/bootstrap $X/native5-core $X/core-app.crates 42
SLOT=/Volumes/StorSSD/rattle/.buildlock-i ./run-native.sh $X/native5/bootstrap $X/native5-std $X/std-app.crates 0
```

Things to know:
- **Rebuild everything after a compiler change.** Every object carries `compiler_source`, so a store
  that one C2 wrote can't be linked by another ("written by another version of the compiler"). After
  any compiler change, the app or the 58 crates must be compiled again, not only linked.
- **`tree-upload.tar.gz`** holds `rattle/{compiler,library,third_party,build}` of `$X/tree`, sha256
  `f93e6995...cc9f`. It was made with `COPYFILE_DISABLE=1 tar --no-xattrs -czf`.

## Files

| file | what |
|---|---|
| `patch.diff` | HEAD (`cfb560c1`) to the W8.5 tree. 58 files: W6.1's patch (`bootstrap/steps.sh` included), the WordLow/WordHigh relocations fix, W8.4's SUBTRACTOR fix and 47 + 1 `targets` changes, W8.4's `w8-ddc.yml`, and this fix. `git apply --check` and `git apply` take it on HEAD's files, and applied to a HEAD archive it gives the tree's `compiler`, `library`, `third_party`, `.github` and `steps.sh` byte for byte. Generated `build/` files are not in it: run `source-hash.sh` (or W8.4's `generate.sh`) with `RATTLE_TARGET=aarch64-macos` |
| `tables-fix.diff` | this fix alone, on W8.4's tree (`line.rt`, `routine.rt`) |
| `make-patch.py` | writes `patch.diff` from a `git archive HEAD` and the tree |
| `source-hash.sh` | rewrites only `compiler_source` as `steps.sh` does. It reproduces W8.4's two hashes |
| `build-c2.sh` | W8.4's, on `$X`. The output goes to `$X/$OUT` |
| `ddc_modal.py`, `run-modal.sh`, `ledger.tsv` | W8.4's, with `--tree-parent`/`--rattle`, a `--crate-name` for `ENTRY=link`, and `ENTRY=run` to run an x86-64 ELF. The stop is at $2 |
| `link-app.sh` | Mac link of `store/link/*/NAME` from a store tarball (W8.4's `link-mac.sh`, generalized) |
| `run-native.sh` | native compiler on a crate list, Mac link, run, status check |
| `listings.py`, `check-listings.py` | parser of the generated `table_listings`, and the checks above |
| `tables-app/main.rt` | the table-runtime app |
| `tables-dump/main.rt`, `build-dump-x86.sh`, `x86-tables-dump.txt` | the x86 byte-identity test and its output |
| `disasm-tables-app.txt` | the hand-checked disassembly |

**Claims.** `claims.py` holds `line.rt` and `routine.rt` (file level, `W8.5`). `claims.py verify --agent
W8.5 --patch tables-fix.diff` gives 0 changes outside the claims. The rest of `patch.diff` is W6.1's and
W8.4's.

**Modal.** About $0.09 for 9 runs (`ledger.tsv`). `MODAL_PROFILE=rattle` was set for every call, and no
app is left running. `~/.modal.toml` was neither read nor printed, and the profile was never switched.

**Not done.** The stage2 = stage3 fixpoint. Comparing the native compiler's outputs with C2d's, which
differ by design in `compiler_source`.
