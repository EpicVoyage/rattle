# M7 ARM64 distance checks on Apple Silicon

Run from this directory on arm64-macos with Python 3.10+, a native Rattle
compiler, AnTT and the bootstrap mounts described in ../M7-branches/README.md.
The sibling M7-steps and M7-branches directories are dependencies.

    ./check.sh --rattle /absolute/path/to/rattle-aarch64-macos

For the standalone proofs only, run

    ../../../build/cargo-mac/release/antt check -j 1 --no-cache src

The driver prints the temporary directory containing the generated test crate,
its MIR and executable. It forwards cache options to rattle-prove. The empty
main checks launch only. The default configuration permits cached core proofs.

## What is checked

extract.py reads compiler/backend/arm64/encode/src/imm.rt and adds contracts to
nine copied function bodies. The native verifier checks the isolated crate.
The shared file src/Contract.antt is also its specs/Lib.antt. The proof of
fits_signed assumes 1 through 63 bits, signed_field and words assume 1 through
32 bits. The public branch14, branch19, branch26, adr and adrp contracts cover
all values of their declared argument types.

src/Lib.antt proves equality of the option results with bootstrap branch_field
and signed_field, including failures. ADRP uses the difference of page numbers.
next-pc connects the second instruction's displacement d - 4 to its actual PC.
long-fields ties the contract results to both words of a long conditional
branch via M7-steps, assuming a non-always condition, a destination outside
the near range and a reachable second branch.

For a negative control, change only the generated branch26 body from
words(offset, 26) to words(offset, 19) after extraction and before invoking
rattle-prove. Expect an unsolved branch26-returns goal. For example, at
1,048,576 bytes the word offset 262,144 fits only the wider of these fields.

The next integration point is assembler/src/assembler.rt under
compiler/backend/arm64. Verify distance and condition_words, including
the bound for i64 subtraction, the slot count and unreachable targets.
The mathematical next-pc identity alone gives no machine overflow guarantee.
The full production crate and compiler-to-machine-code refinement remain open.
