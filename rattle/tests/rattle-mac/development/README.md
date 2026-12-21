# Edit and rebuild on Apple Silicon

Run from the inner `rattle/` directory with Python 3, Apple Command Line
Tools, Homebrew Bash and a native compiler matching the checkout.

```sh
export RATTLE_BIN=/absolute/path/to/rattle
python3 -B tests/rattle-mac/development/check.py
python3 -B tests/rattle-mac/development/proof.py
```

Both tests reuse the two small [M4.3 source files](../../../tools/arm64-port/M4.3/crates)
in a private working directory. Neither builds the standard library. They
run at low priority with one compiler thread. A first proof run may need to
check the logic. Use the normal `RATTLE_PROVE_CACHE` to reuse checked logic.
If the compiler was built from a separate matching source tree, set
`RATTLE_PROVE_SOURCE` to that tree's inner `rattle/` directory for proof.py.

## Edit loop

`check.py` runs eight rounds with the compiler's stdin-driven `--incremental`
mode and seven with filesystem-driven `--watch`. Each round also starts a
fresh baseline build of the same inputs. Edits use atomic file replacement.
A same-length change in a library body changes the answer from 42 to 41.
An unresolved name must fail in the library. Repairing it restores 42.
Changing only the caller gives 40. Renaming the public function must then
invalidate the caller, with a diagnostic at the caller's file. Updating
the caller restores 42. Incremental mode also tests a no-change rebuild.

For each successful build the test links the emitted Mach-O object with
the native runtime and executes it. It compares observable results against
an explicit oracle. Cached object bytes may differ. After an error it checks
the reported status, file and identifier and never runs stale output.
Each watcher response has a 90-second deadline. Cleanup signals the test's
own process group on success, timeout, interruption or failure.

## Proof changes

`proof.py` runs the proof driver four times using the same output directory.
A correct proof passes, a false postcondition requires a counterexample,
an undefined proof term must be diagnosed, and the original must pass
again. Each refusal must occur at the theorem step and leave no success
marker. Each invocation has a ten-minute deadline.

These are separate workflows. The compiler's incremental modes are for
`build --unproved`; they do not produce proof verdicts, watch proof files,
or relink and restart the user's executable. The proof test stops at typing
with `--prove-only`. This fixture covers direct dependencies and baseline
code generation. It does not exercise Quick, O3, manifest changes or edits
to trait implementations for slices and strings. See the incremental
exceptions in [REFERENCE.md](../../../docs/REFERENCE.md).
