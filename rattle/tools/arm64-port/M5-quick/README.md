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
Only the native assembler's result can escape finish. Unsupported operations,
unbound targets and unresolved external references decline the entire function.
Quick handles fixed and indexed accesses, selected integer arithmetic, register
moves and extension. It clears the high half on 32-bit assignment. Natural
scales can use a register-offset load or store directly. The other scales use
a shifted add with a reserved temporary.

Integer comparisons and zero tests enable conditional moves, byte results and
branches. Binding a label invalidates the remembered comparison. A forward
reference owns one binding token per target. Back edges reuse the bound label.
The tests check generated instructions as well as results, including a backward
conditional branch, signed overflow boundaries and adjacent memory guards.
Each generated program has a 30-second execution limit in check.sh.

words.rt checks constant shifts, rotation and multiplication. scalar-test.rt
covers scalar f32 and f64 operations, conversions, NaN and negative zero.
vectors.rt exercises selected integer NEON operations on 128-bit vectors.
check-neon.py compares 68 encodings with Apple clang. The object checks
use otool to distinguish Quick code from baseline fallback. These tests
do not establish a speedup or a machine-code proof.

Run the larger comparison with

    python3 compare-std.py /absolute/path/to/dist/rattle-aarch64-macos

It compiles the 17-crate assembler fixture, including std, through both CLI
levels. The test exercises a Quick root that only C calls, the thread-local
destructor. The rattle-mac wrapper now accepts --quick to opt into this
whole-source mode. It does not combine with --prove or --o3.

## Frames and calls

check.sh also requires the AnTT checker at build/cargo-mac/release/antt or
in ANTT. It checks the arithmetic model in src/Lib.antt without a cache.
The model proves 16-byte frame alignment, space for spills and up to three
saved registers, disjoint save slots, the frame bound and the incoming
argument equation. It does not prove that the compiler implements the model.

The archive reserves x29 for the frame pointer. A framed function checks its
full depth against x27 before writing the stack. The saved x29/x30 pair sits
above the aligned local area, including any saves of x19, x20 and x21.
The incoming stack argument at index i is at new SP + total size + 8*i.
Outgoing stack arguments start at the current SP. Both direct calls and
calls through a descriptor invalidate the remembered comparison.

calls.rt exercises nested calls, 2048 recursive steps, a register swap,
spills, function pointers and nine arguments. check-frames.py inspects the
Quick object to detect accidental fallback. It also reruns both binaries
with a 16 KiB stack, where the runtime deliberately traps on overflow.
A guard-page fault is a test failure.

## 17-crate checkpoint

At 0f67bdeb9 the linked Quick __text section measured 403,568 bytes
against 354,176 bytes for baseline (+13.9%). Before the constant shifts
and related integer changes, Quick measured 422,064 bytes at 7d4ab5751.
The two builds produced identical output in each comparison.

Quick fallback diagnostics fell from 160 to 127. These count notes, not
unique functions. The first reported reason can change when an earlier
instruction gains support. The largest remaining groups were words.sync
(44), arithmetic operands (40) and words.shift_by (17).
At b5510c255 the same comparison reported 96 notes. Variable register
shifts no longer appeared. The main remaining groups were words.sync (46),
words.wide (14) and immediate_word (13). Synchronization was still on baseline at that checkpoint.

words.rt compares wrapping left, logical right and arithmetic right shifts
at counts N-1, N and N+1 for N = 32 and 64. The object checks require
register shifts. Signed and unsigned byte and halfword tests check the
condition codes for register and immediate comparisons. Quick can widen
these inputs before comparing them. The 17-crate object also contains
direct narrow byte comparisons. Direct halfword lowering still needs a
fixture that bypasses widening.

## Wide integer operations

wide.rt compares the low and high halves of unsigned register products,
signed overflow and the low result, plus signed and unsigned quotients and
remainders. check.sh requires the high multiply before the low multiply,
so a destination can alias an input. It also checks that MSUB uses the
original dividend and divisor with the temporary quotient.

The archive rewrite in enable.py distinguishes the ordinary Divide call
from DivideLong before both become the same unsigned wide opcode. Only
ordinary 64-bit division can use the baseline assembler's Div and Idiv
instructions directly. A separate high dividend word must survive, so
DivideLong still declines the function. The regression divides 2^64 + 5
by 3, which would give 1 if the high word were dropped.

At e39798b42 the 17-crate run reported 86 fallback notes, including 49
synchronization operations, 13 immediate operand cases and 7 literal
stores. No wide operation was the first reason in that run. The separate
wide.rt fixture still reports the expected fallback for long_division.

## Atomic operations and bit counts

Run the separate thread comparison with

    python3 -B compare-std.py /absolute/path/to/dist/rattle-aarch64-macos --atomic

Quick must distinguish release stores from ordinary stores before the x86
emitter merges them. The archive maps release stores to STLR and loads to
LDAR. Sequentially consistent stores use the existing swap path. Swap,
fetch-add and compare-exchange use the baseline assembler's acquire-release
LSE instructions. The fixture checks the Quick objects for those opcodes,
compares two threads incrementing a shared counter, and tests a payload
published via a release flag. These executions do not prove memory ordering
for every interleaving.

counts.rt checks zero and high-bit inputs, byte reversal and spin hints.
The population count sequence uses v24 because v16 can be live in Quick.

## Constants and spill slots

memory.rt checks indexed constant stores at all four widths with adjacent
guards. Halfwords use a register source. The other widths form the address
in x17 before loading the literal into x16, since a large displacement can
use x16 as scratch. A 16-argument function forces spills. The object checks
require comparisons of stack values with both a constant and a register.

## Remaining M5 work

At a62ab881f the 17-crate test reported 16 fallback notes, down from 44.
The separate atomic fixture dropped from 22 to 2. Both still exercise
baseline fallback. A note records the first unsupported
operation encountered. Neither fixture covers all encoder paths.

| Group | Notes in 17 crates | Next checks |
| --- | ---: | --- |
| Arithmetic and accesses | 6 | 4 accesses, 1 conditional move and 1 binary operation. Include aliasing and signed values. |
| Control flow | 9 | 6 jump tables, 2 traps and 1 symbol jump. Verify targets and termination. |
| SIMD | 1 | Shuffle order and aliasing, then lane shifts and sign masks. |
| Other paths | 0 | Long division, fused scalar and vector products, integer/float conversions and remaining operand forms. |

The x86 push, pop and stack-check helpers are superseded by the native
frame path. Audit the other unhandled encoder entries in enable.py even
when the fixtures report no fallback. Check direct halfword comparisons
without widening and preserve baseline fallback for unsupported cases.
For each new path compare outputs and inspect the Quick object before
marking it covered.
