# CARGO1: Rattle crates inside an ordinary Cargo project (arm64 macOS)

Goal: a Rust project on an arm64 Mac keeps Cargo and crates.io and writes only its critical parts in
Rattle, proved or not, and `cargo build` just works.

Result: **it works**, with no compiler change. `tools/cargo/rattle-build` is a build-dependency that
proves (optionally), compiles and links Rattle crates from `build.rs` and generates their bindings;
`tools/cargo/examples/cli-parser` is a clap CLI whose input parser is a proved Rattle crate; all five
tests pass. The user guide is [tools/cargo/README.md](../../cargo/README.md).

Everything ran natively on 2026-12-20 on the M3 Pro, tree at `b48939b15`, with the release `rattle`
(`scratch/m4-2/stage2/rattle`, sha256 `5da56f7c9996c942…`), Homebrew rustc 1.97.1 and rustup's stable
cargo (Homebrew's cargo is broken here), offline, under build slot j, `nice -n 10`, cargo `-j 2`, 2 prover
threads. Scratch: `scratch/cargo1/` (`bin/cargo-env.sh` is the environment of every run below).

## Answer in short

1. **A library and not a program:** `rattle link --target aarch64-macos` has no library mode. A crate with
   exports and no `main` is refused (`error: a library that C starts isn't supported for aarch64-macos
   yet`). The smallest way, which needs **no compiler change**: link the crates with a generated host
   crate whose `main` calls one C import that never returns, and rename `_main` in the Mach-O object to
   `_rattle_build_start` (a small symbol-table edit in rattle-build, `macho.rs`). Rust then starts the runtime on
   a thread of its own and calls the exports from any thread.
2. **The runtime under a Rust `main`:** Rust calls nothing first (each safe wrapper calls `init()`, a
   `Once`). Rattle keeps its own heap, its own thread locals (made per calling thread on its first call),
   its own stacks (8 MiB, borrowed per calling thread; Rust's stack size doesn't matter), and aborts by
   SIGILL on a panic and SIGTRAP on a stack overflow, which `init()` reports on stderr. The darwin
   `shim.o`/`threads.o` link in as they are.
3. **Types:** scalars, `bool`, `char`, `&[T]`/`&mut [T]` (two C words), `&T`/`&mut T`/`Option<&T>`,
   `#[repr(C)]` structs by value and as out-parameters, and opaque handles all work both ways. `&str` is
   refused by Rattle at the C boundary, so text crosses as `&[u8]`. An owned buffer stays on the heap that
   made it: Rattle hands out a handle and exports its free function, or, better, Rust owns the buffer and
   Rattle fills a `&mut [T]`.
4. **BUGS1's `early` bites, and is avoided:** an export that only C calls is dropped from a program with no
   C import. The host crate's one import (`rattle_build_park`) makes every link hosted, which keeps them;
   the bindings check would fail the build if one went missing.
5. **The library proof cache is not relocatable:** a `cp -Rc` of M4.3's cache misses at core, because
   rattle-prove's crate keys hash the cache's own path. `patch.diff` adds `--key-cache` /
   `RATTLE_PROVE_KEY_CACHE` so that a copy hits; with it, a warm proof of the parser takes about 90 s and
   core is "proved already".

## 1. A library, not a program

What exists (`compiler/cli/src/steps.rt`, `link_inputs`): on aarch64-macos, `link` writes a whole Mach-O
object with `_main`. If the objects cross to C (`adapters::needs_image`), it takes the hosted path
(`link_hosted_mach_object`), which refuses a library:

```
$ cat k/src/lib.rt        # an export and one import, no main
$ build.sh k.crates -o k.exe ...                                  # scratch/cargo1/e6
ok 2 / 2; ran 3 steps; adopted 0 crates from selfbuild-2; linked: None
error: a library that C starts isn't supported for aarch64-macos yet
```

A real library mode would need the compiler's `hosted::library_runtime` for Mach-O (a start that runs as
a constructor and returns) and the Mach-O writer to emit it; that is a compiler change and was not made.

What works instead. The hosted start is libSystem's `main(argc, argv, envp)`: it maps Rattle's main stack,
creates the thread key, fills the statics and tables, calls Rattle's `main`, and then calls `exit`
(`hosted/src/routines.rt`, `run_main`). So:

- rattle-build adds a host crate, `rattle_build_host`, with `fn main() -> u8 { rattle_build_park(); 0 }`
  and the import `safe fn rattle_build_park();`;
- after `rattle link`, it renames the object's `_main` to `_rattle_build_start` (`macho.rs`: new names are
  appended to a copy of the string table; code and relocations are untouched);
- the generated Rust defines `rattle_build_park` (mark ready, then park forever) and `init()`, which spawns
  a thread `rattle-main` that calls `rattle_build_start(*_NSGetArgc(), *_NSGetArgv(), *_NSGetEnviron())`
  and waits until Rattle's `main` has parked.

The parked thread holds Rattle's main stack. The process ends as Rust ends it.

Evidence, by hand first (scratch/cargo1/e2, e3, e4) and then through rattle-build:

```
$ ./rmain              # e2: Rust main, init on a thread, add_one(41)
add_one(41) = 42
$ ./rmain threads      # 8 Rust threads x 100,000 calls
5000050000 ... 5000750000        exit 0
$ ./rmain noinit       # a call before the start
exit 132               # SIGILL, no message
```

## 2. The runtime when Rust is main

| Part | What happens | Evidence |
|---|---|---|
| What Rust calls first | nothing: each wrapper calls `rattle_runtime::init()` (a `Once`); a raw `ffi` call before it traps (SIGILL) | `a_raw_call_before_init_traps` |
| Allocator | Rattle's heap (`std::alloc::Heap`, pages by `mmap` through `rattle_darwin_map_pages`) next to Rust's malloc; neither sees the other's blocks | `handles_and_owned_buffers` (64 MiB on Rattle's heap, freed by Rattle) |
| Thread locals | per calling thread, made at its first call (hosted `enter`), dropped by the pthread key's destructor when it ends | `eight_threads_at_once` (both projects) |
| Threads Rattle spawns | work under a Rust main (hosted `spawn` is a pthread) | `rattle_spawns_threads_under_a_rust_main` |
| Stack | Rattle code runs on Rattle's stacks, never Rust's: a call from a Rust thread borrows one of the link's size (8 MiB default, `Config::stack_size`). Overflow is `brk`: SIGTRAP | `rattle_runs_on_its_own_stack` (5,000 levels from a 64 KiB Rust thread), `a_rattle_stack_overflow_aborts_visibly` |
| Panics | `udf`: SIGILL, no unwinding, no Rust destructors; core and std print nothing for `panic!`. `init()` installs a SIGILL/SIGTRAP handler (unless one is there) that writes one line to stderr and lets the signal end the process | `a_rattle_panic_aborts_visibly` |
| Arguments | the start copies libSystem's argc/argv/environ; Rattle's `std::env::args()` matches Rust's | `rattle_sees_the_process_arguments` |
| shim.o, threads.o | compiled from `compiler/backend/runtime/darwin` by clang, as build.sh does, and put in the same archive | every link |
| Release, fat LTO | works: `_rattle_build_park` survives (it is `#[no_mangle]`) | `CARGO_PROFILE_RELEASE_LTO=fat cargo build --release`: `sum: 6`, `nm` shows `_rattle_build_park`, `_rattle_build_start` |

A finding that shaped the bindings: **unproved Rattle code checks nothing at run time.** In e2,
`boom(7)` indexes a 3-element array and returns `35291332` instead of panicking. So a wrapper is a safe
`fn` only for a proved crate (and no `requires`, no raw pointer, not `unsafe extern "C"`).

## 3. Types across the boundary

All in `tools/cargo/tests/boundary` (`rattle/kit/src/lib.rt`, unproved, on std):

| Kind | Rattle export | Rust | Test |
|---|---|---|---|
| scalars, `bool`, `char`, `f64` | `kit_scalars`, `kit_not`, `kit_char_code` | same types | `scalars_and_structs` |
| `&[u8]` | `kit_count(bytes: &[u8], what: u8)` | `*const u8, usize`; wrapper `&[u8]` (`"..".as_bytes()`) | `slices_and_text` |
| `&mut [u8]` (caller-owned buffer) | `kit_fill` | `*mut u8, usize`; wrapper `&mut [u8]` | `slices_and_text` |
| `&str` | refused: `error: foreign code can't take or return this type` at `text: &str` (e5) | pass `&[u8]` | |
| `#[repr(C)]` struct by value, both ways | `kit_pair`, `kit_swap` | generated `Pair` (16 bytes, x0/x1) | `scalars_and_structs` |
| out-parameter | `kit_out(x, out: &mut Pair) -> bool` | `&mut Pair` | `scalars_and_structs` |
| `Option<&u32>` | `kit_maybe` | `Option<&u32>` | `scalars_and_structs` |
| opaque handle | `kit_counter_new/push/sum/free` (`Box::into_raw` / `from_raw`) | generated opaque `Counter`; a hand-written RAII `boundary::Counter` | `handles_and_owned_buffers` |
| owned buffer | `kit_bytes_new/len/copy/free`: Rattle allocates, Rust copies out, Rattle frees | `boundary::rattle_bytes` | `handles_and_owned_buffers` |

Who frees: the side that allocated. Rattle can't free Rust memory and Rust must not `free` Rattle's (a
different heap; nothing would catch it).

## 4. The bindings

Source of the signatures: the export headers in the crate's `.rt` files, parsed by a small lexer
(`bindings.rs`), with the crate's `#[repr(C)]` structs and `pub const` integers; then checked by name
against the linked object's defined symbols, both ways. Reasons: the `.rti`/`.rtc` interfaces are binary,
`rattle shims` covers only `extern "Rust"` imports, and the MIR decoder (`tools/variant-b-llvm/mirdec.py`)
is a prototype outside the tree's tools. The clauses go into each wrapper's rustdoc verbatim. Generated
for the example:

```rust
pub fn parse_numbers(text: &[u8], out: &mut [u32]) -> Parsed {
    super::rattle_runtime::init();
    unsafe { ffi::parse_numbers(text.as_ptr(), text.len(), out.as_mut_ptr(), out.len()) }
}
```

## 5. The tests

`tools/cargo/tests/run.sh WORK [a b c d e]`, each in a copy under WORK:

```sh
. scratch/cargo1/bin/cargo-env.sh; export RATTLE_BUILD_SLOT=/Volumes/StorSSD/rattle/.buildlock-j
tools/cargo/tests/run.sh scratch/cargo1/tests b
tools/cargo/tests/run.sh scratch/cargo1/tests a c d e
```

Outputs (`scratch/cargo1/tests-b.out`, `tests-acde.out`, and the rerun of c and d below):

```
run.sh: PASS b1: cargo build exits 101 with the prover's message
  error: rattle-build: a proof failed, so the build stops. rattle-prove said (.../out/rattle/prove.err):
  error: `parse_numbers` has goals that its tactic doesn't prove
      goal returns-then-not-has_digit-clause-known, line 50 : ⟦result.status ≤ 2⟧ where result = { count = loop-i.count; status = 4; position = loop-i.i; }
      goal returns-then-count-len-clause-known, line 53 : ⟦result.status ≤ 2⟧ where result = { count = loop-i.count; status = 3; position = loop-i.i; }
      ...
run.sh: PASS b2: cargo build exits 101 with the prover's message
  error: `parse_numbers` has goals that its tactic doesn't prove
      goal in_bounds-text, line 47 : loop-i.i < (length args.text.now)
      ...
run.sh: a: cargo build 222 s
run.sh: PASS a: cli-parser 3,10,250
run.sh: PASS a: cargo test (6 tests)
run.sh: PASS a: the proved export's wrapper is a safe fn
run.sh: PASS d: 8 threads on the proved parser
run.sh: PASS d: 8 threads on kit's heap and handles
run.sh: PASS e: a Rust edit rebuilt in 4 s with no build script run (rattle-build.log still 11 commands)
run.sh: PASS e: no edit: Fresh
run.sh: PASS e: a Rattle edit reran the build script in 196 s: rattle-prove: core: proved already (...); selfbuild: ok 3 / 3; ran 3 steps; ...
run.sh: PASS c: tests/boundary (10 tests)
status ExitStatus(unix_wait_status(4)), stderr ""                                       # a raw call before init
status ExitStatus(unix_wait_status(5)), stderr "rattle-build: SIGTRAP: a Rattle stack overflow, or a trap in other code\n"
status ExitStatus(unix_wait_status(4)), stdout "before the call\n", stderr "rattle-build: SIGILL: a Rattle function panicked (Rattle panics abort the process)\n"
run.sh: 0 failed
```

- **(a)** `cargo build --offline` of cli-parser with `.prove(true)`: 222 s cold in a fresh target (clap and
  its dependencies, the parser's proof about 90-150 s at 2 threads, the Rattle steps 1 s, since the store
  had core). `cli-parser 3,10,250` prints the numbers, count and sum; `cli-parser 12,x4` exits 2 with
  `error: byte 3 is neither a digit nor a comma` and a caret. `cargo test`: 3 CLI tests (including
  clap's `--help`) and 3 parser tests (edges, 20,000 texts against a Rust model).
- **(b)** b1 weakens nothing and states a false `ensures` (`status ≤ 2`); b2 changes `<` to `<=` in the loop,
  so `text[i]` could read one byte past the end. Both stop `cargo build` (exit 101) at the theorem, and
  cargo prints the prover's goals, with their lines and what they know.
- **(c)** `kit_checked(9)` panics: the child is killed by SIGILL, its stdout has what Rust flushed before the
  call and nothing after, and stderr has rattle-build's line. A stack overflow: SIGTRAP and its line. A
  raw `ffi` call before `init()`: SIGILL, with no line (the handler comes with `init()`).
- **(d)** 8 Rust threads x 20,000 parses each against the model (cli-parser), and 8 threads x 50 rounds of
  Rattle handles, pushes and 4 KiB Rattle buffers (boundary).
- **(e)** with `rerun-if-changed` on every Rattle source, a Rust-only edit doesn't run the build script
  at all (`cargo build -v`: `Dirty cli-parser ... src/main.rs has changed`, `Compiling cli-parser`, no
  `build-script-build`, 3.0 s); no edit is `Fresh`; an edit of the Rattle crate reruns it, and then
  selfbuild redoes only the parser's 3 steps and rattle-prove only the parser (core "proved already").

Not rerun: after the c/d rerun I fixed only `run.sh`'s argument order (cargo's options went after `--` to
the test harness, which broke c); a, b and e had passed with the old order and were not run again, to keep
the machine quiet at night.

## 6. The proof cache (why M4.3's cache missed, and the patch)

The coordinator's point: use M4.3's cache. A clone (`cp -Rc scratch/m4-3/cache-native scratch/cargo1/prove-cache`,
0.9 s on APFS) with `--source scratch/m4-3/tree/rattle` and the same `rattle` (5da56f7c…) **missed at
core** (`core: interface`, `core: contracts`, ...). The binary and the source tree were the same; the
cause is the third one: `crate_key` hashes every step's words, and the words name the cache's own path
(`--checked-logic $cache/logic-KEY/checked`, the library's `--interface $cache/crates/...`). So a cache
can't be copied or moved. With HEAD's tree as `--source` it misses for the same reason, and also because
the source path is in the logic's key and std changed in P5.2.

I started a cold run first (HEAD's tree) and stopped it after the coordinator's message, in core's theorem
step; nothing of it is used.

`patch.diff` (against b48939b15, `git apply --check` passes; `tools/prove/rattle-prove` claimed with
`claims.py claim --agent CARGO1 --kind file mod:tools/prove/rattle-prove`) adds `--key-cache DIR` /
`RATTLE_PROVE_KEY_CACHE`: the words are hashed with the cache's path replaced by DIR, and the steps still
use the real cache. With `RATTLE_PROVE_KEY_CACHE=scratch/m4-3/cache-native`, the clone hits:

```
rattle-prove: core: proved already (/Volumes/StorSSD/rattle/scratch/cargo1/prove-cache/crates/core-59c01b250716eecd574c)
rattle-prove: parser: interface / contracts / theorem / typing          # about 90 s at 2 threads
```

The patched copy that ran is `scratch/cargo1/prove-driver/rattle-prove` (rattle-build's `RATTLE_PROVE`).
The tree was not changed.

## 7. What is proved against what is trusted

- **The proofs are against M4.3's tree** (`scratch/m4-3/tree/rattle`, `a46483a4d` + rattle-prove), whose
  cache holds core's proofs, **and the build is HEAD's** (`b48939b15`). For this parser that is the same
  thing: it depends on core only, and `diff -rq` finds no difference between the two trees in
  `library/core`, `logic` and `antt`; HEAD's only library changes since are std's (P5.2). A crate on std
  would be proved against the old std until the library is re-proved at HEAD.
- **Proved:** the parser's MIR, `#![total]`: every index (`text[i]`, `out[count]`) in bounds, no overflow
  (`value * 10 + digit`, `count += 1`), no panic, termination (the measure), and the six `ensures`. No
  invariant was needed beyond bounds and lengths, and the default tactic closed every goal.
- **Assumed:** that Rust passes a real slice for each `&[u8]`/`&mut [u32]`; the safe wrapper makes the type
  system ensure that.
- **Trusted:** the arm64 code of the baseline generator (compiled from the same sources, tested, not
  proved; M4.3: the verdict can't write arm64 yet), the hosted runtime and the darwin C half,
  rattle-build (its host crate, the `_main` rename, its bindings, checked by name against the object and
  by type only against the source text), ld, rustc, clap and the Rust code.

## 8. Notes for others

- **BUGS1** (`early`): reproduced here (`e1`: `noimport.linked.o` has only `_main`; `withimport.linked.o`
  has `_add_one`). rattle-build is not affected (its host crate imports `rattle_build_park`). BUGS1's notes
  were not in `tools/arm64-port/BUGS1/` when I finished.
- rattle-build reads `tools/rattle-mac/crates.py`'s `plan` and `keys` commands and `selfbuild.py build`;
  BUGS1 has a claim on `crates.py` and REL1 on `build.sh` (which has uncommitted changes in the tree; my
  e1-e6 experiments ran that working copy). rattle-build doesn't call build.sh.
- Not done: `extern "Rust"` imports inside the Rattle crates (build.sh's shims step), a cdylib, and a proof
  workdir shared between profiles (each OUT_DIR proves its crates again).

## Files

| File | What |
|---|---|
| `tools/cargo/README.md` | the user guide |
| `tools/cargo/rattle-build/` | the helper crate: `lib.rs` (Config, the steps), `bindings.rs` (lexer, parser, generator, symbol check), `macho.rs` (symbols, rename), `runtime.rs` (the generated runtime) |
| `tools/cargo/examples/cli-parser/` | the example: `rattle/parser` (proved), `src/` (clap CLI and safe API), `tests/` |
| `tools/cargo/tests/boundary/` | the boundary tests: `rattle/kit` (unproved), `src/`, `tests/boundary.rs` |
| `tools/cargo/tests/run.sh` | tests a to e |
| `patch.diff` | `rattle-prove --key-cache` |
