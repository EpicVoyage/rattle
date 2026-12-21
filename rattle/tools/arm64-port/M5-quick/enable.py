# SPDX-License-Identifier: Apache-2.0
"""Route Quick's flat leaf instructions to the ARM64 assembler in a build archive."""
from pathlib import Path
import re
import sys

tree = Path(sys.argv[1]).resolve() / "tree"
if (tree / ".git").exists() or not (tree / "ARM64-MACOS.md").is_file():
    raise SystemExit("expected a fresh native build archive")
src = tree / "rattle/compiler/backend/codegen/quick/src"
enc = src / "encode.rt"
text = enc.read_text()
for old, new in [
    ("        let is_used = self.is_used(label);", """        self.target_word(label, false, condition);
        let is_used = self.is_used(label);"""),
    ("        aim(&mut self.labels, label, here);", """        self.target_word(label, true, ALWAYS);
        aim(&mut self.labels, label, here);"""),
    ("pub struct Encoder {", "pub struct Encoder {\n    native: assembler::Assembler,\n    declined: bool,\n    returned: bool,\n    compared: bool,\n    open: usize,\n    targets: Vec<Option<Target>>,"),
    ("            bytes: Vec::new(),", """            native: assembler::Assembler::new(),
            declined: false,
            returned: false,
            compared: false,
            targets: Vec::new(),
            open: 0,
            bytes: Vec::new(),"""),
    ("        self.bytes.clear();", """        self.native.clear();
        self.declined = false;
        self.returned = false;
        self.compared = false;
        self.open = 0;
        self.targets.clear();
        self.bytes.clear();"""),
]:
    if text.count(old) != 1:
        raise ValueError(old)
    text = text.replace(old, new)
start = text.index("        let count = self.jumps.len();", text.index("    pub fn finish<"))
end = text.index("\n    }", start)
text = text[:start] + """        if self.declined || !self.returned || self.open != 0 || self.references.len() != 0 {
            return None;
        }
        match self.native.finish() {
            Ok(code) => Some(code),
            Err(_) => None,
        }""" + text[end:]
enc.write_text(text + Path(__file__).with_name("leaf.rt").read_text())

# Leave the emitter's label accounting intact. Unknown operations decline the
# entire function. No bytes from the x86 encoder can reach the returned Code.
supported = {
    ("control", "ret"): "out.native.emit(assembler::Instruction::Ret); out.returned = true;",
    ("words", "constant"): "out.literal(to, word);",
    ("words", "test"): "out.test_word(width, own);",
    ("words", "set_byte"): "out.set_word(condition, to);",
    ("words", "move_if"): "out.select_word(condition, to, from);",
    ("words", "move_unless_below"): "out.select_word(3, to, from);",
    ("words", "store"): "out.access_word(false, width, to, from);",
    ("words", "mov"): "out.copy_word(width, to, from);",
    ("words", "lea"): "out.address_word(width, to, from);",
    ("words", "multiply"): "out.product(width, to, from);",
    ("words", "extend"): "out.extend_word(to, from, width, is_signed);",
    ("words", "alu"): "out.binary(operator, width, to, from);",
    ("words", "immediate"): "out.immediate_word(operator, width, to, word);",
}
seen = set()
for module in ("control", "words", "floats", "vectors"):
    file = src / "encode" / (module + ".rt")
    source = file.read_text()
    def lower(match):
        key = (module, match[2])
        seen.add(key)
        body = supported.get(key, "out.declined = true;")
        return match[1] + "\n    out.bytes.push(0);\n    " + body + "\n}"
    result = re.sub(r"^(pub fn (\w+)<level l>\(out: &mut Encoder.*?^\{).*?^\}", lower, source, flags=re.M | re.S)
    file.write_text(result)
if len(seen) != 55 or not supported.keys() <= seen:
    raise ValueError("review Quick encoder entry points")

asm = tree / "rattle/compiler/backend/arm64/assembler/src"
with (asm / "assembler.rt").open("a") as out:
    out.write(Path(__file__).with_name("indexed.rt").read_text())
encoding = asm / "encode.rt"
body = encoding.read_text()
if body.count("\nfn add_offset(") != 1:
    raise ValueError("review ARM64 offset lowering")
encoding.write_text(body.replace("\nfn add_offset(", "\npub(crate) fn add_offset("))
