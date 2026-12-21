# M7.3 · Native Darwin frame preservation

Run `ANTT=/absolute/path/to/antt python3 -B check.py` from this directory.
The checker reads [the native emitter](../../../compiler/backend/runtime/src/macos_arm64/routines.rt)
and checks the [AnTT model](src/Lib.antt) with one worker and no cache.

## Contract of a returning call

Take the input register values at entry to `open_frame`, **after** any
argument narrowing in `system_call`. An incoming SP aligned to 16 with
space for 192 bytes becomes SP − 192. The call returns with this same
lowered SP. The final post-indexed load adds 192 back.

| Offset from lowered SP | Contents |
| --- | --- |
| 0–15 | old FP and LR |
| 16–47 | x0, x1, x2, x4 |
| 48–55 | x5 |
| 56–63 | unused |
| 64–191 | q0 through q7, two 64-bit halves each |

The model writes a sequence of 23 words into arbitrary memory. It reads
them back using a separate table. `saved_word` establishes the round trip
for each register and half. `untouched_padding` covers the unused slot
during the save. `stack` proves alignment and SP restoration. The combined
`across_call` lemma holds for an arbitrary post-call register bank. It
preserves the saved values, including both halves of every saved vector,
and puts the callee's x0 in x6 before restoring the caller's x0.

## Assumptions and scope

- SP denotes enough valid, writable, private stack memory. Addresses do
  not wrap. The model uses SP-relative whole words and natural arithmetic.
  The callee must preserve the lowered SP and each occupied saved slot.
  The padding and other memory may change.
- x3, x7–x17, other vector registers and flags have no preservation claim.
  Preservation of other platform or callee-saved registers such as x19–x28
  remains an external obligation. The model assumes a normal return.
- The source check compares scalar offsets, register pairs, vector loop,
  result move, SP adjustments and the call sequence with the expected
  source form and slot table. It is a regression guard. The theorem
  assumes the instruction semantics used in the model. It does not
  establish that the emitter, encoder, linker or CPU implements them.
  [M7 Darwin](../M7-darwin/README.md) separately checks emitted code.

AnTT admitted 20 declarations without holes. The checker requires three
deliberately broken copies to fail in the expected lemma. They read q7's
upper half from its lower slot, change the frame to 200 bytes and source
the result from x1.
