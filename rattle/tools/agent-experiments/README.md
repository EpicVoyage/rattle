# Agent experiments: concept first, bodies in parallel

The harness and the record of the experiments in [PARALLEL-AGENTS.md](../../docs/PARALLEL-AGENTS.md),
section 6 ("Result 1", "Result 2") and section 10 (the Y-combinator loop). The discussion of the
results is there; this file describes the tasks, the checks, the arms and how to run them again.

## Purpose

Each experiment asks one question:

- **Arms A, B, C (exp1):** once a crate's concept (types, signatures, contracts) is fixed, does
  writing the bodies with one agent per body beat one agent doing everything, in wall time and
  tokens, for the same result? C adds: does sampling several candidates per body, with the checker
  picking, help?
- **Arm D (exp1):** does forking decoding branches inside one served model (one shared prefix,
  many bodies decoded in one batch) give the speed the agent fan-out did not, and how good are the
  bodies of an open model?
- **Arm D2 (exp1, then exp2):** which loop around the forked model turns its drafts into correct
  code: tree repair, sampling with majority vote, selection by generated tests, constrained output,
  the Y-loop rules (section 10), or a combination? Does the best loop carry over to a task 10x
  larger?
- **exp2 arm A:** can one strong agent write all 87 bodies of a larger crate from a fixed concept?

## Layout

| path | what |
|---|---|
| `exp1/` | the `kvmap` task: `TASK.md`, `skeleton/`, `check.sh`, `check/api/` (the API probe), `eval.sh`, `modal_run.py`, `prepare-arm64.sh` |
| `exp1/concept-C/kvmap/` | arm C's concept (16 stubs), reused byte for byte by arms D and D2 |
| `exp1/workflows/` | arms A, B, C: `armA.js`, `armBC.js` (Claude Code workflow scripts) and `common.txt` (the text every agent got first) |
| `exp2/` | the `cfg` task: as exp1, plus `selftest.sh`, `runapps.py`, `concept/` (the shared concept and its `functions.json`) and `make-functions-json.py` |
| `loop/D/` | arm D: `modal_app.py` (SGLang on Modal), `prompt.py`, `crib.md`, `loop.py`, `session.py`, `run_all.sh` |
| `loop/D2/` | arm D2: `loop.py` (every variant as flags), `behave.py` (generated behaviour tests), `task.py`, `tasks/{kvmap,cfg}/`, `prompt.py`, `modal_app.py`, `crib.md` (the same as D's), `session.py`, `evalrun.py`, `run_series.sh` |

Not here: the hidden tests, the reference implementations, the broken variants and the negative
controls (all under `private/` in the scratch folders), every binary and library store, the arms'
outputs, the run folders and the logs.

## The two tasks

Both are plain-Rattle library crates whose only dependency is `std`, built unproved with the native
stage-1 compilers. Each `TASK.md` is given to every arm word for word, and pins every behaviour
down so that the hidden tests check nothing the spec leaves open. Both require: no panic on any
input (a panic aborts with `SIGILL`), no unchecked arithmetic or indexing (operators leave proof
obligations, and this build proves nothing), only `.rt` files in `src/`, no `#![dialect]` or
`#![targets]`, no `unsafe`, `extern` or I/O.

**kvmap (exp1).** An ordered `u64 -> u64` map kept in a sorted `Vec`: `new` and 8 public functions
(`insert`, `get`, `remove`, `len`, `range_count`, `merge`, `parse_pairs`, `format_pairs`), plus the
enums `Tie` and `ParseError`. One module; the reference is 220 lines; arm C's concept has 16
functions (7 private helpers). TASK.md pins down: `insert` returns the old value even when it is
equal; `range_count` is inclusive at both ends, 0 for `lo > hi`; `merge`'s three tie rules, `Sum`
saturating at `u64::MAX`, and its return value (keys in both); the exact number syntax of
`parse_pairs` (ASCII digits only, leading zeros allowed, must fit a `u64`), splitting at every `,`
and the first `=`, and the order of the four errors within a pair and across pairs (the first wrong
pair decides, duplicates compared by value); `format_pairs`'s canonical form and the round trip.

**cfg (exp2).** A small configuration language in 6 public modules (`error`, `lex`, `value`,
`parse`, `print`, `schema`): 40 public functions and 14 public types; the shared concept has 87
functions (47 private or `pub(crate)`), 142 dependency edges, 32 leaves and a longest chain of 8.
The reference is 1,741 lines; the concept 801 lines in 7 files. TASK.md pins down: byte-based
line and column positions; every lexical rule and the position of each error (a number's `BadNumber`
and `NumberOverflow` precedence, `\u{H}` with 1 to 6 hex digits, control characters); the grammar
and, for each step of the parser, which error it gives at which token (a lexical error wins over
an earlier syntax error, a duplicate key is reported after its value is read); a nesting limit of
32 open lists and tables; dotted-path lookup and set/remove rules (list index segments, which
segment `NotATable` names); a deep merge and what it counts; the canonical printer (byte order,
two-space indent, lower-case `\u{..}` escapes) and its round trip; a type-spec grammar with
canonical text; and the exact order of validation issues.

## The checks

### check.sh (both tasks; arms run it)

`check.sh DIR`:

1. The constraint rules the compiler does not check: only `.rt` files in `src/`, no
   `#![dialect]`/`#![targets]`, no `unsafe`/`extern` outside comments (exit 3).
2. The compiler's `object --baseline` step (the bodies' type and borrow check; first, because a
   wrong body is the common failure), then `interface` and `codegen-interface`.
3. The API probe: the `object` step of `check/api/src/lib.rt`, which names every public item of
   TASK.md with its exact type, against the crate's new interface (a wrong name or signature fails
   here).

It prints the compiler's messages with paths relative to the crate and ends with `PASS in N s` or
`FAIL`. Exit 0 pass, 1 a compiler step failed, 2 usage, 3 a constraint broken. `FAST=1` runs the
`object` step only; `NO_API=1` skips the probe (for a concept still being written); `KEEP=1` keeps
the temp dir; `RULES_ONLY=1` runs only step 1. Each run has its own `mktemp -d`, so any number may
run at once. It does not run the code, and it does not check contracts (below).

Targets: exp1 checks for `x86_64-linux` with the x86-emitting stage 1. exp2 adds `CHECK_TARGET`:
`arm64` (the default, the arm64-emitting compiler, `--target aarch64-macos`), `x86`, or `both`.

Measured on an M3 Pro under `nice -n 10`, with other builds running:

| | exp1 (x86) | exp2 arm64 (default) | exp2 x86 |
|---|---|---|---|
| full check, the reference | 6.1-7.9 s (`interface` 5.1 s); up to 13 s under load | 1.68-2.01 s; 6.2-6.5 s at peaks | 6.6-10.0 s |
| `FAST=1` | 0.4-0.5 s | 0.31-0.34 s | 1.3 s |
| a failing body | 0.5 s | | |
| many at once | 6: 18 s for all; 9: 20 s for all | | |

The x86 `interface` step costs a fixed ~5 s whatever the crate (an empty crate takes 5.0 s): it is
that step's own work over `std`'s interface. The arm64 compiler does it in 1.1 s.

Negative controls (each the reference with one edit):

| control | exp1 | exp2 |
|---|---|---|
| type error | exit 1 at `kvmap object`, ``expected `bool`, found `u64` `` | exit 1 at `cfg object`, ``expected `&Value`, found `&String` `` |
| borrow error | exit 1 at `kvmap object`, "this is borrowed while it is mutably borrowed" | exit 1 at `cfg object`, "this is mutably borrowed while it is already borrowed" |
| missing function | exit 1 at `kvmap object`, ``nothing named `find_index` is in scope`` | |
| wrong signature (`len` returns `u64`) | exit 1 at `api object`, ``expected `usize`, found `u64` `` | the same |
| missing or renamed public item | exit 1 at `api object` (`len` deleted) | exit 1 at `api object` (`get_table` renamed) |
| `#![dialect(Rust)]` / `unsafe` | exit 3 | exit 3 |
| the 11 behavioural broken variants of exp2 | | **exit 0**: check.sh cannot see wrong behaviour |

### selftest.sh (exp2; arms run it)

`selftest.sh CRATE_DIR TEST.rt` builds the crate and a test program the arm wrote (from TASK.md and
the doc comments; one `ok ID NAME` / `FAIL ID NAME` line per check, `main` returns the status),
links it (the compiler's `link --unproved`, then `cc -arch arm64` with cached `shim.o`/`threads.o`)
and runs it natively under a 20 s alarm (`TIMEOUT`). It reports the exit status, or the signal
(`SIGILL` a panic, `SIGTRAP` a stack overflow, `SIGALRM` a timeout) with the last line printed.
Exit 0 pass, 1 a check failed, 2 usage, 3 constraints, 4 the crate does not compile, 5 the test
file does not compile, 6 crashed or timed out, 7 infrastructure. Arm64 only: a full selftest takes
about 2 s, while the x86 path needs 7 s of building before an 8-11 s Modal call.

Measured with the reference and a 50-check test file, load average 8-13:

| at once | wall for all | each |
|---|---|---|
| 1 (8 runs) | 2.09-2.59 s | build 1.8-1.9 s, run 0.1-0.3 s |
| 4 | 5.1 s | 4.8-5.1 s |
| 8 | 11.7 s | 8.3-11.7 s |
| 16 | 27.5 s | 12.8-27.5 s (past the 20 s target; about 10 at once stay under it) |

A 12-line test written from one doc comment passes on the reference and fails on the
`depth-off-by-one` variant, which passes check.sh; each run took 2.1 s.

### Generated behaviour tests in D2's loop (`loop/D2/behave.py`)

D2's loop asks the model for test cases of each function from its doc comment and the spec only,
never from a body: each test is the body of a `fn() -> bool`. `behave.py` builds them **into the
crate**, so they reach private functions and fields: the concept with one candidate body per
function spliced in, each test appended as `fn bt_N() -> bool` to the file of the function it
tests, a `bt_run` dispatcher and a `main` that runs tests `BT_START..BT_STOP` and prints
`ok N`/`FAIL N`. The crate is built as a program (object, link, then P3.9's `link.sh` with prebuilt
`shim.o`/`threads.o`) and run natively; after a crash (5 s timeout per process) it restarts after
the test that died. Tests that do not compile are dropped by mapping the compiler's error lines back
to them (one compile, then one per test as a fallback). An x86 path builds with exp1's compiler and
runs the ELFs in the warm Modal container (`Coder.run_elves`, one process per test); measured once,
it agreed on 8 of 8 scores and was slower. On arm64 one assembly costs about 0.5 s on a quiet Mac
(object 0.12, link 0.08, Mac link 0.05, run 0.26 s) and 4-11 s under the heaviest load.

### eval.sh (the experimenter only)

`eval.sh ARM_CRATE_DIR` copies the crate's `src/` into a new run folder, applies check.sh's
constraint rules, builds the crate and the hidden test app(s) against its interface, links one
program per app, runs them and prints every failing check by ID and name, then
`RESULT pass|fail|crashed|does-not-build|constraints-broken|infrastructure`. Exit 0 pass, 1 a
check failed, 2 usage, 3 constraints, 4 the crate or a test app does not compile (its API differs
from TASK.md), 5 a crash or timeout, 6 infrastructure.

- **x86 (default):** the x86-emitting stage 1, `--target x86_64-linux`; the static ELFs go to a
  Modal function (`modal_run.py`: 0.25 CPU, 512 MiB, `debian_slim`), and only the verdicts come
  back. Each call appends an upper-bound cost estimate to `ledger.tsv`; eval.sh refuses once the
  ledger reaches `STOP_AT` ($0.90).
- **arm64:** the arm64-emitting compiler (from `READY`, checked against its sha256, or
  `ARM64_STAGE1`), `--target aarch64-macos`, run natively. `prepare-arm64.sh` makes its library
  once.
- **Resume after a crash (exp2, `runapps.py`):** each app takes an argument FROM and skips the
  checks below it. After a crash or a 20 s timeout, the check after the last one printed is marked
  `CRASH`/`TIMEOUT` and the app runs again from the next one, so one panic costs one check. exp1's
  single app has no resume: a crash ends the run, and eval.sh names the last check printed.

**Validation.** The reference passes everything: exp1 61 of 61 (16-24 s in all, Modal 3.3-4.5 s);
exp2 189 of 189 on both targets (x86 19.9 s with Modal 10.7 s; arm64 5.1 s). Each broken variant
(the reference with one edit) fails exactly the checks below and no others, the same on both of
exp2's targets. exp2's stub concept scores 1 of 189 (check 210 uses only derived `Clone` and `==`).

| exp1 variant | failing checks |
|---|---|
| `wrong-tie` (KeepSelf and TakeOther swapped) | 25 `merge_keep_self`, 26 `merge_take_other` |
| `range-off-by-one` (`<` for `<=` at `hi`) | 19 `range_inclusive_both_ends`, 21 `range_lo_equals_hi_present`, 24 `range_extremes`, 59 `many_inserts_descending`, 60 `many_removes`, 61 `many_merge` |
| `sum-wraps` (`wrapping_add`) | 28 `merge_sum_saturates` |
| `dup-last-wins` (duplicates accepted) | 50 `parse_duplicate`, 51 `parse_duplicate_by_value`, 52 `parse_first_bad_pair_wins` |
| `panics-in-range` (`panic!` at `lo == 5`) | exit 5, `SIGILL` in check 4 `new_range_count_zero` |
| controls `missing-method`, `type-error` | exit 4 (does not build) |

| exp2 variant | failing checks |
|---|---|
| `lex-leading-zero` (`007` accepted) | 17 `lex_leading_zero`, 63 `parse_lexical_error_first`, 184 `spec_bounds_follow_number_rules` |
| `unicode-7-digits` (`\u{` takes 7 hex digits) | 27 `lex_bad_unicode_escape` |
| `dup-before-value` (duplicate checked before the value) | 48 `parse_value_error_before_duplicate` |
| `depth-off-by-one` (`>` for `>=` in lists) | 65 `parse_33_nested_lists_too_deep`, 67 `parse_mixed_nesting_limit`, 70 `parse_value_nesting_limit` (66, the table limit, passes) |
| `index-leading-zero` (`l.01` accepted) | 113 `lookup_list_index_rules` |
| `merge-counts-added` (added keys counted) | 128 `merge_flat`, 129 `merge_deep`, 131 `merge_empty_and_into_empty`, 132 `merge_counts_nested_replacements` |
| `quote-upper-hex` (`\u{1B}`) | 152 `quote_hex_escapes` (the round trips pass) |
| `indent-four` | 159 `to_text_example`, 161 `to_text_indentation`, 162 `to_text_empty_table_value`, 170 `canonical_form_of_messy_text` |
| `range-exclusive` (upper bound exclusive in `validate`) | 198 `validate_valid_data`, 209 `validate_large` |
| `optional-reported` (optional leaves reported `Missing`) | 199 `validate_optional_leaves` |
| `panics-in-paths` (`panic!` in nested `collect_paths`) | exit 5: crashes in 124 `set_creates_deep_tables`, 134 `paths_example`, 135 `paths_nested_and_dotted_keys`; every other check still scored (186 of 189) |
| `api-renamed` | exit 4: `t3_value` does not compile, the other apps run (149 of 189) |
| controls `type-error`, `uses-unsafe` | exit 4, exit 3 |

## The hidden tests (coverage only)

The tests, the reference implementations and the broken variants are **not published**, so that
future runs, and models trained on public code, cannot have seen them. Only their coverage is given
here. They were written from TASK.md alone; in exp2, every expected error position was counted by
hand against TASK.md's rules.

**exp1:** one test app, 61 checks.

| area | checks |
|---|---|
| `new` (empty map) | 5 |
| `insert` (new, existing, old value, extremes, sorting) | 7 |
| `get` | 1 |
| `remove` (present, absent, reinsert, extremes) | 5 |
| `range_count` (inclusive ends, `lo == hi`, `lo > hi`, extremes) | 6 |
| `merge` (three tie rules, saturation, return value, `other` unchanged, empty sides) | 10 |
| `parse_pairs`, valid (empty text, order, leading zeros, `u64::MAX`) | 5 |
| `parse_pairs`, errors (overflow, missing `=`, empty pairs and parts, whitespace, signs, `1=2=3`, duplicates by value, first bad pair wins, key before value, non-ASCII digits, letters and hex) | 16 |
| `format_pairs` (zero, sorting, round trip) | 3 |
| a few thousand entries (inserts, removes, merge) | 3 |

**exp2:** five test apps, 189 checks. IDs are distinct across apps.

| app | area | checks |
|---|---|---|
| `t1_lex` (39) | `Error::to_text` messages | 3 |
| | tokens and positions (identifiers, bools, ints, strings, escapes, comments, tabs, multi-byte columns, `End` position) | 22 |
| | lexical errors and their positions (overflow, bad suffix, leading zero, lone `-`, unexpected bytes, unterminated string, bad escapes, control characters, first error wins) | 12 |
| | `is_bare_key` | 2 |
| `t2_parse` (50) | valid documents (the three block forms, separators, quoted and dashed keys, lists, nesting, comments, large inputs) | 18 |
| | syntax errors and their positions (every error kind, duplicates incl. after unescaping and in inline tables, the value's error before the duplicate) | 23 |
| | a lexical error wins over an earlier syntax error | 2 |
| | nesting limit (32 lists fine, 33 too deep, tables, mixed, in `parse_value`) | 5 |
| | `parse_value` | 2 |
| `t3_value` (40) | `parse_path` | 2 |
| | `Value` kind and accessors | 2 |
| | `Table` basics (insert, replace, any key, byte order, remove, equality independent of insert order, clone) | 8 |
| | `lookup` and the typed getters (list index rules, scalars, dotted keys) | 7 |
| | `set` (creates tables, does not enter lists, error leaves the table unchanged) | 6 |
| | `remove_path` | 3 |
| | `merge` (flat, deep, kind changes, empty sides, nested counts, lists replaced whole) | 6 |
| | `paths`, `depth` | 3 |
| | many keys, many removes, deep equality | 3 |
| `t4_print` (25) | `quote`, `key_text` | 5 |
| | inline values | 4 |
| | `to_text` (indentation, byte order, empty tables, tables in lists, extreme ints, canonical form of messy text, stability) | 11 |
| | round trips (tricky strings, depth 32, large, values) | 5 |
| `t5_schema` (35) | `TypeSpec::parse`/`to_text` (bases, optional, invalid texts, ranges, bound syntax, lists, canonical equality) | 7 |
| | `matches` | 3 |
| | `Schema::parse`/`from_table`/`spec_at` and their errors (first problem depth first) | 8 |
| | `validate` (the issue order, optional leaves, nested schemas, list elements, `any`, wrong type before range, large) | 16 |
| | `Issue` values | 1 |

## The arms

All arms got the same TASK.md and checker, and none saw the hidden tests: eval.sh scored the final
crate once, after the arm finished, never as feedback.

### A, B, C: Claude agents (exp1/workflows)

Run with the Claude Code workflow tool. Every agent's prompt starts with `common.txt`: the paths
of TASK.md, the skeleton, check.sh and the language guide, and the rules (never read `private/` or
another arm's folder, write only in your own folder, report check runs and failures honestly). The
scripts return each agent's report as structured output (status, check runs, check failures,
notes).

- **A** (`armA.js`): one agent writes the whole crate and iterates with check.sh until it passes.
- **B** (`armBC.js`, `arm: 'B', n: 1`): three phases.
  1. A concept agent writes only types, signatures, doc comments and contracts, with stub bodies,
     makes check.sh pass, and returns the functions with their file and dependencies.
  2. One body agent per function, all in parallel: each copies the concept, replaces only its own
     stub, relies only on the other functions' signatures and doc comments, and makes check.sh pass
     on its copy. If the concept makes the body impossible, it answers `needs_concept_change`
     instead of working around it.
  3. An integrator merges the bodies, runs check.sh, and fixes what is left, recording every
     concept change and every body it had to redo.
- **C** (`armBC.js`, `arm: 'C', n: 3`): B with 3 independent candidates per body; the integrator
  takes the first candidate (in candidate order) that passed check.sh, without judging by reading.

They measure wall time, total tokens, check runs and failures (as each agent reported them),
concept changes and bodies redone, and the hidden-test score. For C, each of the 32 candidates not chosen
was also scored by swapping it alone into the final crate.

exp2's arm A was one Claude agent given TASK.md and the fixed concept (`exp2/concept/`), with
check.sh and selftest.sh; its prompt was not kept in this folder.

### D: one open model, forked (loop/D)

- **Model and server:** `Qwen/Qwen3-Coder-30B-A3B-Instruct-FP8` (revision `dcaee4d4`), SGLang
  0.5.19 (image `lmsysorg/sglang:v0.5.19-cu129-runtime`), one H100 80GB on Modal (`modal_app.py`,
  class `Coder`, 4 CPUs, 32 GiB, called by name from the Mac, no web endpoint).
- **Prompt** (`prompt.py`): raw ChatML so every branch starts with the same tokens. The shared
  prefix (10,441 tokens) is a system line, TASK.md, `crib.md` (only what differs from Rust, with an
  example of each), arm C's concept and the answer format (one fenced block holding only the body
  that replaces `{ todo!() }`). Each branch then asks "Write the body of `NAME`." A repair appends
  the branch's own answer, check.sh's message, and the request again, so it keeps the cache hit.
- **Loop** (`loop.py`): flush the radix cache; prefill the prefix once; generate; splice each body
  alone into a copy of the concept and run `FAST=1 check.sh` on it (4 at a time), plus a no-panic
  lint (`unwrap()`, `expect(`, `todo!`, `panic!`, `unreachable!`, `assert!` count as failures);
  repair the failures, at most 3 rounds; merge the chosen bodies, run the full check.sh, score.
  A function that never passed keeps its `todo!()`.
  - `--mode fork`: 16 branches, greedy; each failing branch repairs in its own context.
  - `--mode serial`: one stream writes all 16 bodies; one repair turn for all failures per round.
  - `--mode fork3`: 48 branches, 3 per function, temperature 0.7 (top_p 0.8, top_k 20); the
    lowest-numbered passing sample wins.
- **Measures:** wall time per phase, prompt, cached, prefilled and decoded tokens (SGLang's own
  counts), check runs and failures by kind, rounds, unfilled functions, the hidden score, and
  (`session.py bench`) batch decode speed at 1, 4, 16 and 48 streams.

### D2: loop variants and the combined loop (loop/D2)

The same model, crib, concept and prompt; one batched `/generate` per round (`Coder.gen`), so each
branch can carry its own sampling parameters. A task is a directory with `task.json` (concept,
spec, crib, checker, eval) and `functions.json` (`task.py`); `tasks/kvmap` and `tasks/cfg` are
the two used. Every variant is a set of `loop.py` flags:

| variant | flags |
|---|---|
| base (round 1's D-fork) | `--n 1` (chain repair, first passing body) |
| V1 tree repair | `--n 1 --repair tree`: per function up to 2 failing parents with distinct first errors, 4 children each at T=0.7 |
| V2 sample + majority | `--n 8 --temp 0.7 --select majority`: the largest group of identical normalized bodies, ties to the earliest |
| V3 sample + tests | `--n 8 --select tests` |
| V4 constrained | `--n 1 --constrain`: an SGLang/xgrammar regex that bans the identifiers `unwrap`, `expect`, `panic`, `todo`, `unimplemented`, `unreachable`, `assert`, `assert_eq` and forces the block's shape |
| Y rules alone | `--n 1 --ycomb` |
| **C6, the combined loop** | `--n 8 --ycomb --select tests --checker arm64` |
| C6 without the Y rules | `--n 8 --repair tree --select tests --checker arm64` |
| exp2 (`cfg`) | C6 with `--task tasks/cfg --n 4 --test-branches 1 --max-tokens 2000` (435 branches in the first batch) |

- **Selection by tests:** 2 test branches per function (T=0.6, 4 tests each) are decoded in the same
  batch as the drafts. Starting from the majority body of every function, each alternative body is
  swapped in alone, all tests run, and the alternative that passes the most is kept.
- **Per-branch checker:** `--checker checksh` is `FAST=1 check.sh` (x86); `--checker arm64` runs
  the arm64 compiler's `object` step directly. Identical normalized bodies are checked once.
- **The Y-loop rules** (`--ycomb`, section 10):
  - *Measure:* (compile errors, failing generated tests, lint hits), compared lexicographically. A
    repair child is kept only if it lowers its chain's kept state; otherwise the round is
    discarded and the chain forks 4 children at T=0.7 from the kept state (repeating greedy from the
    same state would repeat the answer). The budget is 3 rounds, plus 2 behaviour rounds.
  - *Chains:* at the first repair round, up to 2 distinct drafts per failing function (lowest
    measure first) each start a chain.
  - *Cycles:* the normalized text of every body generated for a function is hashed, and a child
    that repeats an earlier body is never kept. If a round has no child that lowers the measure and
    one of them is a repeat, the chain stops iterating and forks 4 children at T=0.7 from its last
    state that compiled.
  - *Behaviour repair:* after selection, a function whose chosen body fails some of its own
    generated tests gets repair rounds with those tests in the message. A child is kept only if it
    still checks and lints clean, fails fewer of its own tests, and no other test newly fails. The
    tests term is used only in this phase; in the compile phase the measure is in effect
    (compile errors, lint).
- **Measures:** as D, plus branches by kind and the widest batch, check cache hits, tests generated
  and kept, assemblies and test runs, how often each Y rule fired (kept, discarded, cycle stops,
  forks, repeats), behaviour-repair outcomes, and the per-run cost estimate.

## How to reproduce

### What must exist first

- **An arm64 Mac** with Python 3, `clang`/`cc`, `perl` and `file`. Load matters: every timing above
  was taken on an M3 Pro shared with other builds.
- **The native compilers,** from this repository's releases (see ARM64-MACOS.md), sha256-checked:
  - `stage1-arm64-macos-2026-12-19` (sha256 `6678f0ef...3829`): an arm64 Mach-O that emits
    x86-64. Put it at `exp1/stage1/bootstrap` and `exp2/stage1/bootstrap`, or set `X86_STAGE1`.
  - `stage1b-arm64-macos-2026-12-19` (sha256 `ed04ae30...d891`): the arm64-emitting compiler
    (W8.5's). Name it with `ARM64_STAGE1` (or a `READY` file), and for D2 also as
    `loop/D2/arm64/bootstrap`.
- **Library stores:** `core, os, access, heap, global, alloc, std`, each `.interface`,
  `.codegen-interface` and `.object`, built by the matching compiler:
  - x86: `exp1/lib/` and `exp2/lib/` (or `X86_LIB`), taken from W6.3's `store4`.
  - arm64: `prepare-arm64.sh STAGE1` makes `arm64/SHA/{stage1,lib,link}` and `arm64/CURRENT`
    (exp2), either by cloning a store that exact compiler wrote (`LIB_STORE=`, which checks the
    compiler's sha256 and every step's target) or by building from the tree with `selfbuild.py`
    under the build slot (10 min 39 s, 2 jobs; the result was byte-identical to the clone). It also
    builds `shim.o`/`threads.o` from the tree's `compiler/backend/runtime/darwin/`. For D2, point
    `ARM64_LIB` at the `lib/` folder (default `loop/D2/arm64/lib`).
- **The hidden tests** for eval.sh, under `PRIVATE_DIR` (default `exp1/private`, `exp2/private`):
  `tests/src/main.rt` (exp1); `tests/apps.json` and `tests/t*/src/main.rt` (exp2). They are not
  published; without them, check.sh, selftest.sh and the loops run, but nothing can be scored.
- **Modal:** a venv with the `modal` client (`MODAL`, default `/Volumes/StorSSD/modal-venv/bin/modal`;
  `PY` for the loops' Python), and a configured profile named in `MODAL_PROFILE` (default `rattle`).
  The scripts never read `~/.modal.toml` or switch the active profile; the variable is set only for
  their own calls.
- **For arms D and D2:** the model weights in the Modal volume `rattle-exp1-armD-weights`
  (`modal run modal_app.py::download` in `loop/D`, CPU only) and the deployed apps
  `rattle-exp1-armD` / `rattle-exp1-armD2`. D2's `CoderOSS` (`openai/gpt-oss-120b`) is written but
  was never started.
- **For arms A-C:** Claude Code with the workflow tool.

### Environment variables

| variable | default | used by |
|---|---|---|
| `X86_STAGE1`, `X86_LIB` | `stage1/bootstrap`, `lib/` beside the script | check.sh, eval.sh, behave.py (exp1's) |
| `ARM64_DIR` | `arm64/` beside the script | exp2's check.sh, selftest.sh, eval.sh; both prepare-arm64.sh |
| `ARM64_STAGE1`, `READY` | `READY` = `/Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.4/READY` | eval.sh; `ARM64_STAGE1` also behave.py (default `loop/D2/arm64/bootstrap`) |
| `ARM64_LIB` | `loop/D2/arm64/lib` | behave.py |
| `RATTLE_HOME` | `/Volumes/StorSSD/rattle` | exp2's eval.sh: the base of READY's relative paths |
| `PRIVATE_DIR` | `private/` beside eval.sh | eval.sh (tests and run folders) |
| `LIB_STORE`, `TREE`, `RATTLE_ROOT`, `SELFBUILD`, `BUILD_SLOT`, `LINK_SH` | W6.3/W8.5 trees and tools under `/Volumes/StorSSD/rattle`; slot `/Volumes/StorSSD/rattle/.buildlock-f` | prepare-arm64.sh, exp1's eval.sh |
| `RATTLE_TREE` | `/Volumes/StorSSD/rattle/scratch/w8-W8.4/w85/tree/rattle` | behave.py (link.sh, shim.c, threads.c) |
| `EXP1_DIR`, `KVMAP_CONCEPT` | `exp1/`, `exp1/concept-C/kvmap/src/lib.rt` | loop/D, behave.py |
| `MODAL`, `PY`, `MODAL_PROFILE` | `/Volumes/StorSSD/modal-venv/bin/{modal,python}`, `rattle` | eval.sh, run_all.sh, run_series.sh |
| `EVAL_TARGET`, `CHECK_TARGET`, `STOP_AT`, `TIMEOUT`, `JOBS` | `x86` (exp2; exp1 picks arm64 if READY exists), `arm64`, `0.90`, `20`, `2` | eval.sh, check.sh |

Left as they are: the absolute paths inside both TASK.md files and `common.txt` (they are part of
the prompts, and D's prefix is TASK.md byte for byte), paths in docstrings and comments, and the
Modal app and volume names in `loop/*/modal_app.py`.

### Commands

```sh
# the checkers, on the concepts (a stub concept passes)
exp1/check.sh exp1/concept-C/kvmap
exp2/check.sh exp2/concept                  # arm64; CHECK_TARGET=x86|both
exp2/selftest.sh MY_CRATE MY_TESTS/t1.rt

# score a crate
exp1/eval.sh MY_CRATE                       # x86 on Modal
EVAL_TARGET=arm64 exp2/eval.sh MY_CRATE     # natively; prepare-arm64.sh runs once if needed

# arms A, B, C: run the workflow scripts with args
#   armA.js  {common: <common.txt>}
#   armBC.js {common: <common.txt>, arm: 'B', n: 1}   and   {..., arm: 'C', n: 3}

# arm D (in loop/D)
modal run modal_app.py::download && modal deploy modal_app.py
python session.py info                      # cold start
SKIP_INFO=1 ./run_all.sh                    # bench, D-fork, D-serial, D-fork-N3, then stops the app

# arm D2 (in loop/D2)
modal deploy modal_app.py
python session.py info; python session.py bench qwen 1,16,64,128,160
python loop.py C6-1 --n 8 --ycomb --select tests --checker arm64
./run_series.sh Y-1 "--n 1 --ycomb" C6noY-1 "--n 8 --repair tree --select tests --checker arm64"
python loop.py cfg-C6-1 --task tasks/cfg --n 4 --test-branches 1 --max-tokens 2000 \
    --ycomb --select tests --checker arm64
modal app stop rattle-exp1-armD2
```

The Modal commands need `MODAL_PROFILE` set. `loop.py` refuses to start when its `ledger.tsv`
estimate is within $0.30-0.50 of `--budget`. A run writes `runs/RUN/` (`events.jsonl` with every
generation and check, `branches/`, the final crate, `summary.json`, `eval.log`) beside the loop.

### Cost per run

| what | cost |
|---|---|
| eval.sh on Modal | about $0.00014 a run (upper-bound estimate); arm64 runs locally |
| arms A, B, C (kvmap) | 74 k, 1.04 M and 2.63 M Claude tokens |
| exp2 arm A | 133 k Claude tokens |
| arm D, one run on a warm H100 | $0.029-0.082 (list rate, whole wall time billed); a cold start 209-245 s and $0.29-0.35; two sessions of three runs billed $1.20 in all |
| arm D2 on kvmap | $0.02-0.29 a run; C6 $0.039-0.055 |
| arm D2 on cfg | $1.48 for the run, plus a $0.26 cold start; all of D2 was billed $4.23 |

## Results

The same numbers as PARALLEL-AGENTS.md section 6, where they are discussed.

**exp1, kvmap (61 hidden checks):**

| arm | how | wall time | tokens | checks (failed) | hidden tests |
|---|---|---|---|---|---|
| A | one Claude agent | 1 min 57 s | 74 k | 1 (0) | 61/61 |
| B | Claude: concept agent, 17 body agents, integrator | 5 min 10 s (concept 2 min 51 s) | 1.04 M | 21 (1) | 61/61 |
| C | B with 3 candidates per body, the checker picks | 7 min 28 s | 2.63 M | 17 + bodies (0) | 61/61 |
| D-fork | one open model (Qwen3-Coder-30B-A3B, FP8, SGLang on one H100), 16 forked branches from the C concept, repairs in each branch | 22-43 s | 11 k prefilled, 2.4 k decoded | 23 (8) | crash, twice |
| D-serial | the same model writes the 16 bodies in one stream | 32-48 s | 12 k / 2.9 k | 29 (14) | crash, twice |
| D-fork-N3 | 3 samples per body from the fork | 26-63 s | 11 k / 6.0 k | 60 (17) | 61/61, then crash |

**exp1, D2's loops on kvmap (2-5 runs each):**

| loop | runs passing 61/61 | median wall |
|---|---|---|
| round 1's loop (draft, check, repair in the branch) | 0 of 3 | 39 s |
| tree repair (4 forks from a failing branch) | 1 of 3 | 42 s |
| 8 samples per function, majority vote | 2 of 3 | 92 s |
| 8 samples, picked by tests the model wrote from the doc comments | 0 of 2 (60/61 once) | 99-220 s |
| output constrained to ban `unwrap` and the like | 0 of 3 | 105 s |
| Y-loop rules alone (section 10) | 0 of 3 | 20 s |
| **combined: 8 samples, test selection, the Y-loop rules, native per-branch checks** | **5 of 5** | **32 s** |
| the same without the Y-loop rules | 1 of 3 | 28 s |

**exp2, cfg (189 hidden checks):**

| arm | wall | tokens | hidden checks |
|---|---|---|---|
| A: one Claude agent from the fixed concept | 6 min 20 s | 133 k | **189/189** |
| the combined loop, open model, 435 branches (4 samples x 87) | 19 min (860 s of it checking) | 139 k prefilled, 108 k decoded | 0/189 (28/189 with two `unsafe` bodies removed) |

## Known limits

- **Contracts are not checked.** Neither native compiler has a `contracts` step: contracts are
  not proved, not type checked, not even parsed (`ensures { result ≡ ((( }` passes check.sh). The
  checker proves that code compiles, not that it is right; one off-by-one passed every check.
- **The tests and the reference have one author.** A misreading of TASK.md shared by both would
  not show. The broken variants show only that the tests see the edits they target. exp2's concept
  was written by the same author before the reference, which then needed no concept change; that
  shows the concept suffices, not that another reader reads it the same way.
- **exp2's D2 run used a per-branch checker that missed the `unsafe` ban.** `--checker arm64` runs
  only the compiler's `object` step, not check.sh's constraint rules, so two `unsafe` bodies were
  accepted and the merged crate failed eval.sh's rules (0/189). Fixed after the run: the lint now
  also rejects `unsafe` and `extern` (in `loop/D2/loop.py`).
- **Few runs per variant.** 1 run per arm for A-C, 2 per mode for D, 2-5 per D2 variant, 1 on cfg
  (a second was stopped for budget). The rates are small samples; D2's failures are explained body
  by body (the same three bugs), but not by repeated measurement.
- **Wall times depend on load.** Checks ran on a Mac shared with other builds (load average 5-14),
  so times compare only within a batch. D2 changed the per-branch checker between variants
  (`checksh` for base to Y, `arm64` for C6), which changes wall time, not verdicts.
- **Token counts are not one unit.** A Claude agent's tokens include its tool calls and reading;
  the open model's prompt tokens are mostly cache hits on our own GPU.
