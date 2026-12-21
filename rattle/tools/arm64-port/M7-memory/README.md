# M7.4 · Little-endian frame memory

Run `ANTT=/absolute/path/to/antt python3 -B check.py` from here. The checker
uses one AnTT worker, disables the cache and imports the adjacent
[M7.3 frame project](../M7-frame-preservation/README.md). It admitted 16
declarations without holes. It also rejected a wrong load radix, a
one-byte address error and overlapping 64-bit stores in the indicated lemmas.

## What the kernel checks

[Lib.antt](src/Lib.antt) models memory as a function from natural byte
addresses to natural values. A valid initial memory contains values below
256. A store writes the least significant byte at the lowest address and
continues with the quotient by 256. A load reconstructs the number with
weight 256 for the remaining bytes.

- `store_valid` preserves byte validity. `first_byte` states the order.
  `roundtrip` proves exact recovery for any width n and value below 256ⁿ.
  Width zero permits only zero for exact recovery.
- `before` and `after` preserve every byte outside [a, a+n), including
  the first byte after the interval. `load_before` and `load_after` lift
  that result to whole disjoint reads of arbitrary widths.
- `frame_vector` uses the actual M7.3 definitions of frame size and Q offsets.
  Given an aligned incoming SP in [192, 2⁶⁴), any Q slot 0–7 fits in the frame,
  starts at a 16-byte boundary and ends without wrapping. A fitting 128-bit
  value reads back exactly and all bytes outside the frame are unchanged.
- `scalar_preserved` shows that a Q store preserves reads of all seven
  scalar slots. `pair_words` handles the split representation used by M7.3.
  It reads both original words after consecutive low and high stores.

## Assumptions

The general memory lemmas use unbounded addresses. Application to a machine
requires each byte range to be allocated, accessible with the requested
permissions, suitably aligned for the actual operation and free of address
wrap. Memory is stable between store and load except for the explicit writes.
There is no concurrency, fault, speculation, MMIO or alias through a second
mapping in this model. It assumes little-endian byte semantics. The
[Darwin emitter](../../../compiler/backend/runtime/src/macos_arm64/routines.rt)
uses paired vector loads and stores. Relating each machine instruction to
these byte operations, including faults and atomicity, remains outside this
proof. The two-word and whole-vector statements are separate round trips.
