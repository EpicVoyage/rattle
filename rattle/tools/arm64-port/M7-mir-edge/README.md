# M7.2 · A u32 comparison and two successors

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon with
the [bootstrap mounts](../M7-branches/) and Xcode Command Line Tools.

For two zero-extended u32 operands, `edge` relates MIR's integer GE result
to the choice made by the emitted ARM64 B.GE. The proof combines the
[comparison flags](../M7-flags/) and [near branch step](../M7-steps/).
It covers both directions within the conditional branch range. The taken
edge reaches the supplied target. The other advances four bytes modulo
2^64. Both preserve LR and the abstract payload.

The checker reverses the displacement, changes fallthrough to eight bytes
and swaps the MIR operands. Each must break the theorem. Two independent
assembly routines check offsets +12 and -12 against C for 49 operand pairs
each, including equality and values across the u32 sign bit.

The theorem assumes the comparison operands are already in registers and
the destination represents the right MIR block. It covers one decision.
Register allocation, insertion of extra branch slots, MIR block layout,
loop invariants and preservation of effects across blocks remain open.
