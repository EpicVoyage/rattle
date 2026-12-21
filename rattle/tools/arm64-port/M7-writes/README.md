# M7 fixup writes and shared conditional branches

Run from here with the four earlier M7 directories present, Python 3.10+,
Apple command line tools and the bootstrap mounts described in M7-branches.

    ./check.sh --rattle /absolute/path/to/rattle-aarch64-macos
    python3 measure.py /absolute/path/to/rattle-aarch64-macos

check.sh accepts the cache arguments described in M7-steps. It runs standalone
AnTT without caching, a C/assembly fixture, the native proof driver and the
resulting executable. It prints the temporary directory for inspection.

## Writes

extract.py builds an isolated crate with 32 production functions, flattening
module paths and renaming data::adr to adr_data to distinguish it from imm::adr.
It adds contracts to the bodies and uses the prior M7 extractors and selectors.
Extra.antt extends the distance spec with direct jumps, addresses and writes.

* write requires four available bytes and replaces exactly those bytes using
  core's little_endian. write_words requires eight and only writes on success.
  It deliberately ignores count. Only pass a reserved pair to this function.
* fill requires four bytes for Branch and eight for Condition or Address.
  Its exact clause checks the result and whole output against the slot model.
  Separate clauses cover unchanged prefix, suffix and no writes on failure.
  fill_compact requires only four bytes for every variant and proves a single
  little-endian word on success, or a completely unchanged buffer on failure.
  The address model describes the selected encoding. Execution semantics for
  ADR plus ADD/SUB, label allocation and binding remain open.
* bound_offset and with_jumps require each referenced label to be present
  and bound, with space for its slot. Batch.run checks the boolean and all
  bytes in list order, including overlapping writes. Failure stops the loop
  and keeps earlier writes. The caller must discard a failed trial buffer.
  Inverting the reaches test in the generated crate fails the proof.
* smoke.rt checks nine slot cases and two three-fixup batches. Exit codes identify
  cases. For a negative control change the second write's offset from at + 4
  to at in the generated crate before rattle-prove. Expect a failure at
  write_words-returns-clause-buffer.

The standalone frame, keep-earlier and keep-later lemmas cover fixed-width
replacement in arbitrary lists, assuming disjoint ranges. The native verdict
is for this isolated MIR. The full compiler and its lowering remain open.

## A possible compact layout

Inspired by the gateway index in punnerud/mpee, docs/matcodec-gateway-index.md.
For a distant conditional target, remember the address of the second word
of a long pair. It is already a plain B to the destination. A later site can
branch conditionally to that word and fall through at PC + 4. The first
site's inverted condition is never evaluated by the later site. Use a direct
short branch when possible. Never apply this to BL or ADR.

gateway-word identifies that second word. previous-near checks the backward
range, and via-gateway proves both successors in the projected state, with
the link register preserved. The gateway must remain live and reachable.
gateway.S exercises two different conditions on the Mac for a target over
1 MiB away. No production code changes are made here.

measure.py counts patterns in a thin Mach-O __text. It simulates one recent
gateway per target in original address order. Counts are candidates and can
include unrelated instruction pairs or code from another emitter. It cannot
identify safe entry points, function boundaries or relocations.

For implementation, choose widths before emission, with label identities and
fixups available. Start with four-byte conditionals. Recompute positions and
widen out-of-range sites monotonically until stable, checking each gateway
against the final layout. Keep anchors fixed, remap relocations and all
PC-relative references, and reject unreachable targets. An alternative for
small functions is an upper bound below 1 MiB including all padding. A compact
slot needs its own four-byte fixup and cannot be passed to write_words.
Never remove NOPs from an already linked binary based on pattern counts.
