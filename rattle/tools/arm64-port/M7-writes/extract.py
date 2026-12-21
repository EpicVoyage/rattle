# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import subprocess
import re
import sys

here = Path(__file__).resolve().parent
arm = here.parents[2] / "compiler/backend/arm64"
assembler = (arm / "assembler/src/assembler.rt").read_text()
data = (arm / "encode/src/data.rt").read_text()
lib = (arm / "encode/src/lib.rt").read_text()


def block(text, pattern):
    item, = re.findall("^(" + pattern + r".*?^\})", text, re.M | re.S)
    return item


def function(text, name, contract=""):
    code = block(text, r"(?:pub )?fn " + name + r"\(")
    sig, body = code.split(" {", 1)
    print(sig, contract, "{" + body, sep="\n")


def definition(text, pattern):
    print("#[derive(Clone, Copy)]")
    print(block(text, pattern))


base = subprocess.check_output([sys.executable, here.parent / "M7-conditions/extract.py"], text=True)
print(base[:base.index("// SPDX-License-Identifier: Apache-2.0")])
print("ghost { from native.List use get_elem? as item_at };")
print("#[derive(Clone, Copy, PartialEq, Eq)]")
print(block(lib, "pub enum Size "))
definition(data, "pub enum Arith ")
def value(text, name, expr):
    function(text, name, "    ensures { result ≡ " + expr + " }")


size = "elim s [ types.W ↦ 0 | types.X ↦ 0x8000_0000 ]"
opcode = "elim op [ types.Add ↦ 0 | types.Adds ↦ 0x2000_0000 | types.Sub ↦ 0x4000_0000 | types.Subs ↦ 0x6000_0000 ]"
value(lib, "reg", "bit_and n 31")
value(lib, "sf", size)
value(data, "arith_bits", opcode)
value(data, "arith_imm", f"specs.arith ({size}) ({opcode}) rd rn imm")
value(data, "pc_relative", "specs.pcword op rd offset")
value(data.replace("fn adr(", "fn adr_data("), "adr_data", "specs.pcword 0x1000_0000 rd offset")
definition(assembler, "pub struct Label ")
definition(assembler, "enum Slot ")
definition(assembler, "struct Fixup ")
assembler = (assembler.replace("imm::", "").replace("branch::", "")
             .replace("data::adr(", "adr_data(").replace("data::arith_imm", "arith_imm"))
value(assembler, "branch_word", "specs.direct link (specs.words d 26)")
function(assembler, "address_words", """    requires { pos 0 -ℤ pos 4294967295 ≤ℤ d }
    ensures { (result.first, result.second, result.count, result.reaches) ≡ specs.address rd d slot }""")
function(assembler, "write", """    requires { at + 4 ≤ length bytes.old }
    ensures { bytes.new ≡ take at bytes.old ++ (specs.little_endian 4 word ++ drop (at + 4) bytes.old) }""")
function(assembler, "write_words", """    requires { at + 8 ≤ length bytes.old }
    ensures prefix { take at bytes.new ≡ take at bytes.old }
    ensures { result ≡ words.reaches }
    ensures buffer {
        bytes.new ≡ cond words.reaches
        (take at bytes.old ++ (specs.little_endian 4 words.first ++
           (specs.little_endian 4 words.second ++ drop (at + 8) bytes.old))) bytes.old
    }""")
function(assembler, "fill", """    requires {
        fixup.offset + (elim fixup.slot [ types.Branch _ ↦ 4 | types.Condition _ ↦ 8 | types.Address _ ↦ 8 ]) ≤ length bytes.old
    }
    ensures exact { (result, bytes.new) ≡ specs.step bytes.old fixup target false }
    ensures failure { result ≡ false → bytes.new ≡ bytes.old }
    ensures prefix { take fixup.offset bytes.new ≡ take fixup.offset bytes.old }
    ensures suffix {
        let end : ℕ = fixup.offset + (elim fixup.slot [ types.Branch _ ↦ 4 | types.Condition _ ↦ 8 | types.Address _ ↦ 8 ]) in
        drop end bytes.new ≡ drop end bytes.old
    }""")
function(assembler, "fill_compact", """    requires { fixup.offset + 4 ≤ length bytes.old }
    ensures exact { (result, bytes.new) ≡ specs.step bytes.old fixup target true }
    ensures failure { result ≡ false → bytes.new ≡ bytes.old }
    ensures prefix { take fixup.offset bytes.new ≡ take fixup.offset bytes.old }
    ensures suffix { drop (fixup.offset + 4) bytes.new ≡ drop (fixup.offset + 4) bytes.old }""")
function(assembler, "bound_offset", """    requires { specs.Bound labels.now label.index }
    ensures { item_at labels.now label.index ≡ Some (Some result) }""")
function(assembler, "with_jumps", """    requires { specs.Ready fixups.now labels.now compact (length bytes.old) }
    ensures { (result, bytes.new) ≡ specs.run specs.step bytes.old fixups.now labels.now compact }""")
print((here / "smoke.rt").read_text())
