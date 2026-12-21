# M7.1 · Signed stack comparison

Run `ANTT=/absolute/path/to/antt python3 -B check.py` with the
[bootstrap mounts](../M7-branches/). The checker also challenges the
condition code, the stack limit and the sign bit.

For two addresses below 2^63, `flags` derives the negative, zero,
no-borrow and signed-overflow flags of 64-bit CMP. The subtraction wraps
modulo 2^64. The operands can differ by at most 2^63 − 1, so V is clear.
`compare` uses the existing condition evaluator for GE (code 10).
`guard` applies that result to the [native frame](../M7-compose/).
With initial SP at least 112, subtracting 16 and then 96 before comparing
against X27 permits the branch exactly when X27 + 112 ≤ SP.

This theorem assumes the stated subtraction and flag semantics. Decoding,
other signed ranges, the initial stack save and exception delivery are
separate obligations.
