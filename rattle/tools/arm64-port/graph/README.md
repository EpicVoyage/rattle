# arm64-port/graph: a planner driven by the code's dependency graph

The next waves of the arm64 macOS port come from the code's own graph, not from a hand-made list.
`extract.py` reads the tree into `graph.json`. `frontier.py` combines it with `status.json` and gives
the ready set, the critical path and a wave plan. `impact.py` shows what a change affects and which
tests to rerun. `coverage.py` lists target-specific code that no test covers and no package owns.

The scripts use only the Python 3 standard library. They read the repo and run git read-only (`log`,
`diff`, `show`, `status`). They write only into this folder. They start no build. Run them with
`nice -n 10`. A full extract takes about 30 s.

## Use

```sh
cd tools/arm64-port/graph
nice -n 10 python3 extract.py                  # graph.json (about 43 MB)
nice -n 10 python3 frontier.py plan            # wave4.plan.json: ready set, critical path, packages
nice -n 10 python3 frontier.py plan --after-doing --out wave4-ahead.plan.json   # look-ahead
nice -n 10 python3 coverage.py                 # coverage.json and a list of the gaps
nice -n 10 python3 impact.py --worktree        # what the changes in progress affect
nice -n 10 python3 impact.py --report          # affected set per recent commit, as a table
python3 frontier.py show P3.6 mod:compiler/backend/runtime/src/calls.rt   # status and the reason
```

### After a wave

1. Rerun `extract.py`, because the code changed.
2. Record each package's result, with the test that proves it:
   ```sh
   python3 frontier.py mark P3.6 --status done --evidence "ladder m1.2 16/16, oracle replay 0 diffs" \
       --test "tools/arm64-ladder/run.sh m1.2"
   python3 frontier.py mark P3.8 --status failed --evidence "threads ladder: dekker hangs"
   ```
   `mark` stores the node's `own_hash` and `hash` and the commit. For a package that is done, it also
   marks every file the package owns as done, with that file's hash.
3. `frontier.py plan --wave wave5` gives the next wave. A done node whose hash has changed since
   then is listed under `stale_since_green`: rerun its tests.
4. `impact.py --git <green>..HEAD` gives the smallest set of tests to rerun.

`frontier.py seed --force` rewrites `status.json` from what was known on 2026-12-19:
- M0 and M1 are done, and so are the packages of waves 1 and 2 (wave1.json, wave2.json,
  ARM64-MACOS.md).
- P2.1, P2.3, P2.4, P3.6, P3.8, P3.9, P4.1 and P4.3 are `doing`.
- Each file of a done package gets its hash at the commit of its last green wave (`git show`).
  Files that wave 3 has edited since then show up as stale.

After that, edit status.json only with `mark`.

## Files

| File | What it is |
|---|---|
| `graphlib.py` | Shared code: a lexer for `.rt` that keeps offsets, use-tree expansion, Tarjan SCC, and the graph loader. |
| `extract.py` | Writes `graph.json`. With `--mir DIR` it reads MIR from the given stage0 WORK folders. By default it finds them under `scratch/`. `--no-mir` skips this. |
| `frontier.py` | The `plan`, `mark`, `seed` and `show` commands. |
| `impact.py` | The affected set and the tests to rerun, for files, `--git A..B`, `--commit C`, `--worktree` or `--report`. |
| `coverage.py` | The "have we covered everything" check. |
| `status.json` | Status per node: `todo`, `doing`, `done` or `failed`, with evidence, tests, hashes and the green commit. `in_flight` lists the files git showed changed at seeding time. |
| `wave4.plan.json`, `wave4-ahead.plan.json` | The plans for wave 4, strict and look-ahead. |

## The graph

Each node has an `id`, a `level`, a `kind`, a `path`, `class`, `evidence` (`file:line` plus the text),
`own_hash` and `hash`. Each edge has `from`, `to`, a `kind` and `approx` (true when the edge is
inferred). Edges point from the dependent to its dependency.

| Level | Id | What it is | Source | How exact |
|---|---|---|---|---|
| package | `pkg:P3.6` | A work package of PLAN.md, its plan dependencies (`plan-dep`) and the files it owns (`owns`) | PLAN.md tables, wave1.json, wave2.json | The dependencies are as written. The P5 dependencies are inferred from the text (P3.10) and marked approx. File names are matched by suffix, preferring files near the row's other paths. Misses are in `files_unresolved`. |
| crate | `crate:compiler/backend/x86/assembler:assembler` | `rattle_library`, `rattle_binary`, `rattle_test` and `printed_crate` targets. `depends` comes from `deps`, plus core unless `uses_core = False`. It also covers the AnTT projects (`crate:antt:bootstrap/backend`, `crate:antt:bootstrap/backend-a64`) and groups of plain files (`files:*`). | BUILD.bazel. This is the same list `bootstrap/steps.sh` reads for stage0. | Exact as declared. Generated crates (`table_listings`, `logic-hashes`, `source-hash`) have no sources here. |
| module | `mod:<path>` | Every `.rt` file in a crate's `mod` tree, and every `.antt` file of the two AnTT backends. Also the scripts, C and Rust files the port touches (bootstrap/*.sh, stage0.sh, bootstrap/image, runtime/darwin, backend-a64/container and runtime, tools/a64-harness). | `mod` (with `#[path]` and inline modules) and `use` trees resolved through modules and `pub use` re-exports. AnTT `from X use` / `use X as`, with mounts. | The `mod` tree is exact. `use` resolution is close: it ignores `cfg` and macros. `path-ref` (a qualified path in a body) and `calls` (module-level calls from the function level) are approximate. |
| function | `fn:<path>::<Type>::<name>` | Functions and methods of the crates under `compiler/backend/**` (about 20k) | Its own brace-matching parser. It skips `ensures`/`requires` clauses and `ghost` blocks. | **Approximate** (below). `calls-exact` edges come from MIR, where a WORK folder has it. |
| test | `test:rung:m1.1`, `test:feature:floats`, `test:oracle:add`, `test:harness:calls`, `test:crate:<pkg>`, `test:port:P3.2` | The test map: `exercises` edges to what a test reaches | catalog.json (crate lists, `needs`), x86-oracle vector families, a64-harness folders, crate `tests/` folders and their stage0 `crates` lists, tools/arm64-port/P*, runtime/darwin/tests | Approximate. Ladder features are matched to backend nodes by words. Oracle families are matched to the lowering functions in arm64/assembler by name. Harness folders are matched by module name. |

### The approximate call graph

- A free call `f(..)` resolves in the module's scope: local functions, named imports, then glob
  imports.
- `path::f(..)` resolves through modules and re-exports. `Type::f(..)` and `Self::f(..)` resolve to
  methods of that type in the crate.
- `self.m(..)` resolves to methods of the enclosing `impl` type. Rattle spreads `impl Codegen` over
  many files, so the whole crate is searched.
- Any other `.m(..)` links to every method named `m` in the crate and the crates below it, if there are
  at most 6. With more candidates, the call is recorded in `unresolved_calls`.
- A function name used as a value gives a `refs` edge (function pointers).

Not followed: closures passed in and called later, `dyn` and trait dispatch (other than by name),
generic instantiation, macros (`macro_rules!` bodies), `cfg`, and calls from inside macro invocations
whose tokens hide the call. Nested functions count as part of their parent.

**Measured against MIR.** stage0 WORK folders hold MIR for every function they compiled. In
`scratch/w3-P3.6/s0/x86.work` that is the baseline backend, object, layout, abi, mir and types, plus
the arm64 encode/assembler/runtime folders. The MIR ids map to names through the `Crate_*` records
(`id`, `name`, `parent`, `crate`), and each WORK crate maps to a repo crate by the contents of its
`pieces/`. `M.function ID` gives exact direct calls. `M.method` (trait calls) and instance ids of
generics are left out, and their counts are reported. This is cheap (about 1 s) and done by default.
On 2026-12-19 it gave 5,838 exact edges:
- 72% of them are also in the approximate graph (recall).
- Precision depends on how the call was resolved: `local`, `path`, `method-self` and `assoc` are 99-100%
  right; `method-name` is 46% right (it over-links on purpose).
- Most misses are calls through fields (`self.x.m()` with more than 6 candidates), calls inside
  closures, and helpers reached through traits.

MIR covers only what the WORK's app reached, and the folder may be in use. Each run reads whatever is
there.

## Classification

Each module and function gets a `class`:

- **target-specific**: evidence is found. The kinds are
  - `x86_direct`: it uses a crate in compiler/backend/x86 other than the assembler;
  - `x86_impl`: it is inside compiler/backend/x86;
  - `x86_api`: x86 register or instruction names from the x86-shaped `assembler` crate. That alone
    gives `severity: x86-api`.
  - `linux_syscall`: `#[system_call]`, syscall names or numbers, `os::linux`, futex, statx, ...;
  - `elf`;
  - `proc` (`/proc/`);
  - `page4k`: 4096, 4095, 0xfff or a shift by 12, on a line that also mentions pages;
  - `target_name`: an `"x86_64..."` string or `target_arch`;
  - `inline_asm`;
  - `host_linux` in scripts: musl, nproc, rust-lld, `--build-id`;
  - `x86_isa_antt`: the x86 AnTT backend.

  Every mark has `file:line`. Weak kinds such as `page4k?`, `a64_aware`, `ghost_x86` (spec references
  that matter only for proofs) and `bash4?` are recorded but do not make a node target-specific.
  `#![targets("x86_64-linux")]` lines are ignored, because P3.1 handles them with sed.
- **ported**: it lives on the arm64 side (compiler/backend/arm64, runtime/darwin, runtime macos_arm64,
  link macho, bootstrap/backend-a64, tools/a64-harness, mac-env.sh, stage0-cache.sh). Files that done
  packages own also count as done through status.
- **target-neutral**: parsed and no evidence. **unknown**: generated or external (AnTT mounts).

Each node also gets a milestone:
- crates in the closure of `compiler/cli/bootstrap` are M3, and the rest of `compiler/cli/rattle`'s
  closure is M4;
- library is M2;
- codegen/quick and the x86 inst/encode/machine/support crates are M5, since their twins are P5.1 and
  P5.2;
- optimizing is M6;
- refinement, proofs, specs, lemmas and theory are M7.

The plan output lists the target-specific crates in stage 1's closure that the milestone rule defers
(`stage1_crates_deferred_by_path`). Check that stage 1 does not call them on its arm64 path.

## Status, readiness and the plan

The effective status of a node is resolved in this order, and `frontier.py show` prints the reason.

1. An entry in status.json.
2. Neutral if the node is target-neutral.
3. If packages own it: `doing` if any owner is doing. Otherwise the status of the first owner in plan
   order that is not done. `done` once all owners are done.
4. `doing` if git status shows the file changed now (`--no-git-locks` turns this off).
5. `done` if the node is ported.
6. `covered`:
   - x86-api-only code is covered by the A64 twin of `assembler` (P3.4a-c);
   - library code with only Linux evidence is covered by the shim, because std stays Linux-shaped
     (P2.2);
   - bootstrap/backend is covered by its twin backend-a64 (M1);
   - other nodes are covered by a twin path (`x86`→`arm64`, `elf`→`macho`, `linux`→`macos_arm64`/
     `darwin`) once that twin is done.
7. `deferred` if the milestone is after `--max-milestone` (default M4).
8. Otherwise `todo`.

An unowned target-specific module gets an inferred owner: the packages that own other modules of the
same crate.

**Units** are the remaining modules and packages (todo, doing or failed).
- A unit depends on the modules it uses or calls. Through target-neutral modules, it depends on the
  non-neutral ones they lead to.
- A unit also depends on the plan dependencies of the package now responsible for it.
- If the owner is only inferred and that owner is doing, the unit also waits for the owner.
- A package depends on its plan dependencies and on the modules it is responsible for.

Strongly connected components are one unit (`cycles`).

- **Ready**: a todo component whose dependencies are all done, neutral or covered.
- **Critical path**: the longest chain of remaining components, weighted by the lines of their
  target-specific functions, or the PLAN.md line estimate for a package.
- **Priority**: critical path first, then the number of remaining components that depend on the unit
  (`unblocks`).
- **Packages**:
  - Ready components that share a file, or the same owner or crate, go into one package, up to
    `--max-lines` (1,500).
  - A blocked component of the same crate goes into the package after its prerequisites when its only
    open dependencies are already there (`absorbed_after_ready`).
  - A component that touches a file of a doing package, or a file git shows changed, is left out
    (`ready_locked_out`).
  - Each package lists `may_edit`, `must_not_edit` (doing packages' files, in-flight files and the
    other wave packages' files), `deps_satisfied`, `suggested_tests` (tests that exercise its nodes,
    with the smallest ladder programs) and `tests_to_write` (target-specific functions no test
    exercises: one small oracle-style program each).
  - A `warning` names any doing package that shares a crate with it.
- **--after-doing** plans as if the doing packages pass, but only those whose own plan dependencies
  are done. P4.1, for example, waits for P3.11. Their files stay locked.

The plan also lists:
- `plan_vs_code_inversions`: code that uses a file a later package changes;
- `unowned_target_specific`;
- `shared_blockers`: one node that blocks several units, and so is done once for all of them;
- `stale_since_green`.

## Hashes

- `own_hash` covers a node's own source: the file for a module, the text of a function, the row for
  a package.
- `hash` combines `own_hash` with the hashes of what the node depends on (all dependency kinds),
  computed over strongly connected components, the way Bazel and Nix do it. A cycle shares one
  component hash.

"Unchanged since the last green run" is then `status.nodes[n].own_hash == graph.nodes[n].own_hash`,
or the same test with `hash` to include the dependencies. `frontier.py` uses `own_hash` for
`stale_since_green`.

## Impact and coverage

`impact.py` maps changed lines to functions, using the hunks of `git diff -U0`. For a commit, it
does this only if the file is unchanged since then; otherwise the whole file counts. It then takes the
reverse closure:
- functions over `calls`, `calls-exact` and `refs`;
- modules over `uses`, `calls`, `path-ref` and `imports`;
- crates to rebuild over `depends`.

It is conservative in these cases:
- A change outside every function changes the module, and so every function of every module that
  uses it.
- A changed function also pulls in every function with an unresolved call or method of the same name
  in a crate that can reach it.
- `macro_rules!` affects the whole crate.
- A BUILD.bazel change affects the crate and all crates above it.
- A changed test file reruns its own test.

The tests to rerun are the tests that exercise anything affected.

`coverage.py` checks each open target-specific module and function. For each one it asks whether a
test reaches it (exact, through its module, or only through its crate) and whether a package owns it
(or an inferred owner exists).

## A periodic full run stays necessary

The graph is approximate. The call graph misses about a quarter of the exact edges, and `use`
resolution ignores macros and `cfg`. The test map is matched by names and words. So `impact.py` can
leave out a test that a change breaks, and `frontier.py` can call a unit ready when a dependency it
cannot see is still open. Treat them as a way to order work and to choose the tests for a quick
check, not as proof.

Run the whole ladder (`tools/arm64-ladder/run.sh`), the oracle replay and the harnesses regularly: at
least once per wave, and before a milestone is called done. Rerun `extract.py` after every wave. Each
miss a full run finds is an edge the graph lacks. Add it: a test-map entry in `extract_tests`, a
covering rule, or a better resolver.
