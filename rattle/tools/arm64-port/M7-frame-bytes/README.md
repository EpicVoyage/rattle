# Darwin register saves as little-endian byte transfers

Run `ANTT=/absolute/path/to/antt python3 -B check.py` from here. This checks
the [M7.3 emitter layout guard](../M7-frame-preservation/README.md) and
proofs, then checks the byte refinement with one worker and no cache.

[Lib.antt](src/Lib.antt) replaces the assumption that the callee leaves saved
**word values** intact with an assumption about the **bytes** at their
addresses. It composes the [M7.4 little-endian loads and stores](../M7-memory/README.md)
with M7.3's word-level call theorem.

1. `write_sim` shows that an aligned eight-byte store implements one word
   update at every aligned observation address. Nonoverlapping loads follow
   from the disjoint-read lemmas and the matching load from roundtrip.
2. `spill` sequences the 23 eight-byte transfers from the native save layout.
   Its result type indexes the byte image by the original M7.3 save. A wrong
   slot or register breaks the correspondence.
3. `read_same` lifts pointwise byte agreement over a range to load equality.
   `preserved` derives the M7.3 protection premise from agreement on the
   184 saved bytes. The eight padding bytes and other memory may change.
4. `native_call` applies the frame theorem to those byte reads. It yields
   stack alignment and restoration, all saved values and the result in x6.
   `recover_vector` proves the 16-byte read of adjacent halves returns the
   low word plus 2⁶⁴ times the high word.

The local run admitted 15 new declarations without holes. Three mutations
were rejected in the expected declarations. They overwrite the low half of
q7, protect only seven bytes per word, and shift the high half by 56 bits.

## Assumptions

The byte model uses offsets from the lowered SP. SP must start aligned with
192 valid writable bytes below it and enough room for the callee. Neither
addresses nor complete accesses may wrap. Each input word is below 2⁶⁴.
The incoming bank is observed after the argument narrowing in the emitter.
The callee returns normally with the same lowered SP, leaves the saved bytes
unchanged and may otherwise clobber the modeled caller-saved registers.

A scalar pair is modeled as two successful eight-byte transfers. A Q pair
is modeled as four, low half first. This assumes the architectural effects
of the decoded instructions, sequential memory and no concurrent observer
or fault. The source guard is a regression check. Deriving these effects
from encoded bytes and proving the actual execution remain open.
