# Concept first, details in parallel: many agents on one Rattle program (design)

> [!NOTE]
> This is a design with an experiment still to run. Parts of it exist: the claims check
> ([tools/arm64-port/graph/](rattle/tools/arm64-port/graph/README.md): `claims.py`, `regions.py`)
> and the content-keyed self-build driver on the native compiler
> ([tools/arm64-port/W6.3/](rattle/tools/arm64-port/W6.3/README.md): `selfbuild.py`). The speedup
> claimed below is a hypothesis, not a measurement.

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
([tools/modal/](rattle/tools/modal/README.md)) already build `antt` and run stage0 there. A first step is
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
