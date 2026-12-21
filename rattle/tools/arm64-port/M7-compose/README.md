# M7.8 · A baseline call, byte increment and return

Run `ANTT=/absolute/path/to/antt python3 -B check.py` with the generated
[mounts](../M7-branches/README.md). Optionally pass the unstripped native
executable from [M7-path](../M7-path/) as the sole argument. The checker
reads its Mach-O symbols and text without running it. The reference trace
came from the baseline build of `tests/rattle-mac/prove-std.crates`.

| Address before image slide | Recorded operation |
| --- | --- |
| 0x10000408c | Set X0 to 41 |
| 0x100004090 | BL to mylib::next.thunk at 0x100004010 |
| 0x10000403c | ADDS X6, X6, #1 |
| 0x100004050 | RET X30 to 0x100004094 |

## What composes

The checker assembles temporary AnTT projects from the existing
[slide](../M7-path/slide.antt), [relocation](../M7-reloc-compose/Lib.antt),
[increment](../M7-mir-step/Lib.antt) and [control](../M7-steps/src/Lib.antt)
proofs. It checks them with one thread and no cache. The trace project
admits 19 declarations, including nine from the increment module.

`internal` obtains a control step from the observed backward BL word via
the BR26 patch formula. This internal branch is already resolved in the
object. The formula establishes the instruction's value without requiring
a relocation record for that site.

`composed` starts at the BL for any common nonnegative image slide with a
representable continuation and any input whose low byte is below 42. It
establishes the entry and RET addresses, runs the projected return step,
and shows that both PC and X30 contain the address after the call.
The returned payload agrees with the strict MIR u8 addition operator.
In particular the fixture's input 41 gives 42. A negative control adds
four bytes to the callee's saved X30. The checker requires AnTT to reject
the composed theorem for that altered body.

## Proof boundary

The body is a summary. It assumes the stack check passes, the prologue,
moves and spills deliver the low byte of X0 to X6, and the epilogue
reaches RET at entry + 64 with X30 restored and the ADDS result intact.
The proof uses the projected ADDS result and branch/return semantics.
It does not model memory, flags, stack faults or intervening instructions.
The initial MOV is checked as a recorded word. The caller supplies the
input value in the model. The association of the function with that MIR
operator, the extraction of code, loader behavior, and execution after
the continuation remain outside this theorem.
