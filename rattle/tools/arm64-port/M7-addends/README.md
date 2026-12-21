# M7.5 · Positive Mach-O branch addends

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon with
the [bootstrap mounts](../M7-branches/README.md) and Xcode command line tools.

The checker assembles a BL to an external symbol plus 12 bytes and checks
the zero-immediate placeholder and paired ADDEND/BR26 relocation. It reads
the linked word and both addresses from the Apple linker output. The fixture
is inspected only. AnTT checks those values against the general theorem
and rejects omitting or doubling the addend.

For a positive aligned signed-24-bit addend, the adjusted destination must
be in BL range and aligned relative to the PC. [Linked](../M7-path/slide.antt)
then gives the destination and return address under a common slide if the
slid target fits. The examples include a backward call and the upper range
endpoint. This assumes correct relocation parsing and symbol resolution.
Negative addends, stubs and the implementation of the linker remain open.
