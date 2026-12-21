# SPDX-License-Identifier: Apache-2.0
"""Print a small verification crate containing the production encoder bodies."""
from pathlib import Path
import re

src = Path(__file__).resolve().parents[4] / "compiler/backend/arm64/encode/src"


def definition(file, prefix):
    text = (src / file).read_text()
    matches = re.findall(r"^(" + prefix + r"[^\n]*?) (\{\n.*?^\})", text, re.M | re.S)
    if len(matches) != 1:
        raise ValueError(f"Expected one {prefix} in {file}, got {len(matches)}")
    return matches[0]


def function(file, name, contract):
    signature, block = definition(file, "pub fn " + name + r"\(")
    print(signature, "    " + contract, block, sep="\n")


def enumeration(file, name):
    signature, block = definition(file, "pub enum " + name)
    print("#[derive(Clone, Copy, PartialEq, Eq)]")
    print(signature, block)


def cases(arg, names, values):
    return "elim " + arg + " [ " + " | ".join(
        f"types.{k} ↦ {v}" for k, v in zip(names.split(), values, strict=True)) + " ]"


print('#![targets("aarch64-macos")]')
lib, branch = "lib.rt", "branch.rt"
enumeration(lib, "Cond")
enumeration(branch, "Jump")
lr, = re.findall(r"^pub const LR: u32 = [0-9]+;", (src / lib).read_text(), re.M)
print(lr)
function(lib, "field", "requires { bits < 32 }\n    ensures { result ≡ bit_and value (2 ^ bits - 1) }")
function(lib, "reg", "ensures { result ≡ bit_and n 31 }")
function(branch, "branch", "ensures { result ≡ bit_or (cond link 0x9400_0000 0x1400_0000) (bit_and offset 67108863) }")
cc = "Eq Ne Hs Lo Mi Pl Vs Vc Hi Ls Ge Lt Gt Le Al Nv"
function(lib, "cond_bits", "ensures { result ≡ " + cases("c", cc, range(16)) + " }")
function(branch, "branch_cond", "ensures { result ≡ bit_or (bit_or 0x5400_0000 (bit_and offset 524287 * 32 % 4294967296)) (" + cases("cond", cc, range(16)) + ") }")
jump = cases("op", "Br Blr Ret", ["0xD61F_0000", "0xD63F_0000", "0xD65F_0000"])
function(branch, "branch_reg", "ensures { result ≡ bit_or (" + jump + ") (bit_and rn 31 * 32 % 4294967296) }")
function(branch, "ret", "ensures { result ≡ 0xD65F_03C0 }")
function(branch, "hint", "ensures { result ≡ bit_or 0xD503_201F (bit_and n 127 * 32 % 4294967296) }")
function(branch, "nop", "ensures { result ≡ 0xD503_201F }")
enumeration(lib, "Size")
enumeration(branch, "Trap")
enumeration(branch, "Barrier")
size = cases("s", "W X", ["0", "0x8000_0000"])
function(lib, "sf", "ensures { result ≡ " + size + " }")
function(branch, "compare_branch", "ensures { result ≡ bit_or (bit_or (bit_or (" + size +
         ") (cond nonzero 0x3500_0000 0x3400_0000)) (bit_and offset 524287 * 32 % 4294967296)) (bit_and rt 31) }")
function(branch, "test_branch", """ensures {
    let b = bit_and bit 63 in
    result ≡ bit_or (bit_or (bit_or (bit_or (cond nonzero 0x3700_0000 0x3600_0000)
        (b / 32 * 2147483648 % 4294967296)) (bit_and b 31 * 524288 % 4294967296))
        (bit_and offset 16383 * 32 % 4294967296)) (bit_and rt 31)
    }""")
trap = cases("op", "Svc Hvc Brk Hlt", ["0xD400_0001", "0xD400_0002", "0xD420_0000", "0xD440_0000"])
function(branch, "exception", "ensures { result ≡ bit_or (" + trap + ") (bit_and imm16 65535 * 32 % 4294967296) }")
function(branch, "udf", "ensures { result ≡ bit_and imm16 65535 }")
barrier = cases("op", "Dsb Dmb Isb", ["0xD503_309F", "0xD503_30BF", "0xD503_30DF"])
function(branch, "barrier", "ensures { result ≡ bit_or (" + barrier + ") (bit_and option 15 * 256 % 4294967296) }")
for name, op in [("system_read", "0xD530_0000"), ("system_write", "0xD510_0000")]:
    function(branch, name, "ensures { result ≡ bit_or (bit_or " + op +
             " (bit_and sysreg 32767 * 32 % 4294967296)) (bit_and rt 31) }")
print("fn main() -> u8 { 0 }")
