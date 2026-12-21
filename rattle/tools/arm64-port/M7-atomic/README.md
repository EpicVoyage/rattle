# M7.4 · Byte compare-and-swap

Set `ANTT` to the native checker and run `python3 -B check.py` here. Add the
path to an existing unstripped `quick.o` from the [M5 comparison](../M5-quick/compare-std.py)
with `--atomic` to check the emitted word. The checker runs AnTT locally
with one worker and builds no compiler.

The [model](src/Lib.antt) covers the byte CAS in
[`atomic::attempt`](../M5-quick/atomic.rt). The
[assembler](../../../compiler/backend/arm64/assembler/src/machine.rt)
copies the expected value from x6 into x16. The emitted CASALB uses
x0 as the address and the low byte of x3 as the replacement. The fields
theorem checks the concrete instruction, including its acquire and release
bits. The optional object check locates the surrounding moves, shift,
comparison and insertion by their words and proves equality between
the intervening instruction and the model's 0x08f0fc03.

Assume a valid, accessible byte in normal memory, an LSE-capable CPU
and a single atomic memory transition. CAS returns the zero-extended old
byte in x16 and preserves all other registers. Only a match stores the
replacement. All other byte addresses retain their values. A failed CAS
preserves the abstract memory contents, without excluding a physical
write-back of the same value. Subsequent shifted comparison and low-byte
insertion recover the success flag and preserve the upper bits of x6.
The fixture-specific lemmas relate a zero-extended expectation in x1
and the value 17 to the final equality test.

This checks local state and arithmetic. Atomicity is an input assumption.
Decoding the ordering bits does not establish multicore acquire/release
semantics, weak-memory histories, fairness or progress. Object extraction,
the projected instruction semantics and control flow remain trusted.

The first run admitted 21 declarations and one more for the actual Quick
object. Three negative controls cleared the release bit, returned the wrong
register value or stored on failure. AnTT rejected each mutation.

## Two-core release/acquire message passing

The last test in `atomic.rt` writes 42 to an atomic payload, then publishes
1 to a separate flag. A second core waits until it reads 1, then reads the
payload. The optional object check now also reads the STLR X6,[X0] word
in `atomic::publish` and the LDAR X6,[X0] word in `atomic::observe`. AnTT
checks both words, including register indices, against the model.

The four events have ranks witnessing acyclicity of these assumed edges.

| Edge | Reason in this model |
| --- | --- |
| payload write → flag write | STLR orders the earlier write |
| flag write → flag read | the successful read sees the only write of 1 |
| flag read → payload read | LDAR orders the later read |
| payload read → payload write | only if the read saw the initial 0, a from-read edge |
| payload write → payload read | only if the read saw 42 |

A stale read would close a cycle. The `message` theorem therefore gives 42,
and `delivered` witnesses a consistent non-stale execution. Replacing STLR
with STR or LDAR with LDR removes an edge. The model admits explicit stale
executions in `weak-store` and `weak-load`. The checker also tries the original
guarantee with each weaker opcode and requires AnTT to reject it.

This is a four-event abstraction. It assumes coherent normal memory, two
distinct aligned locations initialized to zero, one writer, untorn accesses
and the listed ordering rules. It takes the final successful flag read as
given. Ranks encode a partial order's constraints, not elapsed time. This
does not establish the architecture's full memory model, compiler preservation
of program order, eventual observation or termination of the wait loop.
A stale witness in the abstraction makes no prediction about how often
a real Mac exhibits that outcome.

The extended run admitted 32 declarations plus three object checks.
All five negative controls were rejected.
