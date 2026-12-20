# REL2: `--prove` ships what was proved, and the next release candidate of the native rattle

Base: `f2418174f` (branch arm64-macos). `patch.diff` (here) applies with `git apply` to that commit. It does not
contain this folder.

Result, in short:

- **The gap is closed.** `tools/rattle-mac/build.sh --prove` no longer proves and then ships a separate
  selfbuild build. The proof driver compiles every Rattle crate itself, from the sources that the verdict holds
  for, with `std` under `--feature std/linux-calls` as it was proved. Without Rust or C, OUT is the driver's
  executable, byte for byte. With Rust or C crates, build.sh links the driver's objects, in the driver's order,
  and the driver's runtime C half, with the foreign objects.
- **A program whose Rattle crates call Rust or C is refused**, with a clear message: a verdict for aarch64-macos
  takes no foreign code (only a verdict with `--image`, which is x86_64-linux only, takes foreign axioms).
  Nothing is shipped under `--prove` that was not proved.
- **`tests/rattle-mac/prove.sh`**, 4 cases, 29 checks, all PASS with the release candidate.
- **The release candidate** is `scratch/rel2/dist/`:
  `rattle-aarch64-macos` 117,276,680 bytes, sha256 `5b3a72f703b4e45b33d2905344ba993d4a5e89c6a2ac9516c8640ddf89dd7e9d`;
  `rattle-lib-aarch64-macos.tar.gz` 7,714,800 bytes, sha256 `fbc3a3f487f198a037cdddf96e10521a44bf93d8c182abd9ff9146d7f17a68f9`.
  Every check passes: REL1's list, P5.3's 12 probes, and `tools/cargo/tests/run.sh` (0 failed).
- **The final release commit will be `f2418174f` plus this patch, once you have committed it.** The candidate
  was built from `16be84e76`, a temporary commit of the same patch in a scratch worktree (without the two
  sha256 lines of `rattle.rb`, which were filled from that build). The binary is the same bytes for
  `f2418174f`, for an earlier REL2 commit (`b9d5996a1`) and for `16be84e76`, so it will be for your commit too.
  The library bundle's `MANIFEST.json` names the commit, so its sha256 will change (its other files do not).

Everything ran natively on 2026-12-20 on the M3 Pro (macOS 26.7.2), under build slot b (`until mkdir`, trap
rmdir, `scratch/rel2/slot.sh`), `nice -n 10`, TMPDIR and all scratch under `/Volumes/StorSSD/rattle/scratch/rel2/`
(below: `$R2`). quiet.sh ran throughout (`PRIO='rel2/'`); I did not touch it. The main checkout's git state was not
changed. The worktree `$R2/wt` was removed at the end. Nothing was pushed or released.

## Files

| File | What |
|---|---|
| `tools/rattle-mac/build.sh` | `--prove` builds OUT from the driver's output (below); OUT is removed before the proof, so a refusal leaves none; `--axiom` and another `--library` are refused under `--prove`; selfbuild's store and the library bundle are not used under `--prove`; an OUT that is a folder is refused; `cc.cmd` and `link.objects` record what was linked |
| `tools/prove/rattle-prove` | `--objects LIST` (what the link takes: `crate NAME DIR` lines, dependencies first, then `runtime DIR`), `--no-link` (stop after the objects), and `NAME.object.words` beside each object (the words its object step ran with). A cached object without its words is compiled again |
| `tests/rattle-mac/prove.sh` | the test (cases `std`, `io`, `c`, `ffi`), with `prove-std.crates`, `prove-io.crates`, `prove-c.crates`, `prove/announce.c`, `prove/hello/src/main.rt` |
| `tools/rattle-mac/README.md` | `--prove`, and "What is proved and what is trusted" |
| `tools/release/GETTING-STARTED.md` | section 4 rerun with this candidate on `std`, and section 6 |
| `tools/release/rattle.rb` | this candidate's sha256 values |

Claims: `mod:tools/rattle-mac/build.sh`, `mod:tools/rattle-mac/README.md`, `mod:tools/release/GETTING-STARTED.md`,
`mod:tools/release/rattle.rb`, `mod:tools/prove/rattle-prove`, `mod:tests/rattle-mac/run.sh` and
`mod:tests/rattle-mac/prove.sh`, as agent REL2 (task `rel2-prove`). They stay until the patch is merged
(`claims.py release --agent REL2`). `run.sh` was claimed but not changed.

## 1. The gap, and the fix

STDPROOF's note: build.sh ran `rattle-prove` and then built the program again with selfbuild. That build used
P5.3's libSystem layer of `std` (the feature is off unless the driver sets it), so the executable a user got was
not the one proved. The driver's own `--output` was the proved executable, and build.sh threw it away.

### What `--prove` does now

1. The Rattle crates go to the driver as before (`NAME=FOLDER,DEPENDENCY...`), with
   `--output OUT.build/prove/$(basename OUT)` and `--objects OUT.build/prove/objects.tsv`, and `--link-option`
   words (`--stack-size`, `--table-space`). OUT is removed first.
2. The driver proves the crates and the library, checks the verdict and writes the MIR it verified
   (`OUT.build/prove/NAME.mir`). It compiles every crate with `object --baseline`, the library's with their
   proved words: `std` with `--feature std/linux-calls`. Each object's words go to `NAME.object.words`.
3. **No Rust or C crates, and no `extern "Rust"` block:** the driver links the program (`rattle link --unproved
   --executable` with the driver's `shim.o` and `threads.o`, as before), and build.sh copies that file to OUT and
   checks its signature. The ad hoc signature names the file, so the driver writes it under OUT's name.
4. **Rust or C crates, or an `extern "Rust"` block:** the driver runs with `--no-link`. build.sh makes the shims
   against the driver's interfaces (`NAME.interface`, `NAME.rtc` from `objects.tsv`), builds the Rust and C
   crates as before, then runs `rattle link --unproved` on the driver's `.rto` files, in the driver's order, with
   the driver's link words (no `--library-crates`, as the driver links), and `cc` with the driver's runtime C half.
5. A refusal exits 5. If the program has foreign code and the verdict refused it for that, build.sh adds:
   `error: --prove: a verdict for aarch64-macos takes no foreign code, so a program whose Rattle crates call Rust
   or C can't be proved yet (its Rattle libraries can); build it without --prove`.

Why build.sh links the foreign case, and the driver does not: the driver's link is `rattle link --executable`,
P5.1's writer, which takes relocatable objects only, drops unwind tables and binds every import to libSystem
(`tools/rattle-mac/README.md`, `--self-link`). build.sh's `cc` link is the one that carries Rust staticlibs.

### Can a program with Rust or C be proved? Only if its Rattle crates don't call it

M4.2's binary on STDPROOF's warm cache (`scratch/stdproof/cache`, cloned; `exp1`), `tests/ffi/rust/handles`
(core and a Rust crate, with proofs): interface, contracts, theorem and typing pass, and the verdict refuses:

```
rattle-prove: handles: verdict
error: the program needs `handles::Text::impl-Drop::drop`, which is foreign or which its crate's theorem leaves out
error: the program needs `handles::new_text`, which is foreign or which its crate's theorem leaves out
error: the program needs `handles::push`, which is foreign or which its crate's theorem leaves out
error: the program needs `handles::as_str`, which is foreign or which its crate's theorem leaves out
found 4 errors
rattle-prove: the verdict step of handles failed (exit 1)
error: --prove: a verdict for aarch64-macos takes no foreign code, so a program whose Rattle crates call Rust or C can't be proved yet (its Rattle libraries can); build it without --prove
```

`compiler/cli/src/arguments.rt:533`: "only a verdict with an `--image` takes an `--axiom` for foreign code", and
`--image` is x86_64-linux's hosted verdict. So the foreign link path (step 4) applies to Rust or C that the Rattle
crates don't call: constructors, or a Rust crate kept for its side effects. Case `c` of the test covers it.

## 2. The test: `tests/rattle-mac/prove.sh WORK [CASE...]`

```sh
RATTLE_BIN=$R2/rc2/dist/rattle-aarch64-macos RATTLE_PROVE_ARGS="--threads 4 --cache $R2/pcache" \
  STORE=$R2/rc2/checks/prove-store JOBS=4 tests/rattle-mac/prove.sh $R2/rc2/checks/prove
```

| case | crates | what it checks |
|---|---|---|
| `std` | M4.3's example on `std` | OUT is the driver's executable (cmp); every object in `objects.tsv` is what its recorded words compile to when run again; std's words have `--feature std/linux-calls`; without it std compiles to other bytes, and those are the unproved build's std object (its selfbuild store entry, cmp); both programs exit 42 |
| `io` | a proved hello on `std` | OUT is the driver's executable; both print `Hello, world!`; with `RATTLE_SHIM_LOG=2` the proved one's `write` goes through the runtime's shim, the unproved one's doesn't |
| `c` | `std`'s crates and a C file they don't call | the driver stopped before the link; `rattle link` took the driver's 9 objects in its order (`link.objects` against `objects.tsv`); `cc` took the driver's `shim.o` and `threads.o`; OUT exits 42 and the C constructor ran |
| `ffi` | `tests/ffi/rust/handles` | refused at the verdict, build.sh exit 5, no OUT |

With the release candidate (`rc2`, the same output with `rc1`), on the proof cache the guide's cold run made,
7m29s:

```
PASS  std/prove: build.sh --prove exit 0 (/Volumes/StorSSD/rattle/scratch/rel2/rc2/checks/prove/std/prove.build.log)
PASS  std/driver-executable: OUT is the driver's executable, byte for byte (sha256 19ca60a606ab26b4, 19ca60a606ab26b4)
PASS  std/object-core: core.rto (6029ccc5d9e975b7) is what its recorded words compile to
PASS  std/object-os: os.rto (e05051bef1fd1eb3) is what its recorded words compile to
PASS  std/object-access: access.rto (e709d40f58d69510) is what its recorded words compile to
PASS  std/object-global: global.rto (3ac75d9ff9818f5f) is what its recorded words compile to
PASS  std/object-alloc: alloc.rto (6da02a00de85df5e) is what its recorded words compile to
PASS  std/object-heap: heap.rto (026668e23b366651) is what its recorded words compile to
PASS  std/object-std: std.rto (fa3585d2cb6ebab1) is what its recorded words compile to
PASS  std/object-mylib: mylib.rto (023f898551b2a77b) is what its recorded words compile to
PASS  std/object-app: app.rto (5e44e19199e6852c) is what its recorded words compile to
PASS  std/feature: std's object words have --feature std/linux-calls
PASS  std/feature-matters: without the feature, std compiles to other bytes (cb9db255a7fc3923)
PASS  std/unproved: build.sh without --prove exit 0 (/Volumes/StorSSD/rattle/scratch/rel2/rc2/checks/prove/std/unproved.build.log)
PASS  std/unproved-std: the unproved build's std object is the libSystem one, not the proved one
PASS  std/unproved-runs: the unproved program exits 42
PASS  std/runs: the proved program exits 42
PASS  io/prove: build.sh --prove exit 0 (/Volumes/StorSSD/rattle/scratch/rel2/rc2/checks/prove/io/prove.build.log)
PASS  io/unproved: build.sh without --prove exit 0 (/Volumes/StorSSD/rattle/scratch/rel2/rc2/checks/prove/io/unproved.build.log)
PASS  io/driver-executable: OUT is the driver's executable, byte for byte
PASS  io/runs: both print Hello, world! and exit 0
PASS  io/proved-shim: the proved program's write goes through the shim: rattle-shim: write(0x1, 0x119e8be90, 0xe, 0x114a68260, 0x1001, 0x1001) = 14
PASS  io/unproved-libsystem: the unproved program makes no call through the shim (0 lines)
PASS  c/prove: build.sh --prove exit 0 (/Volumes/StorSSD/rattle/scratch/rel2/rc2/checks/prove/c/prove.build.log)
PASS  c/no-link: the driver stopped before the link
PASS  c/objects: rattle link took the driver's 9 objects, in its order
PASS  c/runtime: cc linked the driver's shim.o and threads.o (/Volumes/StorSSD/rattle/scratch/rel2/pcache/darwin-6e60857a3f96b2a063b4)
PASS  c/runs: the program exits 42, and its C constructor ran: prove-c: the C object is linked
PASS  ffi/refused: the prover refused it, build.sh exit 5, no OUT: error: the program needs `handles::Text::impl-Drop::drop`, which is foreign or which its crate's theorem leaves out

real	7m29.197s
```

With M4.2's binary (`5da56f7c`) on a clone of STDPROOF's cache, cases `std`, `c` and `ffi` also all passed
(`exp1`, 5m13s and 1m21s). There, the proved program's sha256 was `0aa920843e3880a3…`, STDPROOF's `t1-tree`
executable: the driver's output is what STDPROOF proved.

The verified MIR of the guide's run, `next.mir`, has sha256 `72fd5b4798071ebf…bc54c`, the same as STDPROOF's
(`t1-tree`, `t2-warm` and Modal's x86_64-linux `library.mir`).

## 3. The release candidate

### Commands

```sh
R2=/Volumes/StorSSD/rattle/scratch/rel2
git -C /Volumes/StorSSD/rattle worktree add --detach $R2/wt f2418174f
# ... the patch, committed in the worktree only (detached): b9d5996a1, then 16be84e76
$R2/slot.sh $R2/wt/rattle/tools/release/build-native.sh --work $R2/rc2 --compiler $R2/stage1/bootstrap \
  --repo $R2/wt --commit 16be84e76 --cache $R2/cache --antt $R2/tools/antt --jobs 4 --cargo-jobs 4
```

- `$R2/stage1/bootstrap` is REL1's copy of W8.1's stage 2 (sha256 `ed04ae30…d891`).
- `$R2/tools/antt` is REL1's copy (`b1b5b125…f844`), for generate.sh only. It predates SPEED1's antt change, which
  is the proved store kernel's Darwin mmap numbers (`antt/kernels/proved/store/src/raw.rs`) and does not reach
  table listings. The antt inside the binary is built from the archive's sources (the image step).
- `$R2/cache/store` started as a clone (`cp -c`) of REL1's `cache/store`. The Cargo folder and the image were new:
  SPEED1 changed antt's git tree, so the image key changed.

### Times (s)

| step | warm-up (`f2418174f`, new image) | rc1 (`b9d5996a1`) | rc2 (`16be84e76`) |
|---|---|---|---|
| tree | 19.1 | 18.2 | 32.8 |
| generate | 33.8 | 34.2 | 38.4 |
| rattle (210 crates) | 300.1 (609 steps) | 1.7 (0 steps) | 3.2 (0 steps) |
| shims | 5.3 | 4.9 | 6.8 |
| image | **652.9 (built)**, 68,266,096 bytes | 1.0 (cached) | 1.2 (cached) |
| link | 9.9 | 3.1 | 3.4 |
| c / cc / check | 2.3 / 1.6 / 1.5 | 2.0 / 1.7 / 1.2 | 1.6 / 1.2 / 1.4 |
| bundle | 91.8 | 11.3 | 25.2 |
| total | **1125 s** (2446 s user, max RSS 10.4 GB) | 86 s | 122 s |

The image was built once, in the warm-up, with a new Cargo folder: 652.9 s. `antt.shims` (`76df0453…`, 70,667 bytes) is REL1's, so the image's key changed only through antt's tree.

| | value |
|---|---|
| `rattle-aarch64-macos` | 117,276,680 bytes, sha256 `5b3a72f703b4e45b33d2905344ba993d4a5e89c6a2ac9516c8640ddf89dd7e9d`, the same in all three builds |
| `rattle.o` | 69,075,440 bytes, `cb1f8158…5a3c` |
| `librattle_image.a` | `4de8c9f8…e33c` (image key `eebc6886…`, src key `9230665c…`) |
| `compiler_source` | `e125661b190cff1e` |
| `rattle-lib-aarch64-macos.tar.gz` | 7,714,800 bytes, `fbc3a3f4…68f9`. The three builds' bundles differ only in `MANIFEST.json`'s commit |

`dist/` holds `rattle-aarch64-macos`, `rattle-lib-aarch64-macos.tar.gz`, `SHA256SUMS`, `BUILDINFO` (rc2's) and
`RELEASE-NOTES.md` (a draft). `shasum -a 256 -c SHA256SUMS`: both OK.

### Checks of the release candidate

`$R2/tools/checks.sh` runs each check; outputs are in `$R2/rc1/checks/*.txt` and `$R2/rc2/checks/*.txt`. The
binary is the same bytes in rc1 and rc2. The long checks ran on rc1, and the ones that depend on the tree's
scripts or the bundle ran again on rc2.

| Check | Result |
|---|---|
| `--help` (rc1, rc2) | exit 0, 148 lines, the same text as REL1's rc2 (`diff`: no difference) |
| `codesign -v` (rc1, rc2) | ok; `Identifier=rattle`, `Signature=adhoc`, `flags=0x20002(adhoc,linker-signed)`; loads `/usr/lib/libiconv.2.dylib` and `/usr/lib/libSystem.B.dylib` |
| smoke-core (rc1; `$R2/tools/smoke-core.sh`, REL1's on slot b, against the store entries selfbuild made with the bootstrap compiler) | interface: exit 0, 17 s, 1,107,265 bytes, same; codegen-interface: exit 0, 23 s, 517,518 bytes, same; object --baseline: exit 0, 53 s, 13,566,419 bytes, same. All against the bootstrap compiler's, masked (`rattle e125661b190cff1e`). The sizes are REL1's |
| `link --executable` on hello (`build.sh --self-link`; rc1, rc2) | rc2: `phase mac-link 2.1 s (rattle link --executable); built … in 12.3 s`; `Hello, world!`, exit 0; loads only `/usr/lib/libSystem.B.dylib`; `Signature=adhoc` |
| P5.2's io, time, files (rc1; `$R2/tools/p52.sh`, stdin `one\ntwo\nthree\n`) | `io: exit 7, 4 lines, identical to P5.2/results/g4-io.result`; `time: exit 0, 5 lines, identical to …g4-time.result`; `files: exit 0, 15 lines, identical to …g4-files.result`. Shim calls with `RATTLE_SHIM_LOG=2`: **none** for all three (REL1 counted unlinkat, lseek, nanosleep, symlink, mkdir: P5.3 moved those to libSystem since) |
| `tests/rattle-mac/run.sh` (rc1, rc2) | 9/9 PASS (handles, ffi-rust, adler2, zlib, and the 5 dialect tests, rustc agrees), rc2 2m07s |
| isa-check (rc1; `isa-check.py --selftest --inventory --json`) | `selftest: ok`; `OK; __text 87129656 bytes: code 79314216, recipes 4665904, headers 3149536, data tails 0 in 0 ranges; 19828554 code words (1625020 distinct); 365 mnemonics`, exit 0. The 365 mnemonics are the same set as REL1's rc2. **Only M1 instructions** |
| P5.3's 12 probes (rc1; `COMPILER=… P5.3/tools/probes.sh $R2/wt …`, 3m01s) | below |
| `tools/cargo/tests/run.sh` (rc1, 8m29s) | below |
| the bundle (rc2) | hello with the bundle: `8 of 8 entries added`, built in 12.8 s; with `--lib none`: 24 steps, built in 108.2 s. Both `442497b918c9dd57…c359`: **byte-identical** (rc1: the same, 8.0 s and 121.6 s) |
| `install.sh --from dist --sha256 5b3a72f7…` (rc2) | both assets OK, `sha256 pinned and matched`, binary and bundle installed, exit 0 (the guide's run installed rc1's the same way) |
| `tests/rattle-mac/prove.sh` (rc1, rc2) | 29/29 PASS (section 2) |

Two of checks.sh's own lines failed, not the checks: smoke's first run stopped at `extra[@]: unbound variable`
(an empty array under `set -u` in my script; fixed, and the rerun above passed), and isa's last line, a Python
one-liner that read the JSON as a dict (`AttributeError: 'list' object has no attribute 'keys'`), after
isa-check had exited 0. Reading the list instead: verdict `OK`, 365 mnemonics, the same set as REL1's rc2 JSON.

P5.3's 12 probes. The results are STDPROOF's `checks/mac-tree` byte for byte, but rand's random hash and clock's
ns-per-read figures, which change from run to run:

```
env: exit 0, 12 lines; shim calls:
thread: exit 0, 7 lines; shim calls:
sync: exit 0, 7 lines; shim calls:
tcp: exit 0, 22 lines; shim calls:
udp: exit 0, 18 lines; shim calls:
dns: exit 0, 4 lines; shim calls:
process: exit 3, 2 lines; shim calls:
signal: exit 0, 5 lines; shim calls:
rand: exit 0, 4 lines; shim calls:
io: exit 0, 9 lines; shim calls:
fsmore: exit 0, 9 lines; shim calls:
clock: exit 0, 3 lines; shim calls:
```

`process` asks for exit 3. probes.sh printed two `Terminated: 15 ( sleep 10; kill -9 $pid )` lines, its own
watchdogs being stopped after the probes ended.

`tools/cargo/tests/run.sh` (`RATTLE_SRC` the worktree, `RATTLE_PROVE_CACHE` the guide's cache, 4 prover threads,
cargo -j 2), which REL1 did not run:

```
run.sh: PASS a: cli-parser 3,10,250
run.sh: PASS a: cargo test (6 tests)
run.sh: PASS a: the proved export's wrapper is a safe fn
run.sh: PASS b1: cargo build exits 101 with the prover's message
run.sh: PASS b2: cargo build exits 101 with the prover's message
run.sh: PASS c: tests/boundary (10 tests)
run.sh: PASS d: 8 threads on the proved parser
run.sh: PASS d: 8 threads on kit's heap and handles
run.sh: PASS e: a Rust edit rebuilt in 1 s with no build script run (rattle-build.log still 11 commands)
run.sh: PASS e: no edit: Fresh
run.sh: PASS e: a Rattle edit reran the build script in 88 s: rattle-prove: core: proved already (…/pcache/crates/core-4e86ae36a4116d77b7ed);selfbuild: ok 3 / 3; …
run.sh: 0 failed
```

### The proof with this candidate (GETTING-STARTED.md, section 4)

`$R2/tools/guide-prove.sh` installs rc1's dist into a prefix (`install.sh --from`) and runs the guide's commands,
now on `std`, with `RATTLE_PROVE_ARGS="--threads 4"` and a fresh cache (`$R2/pcache`):

| run | result |
|---|---|
| cold | `phase prove 3933.5 s` (65m36s wall, 195m user): logic 0.3 min, core 27.8 min, os to heap 5.0 min, std 30.5 min, objects 1.9 min; `next exit 42`; 6.7 GB of cache (core 3.3 G, std 2.9 G) |
| warm | `phase prove 13.6 s`, built in 15.5 s; `next is the driver's executable` (cmp) |
| unproved, same crates | built in 8.3 s, exit 42; `next and next-unproved differ` |
| `next(42)` | refused at app's theorem (`grind_qf`: the goal does not follow), `build.sh exit 5`, `ls: next2: No such file or directory` |
| a proved hello (`#[unconfined] main`, `println!`) | `rattle-shim: write(0x1, …, 0xe, …) = 14` under `RATTLE_SHIM_LOG=2`; its unproved build logs nothing. With `#![total]` the prover refuses `println!` (it may run forever or panic); without `#[unconfined]`, "uses `…Arguments::begin`, which may do any IO" |

`fill-prove.py` put those outputs into section 4. Sections 1 to 3 and 5 are REL1's run, and the guide says so.

## 4. What is proved and what is trusted (the docs' change)

GETTING-STARTED.md section 6, rattle-mac/README.md and the release notes now say:

- A proved macOS build goes through the Linux-call layer and the runtime shim: `std` is proved and compiled with
  `--feature std/linux-calls`, it makes Linux's system calls, and `compiler/backend/runtime/darwin/shim.c` carries
  each one out with libSystem. Trusted: the logic's table (`logic/linux/signatures/src/Shapes.antt`, as on
  x86_64-linux) and the shim, unproved C.
- An unproved build uses std's libSystem layer (`sys/darwin.rt`, `sys/macos/`) directly, which no proof covers.
- `--prove` does not use the library bundle or selfbuild's store.

## Not done, and caveats

- **rattle-build (Cargo) has the same gap.** `.prove(true)` runs `rattle-prove --prove-only` and then compiles with
  selfbuild (`tools/cargo/README.md`, "What a build does"), so a Cargo project whose proved Rattle crates use
  `std` links std's unproved libSystem layer. Its example and tests are on `core`, which has no system-call
  layer to differ in. The fix would be the same as build.sh's (the driver's `--objects`/`--no-link`); it is not
  in this patch, and the release notes list it as a known limit.
- **The release commit.** BUILDINFO says `16be84e76`, a commit that exists only in the scratch worktree, which
  is removed now; it is unreachable in the repository and git's gc will drop it. Rebuild the dist from your
  commit with the same command and `--commit` (about 2 minutes on `$R2/cache`): the binary will be
  `5b3a72f7…`, the bundle will differ in its manifest's commit, and `rattle.rb`'s bundle sha256 and the release
  notes' bundle line must then be taken from that build's `SHA256SUMS`.
- `tools/release/GETTING-STARTED.md` sections 1 to 3 and 5 were not rerun with this candidate. Section 1's
  installed sha256 there is REL1's; the commands are unchanged.
- A first `--prove` with this binary needs about an hour (4 threads) and 6.7 GB of cache; there is no proof
  bundle (REL1's "Shipping proofs the same way" still applies).
- `tests/rattle-mac/prove.sh` is not part of `run.sh`: on a cold cache it takes an hour.
- The driver's link for a program without Rust or C stays the driver's (`rattle link --executable` when the
  binary has it, else `cc`), so `--self-link` makes no difference under `--prove`.
- REL1's `rattle-proofs` idea and Bazel were not touched.

## Scratch

`$R2`: `wt/` (removed), `warm/`, `rc1/`, `rc2/` (build-native work folders, checks in `rc*/checks/`), `dist/`,
`cache/` (store, cargo, image, lib-store), `pcache/` (the proof cache of this binary, keyed to `$R2/wt/rattle`,
6.7 GB), `pcache-m42/` (a clone of STDPROOF's cache), `exp1/`, `guide/`, `logs/`, `tools/` (slot.sh, smoke-core.sh,
p52.sh, checks.sh, run-checks.sh, final-checks.sh, guide-prove.sh, fill-prove.py, exp1.sh, phello.sh, prove-io.sh),
`patch.diff`.
