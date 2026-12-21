# M7.3 · Variable stack frames and register spills

Run `ANTT=/absolute/path/to/antt python3 -B check.py` here. The checker
requires rejection of five changes to allocation size, slot stride, spill
destination, reload source and preservation of unrelated registers.

The frame contains any number of 16-byte blocks below the incoming SP.
Given an aligned 64-bit SP and sufficient room, allocation preserves
alignment and deallocation recovers SP. For any two ordered, in-range
word slots the byte intervals are disjoint, aligned and inside the frame.
Each store preserves all bytes outside the frame.

Using the [little-endian byte model](../M7-memory/), the checker proves
that spilling two 64-bit GPRs into these slots and reloading them restores
their original values after arbitrary register changes. Other registers
retain their values from immediately before reload. The model assigns
the lower register number to the lower slot and excludes register 31.

The caller must establish the slot assignment, exclusive writable stack
storage, the same addressing base at reload and absence of intervening
memory writes or faults. This does not verify the allocator, instruction
selection, register liveness or arbitrary sequences of machine operations.
