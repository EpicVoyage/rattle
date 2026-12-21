# SPDX-License-Identifier: Apache-2.0
"""Combine verified encoder bodies with the production conditional branch selector."""
from pathlib import Path
import re
import subprocess
import sys

here = Path(__file__).resolve().parent
arm = here.parents[2] / "compiler/backend/arm64"


def generated(path):
    return subprocess.check_output([sys.executable, here.parent / path], text=True)


def block(text, pattern):
    item, = re.findall("^(" + pattern + r".*?^\})", text, re.M | re.S)
    return item


def contracted(text, name, contract):
    code = block(text, r"(?:pub )?fn " + name + r"\(")
    signature, body = code.split(" {", 1)
    print(signature, "    " + contract, "{" + body, sep="\n")


dist = generated("M7-distances/extract.py")
print(dist[:dist.index("fn main(")])
steps = generated("M7-steps/native/extract.py")
print("#[derive(Clone, Copy, PartialEq, Eq)]")
print(block(steps, "pub enum Cond "))
for name in ("field", "branch", "cond_bits", "branch_cond", "hint", "nop"):
    print(block(steps, "pub fn " + name + r"\("))

cc = "Eq Ne Hs Lo Mi Pl Vs Vc Hi Ls Ge Lt Gt Le Al Nv".split()


def cond_cases(arg, values):
    return f"elim {arg} [ " + " | ".join(
        f"types.{name} ↦ {value}" for name, value in zip(cc, values, strict=True)) + " ]"


bits = cond_cases("c", range(16))
if "result ≡ " + bits not in block(steps, r"pub fn cond_bits\("):
    raise ValueError("M7-steps condition codes changed")
inverse = cond_cases("c", (f"types.{cc[i ^ 1]}" for i in range(16)))
inverse_bits = cond_cases("c", (i ^ 1 for i in range(16)))
result_bits = cond_cases("result", range(16))
contracted((arm / "encode/src/lib.rt").read_text(), "invert",
           f"""ensures {{ result ≡ {inverse} }}
    ensures code {{ let k : ℕ = {result_bits} in k ≡ {inverse_bits} }}""")
assembler = (arm / "assembler/src/assembler.rt").read_text()
print("#[derive(Clone, Copy)]")
print(block(assembler, "struct Words "))
contracted(assembler, "distance", """ensures { result ≡ pos to -ℤ pos from }
    ensures bound { pos 0 -ℤ pos 4294967295 ≤ℤ result }""")
# Flatten the two module paths in the isolated crate.
assembler = assembler.replace("imm::", "").replace("branch::", "")
contracted(assembler, "condition_words", f"""requires {{ pos 0 -ℤ pos 4294967295 ≤ℤ d }}
    ensures {{
      (result.first, result.second, result.count, result.reaches) ≡
        specs.select ({bits}) ({inverse_bits}) slot
          (specs.words d 19) (specs.words (d -ℤ pos 4) 26)
    }}""")
print((here / "smoke.rt").read_text())
