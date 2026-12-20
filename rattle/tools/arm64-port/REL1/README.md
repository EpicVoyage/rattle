# REL1: a reproducible release of the native rattle for Apple silicon, and a way to install it

Goal: one script that builds the full native `rattle` for arm64 macOS from a clean `git archive` of a
commit, with a fast rebuild; a release candidate from `003d4ebf3` that passes the checks; an installer, a
Homebrew formula draft and a getting-started guide.

Result:

- **`tools/release/build-native.sh`** builds `dist/rattle-aarch64-macos`, the library bundle
  `dist/rattle-lib-aarch64-macos.tar.gz`, `SHA256SUMS` and `BUILDINFO`. A rebuild of the same commit with the
  caches warm takes **452 s**, of which the binary is **120 s** (tree 49 s, generate 53 s, then 18 s) and
  the bundle 324 s. The image (Rust/LTO) step is **0.8 s** from its cache and the final link a plain
  **`cc` of 1.4 s**, where M4.2's image step took 4723 s.
- **The release candidate** (`003d4ebf3`, rc2) is `scratch/rel1/dist/`:
  `rattle-aarch64-macos` 117,257,480 bytes, sha256 `ced78832e9695dd2bf0f06a61591fe10f98c856f0705b646e42a20031a47af28`;
  `rattle-lib-aarch64-macos.tar.gz` 7,606,405 bytes, sha256 `db6cc5be3a4081c0f70cf625028f288e5ebcae7ec4aaf2f32eaab5e66866def1`.
  It passes every check asked for: `--help`; smoke-core (interface, codegen-interface and `object --baseline`
  of core byte-identical to the bootstrap compiler's, masked); `link --executable` of hello; P5.2's io,
  time and files (identical to P5.2's results); `tests/rattle-mac/run.sh` 9/9; the M1 baseline (isa-check OK).
- **The library bundle** makes hello's first build **9.3 s instead of 138.2 s**, and the program is
  byte-identical either way.
- **`tools/release/install.sh`** (tested from a folder, and with gh and curl against the existing release
  `rattle-native-aarch64-macos-2026-12-19`), **`tools/release/rattle.rb`** (a draft, filled with rc2's sha256
  values, not published), **`tools/release/GETTING-STARTED.md`** (every command run, real output).

Everything ran natively on 2026-12-20 on the M3 Pro (macOS 26.7.2), under build slot h (the image's
Cargo under slot i), `nice -n 10`. Scratch: `/Volumes/StorSSD/rattle/scratch/rel1/`. No git state was
changed; nothing was pushed or released.

## Files

| File | What |
|---|---|
| `tools/release/build-native.sh` | the release build (`--help` in its header) |
| `tools/release/pack-lib.py` | packs the library bundle from selfbuild's store, deterministically |
| `tools/release/install.sh` | downloads (gh or curl) or takes `--from DIR`, checks sha256, removes the quarantine attribute, installs `PREFIX/bin/rattle` and `PREFIX/share/rattle/rattle-lib-aarch64-macos/` |
| `tools/release/rattle.rb` | Homebrew formula draft (binary + bundle as a resource); `@TAG@`/`@VERSION@` left to fill |
| `tools/release/GETTING-STARTED.md` | install, hello, a Rust crate, `--prove`, Cargo projects, what is proved and trusted |
| `tools/rattle-mac/build.sh` (claimed, `rel1-lib-bundle`) | `--lib`/`RATTLE_LIB` (default: the bundle beside `RATTLE_BIN`), `RATTLE_STORE`, prints the store and its size at the end |

## How to build a release

```sh
R=/Volumes/StorSSD/rattle/scratch/rel1
nice -n 10 tools/release/build-native.sh --work $R/rc2 --compiler $R/stage1/bootstrap --commit 003d4ebf3 \
  --cache $R/cache --antt $R/tools/antt \
  --slot /Volumes/StorSSD/rattle/.buildlock-h --cargo-slot /Volumes/StorSSD/rattle/.buildlock-i
# first time only, to start the Cargo cache from M4.2's warm dir (cloned with cp -c, never written):
#   --seed-cargo /Volumes/StorSSD/rattle/scratch/m4-2/tree/rattle/build/cargo --seed-commit 67451c706
```

- `$R/stage1/bootstrap` is a copy of W8.1's stage 2 (sha256 `ed04ae30…d891`).
- `$R/tools/antt` is a copy of the repo's `build/cargo-mac/release/antt` (sha256 `b1b5b125…f844`). Without
  `--antt`, the script builds antt from the archive into `CACHE/antt/TREE`. That path was started but not run
  to completion: I stopped it at antt-tactics to free the slot for rc1.
- The default cache is `~/Library/Caches/rattle-release`. It needs about 1.8 GB here: store 270 MB,
  cargo 1.4 GB, image 65 MB, lib-store 27 MB.

## The image step: what it depends on, and why it is cached

P4.3's `link-image.sh` ran Cargo's `rustc --bin image` with fat LTO and codegen-units 1, and passed
`rattle.o`, `shim.o` and `threads.o` as `-Clink-arg`. A new `rattle.o` is a new rustc argument, so every
release recompiled and re-LTO'd the whole bin (M4.2: 4723 s), although nothing on the Rust side changed.

What each side needs from the other:

- `rattle.o` (69 MB, the 210 crates linked by `rattle link --unproved`) has 158 undefined symbols:
  141 `_rattle_shim_*` (the Rust side), the C half's `_rattle_darwin_*` and `_rattle_linux_call`, libSystem
  (`pthread_*`, `mprotect`, `exit`) and `__mh_execute_header`.
- The Rust side is antt, the facade, `bootstrap/image`'s allocator and `main.rs`, and `antt.shims` (written by
  `rattle shims` of `compiler/antt`, from the CLI's `extern "Rust"` declarations). It uses only libSystem.
  It never reads `rattle.o`, and its only input that the compiler sources affect is the shims.

So the Rust side is a **staticlib**, `rattle-image` (main.rs without `#![no_main]`, fat LTO, cgu 1,
the RUSTFLAGS of `bazel/rust.bzl`), built in a generated workspace and kept in `CACHE/image/KEY`:

- `KEY = sha256(src_key, sha256(antt.shims))`;
- `src_key = sha256(layout "rel1-image-1", the git trees of antt, compiler/antt-facade, bootstrap/image and
  bazel/rust.bzl, rustc -vV, cargo -V)`.

The final link is then

```
cc -arch arm64 -mmacosx-version-min=13.0 -o rattle rattle.o shim.o threads.o librattle_image.a \
  -liconv -lc -lm -Wl,-dead_strip -Wl,-S
```

`-Wl,-S` drops the debug map as Cargo's `strip = "debuginfo"` does. Without it the binary was
119,667,544 bytes, with 149,301 stabs. The same inputs and the same output file name give the same bytes:
I relinked rc2's command into another folder and `cmp` found no difference. The adhoc signature's
identifier is the file's name, so a different name gives a different UUID and signature.

Cargo's freshness checks are by mtime and path, so the script copies the sources into the workspace once
per `src_key` and sets their mtimes to 2000-01-01. The workspace sits at `TARGET/image-mac`, where
`link-image.sh` put it: Cargo stores a build script's `rerun-if-changed` paths relative to the target dir
when they are below it. Seeded from M4.2's target dir, 22 of the 23 path crates and every registry crate
stayed Fresh. **antt-elab rebuilds once per cache location**, because its build script prints *absolute*
`rerun-if-changed` paths ("the rerun-if-changed instructions changed"). Its `ANTT_SOURCE_STAMP`
(`3ad1e3d9…`) was the same as in M4.2's run, which confirms the sources are the same.

The image step of rc1 took 1790.3 s (Cargo: 29m 45s, 1269 s user, max RSS 10.4 GB). The timestamps split it:

- antt-elab took about 24 min (01:16:45 to 01:40:57), with antt-facade alongside;
- the LTO'd staticlib took **5.6 min** (01:40:57 to 01:46:31): 68,266,096 bytes,
  native-static-libs `-liconv -lSystem -lc -lm`.

When the image needs rebuilding:

| What changed | Cost |
|---|---|
| a Rattle source that leaves the shims alone (the usual case) | nothing: the image is cached |
| the shims (the CLI's `extern "Rust"` set) | the facade and the staticlib (rc1's timestamps: about 7 + 6 min) |
| antt or the toolchain | a new `src_key`, with a warm Cargo dir only per location (see above) |

`6daf02fe7` (SPEED1, after this work) changes `antt/kernels/proved/store/src/raw.rs`, so its first build
gets a new `src_key`.

### Did fat LTO across the boundary matter?

**No: it cannot happen, so the split loses nothing.** `rattle.o` is machine code from Rattle's own
backend, not LLVM bitcode, so rustc's LTO never saw into it, in M4.2's bin either. It only resolved
symbols, as `ld` does now. Fat LTO over the whole Rust side is kept: the staticlib is one LTO unit.

Size against M4.2's binary (114,164,160 bytes, sha256 `5da56f7c…8e5b`):

| | M4.2 | rc2 | Δ |
|---|---|---|---|
| file | 114,164,160 | 117,257,480 | +3,093,320 (+2.7 %) |
| `__TEXT,__text` | 86,915,128 | 87,118,008 | +202,880 (+0.2 %) |
| `__LINKEDIT` | 19,202,048 | 22,102,016 | +2,899,968 |
| symbols / their string table | 260,486 / 13,851,472 | 260,564 / 16,752,920 | |

The code is within 0.2 %. M4.2's `rattle.o` came from an older commit (`67451c706`, 214,004 symbols
against 214,514), so some difference is expected. The rest is `__LINKEDIT`, the string table of the
same symbols: the names add up to the same length in both binaries (16.49 M characters), so the
difference is how ld packs the table, not what it holds. The other format difference is the deployment
target. rustc linked M4.2's with the older `LC_DYLD_INFO` and `dyld_stub_binder`; this one uses chained
fixups, for macOS 13.

Core's interface step, both binaries interleaved, `time-interface.sh`:

| run | M4.2 `5da56f7c` | rc2 `ced78832` |
|---|---|---|
| 4 rounds on the E-cores (`taskpolicy -b`), wall s | 129.3, 126.7, 130.9, 130.4: **mean 129.3** | 132.8, 125.8, 131.2, 128.1: **mean 129.5** |
| 5 earlier rounds, scheduler's choice of cores, wall s | 76.6 (first, cold), 25.3, 17.1, 19.7, 19.3 | 38.1 (first), 19.0, 52.9, 18.1, 35.0 |
| max RSS | 183 MB | 182 MB |

The step takes the same time with both binaries: the E-core rounds are 0.1 % apart. The earlier rounds
were left to the scheduler, and quiet.sh moves processes to the E-cores at its own moment, so they say
little; their best times are 17.1 s and 18.1 s. Both binaries write the same interface after masking the
version line.

## Release candidate times

rc1 is the first build of `003d4ebf3` with the new layout: the store was warm, and Cargo was seeded from
M4.2. rc2 is a rebuild of the same commit after the cc line was changed to add `-S`. rc3 is a rebuild of
`498f528f4`, where the compiler changes (`cli/src/messages.rt`) and the shims do not.

| step | rc1 | rc2 | rc3 (`498f528f4`) |
|---|---|---|---|
| tree (git archive, crate graph) | 160.2 | 48.7 | 39.4 |
| generate | 85.5 | 52.9 | 63.5 |
| rattle (selfbuild, 210 crates) | 6.3 (cold: 572.4 s, 630 steps) | 2.8 | 32 s of work (2 crates, 6 steps), after 2827 s waiting for the slot |
| shims | 268.5 (waiting for the slot) | 6.3 | 1054.0 (waiting for the slot) |
| image | 1790.3 (built) | 0.8 (cached) | **1.0 (cached)** |
| link (rattle.o) | 204.7 | 3.5 | 112.4: link 56.4 s, after 52 s waiting |
| c | 3.3 | 1.8 | 1.8 |
| cc | 2.1 | 1.4 | 1.3 |
| check | 2.1 | 1.6 | 1.4 |
| bundle | 300.4 | 324.2 | 219.3 |
| total | 2835 s | 452 s | 4359 s, about 430 s of it work |

rc3 waited for slot h behind my cold proof run and the timing rounds; the work itself is from
selfbuild's log. `498f528f4` recompiled only `compiler_source` and `cli`. Its shims were the same, so its
image was rc2's. Its binary is 117,257,480 bytes, sha256 `b4ec89b8…0038`, with rattle.o `3e55fccf…`; the
bundle is `8f1a510e…`. `b48939b15` changes only tools/prove and M4.3, so its binary should be rc2's. I
did not build it.

`rattle.o` was the same in rc1 and rc2 (sha256 `c8a49b5e…`), and so was `antt.shims` (`76df0453…`, 70,667
bytes). The shims were also identical to M4.2's.

## Checks of the release candidate (rc2, sha256 `ced78832…`)

| Check | Result |
|---|---|
| `--help` | exit 0, 148 lines. It is M4.2's help plus the new `link` options `--executable` and `--native-object` (P5.1) |
| codesign -v | ok (ad hoc) |
| smoke-core (`M=rc2 tools/smoke-core.sh`) | interface: exit 0, 187 s, 1,107,265 bytes, same; codegen-interface: exit 0, 256 s, 517,518 bytes, same; object --baseline: exit 0, 228 s, 13,566,419 bytes, same. All against the bootstrap compiler's, masked (`rattle 5e3b42218c71695b`) |
| `link --executable` on hello (`build.sh --self-link`) | "phase mac-link 0.7 s (rattle link --executable)", built in 2.1 s; prints `Hello, world!`, exit 0; loads only libSystem; signed ad hoc. M4.2's binary: `error: unknown option --executable` |
| P5.2's io, time, files (with build.sh, stdin `one\ntwo\nthree\n`) | io: exit 7, 4 lines; time: exit 0, 5 lines; files: exit 0, 15 lines. All three are identical to `P5.2/results/g4-*.result`. Shim calls with `RATTLE_SHIM_LOG=2`: io unlinkat 1, lseek 1; time nanosleep 1; files unlinkat 302, symlink 1, mkdir 1, lseek 1 |
| `tests/rattle-mac/run.sh` (`RATTLE_BIN`=rc2) | 9/9 PASS: handles, ffi-rust, adler2, zlib, and the 5 dialect tests, which rustc agrees with. 3:31 |
| M1 baseline: `isa-check.py --selftest --inventory` | `selftest: ok`; `OK; __text 87118008 bytes: code 79303640, recipes 4665664, headers 3148704, data tails 0 in 0 ranges; 19825910 code words (1624903 distinct); 365 mnemonics`. That is the same set of 365 mnemonics as M4.2's binary |
| smoke-core's interface output against M4.2's binary's | the same bytes after masking the version line |

## The library bundle

`rattle-lib-aarch64-macos.tar.gz` holds selfbuild's own store entries:

- `crates/{core,os,access,global,alloc,heap,std}/KEY/` with `.interface`, `.codegen-interface`, `.object`
  and `meta.json`;
- `mac-HASH/`, the runtime's C half: `shim.o` and `threads.o`;
- `MANIFEST.json`: format 1, the target, `rattle_sha256`, the commit, `compiler_source`, the crates and
  their keys, and the runtime folder.

Its keys contain no paths: they are made of the compiler's sha256, the sources and the options. So copying
the entries into any store is all it takes, and selfbuild still checks every key. `build.sh` uses the
bundle only if its `rattle_sha256` is that of `RATTLE_BIN`, and copies only the entries that are missing.
pack-lib.py writes deterministic output: USTAR, sorted, mode 0644, mtime 2000-01-01, root:wheel, and gzip
mtime 0. Packing twice gave the same bytes.

| | |
|---|---|
| compressed / unpacked | 7,606,405 / 28,497,920 bytes (the store after hello: 27 MB) |
| hello, first build, with the bundle | 9.3 s ("8 of 8 entries added", 3 steps: hello's own) |
| hello, first build, `RATTLE_LIB=none` | 138.2 s (24 steps; 521.1 s in a busier run with M4.2's binary) |
| the two executables | byte-identical, sha256 `2863feb8390fd1de…aa9b`. The same bytes as hello from M4.2's binary |

### Shipping proofs the same way (not built)

M4.3's `rattle-prove` cache has `logic-KEY/`, `crates/NAME-KEY/` and `darwin-KEY/`. M4.3's native cache
`scratch/m4-3/cache-native` is 6.6 GiB: core 3.3 G (`core.contracts` alone 518 MB), std 2.9 G, alloc
259 M, logic 157 M.

- **It is not relocatable by itself.** Its keys include the steps' words, which hold absolute paths (the
  source folder, the roots).
- **It is specific to one binary.** The keys include the `rattle`'s sha256, so M4.3's cache (made with
  M4.2's `5da56f7c` binary) gives no hits for this release. My cold run made a new one: 3.8 GB for logic and core..heap (core 3.3 G), plus 730 MB of std before std was refused.
- **Since `498f528f4`**, `--key-cache DIR` / `RATTLE_PROVE_KEY_CACHE` computes the keys as if the cache were
  at DIR. A copied cache then hits.

The release could therefore ship `rattle-proofs-aarch64-macos.tar.gz`, as the library bundle does:

- the library's and the logic's entries, made by the release's own `rattle`, against the release's source
  tree;
- a manifest that names `rattle_sha256`, the commit, and the cache and source paths the keys were made with.

The installer would unpack it into `RATTLE_PROVE_CACHE`, and `build.sh --prove` would pass
`--key-cache` (and the source path) from the manifest. Two things are open:

- the source path is in the keys too, so the user's checkout would have to be at that path, or the source
  folder would need the same treatment as `--key-cache`;
- the size, several GB: zstd, or shipping core and std's `theorem`/`typing` only, would need measuring.

## install.sh and the formula

- `install.sh --from scratch/rel1/rc2/dist --prefix scratch/rel1/prefix --sha256 ced78832…`: both assets OK,
  the pin matched, and the binary and the bundle were installed. `build.sh` then found the bundle by itself
  ("library bundle …/prefix/bin/../share/rattle/rattle-lib-aarch64-macos (commit 003d4ebf3815): 8 of 8
  entries added to the store").
- Quarantine: a copy with `com.apple.quarantine` set was installed without the attribute.
- A tampered binary (one byte appended) was refused: "rattle-aarch64-macos does not match SHA256SUMS",
  exit 1, nothing installed.
- Against the existing release `rattle-native-aarch64-macos-2026-12-19` (M4.2's binary, no bundle), with gh
  and with curl (gh hidden from PATH): "this release has no rattle-lib-aarch64-macos.tar.gz: installing the
  executable only". It installed sha256 `5da56f7c…`. With a bundle of another rattle left in the prefix, it
  printed a note that build.sh will not use it.
- With no `--tag`, gh says "release not found", because every release so far is a pre-release, and
  GitHub's latest never is one. install.sh then says to give `--tag`.
- `rattle.rb`: `ruby -c` Syntax OK. It was not installed through a tap: that would mean making one.

## Proving with the release binary

`build.sh --prove` with rc2 and `tools/prove/rattle-prove`, 4 threads, a fresh cache:

1. **M4.3's example as M4.3 ran it (`mylib` and `app` on `std`): refused.** The run proved logic (30 s),
   core (34.8 min) and os, access, global, alloc and heap (4.3 min). Then **std's `theorem` step failed
   with 15 errors**, one for each libSystem function that P5.2's `library/std/src/sys/darwin.rt` declares:
   `error: a proved function uses std::sys::darwin::stat, which is foreign and unsafe`, then "declare it in
   a .rt file, with a requires that says when it may be called". The others are read, write, close,
   exit_now, clock_gettime, fcntl_get, fcntl_set, fstat, fstatat, lstat, openat, lseek, getdirentries64 and
   errno_location. The run took 3014 s, with a max RSS of 9.9 GB, and build.sh exited 5.
   M4.3 proved std natively on `a46483a4d`, which predates P5.2 (`f8e938d45`): darwin.rt is absent there.
   **So since P5.2, no program on `std` can be proved for aarch64-macos.** I did not try HEAD.
   P5.3 (`e37fa4bad`) adds 6 lines to darwin.rt and much more Darwin code under `sys/macos/`, so it is
   likely refused too. The fix belongs to
   std's owners: contracts (`requires`) for these declarations, or a `safe` marking where that holds, as
   the message says. I did not touch library/.
2. **The same crates on `core` only: proved and built.** That is what rattle-build's Cargo example does.
   - On the warm cache: `phase prove 46.6 s`. rattle-prove: "core: proved already"; mylib and app:
     interface, contracts, theorem, typing; then "app: the verdict holds; wrote the MIR that it verified".
   - Then the baseline objects and link. built in 54.4 s, `./next` exits 42 (`next(41)`).
3. The guide's run, in a fresh cache and a tree at `498f528f4`:
   - cold: `phase prove 1944.5 s` (32.4 min: logic and core; 100 min user), 3.5 GB of cache, `./next`
     exit 42;
   - warm: `phase prove 11.1 s`, built in 14.9 s;
   - `next(42)`, outside the contract: refused at app's theorem with the prover's counterexample (`grind_qf`:
     the goal does not follow), `build.sh exit 5`, nothing written.

   `scratch/rel1/tools/guide-run.sh` runs every command of the guide and keeps their output in
   `scratch/rel1/guide/*.txt`; `fill-guide.py` puts them into GETTING-STARTED.md.

## Rattle inside a Cargo project

In the guide's run, `tools/cargo/examples/cli-parser` was copied out, with rattle-build's path made
absolute. Its `cargo build --offline -j 2` (rustup's cargo 1.96.0, Homebrew's rustc) proves the parser
crate (`.prove(true)`, on the warm core) and builds the CLI in 1m 28s. `./target/debug/cli-parser 3,10,250`
prints `numbers: [3, 10, 250]`, `count: 3`, `sum: 263`. That is the output tools/cargo/tests/run.sh
expects; I did not run run.sh itself.

## Not done, and caveats

- **std cannot be proved for aarch64-macos since P5.2** (above). The library bundle and unproved builds
  are not affected.
- **Which commit to release.** `003d4ebf3` (rc2) is what the brief asked for, but it lacks tools/prove,
  tools/cargo and this change (tools/release, build.sh's bundle support), which the guide uses. A user
  needs a checkout with them and the same `library/`. `498f528f4` has all but this change, and its build
  (rc3, 430 s of work on the warm caches) has the same library. Once tools/release and build.sh are
  committed, a release of that commit with build-native.sh is the clean choice. If antt is unchanged, it
  is minutes; HEAD's antt changed (SPEED1), so it needs one image build.
- The release is not made. `TAG` and `VERSION` in `rattle.rb` are left to fill. The release asset names are
  those of the existing release (`rattle-aarch64-macos`, `SHA256SUMS`) plus `rattle-lib-aarch64-macos.tar.gz`
  and `BUILDINFO`.
- build-native.sh's own antt build (no `--antt`) was not run to completion.
- A brand-new cache without a seed has to compile all of antt's dependencies for the image, once (M4.2's
  warm-up: 106 min).
- HEAD moved during this work, to `e37fa4bad`: SPEED1 changes antt and the Mach-O signer, BUGS1 the compiler, and
  P5.3 std (1,851 lines under `library/std/src/sys`). So the bundle of this release doesn't match HEAD's std
  (build.sh then recompiles std, about 30 s here), and the store's library keys differ.
- `tools/rattle-mac/build.sh` stays claimed (`rel1-lib-bundle`) until this change is merged.
