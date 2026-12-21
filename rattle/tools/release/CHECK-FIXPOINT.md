# Full CLI fixed point on Apple Silicon

Use the same trusted, unchanged build tree and runtime cache throughout.
The bootstrap compiler produces the first full CLI in `WORK`. Run
`check-rebuild.py WORK CACHE REPLAY` to compile the same tree with that CLI.
The cross-version comparison may fail even when the cold build completed.
Investigate any differences independently. This test makes no assertion
about equality with the bootstrap compiler.

After reviewing the replay's linked object and recording its SHA-256, run

    python3 check-fixpoint.py WORK CACHE REPLAY NEW_OUTPUT --object-sha256 SHA256

The script checks the replay report and digest, then links stage 2 with
the native release's arm64 flags, shim objects and pinned runtime archive.
It verifies the signature and runs `--help` before starting the two-job
stage 3 build in a fresh store. Both executables use the basename `rattle`.
The script rejects differences in any crate interface, codegen interface,
object, linked compiler object or signed CLI, including format headers.

Keep the original absolute source paths and Xcode toolchain. The test
assumes trusted build tools and inputs. The two stages share native
runtime objects. Byte equality checks compiler self-reproduction only.
