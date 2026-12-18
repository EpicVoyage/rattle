# P3.7: Mach-O MH_OBJECT writer, files for hand review

The Rattle code below has been parsed but never compiled. No Rattle compiler on this Mac can check
names, types or borrows yet. It is a translation of the Python reference in this folder, and that
reference is tested. When reviewing, compare each Rattle file with its section of `macho_ref.py`.

## What was tested (reference only)

`./run.sh` in this folder does the following:

1. `build_test.py` builds a hand-made description and writes `out/t.o` with `macho_ref.py`. The
   description has two objects with code, rodata, data with pointers, a 256 MiB `Zeroed`, a `Cache`,
   a `ThreadLocal` and an empty static. The fields are those of P3.5: Branch26, Cond19, AdrpAdd,
   AdrpLdr and MovWide. The foreign imports are printf, puts and exit.
2. `cc out/t.o -o out/t && ./out/t` must print three lines and exit 0, and `codesign -v` must pass.
   `_main` checks the following, and each check exits with its own code if it fails:
   - a `bl` resolved in place;
   - printf called through the GOT (AdrpAdd to a foreign function, which becomes a GOT load);
   - a call through a pointer in `__data` (UNSIGNED to a local function, a rebase);
   - a pointer with an addend into `__const`;
   - a pointer to a foreign function (a bind), equal to what AdrpAdd gives;
   - the first and last byte of the 256 MiB zerofill;
   - `LocalsAlign - LoadAddress == 16384` through ADRP/ADD with `ARM64_RELOC_ADDEND`;
   - the same number through MovWide;
   - `LocalsEnd - LocalsStart == 16384`;
   - the thread local is at `FirstLocal`;
   - a store and load in `__rattle_tables`;
   - AdrpLdr with `ldr x`, `ldrb` and `str x`, where ld scales PAGEOFF12 by the access size;
   - a symbol of an empty item at the very end of `__data`.
3. `more_tests.py` runs 14 error cases. Each must fail with the expected `link::Error`:
   - Cond19 to a foreign function;
   - MovWide to an item;
   - Abs64 to an item;
   - AdrpLdr to a foreign item;
   - an x86 field;
   - an alignment above a page, for a static and for a thread local;
   - no start;
   - an unknown target;
   - a foreign function that is not imported;
   - a `bl` past 128 MiB;
   - another object's item that is not imported;
   - an import of a missing item;
   - a duplicate.

   It also writes `out/fail.o`, where one check fails on purpose (expected exit 10), and `out/far.o`,
   which has 100 MiB of code between main and greet, so the `bl` is resolved in place across it.

Results of the last run: all 14 error cases PASS. t, fail and far all link with `cc` without
warnings. The exit codes are 0, 10 and 0. t alone was also linked with `-Wl,-fatal_warnings` and
with `-Wl,-dead_strip`, and both builds exit 0.
All three pass `codesign -v`, and `codesign -dv` reports `adhoc,linker-signed`.
`dyld_info -fixups` shows 3 GOT binds, 2 rebases and 1 bind in `__data`.

The Rattle files were checked only by `parse/parse_only.sh`, which runs stage0's syntax step on
copies of the changed files: `failures = []` for both batches. As a negative control, a file with a
syntax error does fail. Name resolution, type checking and borrow checking were not run. They need
std's name step (about 17 GB, hours), or stage 1 (P2.4).

## Files

### compiler/backend/link/src/macho.rt (new, 10 lines)
Module root: `mod format; pub(crate) mod object; mod relocations; mod symbols;`. The package listed
only the four files under macho/, but a module needs this root file, as `elf.rt` is for `elf/`.
Check that a child module named `object` does not shadow the `object` crate in the sibling files.
They write `use object::{...}`, and inside `macho/object.rt` that has to mean the crate. In Rust
2018 it does. If Rattle resolves it otherwise, rename the module (and the file) to `mach_object`.

### compiler/backend/link/src/macho/format.rt (new, ~295 lines) — reference section "format"
Constants from `<mach-o/loader.h>`, `nlist.h` and `arm64/reloc.h`, the section order and names,
and the writers for `mach_header_64`, `segment_command_64`, `section_64`, `LC_BUILD_VERSION`
(macOS 11.0, no tools), `LC_SYMTAB`, `LC_DYSYMTAB`, `nlist_64` and `relocation_info`. To check:
- the bit layout of `write_relocation`: symbolnum:24, pcrel:1, length:2, extern:1, type:4;
- that `write_addend` has extern = 0 and length = 2;
- that the header flags are 0 (no `MH_SUBSECTIONS_VIA_SYMBOLS`).

### compiler/backend/link/src/macho/symbols.rt (new, ~280 lines) — reference "symbols"
- `SymbolTable::new` writes the symbols in this order:
  - one local (`N_SECT`) per item, in layout order. Symbol index == item index. The name comes
    from `elf::symbols::write_name`.
  - 5 local markers in `__rattle_tls`: PointersStart and PointersEnd (both at the TLS start, so the
    runtime's pointer list is empty), LocalsStart, LocalsEnd (the end of the section) and FirstLocal.
  - `_main` (`N_SECT|N_EXT`) at `Runtime::Start`.
  - the undefined symbols, sorted by name: `__mh_execute_header` and `_<name>` for each foreign
    import (`Declaration::is_foreign`) that the layout does not define.

  It returns `NoStart`, `TooLarge` (2^24 or more symbols, because `r_symbolnum` has 24 bits) or
  `NamesTooLong`.
- `Resolver::resolve` maps a `Symbol` to a `Target`, which is one of three things:
  - `Local{symbol, section, address}`;
  - `Foreign(symbol)`;
  - `Base{symbol: __mh_execute_header, addend}`, for LoadAddress (addend 0) and LocalsAlign
    (addend = align).

  It also checks what `references.rt` checks: the target must be the object's own item, an import,
  a marker or from the runtime. Otherwise it returns `UnknownTarget`.
- `Scope` mirrors `references::Declared`. `Addresses` maps a layout address to an object address:
  the section's object start + (address - layout start of that section).

### compiler/backend/link/src/macho/relocations.rt (new, ~250 lines) — reference "relocations"
The table in the module comment is the specification. To check:
- **Branch26 and Cond19 inside `__text`**: resolved in place, `±128 MiB` / `±1 MiB`, otherwise
  `TooFar`. A Branch26 anywhere else becomes `BRANCH26`. A Cond19 anywhere else is `TooFar`.
- **AdrpAdd to a foreign function**: the `add` is rewritten to `ldr xd, [xn]`, with the registers
  kept, plus `GOT_LOAD_PAGE21/PAGEOFF12`.
- **AdrpAdd or AdrpLdr to anything else**: `PAGE21/PAGEOFF12`. Before each one comes an
  `ARM64_RELOC_ADDEND` when the target is Base with a nonzero addend.
- **AdrpLdr to a foreign item**: `Malformed`, since it would load the contents of a dylib symbol.
- **MovWide and Abs64**: only Base. The value is the addend, which is the distance from the load
  address. Anything else is `Malformed`, because it would need a text relocation.
- **Fields left for `ld`**: zeroed with the same KEEP masks as P3.5's `relocation.rt`.
- **Branch26OrStub and Cond19OrStub**: treated like Branch26 and Cond19, so the stub is ignored.
  This path never adds stubs.
- **The x86 fields**: `Malformed`.
- **Pointers in statics**: the 8 bytes get (Base addend + pointer addend), plus `UNSIGNED` with
  length 3 and extern = 1.
- **Semantics**: these follow P3.5's doc comments in `object/src/relocation.rt`. AdrpLdr is an
  adrp plus a load or store of the target's contents. MovWide and Abs64 hold the target's address
  from the load address. Branch distances are measured from the instruction's start.

### compiler/backend/link/src/macho/object.rt (new, ~280 lines) — reference "object"
`write(objects, layout)` does the following:
- It checks that no item's alignment is above a page (`BadAlignment`).
- It checks the non-foreign imports with `layout.check_import`.
- It places the six sections page-aligned in the object: __text, __const, __data, __bss,
  __rattle_tables, __rattle_tls. `__rattle_tls` is `in_pages(thread_locals)` long.
- It refuses a file section of 2 GiB or more (`TooLarge`), because `r_address` is an int32.
- It writes the items in owner order, with the layout's padding and slack. Code padding is 0
  (`udf #0`), and data padding is 0.
- It lays out the file: header plus commands, then the sections' bytes (16-byte aligned), then the
  text and data relocations, then the symbols and the names (padded to 8). It refuses a file of
  4 GiB or more.

Data without pointers keeps its Rope (holes stay holes). Data with pointers is copied into a
`Vec` and patched there. Check the two disjoint `&mut` field borrows of `bytes`: `bytes.text` with
`bytes.text_relocations`, and `bytes.rodata`/`bytes.data` with `bytes.data_relocations`.

### compiler/backend/link/src/lib.rt (changed)
- `mod macho;` added.
- New `pub fn link_macho_object(objects, pool) -> Result<Rope, Error>`. It calls
  `Layout::new_paged(objects, MACOS_PAGE_BYTES, pool)` and then `macho::object::write`.
- `link` and the ELF path are unchanged.
- No new `Error` variant was added, because `cli/src/messages.rt` matches on them exhaustively.
  `Malformed` and `TooFar` are reused for forms that Mach-O cannot express.

### compiler/backend/link/src/section.rt (changed)
- `Sizes` has a new field `page`. `Sizes::new()` is `Sizes::paged(PAGE_BYTES)`, so the ELF path's
  numbers are identical.
- `Sizes::paged(page)` and `Sizes::page()` are new.
- `Sizes::in_pages(size)` is a method that uses `self.page`. The free `in_pages` (4096) stays for
  `elf.rt`.
- The overhead and maximum footprint are now `8 * page`.
- `Widest::moved` takes `page`.
- `MACOS_PAGE_BYTES = 16384`.
- The `Model` lambda has the extra `page` binder.
- Ghost contracts still say 4096. They hold for the ELF path only, and proofs are off.

### compiler/backend/link/src/layout.rt and layout/measure.rt (changed, not named by the package)
`Layout::new_paged` and `Measure::of_paged` are copies of `new_in`/`measure` and `of`, with
`Sizes::paged(page)`. They had to be added so that the page size can reach `Sizes` from `lib.rt`.
The existing functions are untouched.

## Known limits and open points

- `_main` is the C entry. This assumes the P3.8 runtime's start is called as C `main`.
- LoadAddress is `__mh_execute_header`, which exists only in executables. A dylib would need
  `___dso_handle`.
- Items aligned to more than 16 KiB are refused, so `LocalsAlign` is always 16384 and the
  `ADDEND` limit (2^23) can't be hit.
- A Branch26 that does not reach within `__text` is an error. ld cannot put islands inside one
  atom. A text over 128 MiB needs stubs (port of `stubs.rt` with x16), or
  MH_SUBSECTIONS_VIA_SYMBOLS together with relocations for every branch.
- The writing is serial. The ELF path uses `pool.map` over pieces, and that can come later.
- Hosted mode (exports, the Rust image) is P4.2, not here.
- Nothing calls `link_macho_object` yet. The CLI and codegen hook (`rattle link --target
  aarch64-macos`) is P3.9.
