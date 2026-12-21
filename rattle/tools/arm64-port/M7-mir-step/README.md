# M7.2 · A strict byte addition in the native baseline

Run `ANTT=/absolute/path/to/antt python3 -B check.py` with the generated
mounts described in [M7-branches](../M7-branches/). This checks the recorded
instruction fixture with one thread, no cache, and no compiler rebuild.
AnTT admits 12 declarations. Changing the immediate from 1 to 2 must
fail the encoding proof.

For an existing [M7-path](../M7-path/) build, supply the four artifacts
while they are still available. The path runner normally removes temporary
files on exit. The checker reads the binaries without executing them.

```sh
python3 -B check.py --artifacts "$work/mylib.mir" "$work/p.build/prove/p.mir" \
    "$work/linked.o" "$work/p"
```

## Evidence

* For every byte literal `k`, `byte-word` proves the unshifted encoding of
  `ADDS X6, X6, #k`. The test also compares all 256 words with Apple clang.
  `byte-add` relates the decoded destination to strict MIR when the sum fits.
  `byte-overflow` proves that MIR rejects sums above 255. This leaves the
  runtime overflow check to the caller. The native fixture uses only k = 1.

* The [library](../M4.3/crates/mylib/src/lib.rt) requires `n < 42` and
  returns `n + 1`. The recorded native call with input 41 returned 42.
* `checked-add` relates the actual [MIR strict integer operator](../../../logic/semantics/language/src/Operators.antt)
  for u8 and 1 to the projected 64-bit ADDS destination for every input
  below 255, assuming the word encodes `ADDS X6, X6, #1`. The projection
  extracts the word's imm12 and reduces the result modulo 2^64.
  `next` specializes that result to the low byte of X0 under the contract.
  `overflow` shows the boundary at 255, where strict MIR faults.
* `sequence` checks the ARM64 encoding of seven instructions starting
  at `mylib::next.thunk + 28` against the bootstrap encoder. They move
  the argument, extract the low byte, spill and reload the input at FP−24,
  add 1, and spill and reload the result at FP−32. The artifact check
  matched all 28 bytes in both the object and signed executable.
* The artifact check pins the digest of a 71-byte fragment beginning at
  the symbol name in the interpreter's per-crate MIR and checks for exactly
  one identical fragment in the verdict MIR. This detects changes to this
  example. It does not parse the binary format or establish its meaning.

## Remaining obligations

The mapping to strict u8 addition comes from inspecting the source and
lowering. A verified decoder and correspondence between verdict MIR,
compiler inputs and emitted instructions are still needed. The logic
assumes the specified unshifted ADDS destination semantics and the input
in X6. It does not prove register allocation, the move, extraction, spill
memory, NZCV effects, instruction fetch, or any continuation. In particular
the result relies on valid stack slots and matching reloads. The artifact
check trusts the extractor, symbols and section layout. The linker and
runtime assumptions in M7-path still apply.
