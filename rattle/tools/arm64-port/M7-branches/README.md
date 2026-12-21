# M7 — A64 bootstrap branch bytes and Darwin image layout

Standalone AnTT checks for the Apple Silicon port, based on arm64-macos
cb2ebf0f7. The proofs import the implementation from bootstrap/backend-a64.
They do not change its interface, the release, the compiler or any build flag.

## Reproduce on the Mac

From the top of the Rattle checkout (the directory containing AGENTS.md):

    cd rattle/tools/arm64-port/M7-branches
    ../../../build/cargo-mac/release/antt check -j 1 --no-cache src
    python3 -Bu verify.py

The second command runs the first again, builds the C fixture, compares
instruction words with Apple clang and checks five deliberately broken copies.
It needs Python 3.9+, Apple command line tools, the native AnTT binary and
the normal bootstrap build/mounts. If the mounts are missing, see
bootstrap/mounts/README.md and run bash bootstrap/mounts/generate.sh from
the inner rattle directory in a configured bootstrap checkout. Use modern
Bash. Set ANTT to an absolute binary path to override the verifier's default.
All seeded changes are in temporary directories. No git, signing, publication
or release build is needed. The AnTT project uses the bootstrap's generated
mounts and native extensions. It declares no extra axioms.

## What is checked

* src/Lib.antt, direct-complete and direct-reject. For arbitrary natural
  image offsets, branch_at and call_at accept precisely aligned displacements
  from -134217728 through +134217724. Reaches reads the emitted bytes back,
  checks the B/BL opcode, and relates the signed 26-bit displacement to both
  addresses. Alignment here is relative. Instruction-fetch alignment and
  address-space bounds are separate obligations.
* conditional-complete and conditional-reject. For the two-word branch_if_at,
  decode the packed bytes, test the inverted condition and skip eight bytes
  or branch from the second PC. All 14 invertible conditions and all NZCV
  flag combinations are quantified. Al is rejected separately. next-pc
  models only this sequence. Its first positive skip is fixed by far-bytes.
  Neither a full ISA semantics nor the flags produced by earlier instructions
  are assumed to have been verified by this test.
* image-complete. Given a 16 KiB-aligned image, a 4 KiB page index at most
  2^20 and an ordinary destination, reconstruct ADRP's split immediate from
  the actual bytes and prove it leads to the base. SP is refused, ZR discards
  the result, and an index above 2^20 is rejected for encodable registers.
* src/Header.antt, loader-layout. For an accepted header job, successful
  pointer jobs for every data batch and a naturally aligned entry inside
  Text, derive the size, magic and internal numeric layout checks of
  container/start.c. The proof uses is_whole and induction on pointer lists
  and batches. fields decodes all six 64-bit fields. The 56-byte record,
  zero padding, section ordering and page alignment have separate lemmas.
  Real segment placement, actual mapping size and base alignment are external.
  Pointer row length does not establish the safety of each destination.
* layout.c includes the real start.c in its supported test mode. It exercises
  layout rejection and the last valid and first invalid eight-byte pointer
  destinations. verify.py compares the 56 C bytes with header_page for the
  same Sizes. The 110 clang cases cover B/BL, B.cond and ADRP. These finite
  comparisons are supplementary tests, not proofs of clang or the C loader.
* Mutations change BL to B, omit the second PC correction, substitute the
  Darwin page size in ADRP, change the header padding and add a fourth pointer
  field. The harness checks the clean copy first and expects proof errors.

## Handoff to Claude Code

1. Keep this check separate from release verdicts. The production .rt emitter
   under compiler/backend/arm64 is distinct from RattleMiniA64. In particular,
   assembler/src/assembler.rt condition_words can emit a near branch with
   optional NOP, while bootstrap branch_if_at always reserves eight bytes.
   Connect imm.rt words and branch.rt branch to Reaches, then prove the
   near/far selection and slot fixups. Preserve the invariant in flags.rt
   that conditions passed for inversion exclude Al/Nv.
2. Lift loader-layout through Linker.pack and piece_for. Discharge the entry
   hypotheses from Runtime Start placement. For every relocation, prove
   data <= destination, destination + 8 <= bss, target <= end, and address
   arithmetic without wrap before connecting to the C writes. The existing
   batch result establishes the 24-byte stride only.
3. Relate the decoder equations to a separately specified A64 step including
   BL's X30 write and PC bounds. Then cover memory operations, stack/ABI,
   flags, atomics and calls. Connect lowering, Mach-O loading and Darwin
   services before making any end-to-end executable claim. Leave the current
   MIR-only proof boundary visible until those steps check.
