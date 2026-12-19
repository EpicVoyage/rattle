# W7.6: ladder and bootstrap tooling (false BUILD-TIMEOUT, a survey that never ends)

`patch.diff` (made by `make-patch.sh` from the clone `scratch/w7-W7.6/tree`, applies with `git apply` at
`/Volumes/StorSSD/rattle`) changes tooling only, no compiler source:

- `tools/arm64-ladder/ladder.pl` (exec): on its own timeout it appends `ladder.pl: timed out after S s` to the
  build log, then exits 124. `run.sh` says BUILD-TIMEOUT only for 124 with that last line, so a compiler that
  exits 124 itself is a BUILD-FAIL. A BUILD-FAIL's detail is the log's last `error: ` line, if it has one.
- `tools/arm64-ladder/m2/stage0-a64.sh`: stage0's 124 (xargs aborting because a step exited 255, from
  `bootstrap/modules.sh` `each`/`evaluate`) becomes status 1, with a line that says so.
- `bootstrap/assemble.sh` (shared with x86): the survey stops with `error: the survey stops: ...` after
  `SURVEY_ROUNDS` rounds (500), past `SURVEY_ITEMS` items (1000000), or at an item whose type (its Concrete
  term; pointers are scalars) nests deeper than `SURVEY_DEPTH` (`MAX_TYPE_DEPTH`, 128). Stage 1's own survey
  (scratch/stage1-work, P2.4) has 43 rounds, 90617 items and depth 12; compiler/backend/abi/tables/tests/deep
  has depth 82. assemble.sh isn't in stage0-cache.sh's front sums, so bases stay valid. reference/stage0/README.md
  lists the variables.
- `tools/arm64-ladder/catalog.py` + `catalog.json`: `STAGE0_CANNOT` marks tables_fit, tables_overflow,
  deep_part, too_deep (polymorphic recursion: runtime type tables) and too_nested (runtime nesting abort) as
  not runnable, with `stage0_cannot` and `why_not_runnable`. They stay in rung m1.1 (orders and rung counts are
  unchanged), so run.sh lists them as SKIP. `flags.table_space` is recorded too.
- `tools/arm64-ladder/selftest`: a fake compiler that exits 124 at once must be BUILD-FAIL, and the hanging
  build's log must end with ladder.pl's timeout line.

Scripts here: `slot-a64.sh` (run.sh's compiler: a free wave-7 slot, the clone's stage0-a64.sh, W7.6's copy of
P0/base-core whose sums name the clone's core root), `x86-build.sh` (the same with the default x86 backend),
`make-patch.sh`.
