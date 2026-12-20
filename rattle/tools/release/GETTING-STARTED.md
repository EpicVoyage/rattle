# Getting started with Rattle on an Apple silicon Mac

This guide installs the native `rattle` for arm64 macOS, builds a first program, calls a Rust crate,
and proves a program. Every command below was run as shown, on an M3 Pro with macOS 26.7, and the output
is the real output (a long line is cut with `…`; the paths are those of that run).

You need:

- an Apple silicon Mac (M1 or newer) with macOS 13 or later; the release is one build for all of them;
- Xcode's command line tools (clang, cc, codesign), and python3;
- a checkout of this repository with the release's `library/` (the commit in the release's `BUILDINFO`,
  or a later one where `library/` is unchanged): `build.sh` and the prover read `library/`, `logic/` and
  the runtime's C half from it, and the library bundle matches only the same library sources. Below,
  `$RATTLE_SRC` is its `rattle/` folder. This run used a `git archive` of `498f528f4` (the release is
  `003d4ebf3`; `library/` is the same) with this change's `tools/release` and `tools/rattle-mac/build.sh`;
- for Rust crates, rustc and cargo (Homebrew's rustc 1.97.1 and rustup's stable cargo 1.96.0 were used;
  Homebrew's cargo does not start on this Mac, and `build.sh` falls back to rustup's, which is the
  `Abort trap: 6` in the output below).

**Disk space.** `build.sh` keeps a content-keyed build store in `$RATTLE_STORE` (default
`~/Library/Caches/rattle-mac`), and the prover keeps its cache in `$RATTLE_PROVE_CACHE` (default
`~/.cache/rattle-prove`). The store is about 30 MB per program like these and grows with every new
compiler and program; the proof cache of the standard library is several GB. On a small internal disk, put
both on a big one:

```sh
export RATTLE_STORE=/Volumes/<big disk>/rattle-store
export RATTLE_PROVE_CACHE=/Volumes/<big disk>/rattle-prove
```

`build.sh` prints the store's path and size at the end of every build.

## 1. Install

`tools/release/install.sh` downloads a release's `rattle-aarch64-macos` and the library bundle
`rattle-lib-aarch64-macos.tar.gz` (with `gh` if it is logged in, else `curl`), checks both against the
release's `SHA256SUMS`, removes macOS's quarantine attribute, checks the signature and `rattle --help`, and
installs `PREFIX/bin/rattle` and `PREFIX/share/rattle/rattle-lib-aarch64-macos/` (default prefix
`~/.local`):

```sh
$RATTLE_SRC/tools/release/install.sh --tag <release tag> [--sha256 <sha256 from the release notes>]
```

Releases are pre-releases for now, and GitHub's "latest" never is one, so give `--tag`
(`gh release list -R punnerud/rattle` lists them). `--from DIR` installs from a folder that already holds
the assets: a downloaded release or `tools/release/build-native.sh`'s `dist/`. That is how it ran here:

```text
$ nice -n 10 /Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/release/install.sh --from /Volumes/Sto…
install.sh: assets from /Volumes/StorSSD/rattle/scratch/rel1/dist
rattle-aarch64-macos: OK
rattle-lib-aarch64-macos.tar.gz: OK
install.sh: installed /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/rattle (sha256 ced78832e9695dd2...)
install.sh: installed the library bundle in /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/share/rattle/ratt…
install.sh: add it to your PATH: export PATH="/Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin:$PATH"
install.sh: tools/rattle-mac/build.sh keeps its build cache in $RATTLE_STORE (default ~/Library/Caches/rattle-m…
[exit 0]
```

The bundle holds `core`, `os`, `access`, `global`, `alloc`, `heap` and `std`, compiled by this same
`rattle` (interface, codegen interface and object of each), and the runtime's C half: 7.6 MB. `build.sh`
finds it beside `bin/` and copies it into the store, so the standard library is not compiled again. Here
hello's first build took 9 to 11 s with the bundle and 138 s without it (521 s in a busier run), and the
program was the same, byte for byte. `RATTLE_LIB=none` (or `--lib none`) turns it off.

With Homebrew: `tools/release/rattle.rb` is a draft formula for a tap of your own (not published).

## 2. Hello, world

A program is a `.crates` file: one line per crate, `NAME ROOT DEPENDENCIES...`. The library's crates
(`std` and those below it) are added when named.

```text
$ mkdir -p hello/src && cd hello && printf '%s\n' 'fn main() -> u8 {' '    println!("Hello, world!");' '    0' …
fn main() -> u8 {
    println!("Hello, world!");
    0
}
hello src/main.rt std
[exit 0]
```

```text
$ cd hello && time nice -n 10 /Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/rattle-mac/build.sh h…
rattle-mac: rattle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/rattle (sha256 ced78832e9695dd2), stor…
rattle-mac: program hello: 8 Rattle crates, 0 Rust, 0 C
rattle-mac: library bundle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/../share/rattle/rattle-lib-aar…
ok 8 / 8; ran 3 steps; adopted 0 crates from selfbuild-2; linked: None
rattle-mac: phase rattle 4.4 s (selfbuild exit 0)
rattle-mac: phase link 4.0 s
rattle-mac: phase mac-link 0.2 s (cc); built /Volumes/StorSSD/rattle/scratch/rel1/guide/work/hello/hello in 11.…
rattle-mac: store /Volumes/StorSSD/rattle/scratch/rel1/guide/rattle-store/store-ced78832e969:  27M (set RATTLE_…

real	0m11.703s
user	0m9.269s
sys	0m1.873s
Hello, world!
[exit 0]
```

The phases are: `rattle` compiles each crate into the store (here only `hello`: the library came from the
bundle); `link` links them into a Mach-O object; `mac-link` links that with the runtime's C half by `cc`
and checks the signature. `--self-link` uses `rattle link --executable` instead of `cc` (here: built in 2.1 s, the same output).
`tools/rattle-mac/README.md` has the rest of `build.sh`'s options (`--help` lists them).

## 3. Calling a Rust crate

A crate line `NAME rust:PATH/Cargo.toml` is a Rust crate, built by `cargo build --offline`. The Rattle side
declares what it calls in an `extern "Rust"` block, with `#[rust_path]` naming the Rust crate. Here
`adler2` from crates.io (already in `~/.cargo/registry`, as `--offline` needs). The command copies
`main.rt` from an earlier folder; `cat` shows it:

```text
$ mkdir -p adler/src && cp /Volumes/StorSSD/rattle/scratch/rel1/gs/adler/src/main.rt adler/src/ && cd adler && …
#[rust_path = "adler2"]
extern "Rust" {
    fn adler32_slice(data: &[u8]) -> u32;
}

fn main() -> u8 {
    let checksum = adler32_slice(b"Wikipedia");
    println!("adler32(\"Wikipedia\") = {:08x}", checksum);
    0
}
adler2 rust:~/.cargo/registry/src/index.crates.io-1949cf8c6b5b557f/adler2-2.0.1/Cargo.toml
adler  src/main.rt std adler2
[exit 0]
```

```text
$ cd adler && nice -n 10 /Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/rattle-mac/build.sh adler.…
rattle-mac: rattle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/rattle (sha256 ced78832e9695dd2), stor…
rattle-mac: program adler: 8 Rattle crates, 1 Rust, 0 C
rattle-mac: rustc 1.97.1 (8bab26f4f 2026-07-14) (Homebrew) (LLVM version: 22.1.8)
rattle-mac: library bundle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/../share/rattle/rattle-lib-aar…
ok 8 / 8; ran 3 steps; adopted 0 crates from selfbuild-2; linked: None
rattle-mac: phase rattle 4.1 s (selfbuild exit 0)
rattle-mac: phase shims 5.0 s (adler)
/Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/rattle-mac/build.sh: line 258: 10501 Abort trap: 6 …
/Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/rattle-mac/build.sh: line 258: 10502 Abort trap: 6 …
rattle-mac: cargo ~/.rustup/toolchains/stable-aarch64-apple-darwin/bin/cargo (cargo 1.96.0 (30a34…
rattle-mac: cargo: --extern adler2=/Volumes/StorSSD/rattle/scratch/rel1/guide/work/adler/adler.build/cargo/targ…
rattle-mac: phase rust 1.8 s (7163816 bytes; native libs -lSystem -lc -lm)
rattle-mac: phase link 3.7 s
rattle-mac: phase mac-link 0.3 s (cc); built /Volumes/StorSSD/rattle/scratch/rel1/guide/work/adler/adler in 17.…
rattle-mac: store /Volumes/StorSSD/rattle/scratch/rel1/guide/rattle-store/store-ced78832e969:  27M (set RATTLE_…
adler32("Wikipedia") = 11e60398
[exit 0]
```

`rattle shims` writes the glue for the `extern "Rust"` block, cargo builds `adler2`, and both are linked
into the program. If Homebrew's `cargo` does not start, `build.sh` finds rustup's (as here).

## 4. Proving a program

`--prove` runs the proof driver, `tools/prove/rattle-prove`, over the program's Rattle crates before the
build: for each crate it checks the contracts and proofs, and then a verdict over the whole program. A
crate's folder holds `src/`, and `specs/`, `lemmas/` and `proofs/` beside it. The example is
`tools/arm64-port/M4.3/crates`: a library with a contract, and a program that calls it within it. Its
proofs are in `mylib/proofs/Lib.antt`.

**At this release, a program that uses `std` cannot be proved for aarch64-macos.** `std`'s Darwin layer,
`library/std/src/sys/darwin.rt`, declares libSystem's functions with no contract, and the prover refuses
them (15 errors, after about 50 minutes). So this example depends on `core` only, as rattle-build's Cargo
example does:

```text
$ mkdir -p proved && cp -R /Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/arm64-port/M4.3/crates/m…
//! A contracted library crate.
#![total]
pub fn next(n: u8) -> u8 requires { n < 42 } ensures { result ≤ 42 } { n + 1 }
//! The program: it calls mylib within its contract.
#![total]
fn main() -> u8 { mylib::next(41) }
mylib mylib/src/lib.rt core
app   app/src/main.rt core mylib
[exit 0]
```

The first `--prove` also proves the library crates the program needs, and the checked logic, once, into
`$RATTLE_PROVE_CACHE`. Here, with `RATTLE_PROVE_ARGS="--threads 4"` (the default is a thread per core),
that took 32 minutes (`phase prove 1944.5 s`) for the logic and core, and 3.5 GB of cache:

```text
$ cd proved && time nice -n 10 /Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/rattle-mac/build.sh …
rattle-mac: rattle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/rattle (sha256 ced78832e9695dd2), stor…
rattle-mac: program app: 3 Rattle crates, 0 Rust, 0 C
rattle-mac: phase prove 1944.5 s (/Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/prove/rattle-prov…
rattle-mac: library bundle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/../share/rattle/rattle-lib-aar…
ok 3 / 3; ran 6 steps; adopted 0 crates from selfbuild-2; linked: None
rattle-mac: phase rattle 5.2 s (selfbuild exit 0)
rattle-mac: phase link 0.6 s
rattle-mac: phase mac-link 0.3 s (cc); built /Volumes/StorSSD/rattle/scratch/rel1/guide/work/proved/next in 195…
rattle-mac: store /Volumes/StorSSD/rattle/scratch/rel1/guide/rattle-store/store-ced78832e969:  27M (set RATTLE_…

real	32m33.966s
user	100m46.309s
sys	1m39.874s
next exit 42
[exit 0]
```

After that, a proved build only proves the program's own crates:

```text
$ cd proved && time nice -n 10 /Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/rattle-mac/build.sh …
rattle-mac: rattle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/rattle (sha256 ced78832e9695dd2), stor…
rattle-mac: program app: 3 Rattle crates, 0 Rust, 0 C
rattle-mac: phase prove 11.1 s (/Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/prove/rattle-prove …
rattle-mac: library bundle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/../share/rattle/rattle-lib-aar…
ok 3 / 3; ran 0 steps; adopted 0 crates from selfbuild-2; linked: None
rattle-mac: phase rattle 0.5 s (selfbuild exit 0)
rattle-mac: phase link 0.4 s
rattle-mac: phase mac-link 0.1 s (cc); built /Volumes/StorSSD/rattle/scratch/rel1/guide/work/proved/next in 14.…
rattle-mac: store /Volumes/StorSSD/rattle/scratch/rel1/guide/rattle-store/store-ced78832e969:  27M (set RATTLE_…

real	0m15.098s
user	0m7.944s
sys	0m7.905s
next exit 42
[exit 0]
```

A call outside the contract is refused, and nothing is built (`build.sh` exits 5):

```text
$ cd proved && sed -i '' 's/next(41)/next(42)/' app/src/main.rt && cat app/src/main.rt && nice -n 10 /Volumes/S…
//! The program: it calls mylib within its contract.
#![total]
fn main() -> u8 { mylib::next(42) }
rattle-mac: rattle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/rattle (sha256 ced78832e9695dd2), stor…
rattle-mac: program app: 3 Rattle crates, 0 Rust, 0 C
rattle-mac: phase prove 26.8 s (/Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/prove/rattle-prove …
rattle-prove: rattle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/rattle (sha256 ced78832e9695dd2), so…
rattle-prove: core: proved already (/Volumes/StorSSD/rattle/scratch/rel1/guide/rattle-prove/crates/core-d91876c…
rattle-prove: mylib: interface
rattle-prove: mylib: contracts
rattle-prove: mylib: theorem
rattle-prove: mylib: typing
rattle-prove: app: interface
rattle-prove: app: contracts
rattle-prove: app: theorem
error: change the statement, or bring in a hypothesis that rules out the values shown — `grind_qf`: the goal do…
 --> /Volumes/StorSSD/rattle/scratch/rel1/guide/work/proved/app/proofs/Lib.antt:5:28
  |
5 | main-next-requires known = grind_qf
  |                            ^^^^^^^^
      The hypotheses hold, and the goal fails, where it asks for `next-requires-as-written {𝓁} record {} known.…
      (to paste this, add: from Rattle.mylib.contracts use next-requires-as-written)

found 1 error
rattle-prove: the theorem step of app failed (exit 1)
build.sh exit 5
ls: next2: No such file or directory
[exit 1]
```

With `std`, the same program (its crates listing `std`) gets this far. This was an earlier run, with the
repository's tree (the same `library/`) and another prefix:

```text
$ cat prove.crates
mylib mylib/src/lib.rt std
app   app/src/main.rt std mylib
$ build.sh prove.crates -o app --prove   # the cold run, RATTLE_PROVE_ARGS="--threads 4"
rattle-mac: rattle /Volumes/StorSSD/rattle/scratch/rel1/prefix/bin/rattle (sha256 ced78832e9695dd2), store /Vol…
rattle-mac: program app: 9 Rattle crates, 0 Rust, 0 C
rattle-mac: phase prove 3014.4 s (/Volumes/StorSSD/rattle/rattle/tools/prove/rattle-prove exit 1; /Volumes/Stor…
error: a proved function uses `std::sys::darwin::stat`, which is foreign and unsafe
  --> /Volumes/StorSSD/rattle/rattle/library/std/src/sys/darwin.rt:53:5
   |
53 |     pub(crate) fn stat(path: *const u8, status: *mut Stat) -> i32;
   |     ^
    declare it in a `.rt` file, with a `requires` that says when it may be called
    mark it `safe` only if it is safe at any arguments, since proofs then assume that

…  (14 more, one for each libSystem function of std::sys::darwin)
found 15 errors
rattle-prove: the theorem step of std failed (exit 1)
build.sh exit 5
```

`RATTLE_PROVE_ARGS` passes options to `rattle-prove` (for example `--threads 4`). The cache is
specific to one `rattle` binary and one source folder: its keys hold the compiler's sha256 and the
absolute paths of the sources. A copied cache (`cp -Rc`) hits only with `--key-cache OLD` (or
`RATTLE_PROVE_KEY_CACHE=OLD`), where OLD is where it was made.

## 5. Rattle inside a Cargo project

An ordinary Rust project can keep Cargo and crates.io and write only some crates in Rattle, proved or
not: `tools/cargo/rattle-build` is a build-dependency that compiles (and with `.prove(true)` proves) them
from `build.rs` and generates safe Rust bindings. The guide is [tools/cargo/README.md](../cargo/README.md),
and its example is [tools/cargo/examples/cli-parser](../cargo/examples/cli-parser).

Here is the example, copied and built as a user would, with the `rattle` and the caches above:

```text
$ cp -R $RATTLE_SRC/tools/cargo/examples/cli-parser . && cd cli-parser && sed -i "" "s#\"../../rattle-build\"#\…
fn main() {
    rattle_build::Config::new()
        .crate_("parser", "rattle/parser/src/lib.rt")
        .prove(true)
        .compile();
}
[build-dependencies]
rattle-build = { path = "/Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/cargo/rattle-build" }
[exit 0]
```

```text
$ cd cli-parser && time RUSTC=/opt/homebrew/bin/rustc nice -n 10 ~/.rustup/toolchains/stable-aarch64-apple-darw…
   Compiling clap_derive v4.6.1
   Compiling clap v4.6.1
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 1m 28s

real	1m28.286s
user	2m0.381s
sys	0m13.326s
numbers: [3, 10, 250]
count: 3
sum: 263
[exit 0]
```


## 6. What is proved, and what is trusted

What a proof gives you, for a program built with `--prove`:

- every Rattle crate of the program, and the library crates it uses, meets its contracts (`requires`,
  `ensures`), and its MIR, the compiler's intermediate form, has no undefined behaviour (memory safety
  included, and no arithmetic overflow), also in `unsafe` code;
- every call is checked against the callee's contract, across crates, and the verdict holds for the
  whole program's MIR (section 4 shows a refused call).

What you trust, and is not proved:

- **AnTT**, the checker that checks the proofs (its Rust implementation), and the `rattle` binary itself,
  which links AnTT and is built without checking proofs. This release was built from a clean
  `git archive` of the commit in `BUILDINFO`, by the stage 2 compiler named there
  (`tools/release/build-native.sh`, with its inputs' sha256 in `BUILDINFO`).
- **The front end**, which turns source into MIR: it is proved memory safe, but trusted to be correct.
- **The arm64 code generator.** For x86-64 Linux, the backend's theorem carries the proof down to the
  executable. For aarch64-macos, the verdict checks the MIR and then the executable is compiled from the same
  sources by the baseline arm64 generator (`object --baseline`, `link`), which is tested (byte-identical
  results, the test suites, `tests/rattle-mac/run.sh`) but not proved.
- **The rest of the platform**: the runtime's C half (`compiler/backend/runtime/darwin/shim.c`, `threads.c`),
  clang, `cc`/`ld`, libSystem and the macOS kernel.
- **Foreign code**: Rust and C crates are never proved. What the Rattle side assumes about an
  `extern "Rust"` or `extern "C"` function is an axiom.
- **The library bundle** is prebuilt objects. They are selfbuild's own store entries, keyed by the
  `rattle`'s sha256 and the library's sources, so a bundle from another `rattle` is not used; to not trust
  it, build with `RATTLE_LIB=none`, which gives the same program, byte for byte.

Without `--prove`, nothing is proved, and an unproved Rattle crate checks no index and no overflow at run
time: the compiled code relies on the proof. A proved program can still stop when it runs out of stack or
heap. The repository's [threat model](../../docs/THREAT_MODEL.md) lists the trusted base and the known holes.
