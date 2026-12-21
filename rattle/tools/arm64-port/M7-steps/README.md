# M7 control flow handoff, 2026-12-21

Depends on the adjacent M7-branches directory. Run ./check.sh --rattle /absolute/path/to/rattle on macOS with Python 3.10+ and bootstrap mounts. To reuse the local test cache on this machine, from this folder:

    r=/Volumes/StorSSD/rattle/scratch/rel2
    ./check.sh --rattle "$r/rc3/dist/rattle-aarch64-macos" --cache /Volumes/StorSSD/tmp/m7-all/cache --key-cache "$r/pcache" --key-source "$r/wt/rattle"

For AnTT alone run ../../../build/cargo-mac/release/antt check -j 1 --no-cache src.
The 52 declarations include a projected control state, PC and X30 semantics,
near branches with optional NOP, long conditional sequences, register jumps,
BLR X30 and 14/19/26-bit distance arithmetic. See both-steps, long-slot,
near-slot, reg-execute and far-selected in src/Lib.antt.

native/extract.py copies individual production function bodies from
compiler/backend/arm64/encode/src into an isolated crate and adds contracts.
field requires its documented bits < 32. The driver checks the MIR of that
crate. Its empty main is a launch smoke test only. The formulas in the AnTT
model and native contracts are manually matched. Next connect actual imm.rt
words and assembler.rt condition_words, including their callers, to these
specifications. The full .rt crate, instruction fetch, faults, memory and
the compiler-to-executable refinement remain open. Do not change release flags.
