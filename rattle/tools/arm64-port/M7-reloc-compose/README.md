# M7.5 · ARM64 BR26 patch to execution

Run `ANTT=/absolute/path/to/antt python3 -B check.py` in this directory
with the [bootstrap mounts](../M7-branches/README.md) and generated
`build/call-table`. The temporary project imports [M7-steps](../M7-steps/)
and copies [the exact M7-path model](../M7-path/slide.antt). The uncached
single-threaded check admits four existing and six new declarations.

For a zero-addend BL placeholder, the only displacement premises are the
signed byte bounds **−134217728 through 134217724** and four-byte alignment.
The caller supplies the site and resolved destination.

1. `patch-encoding` derives equality of the masked BR26 patch and the
   bootstrap call instruction read back from its emitted bytes. It uses
   `field-exists` to identify the low 26 bits even for a negative offset.
2. `patch-executes` transfers `direct-complete` through this equality into
   `slide-step`. The linked word needs no separate opcode or displacement
   hypothesis. For a common nonnegative slide with representable target,
   the projected A64 step reaches that slid target, writes the next PC
   modulo 2^64 to X30, and preserves the abstract payload.
3. `resolved-call` gives the result directly for the model's patch output.
   Concrete checks include both extreme displacements and the shim call
   observed at object offset 0x4cc in an earlier [M7-path](../M7-path/)
   baseline run. Changing one low bit of that word fails the shim proof.

The concrete example is a recorded observation. Run M7-path separately
to extract current native words. The theorem assumes correct symbol and
site selection, instruction fetch, aligned mappings and the projected
execution model. It does not verify the linker implementation, other
relocation kinds, nonzero addends, veneers, the loader or the callee.
