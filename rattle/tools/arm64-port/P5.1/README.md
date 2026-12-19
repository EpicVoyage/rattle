# P5.1: Rattle writes the signed Mach-O executable itself

On aarch64-macos, the `link` step can now write the final executable itself. You ask for it with
`--executable`, and each C object goes in with `--native-object FILE`:

    rattle link --library-crates core,os,access,heap,global,alloc,std --crate-name NAME --output OUT \
      --unproved --target aarch64-macos --executable \
      --native-object shim.o --native-object threads.o  CRATE.object...

OUT is a signed arm64 `MH_EXECUTE` file. It loads `/usr/lib/libSystem.B.dylib` and runs under the
kernel's signature enforcement. No `cc`, `ld` or `codesign` runs, and SHA-256 is computed in Rattle.
Without `--executable`, `link` still writes the Mach-O object that P3.9's `link.sh` hands to `cc`.

**Status: done.** A compiler whose link step wrote its own signed executable rebuilds itself byte
for byte. B, built by A, and C, built by B, are both linked by their own `--executable`, and
`cmp b/bootstrap c/bootstrap` reports no difference (sha256 `60e6c24d…44c0`). All 174 crate outputs
are equal. The small programs (exit 42, hello, threads) build and run through the CLI path, and pass
`codesign -v -v`. The writer gives the same bytes as the Python reference on every input tried.

It is slower than `cc`. On the 58-crate compiler, the writer adds about 1.2 s of wall time at a
quiet moment, and 4 to 13 s of CPU time on the shared machine, where ld takes about 1 s
(see Timings). Most of that is the SHA-256 code from the baseline code generator.

## Where the code is (patch.diff, on top of W8.5's)

| File (rattle/compiler/...) | What |
|---|---|
| backend/link/src/macho/reader.rt (new, 352 lines) | Reads and checks a relocatable Mach-O. It validates the header, every command, and the range of every section, relocation, symbol and name before anything is used. |
| backend/link/src/macho/executable.rt (new, 1440) | Gathers sections, resolves symbols, builds the GOT and stubs, lays out segments, relocates, and writes the fixup opcodes, symbol tables, load commands, UUID and signature. |
| backend/link/src/macho/exports.rt (new, 182) | ULEB/SLEB and the export trie. |
| backend/link/src/macho/sign.rt (new, 267) | SHA-256 and the ad hoc signature (SuperBlob, CodeDirectory, empty requirements). Pages are hashed in parallel on the link step's pool. |
| backend/link/src/macho.rt, lib.rt | `pub use MachInput`; `link::link_macho_executable(inputs, identifier, pool)`. |
| cli/src/arguments.rt | `--executable` and `--native-object FILE` (repeated), plus their checks; `may_read` covers the native objects. |
| cli/src/steps.rt | `link_mach_object` and `link_hosted_mach_object` hand the program's object and the native objects to the writer when `--executable` is given (`write_mach_executable`). |

The signature's identifier is `--crate-name`. Nothing in the file depends on the output path, the
time, or the order of a hash map. Hash maps are only used for lookups.

## Format choices

**Segments.** The file has `__PAGEZERO` (4 GiB, no access), then `__TEXT` (r-x), `__DATA_CONST`
(rw-, `SG_READ_ONLY`), `__DATA` (rw-) and `__LINKEDIT`, aligned to 16 KiB pages and starting at
0x100000000.

- **`__TEXT`** holds the header and commands, then `__text`, `__stubs`, `__const`, `__cstring`, the
  literal sections, and anything else.
- **`__DATA_CONST`** holds `__got`, then every `__DATA,__const`, which is moved there as ld does.
- **`__DATA`** holds the data, then `__thread_vars`, `__thread_data`, and finally the zero-fill
  sections (`__thread_bss` first).

Sections with the same segment and name are joined in input order, and none is ever split.

**Commands.** `LC_SEGMENT_64` ×5, `LC_DYLD_INFO_ONLY`, `LC_SYMTAB`, `LC_DYSYMTAB`,
`LC_LOAD_DYLINKER` (/usr/lib/dyld), `LC_UUID`, `LC_BUILD_VERSION`, `LC_MAIN` (`_main`),
`LC_LOAD_DYLIB` (/usr/lib/libSystem.B.dylib) and `LC_CODE_SIGNATURE`.

- `LC_BUILD_VERSION` takes the largest `minos` and `sdk` of the inputs, or 13.0 if none has one.
- The header flags are `MH_NOUNDEFS | MH_DYLDLINK | MH_TWOLEVEL | MH_PIE`, plus
  `MH_HAS_TLV_DESCRIPTORS` when there are thread-locals.

**Imports: classic `LC_DYLD_INFO_ONLY` opcodes, not chained fixups.** Both work with dyld on
macOS 26.7.2 (25G332). The writer's output runs, and `DYLD_PRINT_BINDINGS` shows every import
resolving to the same library and symbol as under ld's chained-fixups output (see the tests). I chose
the opcodes because they are simpler:

- A rebase or bind is a list entry in `__LINKEDIT`. The slot keeps its plain value: the target
  address for a rebase, 0 for a bind. Nothing is encoded in place.
- Chained fixups need per-page start tables, a `next` field threaded through each 64-bit slot, and
  a 4-byte stride. Addends, high bits and targets must fit the pointer format (DYLD_CHAINED_PTR_64:
  36-bit target, 8-bit high, 12-bit next), and imports go through a separate imports table with
  their own addend encodings.
- The opcodes have none of those limits. Any addend fits (SLEB `BIND_OPCODE_SET_ADDEND_SLEB`), and
  slots can sit anywhere. Rattle's tables and thread-local descriptors need nothing special.
- For the same reason, the reader can check the output with `dyld_info -fixups` without decoding
  chains.

Chained fixups mainly buy page-in laziness and smaller files, and neither matters here. All binds
are non-lazy. A call to an import goes through a 12-byte stub (`adrp x16; ldr x16, [x16, got]; br x16`)
and a `__got` slot, and the same slot serves `GOT_LOAD` relocations. There is no lazy binding and no
`__la_symbol_ptr`, so dyld binds everything at launch: 166 symbols for the compiler.

**Relocations.** The writer handles `UNSIGNED` (64-bit, extern or section, which becomes a rebase or
a bind with an addend), `SUBTRACTOR`+`UNSIGNED`, `BRANCH26` (to a stub when imported), `PAGE21` and
`PAGEOFF12` (scaled by the access size, including 128-bit SIMD), `GOT_LOAD_PAGE21`/`PAGEOFF12`,
`TLVP_LOAD_PAGE21`/`PAGEOFF12` (the `ldr` relaxed to `add` for a local descriptor, as ld does) and
`ADDEND`. Anything else is an error that names the object and the offset.

**Thread-locals.** `__thread_vars` descriptors get a bind of `__tlv_bootstrap` in the first word and
the offset into the template in the third, which is not rebased.

**Symbols.** The table lists locals, then the exported (external) symbols sorted by name, then the
imports (`N_UNDF|N_EXT`, library ordinal 1). The indirect table covers `__stubs` and `__got`. The
export trie (`LC_DYLD_INFO_ONLY` export area) holds the external definitions and
`__mh_execute_header`.

**UUID.** The UUID is derived from the content. The writer zeroes the UUID, hashes every page, takes
the first 16 bytes of the SHA-256 of all the page hashes, sets the version-4 and variant bits, and
then hashes again the pages that hold the UUID.

**Code signature.** It mirrors what ld writes for `-adhoc_codesign`, without the linker-signed flag:

- A SuperBlob (`0xfade0cc0`) with three blobs: the CodeDirectory (`0xfade0c02`), an empty
  Requirements blob (`0xfade0c01`, 12 bytes), and an empty CMS wrapper (`0xfade0b01`, 8 bytes).
- The CodeDirectory has version 0x20400, flags `adhoc` (0x2), hash type SHA-256 (2), and page size
  2^12. It has two special slots: slot -2 holds the SHA-256 of the Requirements blob, and slot -1
  (Info.plist) is zero.
- The code limit is the offset of the signature. `execSeg` has base 0, limit `__TEXT`'s file size,
  and flags `CS_EXECSEG_MAIN_BINARY`.

ld marks its signature `linker-signed` (0x20000) and has no special slots (`hashes=N+0`). The writer
does not set `linker-signed`, so `codesign -v -v` checks it as an ordinary ad hoc signature, with the
requirements slot filled (`hashes=N+2`).

**Not written** (ld writes these, and nothing here needs them):

- `__unwind_info` and `__eh_frame`: `__LD,__compact_unwind` and `__eh_frame` are dropped. Nothing
  here unwinds through them. The compiler, the tests, and the C test with pthreads behave the same
  without them. A debugger or a crash report loses backtraces through C frames.
- `LC_FUNCTION_STARTS`, `LC_DATA_IN_CODE`, `LC_SOURCE_VERSION`.
- `__cstring` deduplication and dead stripping.

Every import is assumed to come from libSystem (ordinal 1). Common symbols are rejected. A weak
definition counts as an ordinary one, so a second definition of the same name is an error
(`` `x` is defined twice ``). There are no weak imports, no other dylibs, and no `-sectcreate`.

## The reference prototype (ref/)

- **`ref/macho_exec.py OUT OBJECT.o...`** (766 lines) is the same algorithm in Python. I wrote it
  first and checked it against ld's output with otool, `dyld_info`, `codesign -dvvv` and
  `DYLD_PRINT_*`. The Rattle writer produces byte-identical files to it for every input tried (below).
- **`ref/compare-ld.sh WRITER OUTDIR NAME OBJECT.o...`** links the same objects with `cc -arch arm64`
  and with a writer, then compares the load commands, fixups by kind, bound symbols, exports,
  `codesign -dvvv`, `codesign -v -v`, `DYLD_PRINT_BINDINGS` and the run.
- **`ref/c-test.c`** is a C test with thread-locals, pthreads, getenv and printf, and exits 42.

## Tests

All commands ran on macOS 26.7.2 (25G332), arm64, ld-27106.1, in /Volumes/StorSSD/rattle/scratch/p5-1
(abbreviated S). The tree is `git archive HEAD` plus W8.5's patch.diff plus this patch. Its
compiler_source hash is `cef64e847e5b73f8`. `cobj/shim.o` and `cobj/threads.o` are
`clang -arch arm64 -Wall -Werror -O2 -c` of compiler/backend/runtime/darwin/{shim,threads}.c, built
once with MACOSX_DEPLOYMENT_TARGET=13.0. shim.o is byte-identical to W8.1's.

### 1. The Python reference against ld (ref/compare-ld.sh)

`ref/compare-ld.sh dev/macho-exec cmp/NAME NAME OBJECTS...` was run on four inputs:

- the C test (`c-test.o`: TLV, pthreads, printf);
- W8.1's `t-core-app/app.o` + shim.o + threads.o;
- `t-std-hello/hello.o` + shim.o + threads.o;
- `stage2/bootstrap.o` (the 58-crate compiler) + shim.o + threads.o.

The full outputs are in compare-ld-{c-test,core-app,hello,bootstrap}.txt. For every input, the two
links have:

- the same bound symbols, and the same fixups by kind. The compiler has 23350 rebases and 166 binds
  in both.
- the same exports.
- the same library and symbol for each import under `DYLD_PRINT_BINDINGS`: 165 lines each for the
  Rattle programs, 0 differences.
- `codesign -v -v` exit 0 for both.
- the same exit status and stdout. For example:

      == run: ld exit 42, Rattle exit 42; stdout same          (c-test, core app)
      == run: ld exit 0, Rattle exit 0; stdout same            (hello std)

The load commands differ only as designed: `LC_DYLD_INFO_ONLY` against ld's `LC_DYLD_CHAINED_FIXUPS`
and `LC_DYLD_EXPORTS_TRIE`, and no `LC_SOURCE_VERSION`, `LC_FUNCTION_STARTS`, `LC_DATA_IN_CODE` or
`__unwind_info`. Rattle's `__literal8`/`__literal16` stay in `__TEXT`, and the `__DATA_CONST,__const`
order differs. In `codesign -dvvv`, ld shows `flags=0x20002(adhoc,linker-signed) hashes=6805+0` and
Rattle shows `flags=0x2(adhoc) hashes=6819+2`.

### 2. The Rattle writer against the reference: byte for byte

The writer was compiled by the native compiler (S/c0/bootstrap = W8.1 stage2, sha256 `ed04ae30…d891`)
into the `macho-exec` driver (app/main.rt). Its output was compared with the reference's:

    $ ./macho-exec app $W/t-core-app/app.o $C/shim.o $C/threads.o; cmp app py/app        -> identical, runs, exit 42
    $ ./macho-exec hello $W/t-std-hello/hello.o ...; cmp hello py/hello                  -> identical, prints "hello std", exit 0
    $ ./macho-exec bootstrap $W/stage2/bootstrap.o ...; cmp bootstrap py/bootstrap       -> identical; its usage text matches stage2's
    (and a.o, the C test: identical, exit 42)

time-links.sh repeats the check on the compiler at every round. In timings/timing-c.log:

    link --executable: --threads 4 == --threads 1
    link --executable == macho-exec on the link step's object
    macho-exec == macho_exec.py

### 3. The signature is enforced (negative-signature.txt)

Flipping one byte at 0x4fff of the core app's entry page makes the kernel kill it at the page-in:

    ok exit 42
    tampered exit 137
    neg/app-tampered: invalid signature (code or signature have been modified)

### 4. CLI checks (negative-cli.txt)

    link --target aarch64-macos --native-object cobj/shim.o   -> error: `--native-object` needs `--executable`, exit 1
    link --target aarch64-macos --executable --image foo      -> error: `--executable` takes no `--image`, exit 1
    link ... --executable --native-object neg-out (= output)  -> error: writing neg-out would overwrite an input, exit 1
    interface --target aarch64-macos --executable             -> error: only `link` for aarch64-macos takes `--executable` or `--native-object`, exit 1
    link --target x86_64-linux --executable                   -> error: this compiler's assembler can't write code for `x86_64-linux`, exit 1

The last error comes from the existing assembler check, which runs before mine.

### 5. Small programs through the CLI path (run-apps.sh)

`run-apps.sh COMPILER OUTDIR` builds each crate list with COMPILER, links it with COMPILER's
`link --executable` (link-exec.sh), and runs it. It was run with compiler A (cc-linked) and with
compiler B (Rattle-linked):

    $ P5.1/run-apps.sh a/bootstrap small-a        (apps-compiler-a.txt)
    $ P5.1/run-apps.sh b/bootstrap small-b        (apps-compiler-b.txt)
    app exit 42 want 42 stdout "" ok
    hello exit 0 want 0 stdout "hello std" ok
    threads exit 42 want 42 stdout "threads 49999500000 159998400000" ok

The three executables from A and from B are byte-identical (`cmp`), and each passes
`codesign -v -v`. The lists are:

- exit 42: core + tools/arm64-ladder/ci/base-core;
- hello: core, os, access, heap, global, alloc and std + ci/base-std;
- threads: the same seven crates + P5.1/threads/main.rt, where four `thread::spawn`+`join` and one
  `thread::join` pair sum ranges.

**No toolchain in the link (no-toolchain.txt).** The link runs with an empty PATH, and the compiler
imports nothing that can start a process:

    $ nice -n 10 env -i PATH=/var/empty c/bootstrap link ... --crate-name threads --output nopath/threads --executable --native-object cobj/shim.o --native-object cobj/threads.o STORE_OBJECTS...
    link exit 0
    threads 49999500000 159998400000
    run exit 42
    same bytes as small-b/threads
    $ nm -u c/bootstrap | grep -ciE "spawn|exec|fork|popen|_system$"
    0

### 6. Self-host fixpoint (stage.sh)

1. **A** was built from the tree by c0, the W8.1 stage2 compiler (selfbuild, 58 crates), and linked
   by `cc` through P3.9's link.sh. Its sha256 is `cf054174…e694`.
2. **B:** `CC_LINK=1 P5.1/stage.sh a/bootstrap store-b b/bootstrap`. A built the tree; its core..std
   came from store-a-std, which A itself had built. A's own `link --executable` wrote B.
   - build: `ok 58 / 58; ran 153 steps`, wall 659 s.
   - link: `link-exec b/bootstrap: 53.14 s wall`, then `60e6c24d0e6757f762aab06f7db23340effb2a7ca592af14963296ec51c444c0  b/bootstrap`.
   - `codesign -v -v b/bootstrap`: valid on disk; satisfies its Designated Requirement.
3. **C:** `P5.1/stage.sh b/bootstrap store-c c/bootstrap`, with a fresh store, all 174 steps run by
   the Rattle-linked B.
   - build: `ok 58 / 58; ran 174 steps`, wall 2431 s on the loaded machine.
   - link: `link-exec c/bootstrap: 53.92 s wall`, then `60e6c24d0e6757f762aab06f7db23340effb2a7ca592af14963296ec51c444c0  c/bootstrap`.
4. **Comparison.**
   - `cmp b/bootstrap c/bootstrap` reports no difference.
   - `W8.1/compare-stores.py store-b store-c` gives `outputs: 174 same, 0 differ, 0 missing`
     (cmp-store-b-store-c.txt). Its exit status is 1 only because neither build ran selfbuild's own
     link (`link: missing (None, None)`). The link is the `--executable` above.
   - A against B (built by c0 and by A): `P5.1/compare-stamped.py store-a store-b` gives
     `174 same past the stamp`. The only difference is each output's first line,
     `rattle 16b96ddcacc02e5e …` against `rattle cef64e847e5b73f8 …`, which is the compiler's source
     hash.
   - The link step's Mach-O object is byte-identical across c0, A and B (`31ad4617…2518`).

I did not run a third stage (C building D). B and C are the same bytes, so C would run exactly the
computation that B ran to make C. The two rounds A→B and B→C already use two different compiler
binaries (A cc-linked, B Rattle-linked) and give the same outputs.

## Timings

`time-links.sh COMPILER STORE OUTDIR ROUNDS` starts from the same 58 crate objects and alternates
the two routes to a signed compiler, all under `nice -n 10` in the build slot:

- **new:** `link --executable`;
- **old:** `link` to a Mach-O object, then P3.9's `link.sh`, which runs `cc`.

It also times the writer and the reference alone on that object, and `cc` alone. The machine is
shared, with a load average of 12 to 14 on 11 cores. Niced processes are mostly put on the
efficiency cores, so the wall times vary up to 20×. CPU time (user+sys) is the steadier figure.

timings/timing-c.log (compiler C, 3 rounds; seconds, wall and CPU):

| route | round 1 | round 2 | round 3 |
|---|---|---|---|
| new: `link --executable` | 57.27 (cpu 23.89) | 82.27 (cpu 33.34) | 88.55 (cpu 31.76) |
| new: `link --executable --threads 4` | 54.24 (cpu 33.68) | 54.96 (cpu 33.66) | 66.34 (cpu 32.23) |
| old: `link` to an object | 47.21 (cpu 20.03) | 47.29 (cpu 19.93) | 56.82 (cpu 19.22) |
| old: then `cc` (ld + signing) | 1.10 (cpu 0.94) | 1.36 (cpu 0.99) | 1.64 (cpu 0.96) |
| writer alone (macho-exec, 4 threads) | 20.93 (cpu 12.03) | 20.76 (cpu 11.79) | 21.14 (cpu 12.36) |
| reference alone (macho_exec.py, hashlib) | 4.86 (cpu 1.99) | 5.61 (cpu 2.20) | 4.62 (cpu 1.97) |

At the one quiet moment caught (timings/timing-b1.log, compiler B, one round, wall only):

| route | wall |
|---|---|
| new: `link --executable` | 4.02 s |
| old: `link` to an object, then `cc` | 2.69 s + 0.13 s = 2.82 s |
| writer alone, 4 threads | 1.03 s |
| reference alone | 0.34 s |

timings/timing-b5.log has five more rounds on B (wall only, 15 to 81 s for the new route). Before
optimization, the writer alone took 17.17 s on the compiler, about 97% of it in `sign::compress` and
the `wrapping_add`/`rotate_right` calls of the baseline code. I rewrote SHA-256 with u64 lanes and
plain operators, masked to 32 bits, and made `hash_pages` parallel over 4096-page chunks on the
pool. That brought it to 3.18 s with 4 threads, still mostly `compress`.

What these numbers mean:

- **Against `cc`.** The writer costs more than `cc` on the same object: 1.0 s against 0.13 s wall
  when quiet, and about 12 s against 1 s of CPU under load. The SHA-256 of the 28 MB file
  dominates, as compiled by the baseline generator, which keeps every temporary in memory.
- **The whole step.** The link step itself (31 s of the compiler's objects, 20 s CPU) costs much
  more than either. The new route adds about 4 to 13 s of CPU on top of it, against about 1 s for
  the old route's `cc`, and it saves writing the 28 MB object and starting the toolchain.
- **`--threads 4`.** It gives the same bytes, but costs more CPU (about 33 s) and saves little wall
  time, so the default of one thread stays. selfbuild passes no `--threads`.
- **What would close the gap.** An optimized (`-O3`) build of the link crate, or u32 arithmetic once
  the baseline lowers `wrapping_add` and `rotate_right` inline. I measured neither.

## Scripts

- `build.sh COMPILER STORE CRATES [SELFBUILD_ARG...]` runs W6.3's `selfbuild.py` with
  `--compile-target aarch64-macos --jobs 4` under the build slot `.buildlock-g` (until-mkdir, trap
  rmdir) and `nice -n 10`.
- `link-exec.sh COMPILER STORE NAME OUT [LINK_ARG...]` runs COMPILER's `link --executable` over a
  store's last build, in selfbuild's object order. It prints the wall time and peak RSS and runs
  `codesign -v`.
- `stage.sh COMPILER STORE OUT` builds the 58-crate compiler and links it with `--executable`. With
  `CC_LINK=1` it also times the old route (link step to a Mach-O object, then P3.9's `link.sh`, which
  uses `cc`) on the same objects.
- `run-apps.sh COMPILER OUTDIR` runs the small programs (exit 42, hello, threads) through the CLI
  path.
- `app/main.rt` is the `macho-exec OUT OBJECT...` driver of the writer, used for development.
- `threads/main.rt` is the threads test.
- `time-links.sh COMPILER STORE OUTDIR [ROUNDS]` runs the timings above and checks the bytes.
- `compare-stamped.py A B` is W8.1's store comparison with the compiler's source stamp set aside.
- `make-patch.sh OUT` regenerates patch.diff from S/base, which is `git archive HEAD` of
  rattle/compiler plus W8.5's patch, and S/tree. I checked that it applies with `git apply` on a
  fresh `git archive HEAD` plus W8.5's patch.diff, and that the result equals the tree
  (8 files changed, 2327 insertions(+), 4 deletions(-)).

## Claims

Agent P5.1, task p5-1-exec, claimed four kinds of region:

- **file:** the four new macho/*.rt files.
- **add:** link/src/lib.rt, link/src/macho.rt, cli/src/arguments.rt, cli/src/steps.rt.
- **body:** `link_mach_object`, `link_hosted_mach_object`, `Arguments::parse`, `Arguments::set` and
  `Arguments::may_read`.
- **signature:** two ranges of arguments.rt.

The signature claim needed `--force`. The conflict claims.py reported was M4.2's claim on
cli/rattle/src/main.rt ("names USAGE/Step"). M4.2 edits only `#![targets]` lines, and P5.1 does not
touch that file. All claims are released at the end (`claims.py release --agent P5.1`).
