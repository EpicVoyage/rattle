# Concept first, details in parallel: many agents on one Rattle program (design)

> [!NOTE]
> A design, now with a first measurement (section 6). One finding is firm: fanning work out to
> many agents is not the method (14-35x the tokens for the same result); forking decoding branches
> inside one model is (the shared prefix paid once, 16 bodies drafted 3x faster than one stream).
> Whether that gives the large speedups claimed for concept-first writing is still a hypothesis:
> on the tasks measured so far, one strong model with a good concept was fast enough on its own.
> Parts exist: the claims check ([tools/arm64-port/graph/](../tools/arm64-port/graph/README.md))
> and the content-keyed self-build driver ([tools/arm64-port/W6.3/](../tools/arm64-port/W6.3/README.md)). The experiments' harness and tests are described in [tools/agent-experiments/](../tools/agent-experiments/README.md).

## 1. Idea

An LLM, or a person, can write a program in two passes:

1. the **concept**: the types, the function signatures and what each function must do;
2. the **details**: the function bodies.

Once the concept is fixed, the bodies do not depend on each other. Each body needs only the
signatures and contracts of what it calls. So the second pass can run in parallel, with one agent
per body, and the wall time is about that of the longest body instead of the sum of all of them.

Rattle may be the best language for this, because its concept can be written down exactly and
checked:

- **Signatures and contracts are the concept.** A Rattle function's header and its
  `requires`/`ensures` clauses say what callers may rely on. That is exactly the boundary an agent
  writing a body needs, and nothing more.
- **Each body is checked against its boundary alone.** The type checker, the borrow checker and the
  prover check a function against its own signature and contract and the contracts of what it calls,
  not against the other bodies. The usual problem with code written in parallel is that the parts do
  not fit when they are put together. Here each part is checked on its own, so a misfit is found in
  the part that has it, by the agent that wrote it, before the merge.
- **Body-only edits are cheap to build.** A body change that leaves a crate's interface byte for byte
  the same rebuilds nothing above it (early cutoff, section 4).

## 2. Prior work

- [Skeleton-of-Thought](https://arxiv.org/abs/2307.15337) (Ning et al., ICLR 2024) prompts a model
  for an answer's skeleton first, then expands the points in parallel. The authors report up to
  [3.72x](https://www.microsoft.com/en-us/research/?p=983583) faster answers across 12 models, and
  note that with B points the ceiling is about Bx. It is about text answers, not code, and nothing
  checks that the expanded points fit together.
- [Eager](https://arxiv.org/pdf/2604.00491) (2026) overlaps code execution with code generation for
  Python. It is a different source of speed, which could be combined with this one.

We know of no measurement of 20-50x for code. The ceiling here is the number of truly independent
bodies, and what stops it is the serial concept pass and the time each check takes (section 5).

## 3. Method

1. **Concept.** One agent, or a person, writes the types, the signatures and the contracts, and
   leaves the bodies as stubs. Rattle checks the concept on its own: every signature resolves, and
   every contract is well typed.
2. **Lanes.** The planner turns the stubs into tasks, one per body, each with a body claim on its
   function. `claims.py check` groups them into lanes and rounds. Body claims on different functions
   never conflict, even in one file or one crate, so a concept with N stubs gives up to N lanes.
3. **Details.** One agent per lane writes its body. It checks the body against the fixed boundary:
   the type checker and borrow checker now, the prover once it runs on the Mac. A failed check goes
   back to the same agent with the compiler's message, so it can fix it itself.
4. **Concept changes.** An agent that finds the concept wrong (a missing parameter, a contract too
   weak to use) does not change it on its own. It makes a signature or contract claim, which
   `claims.py` refuses or flags against the bodies that depend on it, and that names the agents who
   must agree on the change. This is the only coordination, and it is rare: in this port's past
   waves, about 2.5% of claims changed a signature.
5. **Merge.** `claims.py merge` applies the patches in order and runs the cheap boundary check. Then
   `selfbuild.py` builds the merged tree with the native compiler, which is the real check. The
   optimistic scheme is safe because of this step: a conflict that slips past the claims is caught
   by the build, and costs only rework.

The same region model plans the build: `regions.py` says which crate steps a change invalidates,
and `selfbuild.py` keys each crate on its sources and on the interfaces it was built against.

## 4. What exists, measured in this port

| Part | Status | Measured |
|---|---|---|
| Claims and lanes (`claims.py`, `regions.py`) | built, 9/9 self-tests with controls | At milestone M7, 138 units could start at once under the boundary rule, against 5 under file-level planning. On the past waves, no redo would have been needed. |
| Native compiler building itself (`selfbuild.py`) | built | All 76 stage-1 crates and the link in 631 s with 4 processes (stage0: 14254 s). The critical path is 341 s of CPU. |
| Incremental rebuild | built | Touching `global` rebuilds exactly `global`, `alloc` and `std`; a wrong key is caught as stale. |
| Early cutoff on interface bytes | in progress | Without it, a body-only edit in `heap` rebuilt `std` for nothing (240 s of CPU). |
| Proofs on the Mac | missing | The native compiler has no `theorem` step yet, so contracts are type checked but not proved. |

## 5. Limits

- **The concept pass is serial** (Amdahl's law). If it takes a tenth of the work, the speedup is
  at most 10x, however many agents run. A wrong concept costs the rework of every body that relied
  on it.
- **The check runs per crate, not per function.** On the native compiler, the `interface` step of
  `core` takes 137 s, and of a small crate a few seconds. For fast feedback an agent needs to check
  one function against a fixed interface. The compiler has the pieces (the interface of the crate
  and of its dependencies), but no command for this.
- **Proofs.** The strongest part of the idea, a body proved against its contract alone, waits for
  the prover on the Mac (milestone M4: the full `rattle` with `theorem`).
- **Cost.** Many agents at once spend more tokens in total, even when the wall time falls.
- **Independence has to be real.** Bodies that share a private helper, or a mutable data structure
  whose invariants are not in a contract, are not independent. The concept pass has to put those
  invariants in the contracts, or give the helper to one lane.

## 6. Experiment

Once the native compiler emits arm64 and builds itself (stage1b), take a bounded task from this
port and do it both ways:

- **A.** One agent does all of it.
- **B.** One agent writes the concept, `claims.py` makes the lanes, one agent per body fills it in,
  and `selfbuild.py` checks the result.

Candidate tasks: the five floating-point functions that are stubs in today's stage 1 (`mul_add`
f32/f64, `round` ties-away, two interpreter helpers), or one group of the M1 ladder's failures.

Measure:

- wall time;
- the total tokens;
- the number of check failures and rounds per body;
- the concept changes and how many bodies each forced to be redone;
- whether the final code passes the same tests.

The result goes in this file, whatever it is.

### Result 1: `kvmap` (2026-12-19)

The task: a small library crate `kvmap`, an ordered u64 map in a sorted Vec with 8 public
functions (insert, get, remove, len, range_count, merge with tie rules, parse_pairs,
format_pairs) and every edge case specified. Each arm had the same spec and the same fast
checker (`check.sh`: the native stage 1's object, interface and codegen-interface steps, about
6 s, or 0.4 s for the object step alone). The hidden tests (61 checks) ran afterwards on x86-64
Linux, and no arm saw them. Contracts were not checked: the native compiler has no contracts
step. The harness is in `scratch/exp1/` (not in git).

| arm | how | wall time | tokens | checks (failed) | hidden tests |
|---|---|---|---|---|---|
| A | one Claude agent | 1 min 57 s | 74 k | 1 (0) | 61/61 |
| B | Claude: concept agent, 17 body agents, integrator | 5 min 10 s (concept 2 min 51 s) | 1.04 M | 21 (1) | 61/61 |
| C | B with 3 candidates per body, the checker picks | 7 min 28 s | 2.63 M | 17 + bodies (0) | 61/61 |
| D-fork | one open model (Qwen3-Coder-30B-A3B, FP8, SGLang on one H100), 16 forked branches from the C concept, repairs in each branch | 22-43 s | 11 k prefilled, 2.4 k decoded | 23 (8) | crash, twice |
| D-serial | the same model writes the 16 bodies in one stream | 32-48 s | 12 k / 2.9 k | 29 (14) | crash, twice |
| D-fork-N3 | 3 samples per body from the fork | 26-63 s | 11 k / 6.0 k | 60 (17) | 61/61, then crash |

What it shows:

- **Fanning out to agents is not the method.** In B and C every agent re-read the spec, the
  guide and the concept, so B cost 14x A's tokens and took longer, for the same result. The
  concept alone took longer than all of A. No body needed a concept change, and in C all 48
  candidates passed the hidden tests when swapped in one at a time, so sampling had nothing to
  choose between. On a task this small, one strong agent wins.
- **Forking inside one model is the method, and it works as designed.** D prefilled the
  10.4 k-token prefix once: in D-fork's first round 167,306 prompt tokens were processed and 139
  were not cached. The 16 first drafts took 1.85 s on the GPU against 5.60 s for the same bodies
  in one stream; 16 streams decode at about 1,640 tokens/s in total against 196 for one (8.4x),
  48 at about 2,550. Wall time is then dominated by checking, mostly the 9-13 s full check of the
  merged crate, which is where a per-function check would pay.
- **The open model is the weak part, not Rattle.** None of its compile errors was specific to
  Rattle (all would fail in Rust too), and a crib of only what differs from Rust was enough. It
  ignored "never unwrap" (61 times; a lint caught it), and `merge` swung between `unwrap()` and
  a borrow error without converging in 3 of 6 runs. One off-by-one in `push_decimal` passed
  every check: the checker proves the code compiles, not that it is right, which is what
  contracts and the prover are for. Forked branches repaired a body the serial stream kept
  getting wrong in the same way 4 rounds in a row.

Next: a larger task (tens of functions over several modules) where one agent no longer fits in
one pass; Claude with a shared cached prefix in place of the open model; contracts checked as
part of `check.sh` once the native compiler has the step; and a per-function check, so that
checking costs per body rather than per crate.

### Result 2: better loops on the forked model, and a larger task (2026-12-19)

Same open model and fork setup as arm D, on kvmap, each variant run 2-5 times (`scratch/exp1/arms/D2`):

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

- **Generated behaviour tests are what fix wrong code.** Every failure came from three bodies
  (an off-by-one, `insert` returning the new value, `merge` never filled). Selection alone cannot
  fix a bug all samples share; the decreasing measure's middle term (failing generated tests)
  drove repairs that did, and that is where the combined loop's gain over the same loop without
  the rules comes from.
- **The measure broke the 2-cycle.** `merge`'s swing between `unwrap()` and a borrow error ended
  in 5 of 6 runs: the borrow error ranks worse than the kept `unwrap` body, so the round is
  discarded and four branches fork from the better state. Cycle detection never fired on kvmap.
- **Constraining the output moves the failure.** With `unwrap` banned, the model wrote
  `unwrap_or(&0)`, which compiles and hides the case; decoding was also 10-40x slower.
- **The checker, not the GPU, is the bottleneck.** The batch reached 3,887 tokens/s over 160
  streams (225 for one). A body costs 2-3 ms of the native arm64 compile step; the rest of each
  check is process start and loading std's interfaces, so a per-function check in a warm
  compiler process would make a candidate cost milliseconds.

**The larger task** (`cfg`: 6 modules, 87 functions, 189 hidden checks; `scratch/exp2`):

| arm | wall | tokens | hidden checks |
|---|---|---|---|
| A: one Claude agent from the fixed concept | 6 min 20 s | 133 k | **189/189** |
| the combined loop, open model, 435 branches (4 samples x 87) | 19 min (860 s of it checking) | 139 k prefilled, 108 k decoded | 0/189 (28/189 with two `unsafe` bodies removed) |

One strong model with a good concept wrote 87 bodies in 6 minutes without a single compile error.
The open model left 9 of 87 functions uncompiled, and its fast per-branch checker missed the
crate's ban on `unsafe` (fixed after the run). So far, then: the fork mechanism and the Y-loop
rules work and are measured, and the model's quality decides the outcome. The next step is the
fork loop with a strong model (Claude with a shared cached prefix), and a per-function check in
the compiler.

## 7. Parallel inside each loop

Sections 1 to 6 run many agents side by side, but each agent still loops in series: write a body,
check it, read the error, write again. With k rounds, a body takes k generations and k checks one
after the other. Because Rattle's verdict is exact, that loop can be made wide as well:

- **Sample, don't retry.** Generate N candidate bodies at once and check all N in parallel. Keep the
  first that passes. The checker decides, not a judge model, so picking among the candidates is free
  and exact. k rounds in series become one round of N: the wall time is one generation plus one check,
  as long as some candidate passes.
- **Branch on the errors.** When none passes, the failures are not all alike. Group the candidates
  by the checker's message and continue from the best few: a tree search guided by the verifier, the
  way proof search works, instead of a single chain of fixes.
- **Split a body.** A long body has parts of its own: the arms of a `match`, the steps of a proof,
  the helper lemmas a contract needs. These can be stated first and filled in in parallel, the same
  two passes one level down.
- **Prune while writing.** With access to the model's logits, the decoder can ask the type checker,
  token by token, whether the text so far can still type check, and drop the continuations that
  cannot (type-constrained decoding). A wrong candidate then dies at the first wrong token instead
  of after a whole generation and a check.

What this needs:

- **Checks that are cheap and run many at once.** One `interface` step per crate is too slow for N
  candidates of one function. Rattle's goal of under 100 ms from an edit to a binary in incremental
  mode is the scale needed. Until a per-function check exists, each candidate costs a crate check.
- **Inference that is cheap at width.** With a hosted API, N samples cost N times the tokens, though
  not N times the wait. A model we serve ourselves (section 8) shares the prompt (the concept and the
  contracts) across the N samples in one batch. Decoding is limited by memory bandwidth, so a batch
  of N takes little longer than one sample. Pruning while writing needs the logits, which only a model
  we serve gives.

Measure it in the section 6 experiment as a third arm, **C**: B with N candidates per body and the
checker picking. Count the rounds to a passing body and the tokens spent per passing body.

## 8. Models

The method does not need a model trained for Rattle. A general model that reads the language guide
and gets the compiler's messages back can write bodies against a fixed boundary. The experiment in
section 6 uses one. A model of its own could still pay off in two places, both to be decided by
that experiment:

- **Cheap body agents.** The concept needs the strongest model, but bodies against a fixed contract
  are smaller tasks. A small open model, fine-tuned on Rattle's own sources and tests, could fill in
  many bodies at once for less, with the large model left only for the concept and the hard bodies.
- **Learning from the checker.** Rattle's type checker, borrow checker and prover make a reward that
  cannot be gamed: a body checks against its contract or it does not. That suits reinforcement
  learning with verifiable rewards. Every body an agent writes, with the checker's verdict, is a
  training example.

- **Training through discrete choices.** Picking a lemma, a function to call or a pointer into
  the library is a discrete step, with no gradient. RFS ([arXiv 2612.00568](https://arxiv.org/abs/2612.00568))
  rotates `round()` by 45°, which gives a triangle wave, and uses its first Fourier term as a smooth
  surrogate gradient. In rretl-llm it helped some discrete choices (word-sense selection, digit
  arithmetic) and hurt others (variable binding, where plain softmax won), so it is one option to
  compare against STE and softmax, not a default.

Rattle itself runs natively on x86-64 Linux, which is upstream's platform, so the checker can run
beside the model on a GPU cloud such as Modal with no port. The port's Modal tools
([tools/modal/](../tools/modal/README.md)) already build `antt` and run stage0 there. A first step is
a small fine-tune, then measuring on the section 6 task whether it beats the general model on cost
for the same check-pass rate. Only then is a larger effort worth it.

## 9. What carries over from rretl-llm

[rretl-llm](https://github.com/punnerud/rretl-llm) is a research notebook on a small reasoning model
(Qwen3-1.7B), rRETL-style reversible tools and decision trees at inference time. Its domain is
physics and math, not Rattle, and its own README warns that the summaries can read stronger than
the measurements. Several of its measured lessons map onto this design one to one:

| rretl-llm | What it measured | In Rattle |
|---|---|---|
| `split_merge.py`: split, parallel sub-LLMs, merge with per-step validation | On 200 tree-shaped physics problems, correct answers went from 28 % (one pass) to 56 % (split) to **88 %** (split, each step checked, resampled on failure). The split came from the library, not from the model. | Sections 3 and 7: concept, parallel bodies, each checked by Rattle. Here the check is exact (type checker and prover) instead of substituting a value into a law. |
| `plan_split.py`, `plan_rft.py`, `tree_plan.py`: the model makes the split | With prompting alone, the plans were poor (10 % correct). RFT on plans that a verifier accepted without an answer key raised it to 33.5 %. A search tree with a fixed ranking rule reached about 60 %, close to the library's own plan. **The structure did most of the work.** | The concept pass is the hard part (section 5). Treat it as a search: candidate signatures and contracts, checked for consistency by Rattle, with the model choosing only where the search is unsure (the hybrid chooser asked about 1 question per problem). |
| RFT with a verifier (pytest, `math_verify`): sample k, keep the shortest correct trace; a WiSE-FT merge with the base model | +12 points on physics from the merge alone. Choosing among k samples helped more than a longer thinking budget. | Section 8: the checker's verdict is the reward. Section 7: sample N bodies and let the checker pick. |
| `mapper.py`: hidden states mapped linearly into a library's embedding space (bge-small), in one forward pass | For which variable each number is, the asked quantity and the laws to use: 80.5 % on synthetic problems, 85 % with a small top-k search. It needed removing about 19 of 4096 dimensions with massive activations. Plain word search (BM25) beat embeddings where the text used the library's own words. | **Axioms and lemmas as an embedded library.** Embed every axiom, lemma, contract and public signature (the prover's lemma library under `compiler/proving/`, the stated axioms, each crate's interface). A mapper from the model's state ranks which of them a body or a proof step needs (premise selection), and the tree and the checker take it from there. Keep a word-match ranking beside it: Rattle names are exact identifiers, where BM25 won. |
| The pointer protocol (`@1`, `@2`, ...) | When a tool's reading was wrong, accuracy rose from 4 % to 51 %, because the model points at numbered items instead of copying values. | The model refers to lemmas and functions by a pointer into the ranked library, never by a name it writes itself. A cited lemma then cannot be invented, the same way numbers found by a regex cannot be. |
| `think_tool.py`: tool calls while thinking | It learned to always call the tool, not *when* to call it. Traces where the tool was wrong did not teach skepticism. | Prefer a gate decided before generation (as `rretl_tool.py` does): run the check where it is cheap, and do not train the model to judge the checker. Rattle's checker is not wrong in the way a mapper is. |
| `rulesolve.py`: rules as data, branching with a verifier | Hard sudoku: 17 % greedy, 89.5 % with refining, **100 %** with 16 branches × refine. | Section 7's "branch on the errors". |
| rRETL pairs proved in Lean ([movement-lean](https://github.com/punnerud/movement-lean)) | An integer collision step undone exactly; the remainder never has to be stored. | Already used for state migration in [HOTSWAP.md](HOTSWAP.md); the same pairs (transform, residual, inverse) can carry a change of concept to the bodies that rely on it. |

What does not carry over as it is: the numbers. They come from a 1.7B model on mostly synthetic,
in-distribution problems in another domain. The experiment in section 6 has to show whether any of
it holds for Rattle code.

## 10. The Y-combinator loop: writing code as a fixpoint

The Y combinator gives a function's fixpoint, `Y f = f (Y f)`. The loop in this file looks for
one too. Let

```
f(code) = repair(code, check(code))
```

where `check` is the compiler, the tests and later the prover, and `repair` is the model. The loop
is done when `code = f(code)`: the checker has nothing left to say, so nothing changes. We call
the method the **Y-combinator loop**, after the combinator, not the accelerator.

**With a concept, it is a worklist algorithm.** The nodes are the functions, and the edges are
the concept's signatures and contracts. This is how a dataflow analysis reaches its fixpoint:

- *A changed body* that keeps its interface invalidates nothing else. This is early cutoff, and
  `selfbuild.py` already does it for crates (section 4).
- *A changed concept* puts back on the worklist only the functions that rely on what changed
  (`regions.py invalidated`).
- *Fork* iterates every function on the worklist at once, from one shared prefix (section 7). This
  is chaotic iteration, which reaches the same fixpoint as the sequential order when each step
  only adds information.

**Convergence is the hard part.** A dataflow analysis terminates because its functions are
monotone over a lattice of finite height. A model is neither monotone nor deterministic, and
experiment 1 showed the failure: arm D's `merge` swung between `unwrap()` and a borrow error, a
2-cycle that never converged in 3 of 6 runs, and the serial stream repeated the same wrong
`push_decimal` line 4 rounds in a row. Two rules make the loop terminate:

1. **Detect cycles.** Hash each body, as normalized text, per function. When a state repeats,
   the chain is cycling: stop iterating it, and fork new branches from the last state that
   compiled (tree repair, with temperature) instead.
2. **Require a decreasing measure.** A round is kept only if it lowers a well-founded measure:
   lexicographically, the number of compile errors, then failing generated tests, then failing
   lint rules, per function. A round that does not lower it is discarded. Since the measure is a
   tuple of natural numbers and every kept round lowers it, the loop stops; a budget of rounds
   bounds the discarded ones.

The second rule is Rattle's own. The Y combinator has no type in a total language: `#[total]`
recursion needs a measure that decreases, and so does this loop if it is to stop. The bootstrap is
the same shape one level up. A compiler `k` builds its own source, `F(k) = k(source)`, and the
self-build is done when `F(k) = k`, byte for byte (stage2 == stage3, wave 8). Diverse
double-compiling (section 4, W8.4) checks that the fixpoint reached from two different starts is
the same one, which is Wheeler's answer to a compiler that reproduces a backdoor as its own
fixpoint.

**How the loop fails, and what guards each failure.** Terminating is not the same as
succeeding. A fixpoint loop can go wrong in three ways, and hanging is only the first:

1. **It never converges.** A chain cycles (arm D's `merge` 2-cycle), repeats itself (the serial
   stream's `push_decimal`, 4 rounds in a row), or keeps growing the code. *Guard:* the two rules
   above. Cycle detection plus a decreasing measure and a round budget make every chain stop.
2. **It stops short of the fixpoint.** The measure no longer decreases but is not zero: one
   body never becomes right. Stopping here is not success. *Guard:* escalate instead of
   iterating. Fork more branches at a higher temperature, then give that one function to a
   stronger model, then send it back to the concept (the signature or the contract may be the
   problem), and only then ask a person. Each step is recorded with the measure it stopped at.
3. **It reaches the wrong fixpoint.** The checker has nothing to say, but the code is wrong:
   arm D's off-by-one in `push_decimal` passed every check. The loop optimizes against the
   checker, not against what is right, so it finds the checker's weakest spot (Goodhart's law).
   The worst case is a loop that can move the target: weaken a contract, delete a test, or write
   tests that agree with its own bug. Tests written by the same model can share the code's
   mistake. *Guards:*
   - *The concept is fixed for body writers.* They cannot change a signature, contract or test;
     they report `needs_concept_change`, and the concept's owner decides.
   - *Tests are written independently,* in their own branches, from the doc comment and contract
     only, before any body is seen, and they are frozen before bodies are checked against them.
   - *The prover.* A sound prover cannot be gamed: if the checker includes `theorem`, the
     fixpoint is proved correct against the contract, and the only weak spot left is the contract
     itself, which the concept owns and a person reviews. This is why the Y-combinator loop fits
     a language with a prover better than one with only tests.

The bootstrap fails in the same three ways. Output that depends on timestamps, paths or hash
seeds never reaches stage2 == stage3 (1). A compiler bug that needs a fix in its own source stops
the chain before the fixpoint (2). And a compiler that reproduces a backdoor in itself is a wrong
fixpoint (3), which is what diverse double-compiling guards: the same fixpoint reached from two
unrelated starts.


## 11. Parallel work on the Mac compiler

Three agents worked from separate Git worktrees on the same ARM64 optimization.
Their common specification was the low 32 or 64 bits of `x * (1 ± 2^k)`.
Each worktree had a distinct output and the changes were integrated one commit at a time.

| Independent task | Deliverable | Check |
| --- | --- | --- |
| Identify the native optimization path | [O3 target analysis](../tools/arm64-port/M6/OPTIMIZING.md) | Reproduce the ELF mismatch with both flag orders and test the CLI guard |
| Check the arithmetic | [AnTT module](../tools/arm64-port/M6-proof/README.md) | Seven declarations admitted without holes |
| Check the implementation | [Generated cases](../tools/arm64-port/M6-boundary/README.md) | 660 products against modular arithmetic and baseline, plus disassembly checks |

This is a real compiler change with separate mathematical and implementation checks.
The arithmetic proof does not establish that the emitter always chooses the correct
instruction. Separate worktrees isolate edits but cannot prevent semantic conflicts.
