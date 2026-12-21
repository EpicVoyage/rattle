# Shifted products on Apple Silicon

Run `"$ANTT" check -j 1 --no-cache src` in this directory. The project uses the
checkout's AnTT library and native natural numbers. All seven declarations
must pass without holes.

For the [M6 selection rule](../M6/product.rt), take a W or X register value
`x`, width `w` of 32 or 64, legal shift `0 ≤ k < w`, and modulus `m = 2^w`.
The four width-specific theorems cover all inputs including overflow and k=0.

* `add-32`, `add-64` prove that adding the truncated left shift gives the low
  bits of the product by `1 + 2^k`.
* `sub-32`, `sub-64` use the unsigned representative `1 + m - 2^k` of
  `1 - 2^k`. The subtraction adds one modulus before subtracting the truncated
  shift, so natural subtraction cannot saturate. The cancellation lemma
  removes the added modulus even when the original subtraction borrows.

This is an arithmetic proof. It assumes the decoded multiplicand, signed
factor, shift, width and ADD/SUB choice match the formulas, with register
inputs read before the result is written. Instruction selection, encoding,
flags, register mapping and machine execution require separate checks.
