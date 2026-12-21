# M7.7 · ARM64 W offsets

Run `ANTT=/absolute/path/to/antt python3 -B check.py` here. The checker
compares selected source fragments and runs AnTT locally with a single
worker and no cache. It needs the checkout's AnTT libraries.

The [model](src/Lib.antt) covers [M6 offset32](../M6/offset.rt), which
replaces 64-bit address arithmetic followed by narrowing with ADD W or
SUB W for eligible Quick LEA operands.

- `direct` and `shifted` decode the immediate and its shift bit for the
  two accepted branches of `imm::arith`. The second branch requires exact
  divisibility by 4096 and magnitude below 2²⁴.
- `limit`, `negative-limit` and `last-negative` bound the shifted magnitude,
  exclude the magnitude of i32::MIN and cover −16,773,120, the largest
  encodable subtraction. Its field is 8191.
- `decode` recovers both register numbers, the 13-bit field and the
  add/sub bit. The 64-bit size bit and flag-setting bit are clear.
- `signed-offset`, `add`, `sub`, `overflow` and `underflow` relate
  signed displacements and modular W arithmetic to the low half of the
  X result. The natural-number model adds one modulus before subtraction
  to avoid saturating at zero.

The source checks flag drift in selection, immediate packing and word
encoding. They assume the matched Rattle operations implement the model.
In particular, masking and shifting have their usual meanings, OR of
disjoint fields equals addition, unsigned absolute value handles i32::MIN,
the short path excludes SP, and Size::W selects 32-bit arithmetic.
Execution assumes ARM64 W writes clear the high half and leave NZCV
unchanged for these opcodes. Compiler correctness, register allocation,
fallback and hardware execution are outside this proof. The separate
[M6 comparison](../M6/check.sh) executes and inspects native code.

The initial run admitted 15 declarations with no holes. AnTT rejected
temporary variants using shift 11, moving the immediate field one bit
lower and changing the negative endpoint result by one.
