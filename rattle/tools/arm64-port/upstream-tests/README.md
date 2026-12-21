# Upstream tests on Apple Silicon

From the inner `rattle/` folder, use Python 3.9+, a native arm64 Mac,
Homebrew Bash and Xcode Command Line Tools. Point `RATTLE_BIN` at a native
compiler, with its matching bundle in `RATTLE_LIB` if available. Choose a new
output directory in a path without spaces or commas. This runs trusted code
from the original repository, with a single low-priority build worker.

```sh
python3 -B tools/arm64-port/upstream-tests/check.py /tmp/rattle-upstream
```

Use `--inventory` with a different output path to count declarations without
building or executing a program. The original upstream commit
[3237c1496](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests)
must be in local git history. The script extracts its tests into the output
directory. This keeps the input sources, BUILD files and expected outputs
independent of local changes. The compiler, standard library, runtime and
build tools come from the Mac port.

## Reading the results

Each row of `cases.tsv` identifies a source location where a function whose
name ends in `_test` is called in `tests/**/BUILD.bazel`. The script reads
the syntax tree without evaluating Starlark. A comprehension counts once,
even when Bazel would expand it into many targets. For example,
`tests/main/BUILD.bazel` has one program declaration for multiple entry points.
Names computed by an expression are shown as line numbers. Inventory counts
are declaration sites, **not a percentage of Bazel targets tested**.

The 888 declarations include 794 program, 33 logic, 32 errors, 9 rattle,
8 sh, 5 joined, 3 theorem, 2 proves, 1 realigned and 1 imports test calls.
This scope excludes tests defined elsewhere in the repository and targets
created inside macros. A directory with zero sites may contain helper
programs or additional checks.

- **Pass** requires a successful unproved baseline build, arm64 architecture,
  the declared exit status and byte-for-byte stdout. Each selected program
  gets a scratch directory argument and the declared input or EOF, following
  `tests/defs.bzl`. The runner retains logs, binaries, expected bytes and both
  streams. These checks do not exercise proof, interpreter or O3 variants.
- **Fail** means the selected build or execution failed, timed out or differed
  from its oracle. Inspect the per-case files. The runner exits nonzero if a
  case fails. Infrastructure errors can abort the run before the summary.
- **Skip** is limited to four explicit x86 processor requirements in the
  assembly suite. These are CPU constraints, separate from OS constraints.
- **Unrun** carries no verdict about portability. The original realign, deep,
  generate and random helper sources have explicit `x86_64-linux` targets.
  That restriction belongs to those helpers. For instance, the random sample
  has a separate root and remains unrun. A directory or API named Linux is
  insufficient evidence of an OS restriction because the Mac runtime also
  implements a Linux-call shim.

## Recorded run on macOS 26.7.2, arm64

The native baseline run used port checkout `383ca4fbd` and compiler
`80de3b358b93` (SHA-256 `4017de8aedfd82627b5d2c9a09979bc064b93b16371e693cc50dec334b3ffbcb`).
All ten selected programs returned zero. Each output matched the upstream
file or the default empty stream. The following counts include unexpanded
declaration sites as described above.

| Suite | Pass | Fail | Skip | Unrun |
| --- | ---: | ---: | ---: | ---: |
| alignment | 0 | 0 | 0 | 1 |
| arrays | 2 | 0 | 0 | 13 |
| buffer_lists | 1 | 0 | 0 | 2 |
| config | 0 | 0 | 0 | 15 |
| deep | 0 | 0 | 0 | 1 |
| dialect | 1 | 0 | 0 | 152 |
| errors | 0 | 0 | 0 | 1 |
| expansion | 0 | 0 | 0 | 1 |
| ffi | 0 | 0 | 0 | 33 |
| files | 1 | 0 | 0 | 5 |
| first_programs | 3 | 0 | 0 | 23 |
| generate | 0 | 0 | 0 | 0 |
| language | 1 | 0 | 0 | 166 |
| library | 1 | 0 | 0 | 277 |
| main | 0 | 0 | 0 | 1 |
| outside | 0 | 0 | 0 | 0 |
| panic | 0 | 0 | 0 | 1 |
| programs | 0 | 0 | 4 | 123 |
| prover | 0 | 0 | 0 | 30 |
| random | 0 | 0 | 0 | 1 |
| rules | 0 | 0 | 0 | 4 |
| runner | 0 | 0 | 0 | 7 |
| unproved | 0 | 0 | 0 | 17 |
| **Total** | **10** | **0** | **4** | **874** |

| Program | Matched stdout bytes |
| --- | ---: |
| `arrays/cloned:cloned` | 87 |
| `arrays/filled:filled` | 843 |
| `buffer_lists:buffer_lists` | 0 |
| `dialect/boxes:boxes` | 134 |
| `files:files` | 1017 |
| `first_programs/bank:bank` | 164 |
| `first_programs/game_of_life:game_of_life` | 429 |
| `first_programs/word_frequency:word_frequency` | 267 |
| `language/comparisons:comparisons` | 0 |
| `library/formatting:opaque` | 19 |
