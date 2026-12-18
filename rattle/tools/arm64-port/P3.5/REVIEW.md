# P3.5 hand review: arm64 `object::Field` kinds, stubs, reach

Rattle source edits are in the working tree on branch `arm64-macos` and are not committed. The originals
are in this folder as `*.rt.orig`. None of this Rattle code has been compiled, because nothing can
compile Rattle on this Mac yet. `ref.c` mirrors it line for line, and `test.c` tests `ref.c`.

Files: `compiler/backend/object/src/relocation.rt` (+182/-2), `compiler/backend/object/src/stubs.rt`
(+48/-4), `compiler/backend/link/src/reach.rt` (+35/-2). x86 behaviour is unchanged. Every x86 code
path computes what it did before; see "x86 unchanged" below.

## relocation.rt

1. **l.15** `use limits::MAX_OFFSET;` is needed for `Field::reach`. The crate already depends on
   `limits`, since stubs.rt uses it.
2. **l.19-35** New constants:
   - `BRANCH_REACH = 2^27-4`, `CONDITION_REACH = 2^20-4`, `PAGE_REACH = 2^32-4096`. Each is the largest
     image in which every place-to-target distance fits the instruction.
   - The keep-masks `BRANCH_KEEP 0xFC000000`, `CONDITION_KEEP 0xFF00001F`, `ADRP_KEEP 0x9F00001F`,
     `LOW12_KEEP 0xFFC003FF` and `MOVE_KEEP 0xFFE0001F`. These are the bits of each instruction that a
     fill does not touch: opcode, registers, condition, `movk`'s hw, the load's size/opc.
3. **l.57-79** New `Field` variants, placed after the x86 ones:
   - `Branch26`: imm26 of `b` or `bl`.
   - `Cond19`: imm19 of `b.cond`, `cbz`, `cbnz` or literal `ldr`.
   - `AdrpAdd`: `adrp` + `add` imm12. These are Mach-O PAGE21/PAGEOFF12.
   - `AdrpLdr`: `adrp` + load/store with an unsigned offset, scaled by the access size.
   - `MovWide`: `movz` + 3 `movk`, holding the target's link address, not a distance.
   - `Abs64`: 8 data bytes holding the link address.
   - `Branch26OrStub(u32)` and `Cond19OrStub(u32)`: the stubbed forms. The gap is in **bytes from the
     instruction's start** to its stub. x86's NearOrStub stores the rel32 value instead.

   All arm64 distances count from the instruction's **start**. x86 counts from the end.
   **Review point:** I made the arm64 kinds unit variants with no register. The fill reads the
   instruction and keeps every bit outside the immediate, so the assembler's register survives.
   x86 `Address(u8)` needs its register only because its stub rewrites the `lea`.
4. **l.90-91** `width`: AdrpAdd, AdrpLdr and Abs64 are 8 bytes. MovWide is 16. The others stay 4.
5. **l.96-131** New methods:
   - `Field::reach() -> u64`: Near/Address give `MAX_OFFSET`, Branch26 128 MiB-4, Cond19 1 MiB-4. The
     adrp kinds and both `...OrStub` kinds give 4 GiB-4 KiB. Everything else gives `u64::MAX`.
   - `Field::is_a64()` and `Field::is_x86()`. WordLow/WordHigh count as neither, since they are data.
     These let the Mach-O link (P3.7) refuse x86 objects and the ELF link refuse arm64 ones.
6. **l.128-131, 145-149** `value`: for arm64 kinds it returns the first instruction's raw immediate:
   - imm26 = distance/4 mod 2^26
   - imm19
   - 21-bit page delta = (t/4096 - p/4096) mod 2^21
   - `movz` imm16 = t mod 2^16
   - the low half of Abs64

   The doc comment says so.
7. **l.177-190, 204-211** Encode/decode tags are appended:
   - 8 Branch26, 9 Cond19, 10 AdrpAdd, 11 AdrpLdr, 12 MovWide, 13 Abs64
   - 14 Branch26OrStub + u32, 15 Cond19OrStub + u32

   Tags 0-7 are unchanged, so x86 objects decode as before. A compiler built from older sources sees
   tags 8 and up as InvalidValue.
8. **l.261-270** `Relocation::is_near` now also returns true for Branch26 and Cond19, so `has_near`
   and the stub pass see them. On x86 objects the result is unchanged.
9. **l.340-365** The `fill` arms:
   - Branch26 and Cond19 patch imm26, or imm19 shifted left by 5.
   - The `OrStub` forms take the direct distance if `close_or` holds, that is if d is in
     [-2^27, 2^27) or [-2^20, 2^20). Otherwise they take the gap.
   - AdrpAdd patches immlo/immhi and then imm12 = t mod 4096.
   - AdrpLdr patches the same way, but imm12 = (t mod 4096) / access_size(load word).
   - MovWide patches four imm16 chunks.
   - Abs64 writes 8 bytes.
10. **l.370-421** New helpers:
    - `pages`, `page_bits`, `close_or`.
    - `access_size`: the size field gives 2^size. A vector access (V=1) with size=0 and opc bit 23 set
      is a 128-bit q access and gives 16.
    - `patch`, a read-modify-write that keeps the `keep` bits.
    - `read`.

    `patch` and `read` carry `requires` clauses like `overwrite` has.

## stubs.rt

11. **l.19-22** `FAR_BRANCH = [0x90000010, 0x91000210, 0xD61F0200]`, which is `adrp x16,0; add x16,x16,0;
    br x16`. clang gives the same words (`probe.s`). The stub keeps x30, so it serves `bl`, `b` and
    `b.cond` alike. It overwrites only x16, which the plan reserves as encoder scratch.
12. **l.25-27** The doc comment adds the arm64 refusals.
13. **l.45-48, 64-83** `takes_stubs` also needs the new `suit_a64_stubs`. Code stays as it is (no
    stubs) in three cases:
    - Code with both x86 near relocations and arm64 near relocations, which would misalign the stubs.
    - arm64 code whose size is not a multiple of 4.
    - Code where a Branch26 or Cond19 might not reach its stub. The test is
      `most - offset > field.reach()`, with `most` as the existing upper bound
      size + 32 × count.

    For x86-only code this is always true, so it changes nothing.
14. **l.122-123** `to_stub`: Branch26 becomes `Branch26OrStub(start - offset)`, and Cond19 becomes
    `Cond19OrStub(start - offset)`.
15. **l.133-140** `push_parts` is now an explicit `match`, because `is_near` grew:
    - Near and Address push FarLow and FarHigh, as before.
    - Branch26 and Cond19 push `AdrpAdd` at the stub's start to the original target.
16. **l.161-165** `push_stub`: Branch26 and Cond19 push the three FAR_BRANCH words. That is 12 bytes,
    under LARGEST_STUB = 32.

## reach.rt

17. **l.4, 16** Updated doc line and `use object::Field`.
18. **l.61-93** New functions. `check` and `is_small` are not changed:
    - `check_each(objects, layout)`: TooFar if any relocation's `field().reach()` < `padded_total`. It
      returns Ok early when the image is at most 1 MiB.
    - `is_small_for_each(objects, layout)`: whether `check_each` passes, which decides whether to stub.
    - `check_batch_within(batch, size)`.

    For x86 objects `check_each` agrees with `check`, but it scans relocations once the image is over
    1 MiB. That is why x86 `link()` keeps `check`. The Mach-O path (P3.7, `link_macho_object` in
    lib.rt, which is not my file) should call `is_small_for_each` in place of `is_small` and
    `check_each` in place of `check`. `link/src/stubs.rt` needs no change: `in_batch` stubs every batch
    for which `check_batch` (has_near) fails, and that now includes arm64 short branches.

## x86 unchanged (argument)

- Tags 0-7, `width`, `value` and `fill` keep their x86 arms unchanged.
- `is_near` grew only by arm64 variants.
- `push_parts` gives the same output for Near and Address.
- `suit_a64_stubs` returns true when there are no arm64 near relocations.
- `check` and `is_small` are untouched.

## Not done / for other packages

- **Format version.** No object-format version number exists to bump. Files start with a
  `rattle <SOURCE_HASH> object` header (cli/src/header.rt), so any source change, this one included,
  already makes old `.object` files get refused. What stays open is refusing an x86 object in an arm64
  link built by the same compiler. That needs a check at link time, `Field::is_x86()` on any relocation,
  in P3.7/P3.9.
- **Specs.** `object/specs/Formats/RelocationField.antt` (the `format` list), `specs/Code.antt`
  (`width`, `field_value`, `fill`, `is_near`) and `specs/Stubs.antt` do not know the new variants.
  Their catch-all clauses are now wrong for them. They are not in my file list, and with proofs off
  this only matters at M7.
- **Mach-O.** Mach-O has no relocation for Cond19 or MovWide, so P3.7 must resolve those itself.
  With the clang 21 / ld-27106 on this Mac, a **negative addend** on BRANCH26, PAGE21 or PAGEOFF12
  makes clang emit a type-15 relocation pair, and ld refuses it ("relocation ... is not supported").
  The writer should keep addends at zero or above, or define a symbol per item.
- **Image size.** The arm64 stubs reach 4 GiB, not any address. An arm64 image over 4 GiB-4 KiB fails
  `check_each` with TooFar.
