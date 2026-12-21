# Opt-in compact A64 assembler

Use Assembler::new_compact() for a unit whose forward label references fit
a single instruction. The normal constructor retains the original layout.
This is an A64-only constructor. The native macOS build can opt in as described below.

An unresolved local B.cond or ADR reserves four bytes. The assembler never
widens a reserved slot in place. On TooLarge, emit the entire unit again with
Assembler::new(), including labels, prologue and any layout-dependent data.
Use finish() for the trial. finish_short() assumes success. Calling clear()
keeps compact mode and resets the gateway.

For external conditional transfers, one cached pair holds a Symbol and the
location of an unconditional B with a Branch26 relocation. A later conditional
transfer to that exact symbol can target the B directly when it is in range.
The gateway carries the only relocation needed by the pair. The cache never
uses a call as a destination. Missing or distant gateways use the usual
inverted condition and B. The lookup costs constant time per reference.

## Run on Apple Silicon

Set RATTLE_BIN as described in ../../rattle-mac/README.md. Run from here:

    bash check.sh

The script forwards build options such as --store DIR. It builds the real
assembler with object, limits and std, compares compact and normal layouts,
checks gateway selection, clear, out-of-range labels and re-emission, then
runs the original stage0 fixture with its stand-in symbol IDs adapted to the
real object crate. The assembler test programs use the native baseline build.
The separate ../M7-writes/check.sh verifies fill_compact in an isolated crate.
That proof covers the write and failure contracts. The complete assembler,
gateway cache and relocation processing have no end-to-end proof.

The forward test shrinks from 28 to 20 bytes and the repeated-symbol example
from 28 to 24 bytes with two relocations instead of three. These are fixtures.
Measure code size and fallback frequency on real programs before enabling
the mode in a code generator.

## Experimental baseline compiler

Pass --compact to ../../release/build-native.sh in a fresh work directory.
enable.py modifies only that build archive before source hashing. Function
bodies start compact. On Refusal::LargeCode the wrapper repeats compilation
once with normal slots, including label allocation and relocation handling.
Other errors pass through. Reused scratch buffers reset their mode on take.
Thunks and prologues keep the standard layout. The x86 sources are unchanged.

Build the same commit again without --compact in another work directory.
Use the same bootstrap and put a recent bash on PATH, then run

    bash compare.sh /path/to/standard/rattle-aarch64-macos /path/to/compact/rattle-aarch64-macos

This builds and executes both programs twice with isolated stores and measures
Mach-O __text. At 412b7c08e the two programs saved 4096 and 4064 bytes.
The programs share dependencies. These results do not estimate the savings
across the compiler or the frequency of retries.

To exercise the retry path independently of the large-distance assembler test,
in a disposable build archive immediately after enable.py and before hashing,
change the single 'if !reaches {' in assembler.rt to 'if compact || !reaches {'.
Run check.sh with the resulting test compiler. Every nonempty compact fixup
list now fails during compilation. Never distribute the injected compiler.
