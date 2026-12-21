# Checking the Apple Silicon backend

Run the following from the inner `rattle/` directory on Apple Silicon with
[generated mounts](../M7-branches/README.md), the generated `build/call-table`,
Python 3.10+, Xcode Command Line Tools and Homebrew Bash. Set `ANTT` to an
absolute path if the checker is outside `build/cargo-mac/release/`.

    tools/arm64-port/M7/check.sh

The default run checks the models, mutation tests and local C harnesses.
To include the extracted Rattle proofs and build a signed baseline program,
set `RATTLE_BIN` to an absolute native compiler path and run

    tools/arm64-port/M7/check.sh --native

Use a trusted compiler, checkout and proof cache. The first standard library
proof can take a while. The checks stop on failure. The trace pins a specific
layout, so review any changed instructions before updating its expectations.

## What the checks cover

| Task | Evidence | Remaining work |
| --- | --- | --- |
| M7.1 | [CMP flags and B.GE](../M7-flags/), [branch bytes](../M7-branches/), [instruction steps](../M7-steps/) and [W immediates](../M7-instruction-step/) | Decode and prove the full emitted instruction set, including flags and exceptions. |
| M7.2 | [Strict byte addition](../M7-mir-step/) matched to one verdict fragment and [u32 comparison edges](../M7-mir-edge/) | Relate every emitter input and control-flow edge to verified MIR. |
| M7.3 | [Register saves](../M7-frame-preservation/) refined to [byte transfers](../M7-frame-bytes/) and [variable frame slots](../M7-slots/) | Prove arbitrary allocation and spill layouts. |
| M7.4 | [Checked array writes](../M7-bounds/), [memory](../M7-memory/) and [atomics](../M7-atomic/) including a four-event publication example | Justify ordering assumptions and cover arbitrary threads, bounds and faults. |
| M7.5 | [Writes](../M7-writes/), [relocations](../M7-relocations/) and [branch targets](../M7-reloc-compose/) with [signed addends](../M7-addends/) | Cover all relocation types and image loading. |
| M7.6 | [Darwin wrappers](../M7-darwin/) and [foreign calls](../M7-ffi-contract/) | Discharge foreign preconditions at each call site and specify external effects. |
| M7.7 | [Offset rewrite](../M7-offset/) and [32-bit ADD and SUB instructions](../M7-instruction-step/) | Prove the complete Quick and O3 pipelines. |
| M7.8 | [Native trace](../M7-path/) and [stack restoration](../M7-compose/) | Generalize beyond one successful call and compose the proofs for whole programs. |

For separately built objects, follow the individual instructions for
[Quick atomics](../M7-atomic/), [optimized offsets](../M7-instruction-step/)
and [Darwin wrappers](../M7-darwin/). The two commands above do not build
those optional object fixtures. Passing checks give evidence within the
stated models. The ARM64 backend, linker and runtime remain trusted.
