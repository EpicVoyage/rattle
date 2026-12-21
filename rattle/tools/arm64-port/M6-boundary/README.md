# M6 wrapping product boundaries

On Apple Silicon, with Xcode Command Line Tools and an existing compiler
built with `--m6-arm64`, run from the inner `rattle/` directory with Python 3.

```sh
python3 -B tools/arm64-port/M6-boundary/check.py /path/to/dist/rattle-aarch64-macos
```

The script generates one deterministic core-only program. Python computes
each expected result modulo the operand width, then renders it in the source
type. Both baseline and experimental builds must return zero, agree on both
output streams and report no fallback. A failure code selects the factor.
The 660 checks cover 60 typed factors and 11 inputs per factor, including
zero, extreme values, alternating bits and asymmetric high and low halves.

Disassembly checks 20 shifted products at shifts 1, 2, 30 and 31, plus
20 control multiplies. A 64-bit factor with bit 63 set falls outside the
signed 32-bit immediate path. The two signs of the shift-31 delta coincide
modulo 32 bits. Signed i32 operations may be widened before narrowing.
Constants such as 0 and 1 have value checks only, since earlier passes can
fold them away. This is a finite test of unproved builds, not an exhaustive
proof or a check of all register allocations. It can take several minutes.
