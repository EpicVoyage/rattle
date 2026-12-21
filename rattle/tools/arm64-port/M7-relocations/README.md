# M7 ARM64 relocation append

Run on Apple Silicon using the same bootstrap and cache flags as M7-writes.

    ./check.sh --rattle /absolute/path/to/rattle-aarch64-macos

The native proof driver checks the extracted push_shifted loop. Fits requires
start + offset <= 2147483647 for every input. The postcondition compares the
whole output to the previous list followed by shift_all in input order. Only
offsets change. Removing start from the addition breaks the proof.

The isolated crate keeps the production relocation, field, symbol and item
representations, with Clone and Copy and the required relocation methods.
It uses the standard Vec. The test exercises an existing prefix, empty input,
two relocation kinds and the upper bound. Callers must still establish Fits.
Linker resolution and validity of the resulting targets are outside this proof.
