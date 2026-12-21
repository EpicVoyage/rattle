# M7.1 · One W ADD/SUB immediate step

Run `ANTT=/absolute/path/to/antt python3 -B check.py` here. This checks the
[M7 offset model and its source guards](../M7-offset/README.md), then
19 declarations in this project and three deliberate errors. All AnTT
invocations run locally with one worker. A write to the source register,
an eight-byte PC increment and a missing W truncation must be rejected.

The input is a 32-bit instruction word. The model projects the integer
register file, PC, SP and NZCV. It assumes a successful fetch and a valid
instruction in this subset. It does not decode arbitrary instructions.
For an operation bit, a 13-bit immediate field and registers 0 through 30,
`raw-eq` connects the bitwise OR layout of the emitter to the arithmetic
layout in A64Offset. `classify` fixes the opcode, width and non-flag-setting
form. The low five bits name the destination and bits 5 through 9 name the
source. Bit 22 selects the immediate shift. `plain` and `scaled` establish
the link from the selected field to its unsigned magnitude.

`step` reads the old source before updating the destination. `addition` and
`subtraction` recover the old 64-bit calculation followed by narrowing.
`zero-extended` checks that the high 32 bits vanish. `preserve` covers all
other registers. `unchanged` advances PC by four modulo 2⁶⁴ and preserves
SP and NZCV. No premise requires distinct operands. `aliased` instantiates
an in-place subtraction of 12288. Register 31 is excluded in either operand
because M6 rejects SP before selecting this instruction.

An optional argument to `check.py` is the unstripped arm64 object from the
optimized [M6 product fixture](../M6/product-test.rt), before linking with cc.
The checker expects a zero-based text section and the symbol `app::offsets`.
It asks AnTT to equate the extracted ADD 4095 and SUB 12288 words with
`raw` at their observed register indices. The extraction harness was tested
on a synthetic fixture. The standalone proof needs no compiled object.
Source matching, object parsing, compiler translation, fetch and hardware
semantics remain trusted. This is a single-instruction model.
