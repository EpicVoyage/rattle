#!/usr/bin/env python3
# compare.py: the golden test of the A64 encoder. It writes A64/Golden.antt from table.txt, has antt
# compute its words and clang assemble the same lines, and compares them word by word.
import os, re, subprocess, sys

here = os.path.dirname(os.path.abspath(__file__))
# W7.2: a copy of scratch/P1.3/compare.py for W7.2's clone (BACKEND, default its bootstrap/backend-a64), with
# table.txt plus the rows of frinta and fmadd. It writes BACKEND/src/A64/Golden.antt and keeps its scratch in OUT.
repo = "/Volumes/StorSSD/rattle/scratch/w7-W7.2/after/rattle"
backend = os.environ.get("BACKEND", os.path.join(repo, "bootstrap/backend-a64"))
golden = os.path.join(backend, "src/A64/Golden.antt")
antt = os.path.join(repo, "build/cargo-mac/release/antt")
env = dict(os.environ, ANTT_CACHE_DIR="/Volumes/StorSSD/rattle/scratch/w7-W7.2/antt-cache-golden", TERM="dumb")

rows = []
for line in open(os.path.join(here, "table.txt")):
    if not line.strip() or line.startswith("#"):
        continue
    asm, term = line.split("|", 1)
    rows.append(([a.strip() for a in asm.split(";")], term.strip()))

names = sorted({w for _, term in rows for w in re.findall(r"(?<![0-9A-Za-z_])[A-Za-z_][A-Za-z0-9_]*", term)}
               - {"pos", "negsuc", "true", "false"},
               key=lambda w: (w.lower(), w))
uses, line = [], "   "
for name in names + ["Instruction"]:
    if len(line) + len(name) + 2 > 100:
        uses.append(line.rstrip()); line = "   "
    line += " " + name + ","
uses.append(line.rstrip(","))
body = "\n  ∷ ".join("(" + term + ")" for _, term in rows)
open(golden, "w").write(f"""-- Copyright 2026 Anthropic PBC
-- SPDX-License-Identifier: Apache-2.0

-- The golden table of the encoder, which scratch/P1.3/compare.py writes from its table.txt and
-- checks against clang. `words` has 2^32 for an instruction that doesn't encode.

from Prim.Native.Nat use ℕ, ◌^◌
from RattleIntegers.Integer use negsuc, pos
from RattleMiniA64.A64.Encoding use encode
from RattleMiniA64.A64.Instructions use
{chr(10).join(uses)}
from std.Bool use false, true
from std.List use List, [], ◌∷◌
from std.Option use none, some

abbrev pub word_or_mark : Instruction → ℕ
word_or_mark instruction = elim (encode instruction) [ some word ↦ word | none ↦ 2 ^ 32 ]

unfoldable pub words_of : List Instruction → (rest : List ℕ) → List ℕ
words_of [] rest = rest
words_of (first ∷ rest) others = word_or_mark first ∷ words_of rest others

unfoldable pub all_words : List (List Instruction) → List ℕ
all_words [] = []
all_words (first ∷ rest) = words_of first (all_words rest)

abbrev pub golden : List (List Instruction)
golden =
  {body}
  ∷ []

abbrev pub words : List ℕ
words = all_words golden
""")

def run(*args, **kw):
    return subprocess.run(args, capture_output=True, text=True, env=env, **kw)

run(antt, "fmt", golden)
check = run(antt, "check", "--no-cache", golden, cwd=backend)
print(check.stdout + check.stderr, end="")
if check.returncode != 0:
    sys.exit("antt check failed")
nf = run(antt, "nf", golden, "words", cwd=backend)
if nf.returncode != 0:
    sys.exit("antt nf failed:\n" + nf.stdout + nf.stderr)
ours = [int(n) for n in re.findall(r"\b\d+\b", nf.stdout)]

expected_none = sum(1 for asm, _ in rows if asm == ["none"])
refused = ours[len(ours) - expected_none:]
ours = ours[:len(ours) - expected_none]
rows = [(asm, term) for asm, term in rows if asm != ["none"]]
lines = [a for asm, _ in rows for a in asm]
scratch = os.environ.get("OUT", "/Volumes/StorSSD/rattle/scratch/w7-W7.2/golden-out")
os.makedirs(scratch, exist_ok=True)
with open(os.path.join(scratch, "golden.s"), "w") as f:
    f.write(".text\n" + "".join("  " + a + "\n" for a in lines))
cc = run("clang", "-c", "-arch", "arm64", "-o", os.path.join(scratch, "golden.o"), os.path.join(scratch, "golden.s"))
if cc.returncode != 0:
    sys.exit("clang failed:\n" + cc.stderr)
dump = run("otool", "-t", os.path.join(scratch, "golden.o")).stdout
theirs = [int(w, 16) for line in dump.splitlines()[2:] for w in line.split()[1:]]

print(f"antt gave {len(ours)} words, clang {len(theirs)}, for {len(lines)} lines")
bad = 0
for i in range(max(len(ours), len(theirs), len(lines))):
    a = ours[i] if i < len(ours) else None
    b = theirs[i] if i < len(theirs) else None
    text = lines[i] if i < len(lines) else "?"
    mark = "ok " if a == b else "BAD"
    if a != b:
        bad += 1
    fa = "none" if a == 2**32 else ("----" if a is None else f"{a:08x}")
    fb = "----" if b is None else f"{b:08x}"
    print(f"{mark} {fa} {fb}  {text}")
wrongly = [i for i, w in enumerate(refused) if w != 2**32]
for i in wrongly:
    print(f"BAD refusal {i}: encoded as {refused[i]:08x}")
bad += len(wrongly)
print(f"{len(refused) - len(wrongly)} of {len(refused)} invalid instructions refused")
print(f"{bad} mismatches")
sys.exit(1 if bad else 0)
