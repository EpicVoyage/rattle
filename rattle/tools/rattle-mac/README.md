# rattle-mac: build Rattle programs on an arm64 Mac, with Rust crates as a fallback

`build.sh` builds a Rattle program into a native arm64 macOS executable with one command. Where Rattle
can't do something yet, a crate may be Rust instead: the Rattle code calls it through `extern "Rust"`
(or C through `extern "C"`). Nothing needs Bazel, Docker or Rosetta.

## Install

1. **The native `rattle`** (one binary, Apple M1 and newer, macOS 13 or later), from the release
   `rattle-native-aarch64-macos-2026-12-19`:

   ```sh
   gh release download rattle-native-aarch64-macos-2026-12-19 --repo punnerud/rattle
   shasum -a 256 -c SHA256SUMS && chmod +x rattle-aarch64-macos
   mkdir -p ~/bin && mv rattle-aarch64-macos ~/bin/rattle     # or set RATTLE_BIN=/path/to/it
   ```

   (Downloaded with a browser? Run `xattr -d com.apple.quarantine rattle-aarch64-macos` first.)

2. **Rust, only if a crate is Rust:** `brew install rust` (this was tested with rustc 1.97.1, LLVM 22.1.8).
   A `rust:Cargo.toml` line also needs a working `cargo`. If Homebrew's cargo does not start (on the
   test machine it failed with `Library not loaded: libllhttp.9.4.dylib`, a broken libgit2 bottle),
   build.sh uses rustup's stable cargo, or set `CARGO=`. The crates themselves are always compiled by the
   `RUSTC` that build.sh reports (default `/opt/homebrew/bin/rustc`).

3. **This source tree** (for `library/`, the runtime's C half and `selfbuild.py`), and Xcode's command
   line tools (`xcode-select --install`: clang, cc, codesign).

## A crates file

One crate per line, dependencies first: `NAME ROOT [DEPENDENCY...]`. Paths are relative to the file, and
`~/` is your home folder. `core`, `std` and the rest of `library/` need no line. The last Rattle crate
is the program.

```
# app.crates
adler2   rust:~/.cargo/registry/src/index.crates.io-1949cf8c6b5b557f/adler2-2.0.1/Cargo.toml
glue     rust:glue.rs edition=2024 adler2     # a one-file Rust crate; it may use the Cargo crates
fast     c:fast.c cflag=-O3                   # C files, for extern "C"
mylib    mylib/src/lib.rt std
app      app/src/main.rt std mylib adler2
```

| Line | What build.sh does with it |
|---|---|
| `NAME path/to/root.rt DEPS...` | A Rattle crate (`.rt`, or a dialect `.rs` crate). `rattle interface`, `codegen-interface` and `object --baseline`, `--target aarch64-macos`. |
| `NAME rust:FILE.rs [edition=YEAR] [RUST DEPS...]` | `rustc --crate-type rlib` (edition 2024 unless given). |
| `NAME rust:DIR/Cargo.toml [features=A,B] [no-default-features]` | `cargo build --offline --release --lib`, from a carrier package in the work folder, so nothing is written beside the package (not even a `Cargo.lock`). Its dependencies must already be in `~/.cargo/registry`. |
| `NAME c:FILE.c [FILE.c...] [cflag=FLAG...]` | `clang -arch arm64 -O2 -c`. |

In the Rattle code, `NAME` is what `rust_path` names:

```rust
#[rust_path = "adler2"]
extern "Rust" {
    fn adler32_slice(data: &[u8]) -> u32;
}
```

An import's parameters are scalars, opaque types (`type T: Drop;`), `&`/`&mut` of those, slices of scalars
and `&str` (see `compiler/backend/abi/ffi/README.md#rust`). For a generic or richer Rust API, write a
small `rust:glue.rs` crate that wraps it; `tests/rattle-mac/zlib/` does that for miniz_oxide.

## Commands

```sh
tools/rattle-mac/build.sh app.crates -o app                    # build
tools/rattle-mac/build.sh app.crates -o app --jobs 4           # more processes (default 2)
tools/rattle-mac/build.sh app.crates -o app --check-with-rustc # also build the program with rustc, run both, compare
tools/rattle-mac/build.sh app.crates -o app --self-link        # P5.1's own Mach-O writer instead of cc (see below)
tools/rattle-mac/build.sh app.crates -o app --prove            # first M4.3's proofs (see below)
tests/rattle-mac/run.sh /tmp/rattle-mac-tests                  # the examples, with expected outputs
```

Other options: `--store DIR` (the Rattle step cache, default `~/Library/Caches/rattle-mac/store-<rattle>`),
`--work DIR` (default `OUT.build`), `--library DIR`, `--axiom PATH`, `--link-option "--stack-size N"`,
`--slot DIR` (a lock folder to hold while Rattle steps run). `build.sh --help` lists them.

What runs, in order: selfbuild.py (`tools/arm64-port/W6.3`) runs the Rattle steps with your `rattle` into
the store, content-keyed, so the library is built once (about 10 to 20 minutes the first time) and each
later build redoes only the crates that changed. Then `rattle shims` for each crate with an `extern "Rust"`
block, rustc and cargo for the Rust crates, one staticlib (`librattle_foreign.a`) of every crate's shims,
`rattle link --unproved`, and `cc -arch arm64` with the runtime's C half (`shim.o`, `threads.o`) and the
staticlib. The result passes `codesign -v`.

`--o3` is refused: the port's O3 and quick generators still write x86-64, so on the Mac every object is
`--baseline`.

**`--self-link`** links with Rattle's own Mach-O writer (P5.1) instead of `cc`: no cc, ld or codesign runs. If
your `rattle` has `link --executable`, build.sh uses it; the release of 2026-12-19 predates P5.1 and does not,
so then `MACHO_EXEC` must name P5.1's writer driver (`macho-exec OUT OBJECT...`). The writer takes relocatable
objects, not archives, so build.sh hands it every member of the staticlib, after removing the LLVM bitcode that
rustc embeds (`__LLVM` sections, which the writer refuses) with `llvm-objcopy` (Homebrew's `llvm`, or
`OBJCOPY=`). Limits, measured in `tools/arm64-port/M-RUSTFB/README.md`: the writer drops unwind tables, so a
Rust panic that unwinds aborts the program (`catch_unwind` cannot work); every import is bound to libSystem;
there is no dead stripping, so executables are about 0.8 MB larger, and the link takes about 40 s instead of
1 s. `cc` stays the default.

**`--check-with-rustc`** is a differential test for a dialect crate (Rust that Rattle compiles): it also
builds the program crate with rustc (after deleting `#![dialect(Rust)]` and wrapping `fn main() -> u8`),
runs both in fresh folders, and compares the exit status and stdout. Exit 3 if they differ, 4 if rustc
refuses the crate. Only a program crate over the standard library is checked.

**`--prove`** first runs M4.3's `rattle-prove` over your Rattle crates (`tools/prove/rattle-prove` once M4.3
lands, or `RATTLE_PROVE=`; extra words such as `--cache DIR` in `RATTLE_PROVE_ARGS`), and stops with exit 5 if
a proof fails. The Rust and C crates are not given to it. The executable is still the one build.sh links. Until
M4.3 lands, `--prove` stops with exit 5 and says so; `rattle-prove` does not yet handle foreign code, so a
program whose own crate has `extern "Rust"` can't be proved this way yet (its libraries can).

## What is proved and what is trusted

- **Rattle crates keep their proofs.** A proof is about a crate's MIR. `--prove` checks those proofs; the
  build itself is `--unproved`, as every build of the arm64 port is today.
- **Rust crates are trusted, unproved code**, exactly like `rust_deps` under Bazel. rustc checks that each
  import's name and types match the Rust item (the shims fail to compile otherwise), but nothing checks what
  the Rust code does. A proof that calls into Rust takes the import's contract as an axiom (`--axiom`).
  "Falling back to Rust" is a build fallback, not a proof fallback.
- **C files** are trusted in the same way.
- **The machine code is trusted too.** The arm64 baseline generator, `cc`/ld, rustc and LLVM have no proof
  (Rattle's backend proofs are about x86-64). `--check-with-rustc` is a test, not a proof.
