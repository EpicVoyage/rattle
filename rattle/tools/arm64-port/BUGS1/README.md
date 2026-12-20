# BUGS1: three arm64-macos failures of ladder rung m2.9 (`early`, `values`, `overflow`)

M-RUSTFB's m2.9 run through `tools/rattle-mac/ladder-hook.sh` left three rows unexplained. All three are
explained here, with native evidence. Everything ran on the M3 Pro (macOS 26, arm64), natively (only the
Linux end of the x86-64 check, section 4, ran on Modal), in the build slot `.buildlock-e`, under
`nice -n 10`, with at most 4 processes. The base is `003d4ebf3` (branch `arm64-macos`); `patch.diff`
also applies cleanly at `6daf02fe7`, where none of its files has changed. The work was done in a private clone, `S/clone` (`S = scratch/bugs1`), and git
state was not changed anywhere.

| row | what was wrong | whose | fix |
|---|---|---|---|
| `tests/ffi/early` | the link step took the Mach-O **standalone** path for a program that only exports a function, so `_too_soon` was never defined | compiler: `compiler/cli/src/steps.rt:238` | an export makes a Mach-O program hosted, too |
| `tests/ffi/values` | two bugs. (1) **compiler**: an aggregate of `f32`s that C returns in `s0`/`s1` lost every float but the first of each 8-byte word. (2) **test**: snprintf, which is variadic, was declared non-variadic, and Apple's arm64 convention passes variadic arguments on the stack. The SIGILL was Rattle's own `assert!` panic, not an unknown instruction | `compiler/backend/abi/ffi/adapters/src/code.rt:943` (with `:936`); `tests/ffi/values/src/main.rt:45` | load the whole word; declare snprintf with the `()` variadic marker |
| `tests/ffi/overflow` | (1) build.sh compiles `c:` files at `-O2`, where clang shrinks `use_stack`'s 4 KiB array to 1 byte, so the C never reaches the guard; Bazel's default (fastbuild) does not optimize. (2) On Darwin the guard fault is **SIGBUS (138)**, not SIGSEGV (139). The test is written for Linux | `tools/rattle-mac/build.sh:295` + `crates.py:224`; `tests/ffi/overflow/BUILD.bazel:11` | the hook's C lines get `-O0` (as fastbuild); a per-target expectation, 138 on macOS, in `W8.2/native-catalog.py` |

**Before and after**, `run.sh` (the reproducers and regression tests below; `S/runs-before.txt`,
`S/runs-final.txt`):

| case | unfixed compiler (`5da56f7c`, M-RUSTFB's) | fixed compiler (stage B, `85e5eb0d`) |
|---|---|---|
| `early` (`tests/ffi/early`, no import) | build fails: `_too_soon` undefined | PASS 132 |
| `early-import` (control, one libc import) | PASS 132 | PASS 132 |
| `hfa` (`repro/hfa`, f32/f64 aggregates) | FAIL 5 (4 of 10 checks) | PASS 0 |
| `variadic` (`repro/variadic`) | PASS 0 (shows "0.0" unmarked, "2.5" marked) | PASS 0 |
| `values` (`tests/ffi/values`, fixed source) | FAIL 132 (SIGILL = Rattle's abort) | PASS 0 |
| `overflow` (`tests/ffi/overflow`, -O0 C) | 138 | PASS 138 |
| `stack 2100` / `stack 2100 main` / `stack 1900 main` | 138 / 138 / 0 | 138 / 138 / 0 |
| `lines` (crates.py -O0, native-catalog 138, catalog.py keeps `foreign_stack`) | | PASS |

(`overflow` and `stack` don't depend on the compiler fix; "before" already used the fixed tools.)

**Fixpoint (compiler touched, so required):** the full 58-crate bootstrap tree built twice, natively.
Stage A = the patched tree built by c0 (`5da56f7c`); stage B = the same tree built by stage A. Both
58/58, 174 steps; **stage A and stage B are byte-identical** (sha256 `85e5eb0dd274baa8…3821`, `cmp`
silent). Every one of the 174 crate outputs is the same with the header line (which names the building
compiler's `compiler_source`) left out. core + app built by stage B: exit 42.

**x86_64-linux:** unchanged, byte for byte, on everything shared (section 4): 34 per-crate objects,
5 imports objects, 5 image-linked ELF executables and a standalone one, built by an x86-emitting compiler
from the base tree and from the patched tree. Run on Linux (Modal), the patched `values` passes there too
(0), as do `early` (132) and `overflow` (139).

**Ladder:** the m2.9 rows with C through the fixed hook and the fixed catalog: **15 of 15 pass** (`S/ladder/m2.9-e`, stage B), among them `early` 132, `values` 0, `overflow`
138, `chosen_reserve` 133 and `reserve` 133; with the fixed hook but the old catalog, `chosen_reserve` had
failed (138, section 3). The other 8 m2.9 rows with C (`environment` x2, `large`, `two_words`,
`large_values`, `threads`, `late_return`, `callbacks`) fail as in M-RUSTFB's own m2.9 run (clang errors
on Linux-only C, `rattle link` errors, and `threads`' `ulimit -v`, which macOS refuses): the same failures,
not caused or fixed here (`S/ladder/m2.9-f`).


## 1. `early`: an export that only C calls is missing

### Reproducer

`tests/ffi/early` itself (`callers.c`'s constructor calls `too_soon`, which `main.rt` exports;
`main` imports nothing). `run.sh WORK early` builds it with build.sh:

    $ RATTLE_BIN=bin/rattle run.sh runs/before early          # the unfixed compiler, 5da56f7c
    FAIL  early                  build failed: Undefined symbols for architecture arm64:
        "_too_soon", referenced from: _before_main in callers_c-callers.o

`nm` of the linked object (`early.linked.o`, written by `rattle link --target aarch64-macos`) has `T _main`
and no `_too_soon`, and no adapter for it: the export was pruned with everything else not reached from
`main`.

The control, `repro/early/src/with_import.rt`: the same program plus one call to libc's `abs`. With the
**unfixed** compiler it links, and runs to status 132. Its crash report
(`~/Library/Logs/DiagnosticReports/early-*.ips`, faulting thread 0) has the pc in `panic`, called from dyld's
`findAndRunAllInitializers`: the export's adapter is entered before `main`, and Rattle panics, which is what
the test wants (`status = PANICKED`).

### Root cause

`compiler/cli/src/steps.rt:238` (in `link_inputs`):

    if is_mach_object && adapters::needs_image(&crossings).is_some() {
        return link_hosted_mach_object(...)       // adds hosted::mach_exports: `_NAME` for each export

`adapters::needs_image` (`compiler/backend/abi/ffi/adapters/src/lib.rt:74`) skips crossings whose role is
`Entry` (an export) or `ThreadEnd`. So a program whose only crossing is an export goes on to
`load_reached(main)` (`:245`) and `link_mach_object` (`:249`), which neither keeps the export nor defines
its symbol. Its doc comment said so on purpose: "As on x86-64 Linux, exports alone don't make a program
hosted." But on x86-64 Linux a program with `cc_deps` always gets an `--image` (Bazel's `link_image`), and
the image's stubs define the exports. A Mach-O object has no image, so nothing tells the link that C is
there. The rule that holds on Linux drops the export on the Mac. It is not the pruning crate
(`link_prune`) and not the Mach-O writer: `hosted::mach_exports` and `macho/symbols.rt`'s
`exported_names` do export it, once the hosted path runs (the control above).

### Fix

`link_inputs`: on aarch64-macos, `needs_image(...).is_some() || !adapters::exports(&crossings).is_empty()`
takes the hosted path (`exports` lists only `Entry` crossings that have a C name, so an `extern "C" fn`
that is only used as a pointer doesn't count). The two doc comments are corrected. x86-64 Linux is not
touched: the condition is under `is_mach_object`.

After (`RATTLE_BIN=stageA/stage1/bootstrap`, the compiler built from the patched tree):

    PASS  early                  status 132

## 2. `values`: SIGILL with no output

### Which SIGILL

lldb could not run the program: Developer Mode is off on this Mac (`DevToolsSecurity -status`:
"Developer mode is currently disabled"), so `lldb --batch -o run` waits for an authorization dialog (it
was stopped after 2 minutes). Instead, the crash report that macOS writes for every crash
(`~/Library/Logs/DiagnosticReports/values-2026-12-20-003132.000.ips`) gives the faulting pc and the
backtrace, and lldb disassembles the binary statically (no process, no authorization):

    exception EXC_BAD_INSTRUCTION / SIGILL, pc 0x10262f200 (image base 0x10260c000)
      values 0x23200 panic + 0
      values 0x8800  core::process::abort + 32
      values 0x20ee4 <deduplicated_symbol> + 212      (values::main)
      values 0x34cbc hosted_main + 204
      values 0x2306c main + 204

So it is **Rattle's abort** (`panic`, the trap that Rattle's panic ends in), reached from `main`: an
`assert!` failed. It is not an unknown instruction. Rattle's `assert!` without a message prints nothing,
and the program wrote nothing before it, hence no output.

### Which assert

`repro`: `values-probe` (in `S/work/values-probe`) is the test with each `assert!(c)` turned into
`if !(c) { println!(...) }`. With the unfixed compiler:

    assert 1 fails: add_points(point, point).y == 4.0
    assert 9 fails: length == 3 && text[0] == b'2' && text[2] == b'5'
    2 of 12 asserts fail

Two independent faults.

### 2a. The compiler: aggregates of f32s returned from C

`repro/hfa` checks every float of `{f32 x2}`, `{f32 x3}`, `{f32 x4}`, `{f64 x2}`, `{f64 x3}`, as
arguments and as results, and a Rattle `extern "C" fn` returning `{f32 x3}` through C. Unfixed:

    FAIL result f32x2
    FAIL result f32x3
    FAIL result f32x4
    ok   result f64x2
    ok   result f64x3
    FAIL both f32x2
    ok   argument f32x2
    ok   argument f32x3
    ok   argument f32x4
    FAIL Rattle's result to C and back, f32x3      (status 5)

Only results of aggregates of `f32` fail; arguments, `f64` aggregates and C calling Rattle work. That is
why `values`' asserts 11 and 12, which also go through `add_points`, pass: they check `.x` only.

The adapter for `make_f2` (lldb, statically: `disassemble -s 0x1000327c0`):

    bl     0x10004d508               ; make_f2
    fmov   w3, s0
    str    w3, [sp]                  ; x at the frame's result + 0
    fmov   w3, s1
    str    w3, [sp, #0x4]            ; y at + 4
    ldr    w6, [sp]                  ; Rattle's result word: only 32 bits, so y is lost

Root cause: `compiler/backend/abi/ffi/adapters/src/code.rt`, `apple::Adapter::return_in_registers`. Apple's
convention returns the aggregate in one v register per float (`aapcs.rt`), so the plan has two pieces of
4 bytes that go into one 8-byte word of Rattle's. The `'out` loop stores both into the frame. In the `'in`
loop, the piece at offset 4 is skipped (`:936`, "Rattle's word takes all of its bytes at once"), but the
piece at offset 0 is loaded with `width(piece.bytes)` (`:943`), 4 bytes, not the word's 8. `{f32 x3}` loses
`y` the same way (its second word has one float and is right); `{f32 x4}` loses `y` and `w`.

Fix: when the destination is Rattle's word (`!is_c`), load `min(8, size - offset)` bytes, the word's. For
composites in x registers that is `piece.bytes` already, so only aggregates of floats narrower than a word
change. The code is in `mod apple`, which only Apple's convention reaches: x86-64's adapters are
`code.rt`'s other module.

### 2b. The test: snprintf is variadic

`tests/ffi/values/src/main.rt:45` declared `fn format_float(to: &mut [u8], format: *const c_char, value: f64)`
for snprintf. In C, calling a variadic function through a prototype that isn't variadic is undefined.
On x86-64 it works (the double goes in xmm0 both ways, and the adapter sets `al`). On Apple's arm64,
variadic arguments go on the stack (`aapcs.rt`'s header; Apple's "Writing ARM64 code for Apple
platforms"), so snprintf reads its `%f` from the stack, not from d0. `repro/variadic` declares snprintf
both ways:

    without the marker: 3 bytes, [48, 46, 48]        ("0.0": the length is right, the digits are not)
    with the marker: 3 bytes, [50, 46, 53]           ("2.5")

Rattle already has the way to say it: a `()` parameter marks where the variadic arguments start
(`adapters/src/plan.rt:166`, `classes.rt:39`), as std's `sys/darwin.rt` declares `openat` and `fcntl`
(P5.2). The fix is the test: `variadic: ()` in the declaration and `()` in the call. On x86-64 a `()`
parameter has no bytes, and `Pieces::add` skips a value of size 0 (`plan.rt`, `fn add`), so the call is the
same there (checked below).

After both fixes:

    PASS  hfa                    status 0
    PASS  variadic               status 0
    PASS  values                 status 0

## 3. `overflow`: exit 0 where 139 is wanted

The test: a spawned thread runs `probes::use_stack(2100)`, C that recurses 2100 times with a
`volatile uint8_t page[4096]` in each frame, "only a little past the end" of the thread's 8 MiB.

### Why it exits 0

build.sh compiles every `c:` file with `clang -arch arm64 -O2` (`tools/rattle-mac/build.sh:295`), and the
hook's C lines (`crates.py:224`, from the cc_library's `copts`) add nothing. At `-O2` clang keeps only the
byte that is used:

    _use_stack:                               (otool -tvV, build.sh's probes.o)
    sub   sp, sp, #0x20                       a 32-byte frame
    stp   x29, x30, [sp, #0x10]
    ...
    sturb w8, [x29, #-0x1]                    page[0] = 1: the array is one byte now

So 2100 calls take about 67 KB. x86-64 clang does the same at -O2 (`pushq %rax`, no 4 KiB frame); at -O0
both targets keep the 4128-byte frame (`subq $4128, %rsp`; arm64: `mov w9, #4128` and `___chkstk_darwin`).
Bazel's default compilation mode, fastbuild, which the Linux runs use (`.bazelrc` sets none), doesn't
optimize, so the test relies on -O0. The C side of the port, not the runtime, is what differs.

### Where the guard is, and what Darwin reports

With `cflag=-O0`, the same build ends in **138**. The crash report:

    EXC_BAD_ACCESS, SIGBUS, KERN_PROTECTION_FAILURE at 0x000000011a6f3f50
    0x11a6f3f50 is in 0x11a5f4000-0x11a6f4000;  bytes after start: 1048400  bytes before end: 175
          VM_ALLOCATE  11a5f4000-11a6f4000 [ 1024K] ---/rwx      <- the guard
          VM_ALLOCATE  11a6f4000-11af10000 [ 8304K] rw-/rwx      the thread's region
    faulting thread 1: ___chkstk_darwin <- use_stack <- use_stack ...

- **Spawned threads** (a hosted program, as every program with C is): `hosted/src/routines.rt` `spawn` and
  `map_region` (`:293`, `mprotect` at `:314`) map the region with `STACK_GUARD_BYTES` (1 MiB,
  `limits/src/lib.rt`) of PROT_NONE below it. The region is the thread stack size plus the reserve and the
  thread locals: 8304 KiB in this run, from the shell's soft RLIMIT_STACK (8176 KiB, macOS's default; the
  catalog row runs it under `ulimit -s 8192`), the 100 KiB foreign-stack reserve
  (`DEFAULT_FOREIGN_STACK_BYTES`), the thread locals and the entry bytes (`thread.rt`'s
  `find_region_size`), rounded up to 16 KiB pages. The size comes from
  `runtime/darwin/threads.c` `rattle_stack_sizes` (`settings[STACK_SIZE] = thread_bytes`, the soft limit).
  The pthread's own stack (`RATTLE_DARWIN_PTHREAD_STACK`, set in threads.c's `rattle_darwin_spawn`) is the
  standalone runtime's; the hosted spawn calls `pthread_create` with no attributes and moves to the region.
- **The main thread**: `threads.c:138`'s `rattle_map_guarded` puts a 16 KiB PROT_NONE guard
  (`RATTLE_DARWIN_GUARD`) below the main stack. `repro/stack` (C frames whose array escapes, so -O2 keeps
  them; 4144 bytes each) shows the same on both:

      PASS  stack 2100             status 138      (thread)
      PASS  stack 2100 main        status 138
      PASS  stack 1900 main        status 0       (7,877,780 bytes used, inside the 8 MiB)

- **SIGBUS, not SIGSEGV.** XNU reports an access to a mapped page that the protection forbids as
  `EXC_BAD_ACCESS`/`KERN_PROTECTION_FAILURE`, which becomes SIGBUS; only an unmapped address gives SIGSEGV
  (`KERN_INVALID_ADDRESS`). A stack guard is always a mapped PROT_NONE page, on the main thread as on
  spawned ones. So on macOS this test can't give 139. Rust's own stack-overflow handler installs both
  SIGSEGV and SIGBUS handlers for this reason.

So the test is right for Linux and needs a per-target expectation: **139 on x86-64 Linux, 138 on macOS.**

### Fix

- `tools/rattle-mac/crates.py` (`foreign_line`, what the hook makes of a Bazel `cc_library`): `cflag=-O0`
  first, as fastbuild; the rule's own `copts` follow and win. build.sh's default for a user's own `c:`
  lines stays `-O2`.
- `tools/arm64-port/W8.2/native-catalog.py` (the catalog for native Mac runs): `DARWIN_STATUS`, one entry,
  `tests/ffi/overflow:overflow` 139 -> 138, applied only if the row still says 139. The Linux catalog
  and `BUILD.bazel` keep 139. Bazel has no per-target status (`program_test`'s `status` is one int, and
  catalog.py reads it as written), and nothing runs Bazel's tests on the Mac, so the Mac's catalog is
  where the Mac's expectation goes.

    PASS  overflow               status 138
    PASS  crates.py -O0          c_tests_ffi_probes_probes_c c:.../tests/ffi/probes/probes.c cflag=-O0
    PASS  native-catalog.py      overflow expects 138; made 5 stage0_cannot programs runnable; unstaged
                                 648 programs; 1 expectations made Darwin's

### What `-O0` uncovered: `chosen_reserve` lost its `foreign_stack`

Running the m2.9 rows that have C (below) through the fixed hook turned one PASS into a FAIL:
`tests/ffi/chosen_reserve` ended in 138 where it wants 133. Its BUILD gives `foreign_stack = 1 << 20` (C's
512 KiB of `use_stack(128)` frames must fit below the stack's limit, so that Rattle's own check fires, 133).
`tools/arm64-ladder/catalog.py:756` keeps only some of `program_test`'s arguments in `flags`, and
`foreign_stack` was not among them, so the catalog row had `"flags": {}`, the hook passed no
`--foreign-stack`, and the link used the default 100 KiB. At -O2 the C used 32-byte frames and the row
passed by accident; at -O0 the C runs past the reserve into the guard. Fix: `foreign_stack` joins the
kept flags, and catalog.json is regenerated (`python3 -I tools/arm64-ladder/catalog.py --repo .`). At
`003d4ebf3` catalog.py reproduces catalog.json byte for byte (checked in `S/base`), so the regenerated file
differs from HEAD's in exactly two rows: `chosen_reserve`'s flags, and `values`' size (the test is two
lines longer). `run.sh lines` checks both that the row has `foreign_stack` and that catalog.json is
catalog.py's output. The hook already turns
`flags.foreign_stack` into `--link-option "--foreign-stack 1048576"` (its `hook.options` shows it).

### `early` and CARGO1's host crate

CARGO1 (`tools/arm64-port/CARGO1/README.md`, HEAD `498f528f4`) met the same bug from the other side: a
program with no C import keeps only `_main`, and with one import its exports come back. rattle-build
therefore links a generated host crate, `rattle_build_host`, whose `main` calls one import,
`rattle_build_park`, and it renames `_main` afterwards.

- **What this fix makes unnecessary:** the import's role as a *trigger* for the hosted link. With the fix, a
  Mach-O program that has an export is linked hosted whether or not it imports anything (the `early` row and
  `run.sh early` show it: no import, `_too_soon` defined, status 132).
- **What it doesn't:** the host crate itself. It exists because there is no library mode: a crate with
  exports and no `main` is still refused (`link_hosted_mach_object`, `steps.rt`: "a library that C starts
  isn't supported for aarch64-macos yet"), so rattle-build still needs a `main` to link at all, and its
  `rattle_build_park` is also how that `main` signals that the runtime is ready and then parks. So
  rattle-build keeps working unchanged, and could drop the import only if it parked some other way; I would
  leave it.
- **How big a library mode is** (estimate from reading the code; nothing was built): on x86-64 Linux the
  library start is `hosted::library_runtime` (`hosted/src/routines.rt`, `start_library`:
  `runtime::set_up_library` + the thread key), which the image's `.init_array` calls
  (`hosted/src/table.rt:234`). For Mach-O that needs (1) `link_hosted_mach_object` to drop the
  `is_library` refusal and use `library_runtime` instead of `runtime`; (2) the Mach-O object writer
  (`link/src/macho/object.rt`, `symbols.rt`) to emit a `__DATA,__mod_init_func` section
  (S_MOD_INIT_FUNC_POINTERS) with a relocated pointer to the start, and no `_main` (`symbols.rt:38`'s
  `START_NAME` is fixed); and P5.1's executable writer the same if `--executable` is to make dylibs;
  (3) a Darwin variant of `set_up_library`: the macOS standalone start gets its main stack and inputs from
  `threads.c`'s `rattle_darwin_start`, which a constructor would have to call (`set_up_library` itself is
  Linux-shaped: it records an empty argv/envp and the settings, and leaves the stack to each thread's
  `_enter`, which on Mac already borrows a Rattle stack per C thread, as CARGO1 found). That is a few
  hundred lines across `cli`, `hosted`, `link` and the runtime, plus tests, with no new ABI work: the
  exports' adapters and `_enter` already run from any C thread.

## 4. x86_64-linux: unchanged

The two compiler changes are behind Apple-only conditions (`is_mach_object &&` in `link_inputs`; `mod apple`
in `code.rt`), and the test change adds a `()` parameter, which on x86-64 has no bytes. That was checked,
not assumed.

**The compilers.** The native compilers above emit arm64 only ("this compiler's assembler can't write
code for `x86_64-linux`", `cli/src/arguments.rt:518`). So `S/bin/xstage.sh` built two **x86-emitting**
native compilers the way W6.3's stage 1 is shaped: the same 58 crates with `compiler/backend/x86/assembler`
instead of the arm64 assembler (and no `arm64_encode`), `generate.sh` with `RATTLE_TARGET=x86_64-linux`,
and the x86 assembler's root given `aarch64-macos` as a host target by M4.2's `add-a64-targets.py` (in the
scratch trees only). Both built by c0, 57/57 ok:

| | tree | compiler sha256 | `compiler_source` |
|---|---|---|---|
| xbase | `003d4ebf3` (`S/xbase`) | `9ad5370b45c8b1ae…` | `746fb949eb3573e2` |
| xnew | `003d4ebf3` + `patch.diff` (`S/xnew`, `git apply`) | `01e54ada4a98fab0…` | `d9540d817e0160f5` |

**The programs**, each built by both with `x86.sh` (`selfbuild.py --compile-target x86_64-linux`, then
`rattle imports`, `rattle link --image`, and a standalone `rattle link`): `early`, `values` (fixed
source), `values_old` (the source at `003d4ebf3`), `repro/hfa`, `repro/variadic`. The images (the C side,
which needs Linux's linker) were made once on Modal from the imports objects (`x86_modal.py images`: gcc
12.2 -O0, Debian 12, x86-64), and both compilers linked against the same images on the Mac.

    per-crate x86 objects of 5 programs, header line left out: 34 same, 0 differ
    imports objects   early ad700711829520a1  values d97ee1cda50d4cce  values_old d97ee1cda50d4cce
                      hfa 8cc93cba929f30f9    variadic 9bd51e5710ed98bf         (base = new, each)
    linked ELF        early 7609a2ceb8368f24  values 2122a1f59be07483  values_old 5a4a785f6dc5340c
                      hfa 5e2749db736d8d48    variadic cf0a7c3b1ec4949f         (base = new, each, cmp)
    early.standalone  6952fe3302bff3f8                                          (base = new)

(The header line differs because it names each compiler's `compiler_source`, as in the fixpoint.) Also:
`values` and `values_old` have the **same imports object**, so on x86-64 the `()` marker changes nothing
in what the program asks of C.

**Runs on Linux** (`x86_modal.py runs`, Modal, gVisor kernel 4.19, `ulimit -s 8192`):

    early        132                      values      0     values_old   0
    hfa          0  (all 10 checks ok)    variadic    0     (both declarations give "2.5" on x86-64)
    overflow_O0  139                      overflow_O2 139   (probes.c by gcc -O0 / -O2)

So `values`' fixed source passes on x86-64 too, and `early`'s 132 and `overflow`'s 139 are x86-64's
answers. gcc at -O2 keeps `use_stack`'s 4 KiB frame (139 either way); it is clang at -O2 that makes it one
byte, so on the Mac, where build.sh uses clang, the -O0 matters. Modal cost: three containers of 1 CPU for
some seconds each (two `images`, one `runs`), well under $0.05 by Modal's per-second CPU and memory
prices; no GPU. The Modal binary is `/Volumes/StorSSD/modal-venv/bin/modal` (the path in
`tools/modal/run.sh`): the brief's `/Volumes/StorSSD/rattle/modal-venv/bin/modal` does not exist. Every
call had `MODAL_PROFILE=rattle`.

## 5. Files

`patch.diff` (against `003d4ebf3`, `git apply --check` clean there; 7 files, +41 −14):

| file | change |
|---|---|
| `compiler/cli/src/steps.rt` | `early`: an export makes a Mach-O program hosted; two doc comments |
| `compiler/backend/abi/ffi/adapters/src/code.rt` | `values` 2a: `return_in_registers` loads the whole word into Rattle's |
| `tests/ffi/values/src/main.rt` | `values` 2b: snprintf declared and called as variadic |
| `tools/rattle-mac/crates.py` | `overflow`: the hook's C at `-O0`, as Bazel's fastbuild |
| `tools/arm64-port/W8.2/native-catalog.py` | `overflow`: 138 on macOS (`DARWIN_STATUS`) |
| `tools/arm64-ladder/catalog.py`, `catalog.json` | `chosen_reserve`: `foreign_stack` is kept |

In this folder:
- `run.sh WORK [CASE...]`: the reproducers and regression tests (`early early-import hfa variadic values
  overflow stack lines`); `RATTLE_BIN=` the native rattle, `STORE=` a store; exits with the number of
  FAILs.
- `repro/early/src/with_import.rt` (the control), `repro/hfa` (`hfa.c`, `src/main.rt`), `repro/variadic`,
  `repro/stack` (`depth.c`, `src/main.rt`: `stack PAGES [main]`).
- `x86.sh`, `x86_modal.py`: section 4.

The regression tests for the ladder are the rows themselves: `tests/ffi/early`, `tests/ffi/values`,
`tests/ffi/overflow` and `tests/ffi/chosen_reserve` now pass through `ladder-hook.sh`, and `repro/hfa` adds
the f32-aggregate cases that `values` doesn't check (its asserts 11 and 12 read only `.x` of what
`add_points` returns).

## 6. Not done, and limits

- **lldb live debugging**: not possible here (Developer Mode is off and enabling it needs an admin
  dialog); crash reports plus static disassembly gave the pc and the backtrace instead.
- **Bazel on Linux** was not run: the Linux side is the x86-emitting native compilers and Modal above.
  `tests/ffi/values`' Bazel test on Linux would see the same objects (section 4).
- **A per-target status in Bazel** does not exist; `BUILD.bazel` keeps 139 for Linux, and the Mac's 138 is
  in the Mac's catalog.
- **The full 210-crate `rattle`** was not rebuilt with the patch: the fixpoint is over the 58-crate
  bootstrap tree, which contains both changed compiler crates (`cli`, `adapters`).
- **Claims** (`graph/claims.py`, agent BUGS1) are still held for the files above, until merge.

