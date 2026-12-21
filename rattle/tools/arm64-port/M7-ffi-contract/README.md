# M7.6 · C library startup contract on Apple Silicon

From this directory run `ANTT=/absolute/path/to/antt ./check.sh` with Apple
command line tools installed. The script uses one AnTT worker without the
cache, then builds small C tests with the [actual archive adapter](../../rattle-mac/library/start.c).
No compiler rebuild or Rattle library build is required.

## Contract

[Lib.antt](src/Lib.antt) models the result seen by callers that complete the
initialization gate normally. Each caller supplies a **hypothetical** outcome
of trying to start the runtime. The first caller sets the shared status.
Subsequent callers read that status and their proposals are ignored.

| First outcome | Stored status | C operation |
| --- | --- | --- |
| Parked | 0 | `rattle_build_park` calls `finish(0)` |
| Thread creation failed | the original positive error | `launch` calls `finish(status)` |
| Entry returned, including return code zero | EIO | `start` calls `finish(EIO)` |

Positive error codes use `suc e` and EIO uses `suc io`, leaving their numeric
values platform dependent. The return payload is an abstract natural number.
The model ignores that payload and does not specify the C integer representation.

- `sticky` and `first_result` prove by induction that every finite sequence of
  observations after initialization repeats the saved result.
- `parked_ready`, `creation_error` and `premature_return` specialize the trace
  theorem. `success_only_parked` excludes a zero status for either failure.

On the development Mac AnTT admitted 11 declarations without holes. In
separate negative checks, changing the saved-result branch to retry rejected
`sticky`. Returning the raw entry code rejected `premature_return`.

## Evidence and assumptions

The C tests run a fresh process for each scenario. A replacement entry point
parks or returns 0 or 17. The [existing failure fixture](../../../tests/rattle-mac/library/failure.c)
injects EAGAIN by replacing thread creation. Each process checks the status
repeatedly and counts a single attempt. A ten-second alarm limits each run.

The trace theorem assumes a single publication, successful synchronization
and serialization of reads after publication. It does not derive these from
pthread semantics or prove the C implementation. A caller-local failure in
`pthread_once` or `pthread_setcancelstate` bypasses the shared-status read
and is outside this trace. The model also excludes cancellation, spurious
wakeups, nontermination, loader behavior and ABI correctness. The tests use
a substitute entry point and cover finite executions. See the
[FFI review](../../../docs/FFI-REVIEW.md) for tests with a real Rattle archive.
