# P1.1 Mach-O container spike: design note

Machine: Apple M3 Pro, macOS 26.7.2 (25G332), ld-27106.1, Apple clang 21.0.0, page size 16384.
No AnTT was used. Everything here is in `/Volumes/StorSSD/rattle/scratch/P1.1/`.

## Recommendation

**Use (b), the ld-wrapped container, for the stage-1 AnTT backend.** The plan's condition for (b)
holds: the text-to-data distance can be pinned. It is pinned with **two custom segments placed by
`-segaddr`**, not with `-sectcreate` into the standard `__TEXT`/`__DATA`. With the standard segments
`-sectalign` only aligns the sections. Their distance depends on what the stub contains. I measured
0x14000 with an empty stub and 0x30000 with 100 KB of stub data, while the layout wants 0x10000.

(a) also works in full, so it is a tested fallback. It is not stuck with raw `svc`: one
chained-fixup bind to `libSystem/_write` worked. Choose (a) later only if the whole file must come
from the backend, for example once proofs are back and the theorem has to cover the executable
bytes. With (b), the ld wrapper is outside the backend's theorem.

Why (b) for now:
- The shim (P2.2) is ordinary C linked into the same executable, and stage 2 shares it. With (a),
  each libSystem function needs its own bind and the Linux-errno shim would have to be redone in A64.
- ld writes dyld's load commands, LC_UUID, the fixups and the ad-hoc signature. The backend only has
  to split its flat image into two files.
- The stub is generic, so nothing is compiled per program. It reads a 40-byte image header from
  page 0 and checks the layout at run time before it jumps. Per program, only the ld flags and the
  zero-fill size change.

## The image layout both variants use (what P1.2/P1.8 must produce)

This is Directory.antt's `start_of` with 16 KiB pages and a 16 KiB header page. The x86 constants
4096 (header page, `Pointers ↦ 4096`, `PointersStart`, the tables page and `LocalsAlign` in
Directory.antt, plus `4096 +` and `+ 4096` in assemble.sh's awk) all become 16384. Then every
section start is a multiple of 16384.

```
in_pages(n) = (n / 16384 + 1) * 16384          -- at least one page, even when n is a multiple
0x0000   header page (16384)
0x4000   pointers  = PointersStart; 24-byte entries (where, 8, target), image offsets
rodata   = 0x4000 + in_pages(pointers)
text     = rodata + in_pages(rodata)
data     = text   + in_pages(text)              -- the only protection boundary in the file: 16K-aligned
bss      = data   + in_pages(data)              -- the file ends here; the rest is zero-fill
tables   = bss    + in_pages(bss)
locals   = tables + 16384
end      = locals + in_pages(locals)
```
The test program has pointers=24, rodata=6, text=256, data=24, bss=16, locals=16 bytes, which gives
pointers=0x4000 rodata=0x8000 text=0xc000 data=0x10000 bss=0x14000 tables=0x18000 locals=0x1c000
end=0x20000. A stage-1-sized run (`P11_BIG=1`) has rodata 2 MiB, text 24 MiB, data 4 MiB, bss
256 MiB and locals 1 MiB, which gives text=0x20c000 data=0x1a10000 bss=0x1e14000 end=0x11f20000.
All checks pass for that run too.

**Invariant:** at run time, the address of image offset `o` is `base + o`. `base` is 16 KiB aligned,
and dyld slides the whole image as one unit (ASLR; see the mappings below).

### How the code finds its data (the same instruction bytes in (a) and (b))

- An address goes in two instructions:
  `adrp xd, #((target >> 12) - (pc >> 12))` then `add xd, xd, #(target & 0xfff)`.
  To load, use `adrp` then `ldr xt, [xd, #(target & 0xfff)]`, with the offset scaled by the width.
  `pc` and `target` are image offsets. adrp works in 4 KiB pages whatever the VM page size, so it is
  exact under any 16K-aligned slide. Its range is ±4 GiB.
- LoadAddress = `adrp xd, <offset 0>`, with no `add`, because offset 0 is page-aligned.
- Pointer fixups stay in the runtime, as FillsInPointers does on x86. It loops over
  [PointersStart, PointersEnd) and does `*(base+where) = base+target`. dyld does not touch them. The
  slots written must lie in `data` (rw). pointers, rodata and text are r-x in both variants, like the
  read-only ELF segments.
- A libSystem or shim function is called through a data slot: `adrp x9, slot; ldr x16, [x9, lo12];
  blr x16`. dyld fills the slot in (a) (a chained bind). The C stub fills it in (b).
  Suggestion for P1.9: the stub passes a pointer to a shim table in a register instead of writing a
  fixed slot. The image then needs no fixed data offset.

### Test code (encoded by hand in p11.py, checked by disassembling with `objdump -d`)
`exit42`: `mov w0,#42; ret`.
`data-svc`/`data-call`: a frame; the pointer-fill loop; `write(1, msg, 6)`, with msg's address read
from a data slot that the loop filled in, done by raw `svc #0x80` (x16=4) or through the
function-pointer slot; then `w0 = data[16] (40) + bss[0] (0) + 2`, stored to and reloaded from the
last word of the locals page; `ret`.

## (a) the hand-made Mach-O: exact facts (`p11.py a PROG OUT`, then `codesign -s - -f OUT`)

The file is the flat image [0, bss), then __LINKEDIT. The vmaddr is 0x100000000 + image offset.
- mach_header_64: magic 0xfeedfacf, cputype 0x0100000c, subtype 0, MH_EXECUTE, flags 0x00200085
  (NOUNDEFS|DYLDLINK|TWOLEVEL|PIE). It sits in page 0 of the image, together with all the load
  commands: 10 commands, 784 bytes (800 after codesign adds LC_CODE_SIGNATURE). There is plenty of
  room in the 16 KiB header page.
- `__PAGEZERO` vm 0..0x100000000, prot 0.
- `__TEXT` vmaddr 0x100000000, vmsize = filesize = `data`, fileoff 0, prot r-x/r-x. Sections, in
  address order: `__const` (rodata) and `__text` (text, flags 0x80000400). They are optional, but
  they make otool/objdump work.
- `__DATA` vmaddr 0x100000000+data, vmsize = end-data, fileoff = data, filesize = bss-data, prot
  rw/rw. Sections: `__data` and `__bss` (S_ZEROFILL, which covers bss, tables and locals).
- `__LINKEDIT` vmaddr 0x100000000+end, fileoff = bss (where the file part ends), prot r. It must be
  the last segment and the end of the file, because codesign appends the signature there.
- LC_LOAD_DYLINKER `/usr/lib/dyld`; LC_LOAD_DYLIB `/usr/lib/libSystem.B.dylib` (current 1351.0.0,
  compat 1.0.0); LC_DYLD_CHAINED_FIXUPS (dataoff = start of __LINKEDIT); LC_BUILD_VERSION
  (platform 1, minos 14.0, sdk 26.0, ntools 0); LC_MAIN (entryoff = image offset of the entry,
  stacksize 0 = the 8 MiB default).
- **LC_UUID is mandatory.** Without it, macOS 26 dyld aborts with "missing LC_UUID load command"
  (exit 134). I use the MD5 of the content. LC_SYMTAB and LC_DYSYMTAB are not needed.
- Empty chained fixups: a 28-byte header (version 0, starts_offset 32, imports_count 0,
  imports_format 1, symbols_format 0), then starts_in_image {seg_count 4, all offsets 0}.
- With one import (tested): starts_in_segment for __DATA (segment index 2) = {size, page_size 0x4000,
  pointer_format 6 = DYLD_CHAINED_PTR_64_OFFSET, segment_offset = data, max_valid_pointer 0,
  page_count, page_start[] = first fixup offset in the page or 0xFFFF}. page_count is a u16, so it
  covers only the file part (bss-data), not the bss. Each slot holds a bind
  `1<<63 | next<<51 | ordinal`. The import is DYLD_CHAINED_IMPORT `lib_ordinal 1`, name offset 0 →
  `_write`. `dyld_info -fixups` shows `__DATA __data 0x100010000 bind libSystem/_write`.
- Entry: dyld calls the LC_MAIN entry as `main(argc, argv, envp, apple)` with lr pointing back into
  libdyld, which calls `exit(w0)`. So `ret` with w0=42 exits 42. P1.9's Start gets x0-x3 here, not
  the Linux stack record.
- Option: a64 could emit the pointer list as chained rebases (DYLD_CHAINED_PTR_64_OFFSET) instead of
  running FillsInPointers. That is not needed, and I did not test it.

## (b) ld-wrapped: exact facts (`b/link.sh PROG [X]`)

- `text.bin` = image[0, data): the header page, pointers, rodata and text. `data.bin` =
  image[data, bss).
- Page 0 of text.bin carries the image header that the stub reads: `"RATTLEA6"`, then u64 entry,
  data, bss, end (image offsets). In (b) the backend's Header.antt should write this (40 bytes, the
  rest of the page zero) instead of ELF headers.
- Link line (X = image base, default 0x110000000):
  ```
  clang -arch arm64 zero.o stub.o [shim.o] -o app \
    -Wl,-sectcreate,__RATTLE_TEXT,__image,text.bin -Wl,-sectcreate,__RATTLE_DATA,__image,data.bin \
    -Wl,-segprot,__RATTLE_TEXT,rx,rx -Wl,-segprot,__RATTLE_DATA,rw,rw \
    -Wl,-segaddr,__RATTLE_TEXT,X -Wl,-segaddr,__RATTLE_DATA,X+data \
    -Wl,-sectalign,__RATTLE_TEXT,__image,0x4000 -Wl,-sectalign,__RATTLE_DATA,__image,0x4000
  ```
  `zero.s` holds `.section __RATTLE_TEXT,__image` (empty) and
  `.zerofill __RATTLE_DATA,__zero,_rattle_zero,(end-bss),14`, assembled with
  `-DZERO_SIZE=$((end-bss))`.
- Result (otool -l): `__RATTLE_TEXT` vmaddr 0x110000000 size data; `__RATTLE_DATA` vmaddr
  0x110000000+data, filesize bss-data, vmsize end-data; `__DATA,__image` - `__TEXT,__image` = data
  exactly (0x10000 in the test). `__zero` starts at X+bss. The stub's own __TEXT and __DATA_CONST
  stay at 0x100000000.
- ld signs the output by itself (`flags=0x20002(adhoc,linker-signed)`). `codesign -v` passes.
  Re-signing with `codesign -s - -f` also passes and still runs.
- The stub (`b/stub.c`) finds the image through `segment$start$__RATTLE_TEXT`,
  `segment$start$__RATTLE_DATA` and `segment$end$__RATTLE_DATA`. It checks the magic, that the base
  is 16K-aligned, that `rdata - base == header.data` and that `rend - base >= header.end`. Then it
  calls `base + header.entry`. A deliberately wrong `-segaddr` (data +0x4000) prints "stub: data is
  not at its layout distance" and exits 99. This check guards against ld changing its behaviour.

Gotchas I hit (P1.8 must keep these):
1. **Segment order follows first appearance.** When zero.o was the first to mention
   `__RATTLE_DATA`, ld ordered `__RATTLE_DATA` before `__RATTLE_TEXT` and failed with "segment
   __RATTLE_TEXT address is out of order". The fix is the empty `__RATTLE_TEXT,__image` section in
   zero.s, with zero.o first on the command line.
2. **That placeholder must not have code attributes** (`pure_instructions`). With them, ld asserted
   "compact unwind compressed function offset doesn't fit in 24 bits".
3. **Stay below the shared region.** With X = 0x200000000, dyld failed: "dyld cache '(null)' not
   loaded: syscall to map cache into shared region failed" and libSystem was not found. The arm64
   shared region starts at 0x180000000. X = 0x110000000 leaves about 1.75 GiB for the image. Keep
   end ≤ about 1 GiB, or move X.
4. The C `main` returns the image's w0, so `exit(main())` gives the exit code.

## Mappings observed (DYLD_PRINT_SEGMENTS=1, two runs each, so ASLR is active and the image slides together)
```
(a) run1 __TEXT 0x104FE4000-0x104FF4000 __DATA 0x104FF4000-  __LINKEDIT 0x105004000
(a) run2 __TEXT 0x100388000-0x100398000 __DATA 0x100398000-  __LINKEDIT 0x1003A8000
(b) run1 __RATTLE_TEXT 0x114748000-0x114758000 __RATTLE_DATA 0x114758000-
(b) run2 __RATTLE_TEXT 0x110BD8000-0x110BE8000 __RATTLE_DATA 0x110BE8000-
```
dyld prints only the file-backed part of __DATA and __RATTLE_DATA. The store to the last word of
locals (end-4) worked, so the zero-fill is mapped.

## Tests run (`./run_tests.sh`, output in results.txt; `P11_BIG=1 ./run_tests.sh` → results-big.txt)
Both runs: rc 0, 17 PASS, 0 FAIL.
- (a) exit42: codesign -v PASS, exit 42.
- (a) data-svc (raw svc write): codesign -v PASS, exit 42, stdout `hello`.
- (a) data-call-import (bind to `_write`): codesign -v PASS, exit 42, stdout `hello`.
- (b) exit42 and data-call: codesign -v PASS (linker-signed), exit 42, `hello` for data-call, otool
  distance 0x10000 == layout data, and re-signed with `codesign -s - -f` still exit 42.
- (b-std), with the standard __TEXT/__DATA: `__rattle` at 0x100004000/0x100018000 (empty stub) and
  0x100004000/0x100034000 (100 KB of stub data). Exit 99 both times, so the distance is not pinned.
  This was the expected negative result.
- (b) wrong `-segaddr`: the stub refuses, exit 99 (run by hand).

Not tested: write(99) → EBADF mapping (that is T3/P1.9); the stack size and stack check; threads;
chained rebases; any AnTT-produced bytes.

## Files
- `p11.py`: the A64 encoder subset, the image layout, the (a) Mach-O writer, and the (b) blob writer.
- `b/stub.c`, `b/zero.s`, `b/link.sh`: the (b) container. `b/std/stub.c` is the negative test.
- `run_tests.sh`, `results.txt`, `results-big.txt`.
