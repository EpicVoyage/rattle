# M7.5 · Signed Mach-O branch addends

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon with
the [bootstrap mounts](../M7-branches/README.md) and Xcode command line tools.

The checker assembles calls to an external symbol plus 12 and plus 8 bytes.
The local assembler emitted a malformed type 15 relocation for a literal
negative offset. For the second call the checker therefore changes only
the +8 ADDEND payload to 0xfffff8 (-8) before invoking the Apple linker.
It checks both zero-immediate BL placeholders, the paired ADDEND/BR26
relocations and the actual linked words and addresses. It never executes
the fixture.

The positive and negative cases require aligned signed-24-bit addends and
targets within BL range and aligned relative to the PC. For a negative field,
`exact-subtraction` proves that subtracting its magnitude does not truncate
when the symbol address is at least that magnitude. [Linked](../M7-path/slide.antt)
gives the adjusted destination and return address under a common slide if
the slid target fits. Examples cover a backward call, both BL range endpoints,
and the most negative signed-24-bit addend.

Mutations omit or double the positive offset, reverse the negative sign,
allow address underflow or relax the lower BL range bound. The proof assumes
correct relocation parsing and symbol resolution. Stubs and the linker
implementation remain open.
