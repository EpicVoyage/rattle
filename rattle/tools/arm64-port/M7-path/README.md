# M7 · One baseline call from source to execution

Run `python3 -B tools/arm64-port/M7-path/check.py` from the inner `rattle/` directory
on Apple Silicon. Set `RATTLE_BIN` and `ANTT` to absolute paths to the native compiler
and checker. Use the [bootstrap mounts](../M7-branches/README.md), generated
`build/call-table`, Homebrew Bash, Python 3.10+ and Xcode Command Line Tools.
The first run can take several minutes to prove the standard library.
Run on an unchanged checkout with a trusted compiler and proof cache.

The [fixture](../M4.3/crates/) calls `mylib::next(41)` from `app::main`.
The precondition requires an input below 42 and the contract bounds the
result by 42. The expected exact result comes from the implementation.

| Stage | Evidence | What remains open |
| --- | --- | --- |
| Source → MIR | The Mac proof driver checks contracts, typing and the program verdict. The test requires its MIR output and identical driver and wrapper executables. | The verdict covers MIR. The baseline emitter compiles the same sources separately. Establish that its input agrees with that exact verdict MIR. |
| MIR → execution | The interpreter runs per-crate MIR regenerated from the recorded object arguments, including library features. Both interpreter and executable must return 42. | The interpreter expects a different serialization from verdict MIR. Equal exit status tests one observation. Prove simulation of the reachable instructions, memory and calls. |
| Native baseline → object | The driver records the baseline object list. A second link of these objects produces a relocatable Mach-O. At the fixture's entry we expect the literal 41 followed by a direct BL. | Relate native instruction selection and register allocation to MIR. [Write proofs](../M7-writes/) cover individual operations. |
| Object → signed executable | AnTT checks the extracted internal BL at both addresses against [call_at and Reaches](../M7-branches/). It checks a third BL at the first observed external BR26 site after resolution to the Darwin shim. | The [relocation append proof](../M7-relocations/) needs an offset bound. Prove it for each caller, plus symbol resolution, section placement, branch ranges and image loading for the whole file. |
| Darwin execution | The test checks the code signature and runs the binary. [Native wrapper tests](../M7-darwin/) separately exercise preservation and alignment. | The external call site is present in the binary. This fixture does not establish that it runs. |

The six generated proofs cover encoding and destination arithmetic for three
concrete 32-bit words. The bridge trusts the test script, the symbol and
relocation reports from `nm` and `otool`, the Mach-O reader and little-endian
extraction. This narrow fixture expects the current thunk labels and call
offset, and a shared text-relative position for the selected shim call.
A layout change requires review. The checker runs with `--no-cache` and
uses AnTT's kernel and native extensions.

Remaining execution assumptions include Apple Silicon instruction semantics,
correct PC and link-register updates, aligned stacks and valid memory, ABI
agreement, enough resources, correct startup and shutdown, and the behavior
of dyld, the Darwin shim, libSystem and the kernel. The scope excludes Quick,
O3, foreign user code, concurrency and a general end-to-end theorem.
