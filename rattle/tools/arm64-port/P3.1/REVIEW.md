# P3.1 target plumbing: edits to check by hand

Repo: `/Volumes/StorSSD/rattle/rattle` (git root is `/Volumes/StorSSD/rattle`), branch `arm64-macos`.
Nothing here has been compiled or type-checked: no Rattle compiler that could build these crates runs on
this Mac yet. The full diff is in `P3.1.diff` next to this file. Line numbers are those after the edit.

Only these five files were changed. Nothing was committed.

## Design in one paragraph

`resolve::BuildTarget` gets a second variant, `Arm64Macos`, named `"aarch64-macos"`, with encoding tag 1.
It also gets `arch()`, `os()` and `vendor()` methods. The expansion crate does not depend on
`resolve`, so `expansion::Configuration` gets three plain `&'static str` fields, `target_arch`,
`target_os` and `target_vendor`, with defaults equal to the old constants. `cfg` reads those fields
instead of literals. `driver::Session` gets a `target` field (default `X64Linux`) and a setter,
`set_target`, that also fills the three configuration fields. `lay_out` in outputs.rt checks the
session's target instead of the old `TARGET` constant. The CLI gets `--target NAME`, which defaults to
the host as `std::env::consts::{ARCH, OS}` reports it. The CLI refuses a target that the linked
assembler cannot encode, but only for steps that write machine code.

## 1. `compiler/resolve/src/collect/options.rt`

| Line | Edit | Reason |
|---|---|---|
| 7-9 | The doc example now reads `#![targets("x86_64-linux", "aarch64-macos")]`. The `//` comments are realigned. | The doc shows the new name. Because the example is no longer the exact line, `retarget.sh` skips it. |
| 50-53 | `Edition::Year2026.default_targets()` changes from `vec![X64Linux]` to `vec![X64Linux, Arm64Macos]`, and gains one comment line. | This is what the package asks for: "edition default accepts both targets". **Behaviour change**: see risk R1. The order matches the derived `Ord`. `written_targets` sorts the list, so both paths give the same order. |
| 167-172 | The enum gains `Arm64Macos` after `X64Linux`, with a doc comment. | It is declared second, so `X64Linux < Arm64Macos` under the derived `Ord`. The existing test `resolve/tests/src/errors.rt::editions_and_targets` still expects `DependencyLacksTarget(X64Linux)` first for the `""` crate, and that still holds because the sorted list starts with X64Linux. |
| 175 | `fn named` becomes `pub fn named`. | The CLI uses it to parse `--target` and to map the host. |
| 178 | Adds `"aarch64-macos" => Some(BuildTarget::Arm64Macos)`. | Exhaustive string map. |
| 186 | Adds `BuildTarget::Arm64Macos => "aarch64-macos"` in `name()`. | Exhaustive match. |
| 190-212 | New `pub fn arch/os/vendor(self) -> &'static str`. They return x86_64/linux/unknown and aarch64/macos/apple. | These are the values for `cfg(target_arch/os/vendor)`. They are the same values rustc uses for `aarch64-apple-darwin`. |
| 452 | `encode`: `Arm64Macos => 1u8.encode(out)`. | Tag 1, as in PLAN P3.1. Exhaustive match. |
| 460 | `decode`: `1 => Ok(BuildTarget::Arm64Macos)`. | Round-trips with encode. Old files only ever hold tag 0, so they still decode. |

## 2. `compiler/syntax/expand/src/conditions.rt`

| Line | Edit | Reason |
|---|---|---|
| 4-6 | The module doc says that arch, os and vendor come with the `Configuration`. | Doc only. |
| 43-47 | `Configuration` gets `pub target_arch`, `pub target_os` and `pub target_vendor`, all `&'static str`. | `expansion` cannot name `resolve::BuildTarget`, because resolve depends on expansion. Plain strings avoid both a dependency cycle and a new exported type, which would have needed an edit to `lib.rt`'s `pub use` (not in this package). The struct derives `Clone` and `Drop`. `&'static str` is Copy. `fallback::Cause` already has `&'static str` fields. |
| 61-64 | `without_features` sets them to `"x86_64"`, `"linux"` and `"unknown"`. | `without_features` is the only constructor (grep for `Configuration {` finds only this one), so no other literal needs the fields. The defaults equal the old constants, so behaviour is unchanged until something calls `set_target`. |
| 159, 163, 165 | `has_value` compares with `configuration.target_arch/os/vendor` instead of literals. | This is the point of the change. `value: &str == &'static str` is the same comparison as before. |

Unchanged on purpose: `target_endian = "little"`, `target_pointer_width = "64"`, `target_family = "unix"`
and bare `unix` (true on macOS too), and `target_env`/`target_abi = ""`, which is also rustc's value for
aarch64-apple-darwin. `target_has_atomic` stays at 8/16/32/64/ptr; it does not claim 128.

## 3. `compiler/driver/src/session.rt`

| Line | Edit | Reason |
|---|---|---|
| 37 | `use resolve::Interface;` becomes `use resolve::{BuildTarget, Interface};`. | |
| 41-43 | New `const ENCODED_TARGET: BuildTarget = BuildTarget::X64Linux;`. | **The only source of truth** for "what the linked assembler encodes". The x86 and A64 `assembler` crates have the same name and API (PLAN P3.4a), so nothing in the API can tell them apart. See follow-up F2. |
| 58-59 | New field `pub(crate) target: BuildTarget`. | outputs.rt reads it. Adding a field to a struct that has a `ghost has_inputs` field does not touch that ghost's terms. |
| 158 | `with_tests` initialises `target: BuildTarget::X64Linux`. | `Session::new` and `with_tests` keep their signatures. There are about 30 callers in tests and the CLI, so they are not touched. The default keeps today's behaviour. |
| 183-190 | New `pub fn set_target(&mut self, target)`. It sets `self.target` and the three `configuration.target_*` fields. | This mirrors `set_features`/`set_edition` in modules.rt: a plain setter, documented as "call before the first `load`". Like those setters, it does nothing to force a re-resolve if called later. |
| 192-194 | New `pub fn target(&self) -> BuildTarget`. | Read access for callers outside the crate. |
| 196-199 | New `pub fn can_encode(target) -> bool`, an associated fn with no `self`. | The CLI calls it as `driver::Session::can_encode`. It is reachable without editing `driver/src/lib.rt`, because `Session` is already exported. |

## 4. `compiler/driver/src/outputs.rt`

| Line | Edit | Reason |
|---|---|---|
| 37 | `use resolve::{BuildTarget, Interface};` becomes `use resolve::Interface;`. | `BuildTarget` is no longer named in this file. |
| (old 43-44) | Removes `const TARGET: BuildTarget = BuildTarget::X64Linux;`. | This is the change the package asks for: "TARGET from the session". grep finds no other user of `TARGET` in driver or cli. |
| 409-418 | `lay_out` reads `let target = session.target;` and uses it in the `contains` check and in `Error::UnsupportedTarget(target)`. | Same logic, but the target now comes from the session. `session.target` is `pub(crate)`, and this file is in the same crate. The `ensures` clause on `lay_out` is untouched: it reads no new input. |

## 5. `compiler/cli/src/arguments.rt`

| Line | Edit | Reason |
|---|---|---|
| 6, 8 | `use driver::{Session, Tests};` and `use resolve::BuildTarget;`. | cli already depends on `resolve` (BUILD.bazel; `disk.rt` and `steps.rt` use `resolve::Interface`) and on `driver`. |
| 55-58 | USAGE gains a `--target NAME` entry after `--env`. | Help text. It contains no `"`, so it needs no escapes. Every line is within 100 columns. |
| 237-239 | Adds `pub target: BuildTarget` (the resolved target) and the private `given_target: Option<BuildTarget>`. | Two fields: `target` is always valid after `parse`, and the default (the host) is only computed when `--target` is absent. An unknown host is therefore no error when `--target` is given. |
| 296-297 | The struct literal adds `target: BuildTarget::X64Linux` (overwritten in `parse`) and `given_target: None`. | |
| 346-350 | After the `--crate-name`/`--output` check: `arguments.target = match given_target { Some(t) => t, None => host_target()? };` then `arguments.check_target()?;`. | It is resolved once, before the other checks. |
| 501-510 | New `check_target`: if `writes_code(step, writes_mir)` and `!Session::can_encode(target)`, it returns `error: this compiler's assembler can't write code for \`NAME\``. | This is "the compiler refuses a target its linked assembler cannot encode". It applies only to steps that write code, so that an x86 stage 1 can still check crates for aarch64-macos with `--target aarch64-macos` on `interface`/`mir`/`bodies` (PLAN P2.4 wants this). |
| 615 | `set()` adds `"--target" => self.given_target = Some(parse_target(value)?)`. | It takes a value, like the other options in `set()`. If `--target` is given twice, the last one counts. |
| 710-729 | New `fn writes_code(step, writes_mir) -> bool`, an exhaustive match over `Step` written like `writes_unproved`. | true: Build, Object, Imports, Link, and Verdict unless `--mir`. false: every other step. The exhaustive match means a future `Step` variant forces a decision. |
| 874-879 | New `parse_target`, a `match BuildTarget::named(..)` written like `parse_processor`. | Gives `error: unknown target \`x\``. |
| 881-888 | New `host_target`: `format!("{}-{}", std::env::consts::ARCH, std::env::consts::OS)` passed to `BuildTarget::named`. | `"x86_64"+"-"+"linux"` gives `x86_64-linux`, and `"aarch64"+"-"+"macos"` gives `aarch64-macos`. `cfg` is not allowed in `.rt` files, so the host has to come from std's constants. See risk R3. |

## 6. Every `match` on the target enum

`grep -rn "BuildTarget\|X64Linux"` over all `.rt` and `.antt` files gives these matches. All are covered:

- options.rt: `default_targets` (a list, not a match), `named`, `name`, `arch`, `os`, `vendor`, `encode`,
  `decode`. All are exhaustive and filled. **None needed a panicking placeholder**, because every arm
  is a plain value.
- outputs.rt: no match, only `contains`.
- driver/src/error.rt:71 `UnsupportedTarget(BuildTarget)` and resolve/src/error.rt:118
  `DependencyLacksTarget(BuildTarget)`: these only carry the target. Their messages
  (`cli/src/messages/compile.rt:112`, `resolve/src/error.rt:387`) call `target.name()`, so nothing changes.
- resolve/tests/src/errors.rt:392 builds the value `X64Linux` and does not match on it. It still passes
  by the reasoning in section 1 (not run).
- AnTT: `compiler/resolve/specs/Formats/CollectOptionsBuildTarget.antt` has
  `format = one_of [ return BuildTarget.X64Linux ]`. **It was not changed (not in this package).**
  Under proofs, the encode/decode goals in `resolve/proofs/Answers/Collect/Options.antt` (`grind
  formats`) would fail until it reads
  `format = one_of [ return BuildTarget.X64Linux, return BuildTarget.Arm64Macos ]`. This is follow-up F4.
- The reference front end (`reference/`) only lists `targets` as a known attribute
  (`Names/Attributes.antt:39`). It never reads the value, so stage0 accepts the new spelling.

Nowhere in the tree is the backend chosen by matching on the target. The backend is a build-time
crate swap. So there is no place where an arm64 arm with a panicking placeholder belongs.

## 7. retarget.sh (written, NOT run)

`/Volumes/StorSSD/rattle/scratch/P3.1/retarget.sh`. Run it without arguments for a dry-run list, or with
`--apply` to rewrite. The exact command:

```
grep -rlx --include='*.rt' --include='*.rs' '#!\[targets("x86_64-linux")\]' . \
  | xargs -d '\n' sed -i 's/^#!\[targets("x86_64-linux")\]$/#![targets("x86_64-linux", "aarch64-macos")]/'
```

(GNU grep and GNU sed; the script puts the gnubin dirs first on its own PATH and checks for GNU sed.)
The dry run lists **258 files**, saved in `retarget-files.txt`: 159 under compiler/backend, 17 under
compiler/proving, and the rest across compiler/*, tests/{alignment,deep,generate,random},
third_party/rust and tools/*. All are `.rt`; none are `.rs`. The plan's "259" counted one more file
that contains the substring without being a root attribute:

- `compiler/proving/proof-terms/src/terms/text.rt:30`, the message string `NARROW_WORDS`, is left
  alone because the line is not an exact match.
- options.rt's doc line was rewritten by hand (section 1).
- `tests/language/errors/target.rt` (`#![targets()]`) is not matched.

The sed expression was tested on scratch copies (`sedtest/`): `cli/src/lib.rt` changed as expected, and
`text.rt` was unchanged.

## Risks a reviewer should weigh

- **R1. Land options.rt together with retarget.sh.** `library/core`, `std` and `alloc`, plus about 1,200
  test and tool crates, have **no** `#![targets]`. With the new edition default they claim both
  targets. Then any such crate that depends on one of the 258 roots that still say only
  `"x86_64-linux"` fails with `DependencyLacksTarget(Arm64Macos)`. This affects, for example, the many
  `compiler/**/tests/*` crates without the attribute that depend on compiler crates. After the sed,
  every explicit root claims both, so the problem goes away. Note also: the comment "The edition fixes
  these, so a new compiler never makes an old crate claim another target" is now bent. Old crates
  without the attribute do newly claim aarch64-macos. The alternative is a new edition, which is
  heavier; I did what the package asked.
- **R2. The target is not yet passed through.** Nothing calls `Session::set_target` yet. The callers are
  in files outside this package: `cli/src/steps.rt:428-447` (after `Session::with_tests`, next to
  `set_edition`) and `cli/rattle/src/build/jobs.rt:119-127` (`new_session`). Until P3.9 adds
  `session.set_target(arguments.target)` there, every session behaves as `x86_64-linux`, exactly as
  before. `arguments.target` is then parsed and checked, but not used.
- **R3. The host default follows std's constants, not the real machine.** `library/std/src/env.rt:29-38`
  hard-codes `ARCH = "x86_64"` and `OS = "linux"` ("Linux on x86-64 is the only host"). So a stage 1
  that runs natively on the Mac but still has today's std defaults to `x86_64-linux`. In M2 that is
  right, because it still emits x86. In M3, with the A64 assembler, you must pass
  `--target aarch64-macos` until std reports `aarch64`/`macos` (or the default is changed to "what the
  assembler encodes").
- **R4. `ENCODED_TARGET` is hard-coded.** When P3.10 swaps in the A64 `assembler`, session.rt:43 must
  become `BuildTarget::Arm64Macos`. Otherwise the CLI refuses aarch64-macos for code-writing steps,
  and allows x86 code it cannot write. F2 removes this hazard.
- **R5. The golden test `tests/language/errors/target.stderr`** expects
  ``this crate doesn't support `x86_64-linux` ``. That stays true while the session target defaults
  to x86. Once steps.rt passes the host target and the host is aarch64-macos, the message names
  `aarch64-macos`, so the golden test would need a per-target expectation or an explicit `--target`.
- **R6. Unreviewed by any type checker.** Points to look at: the `&'static str` fields in a
  `#[derive(Clone, Drop)]` struct in a `#![never_panics]` crate (precedent: `fallback::Cause` has
  `#[derive(Clone, Copy)]`, and `Arguments<'a>` has `&'a str` fields with `#[derive(Drop)]`); an
  associated `pub fn` without `self` in `impl Session`; and the `const` of enum type (precedent: the
  removed `TARGET`).
- **R7. Proofs, for later (M7).** New functions may need `Allows.antt` entries or proofs:
  `BuildTarget::{arch,os,vendor}`, `Session::{set_target,target,can_encode}`, and
  `Arguments::check_target`, `writes_code`, `parse_target` and `host_target`.

## Follow-ups (not done here; each touches files outside P3.1)

- F1 (P3.9): call `session.set_target(arguments.target)` in `cli/src/steps.rt`, and pass the target
  into `cli/rattle/src/build/jobs.rt::new_session`.
- F2 (P3.4a/P3.10): add `pub const TARGET: &str = "x86_64-linux";` to `x86/assembler/src/lib.rt`
  and `"aarch64-macos"` to the A64 assembler. Then replace session.rt's
  `ENCODED_TARGET` with `BuildTarget::named(assembler::TARGET) == Some(target)` (driver already
  depends on `//compiler/backend/x86/assembler`).
- F3: a dedicated driver error, `Error::UnencodableTarget(BuildTarget)` in `driver/src/error.rt` plus
  its message in `cli/src/messages/compile.rt`, so that the driver itself (in `object()`/`lay_out`) also
  refuses, not only the CLI.
- F4: update `resolve/specs/Formats/CollectOptionsBuildTarget.antt` to
  `one_of [ return BuildTarget.X64Linux, return BuildTarget.Arm64Macos ]`.
- F5: tests, once a compiler runs. In `resolve/tests/src/errors.rt`: `#![targets("aarch64-macos")]`
  resolves; a crate with `#![targets("x86_64-linux", "aarch64-macos")]` over a dependency with only
  x86 fails with `DependencyLacksTarget(Arm64Macos)`. An expand test: with `set_target(Arm64Macos)`,
  `#[cfg(target_os = "macos")]` keeps an item and `#[cfg(target_os = "linux")]` drops it in a `.rs`
  file. CLI: `--target bogus` is an error; `object --target aarch64-macos` with the x86 assembler is
  refused; `mir --target aarch64-macos` is accepted.
- F6: make `library/std/src/env.rt` `consts` per target, so that the host default (R3) is true.
