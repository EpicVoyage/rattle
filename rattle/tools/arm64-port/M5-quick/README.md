# Experimental Quick on Apple Silicon

Pass --quick-arm64 to tools/release/build-native.sh with a fresh work directory.
The compiler's BUILDINFO records quick_arm64 1. No change is made to the shared
x86 backend or to the default release. Use this compiler only for unproved
development builds. The original x86 contracts do not verify these ARM64 bodies.

    ./check.sh /absolute/path/to/dist/rattle-aarch64-macos

The test invokes the full CLI's build step twice on each source, with the same
compiler and core. The default level requests Quick and --baseline requests
baseline. It compares exit status and both streams and checks for a direct
MOVZ X6,42 followed by RET in the Quick object. The separate rattle-mac
per-crate builder continues to pass --baseline.

## Coverage

Quick specializes, simplifies, allocates registers and selects operations.
enable.py substitutes the flat encoder's public operations inside a temporary
build archive. A marker per operation preserves the emitter's empty check.
Only the native assembler's result can escape finish. A declined operation,
jump or reference forces the entire function back through the MIR backend.
The accepted subset covers leaf returns, constants, register moves, integer
extension, simple addressing, fixed-offset loads and stores and selected arithmetic. In particular assignment
to a 32-bit register clears its high half. No instruction in the accepted set
consumes arithmetic flags.

The next groups are memory operands, flag consumers and branches, stack frames,
calls, floating point and vectors. Verify each group against baseline. The
test cases do not establish a speedup or a machine-code proof.

Run the larger comparison with

    python3 compare-std.py /absolute/path/to/dist/rattle-aarch64-macos

It compiles the 17-crate assembler fixture, including std, through both CLI
levels. The test exercises a Quick root that only C calls, the thread-local
destructor. The rattle-mac wrapper now accepts --quick to opt into this
whole-source mode. It does not combine with --prove or --o3.
