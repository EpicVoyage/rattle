# M7 conditional branches on Apple Silicon

From this directory on arm64-macos with M7-branches, M7-steps and M7-distances
present, run the following with Python 3.10+, Apple command line tools, a native
Rattle compiler, and the AnTT binary and mounts described in M7-branches.

    ./check.sh --rattle /absolute/path/to/rattle-aarch64-macos
    python3 negative.py

The first command accepts the cache options in the M7-steps README. It checks
AnTT without a cache, compares the runtime fixture with Apple clang, then
builds an isolated crate through rattle-prove and executes it. The printed
temporary directory holds the actual sources, MIR and executable. A runtime
exit from 1 to 11 identifies the failed case in smoke.rt. The second command
requires four altered copies of the selector to fail at the corresponding proof.

## Scope

extract.py uses the adjacent extractors to include nine immediate functions
and six branch encoding helpers. It adds invert from encode/src/lib.rt and
distance and condition_words from assembler/src/assembler.rt. The two module
prefixes imm:: and branch:: are removed to put the functions in one crate.
The test harness exercises the distance precondition using the same argument
types as condition_to_label and fill. The full callers, flag production, fixup
writes and the final executable's refinement to MIR remain outside this proof.

src/Selector.antt is shared between the native contract and the standalone
proof. It specifies both words, count and reaches. The latter uses the bootstrap
Condition type and the native contract maps the production enum explicitly.
The correspondence between these two enums is manual. Long-branch PC results
require an invertible condition. AL and NV are outside that claim. The current
assembler flags.rt selects neither for JumpIf.

* inverse-number and numeric-choice connect the inverse code to bitwise XOR with 1.
* safe-distance and safe-second bound the signed arithmetic.
* short-words and long-words relate the selector to bootstrap instruction bytes.
* no-encoding includes misalignment and exhaustion of the second branch range.
* short-pc and long-pc use the projected state from M7-steps. They describe both
  successors with an unchanged link register, subject to address bounds.

The runtime cases use EQ. They exercise both signed endpoints, the four-byte
shift of the far branch, slot padding, misalignment and both u32 extremes.
oracle.py checks both fields, including the unused NOP for a one-word result.
