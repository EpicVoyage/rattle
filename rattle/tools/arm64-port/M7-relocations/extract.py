# SPDX-License-Identifier: Apache-2.0
"""Extract relocation definitions and the ARM64 append loop in one test crate."""
from pathlib import Path
import re

compiler = Path(__file__).resolve().parents[3] / "compiler"
obj = compiler / "backend/object/src"


def block(file, pattern):
    item, = re.findall("^(" + pattern + r".*?^\})", file.read_text(), re.M | re.S)
    return item


print('#![targets("aarch64-macos")]')
for file, decl in [
    (compiler / "base/src/item.rt", "struct ItemId"),
    (obj / "symbol.rt", "enum Runtime"),
    (obj / "symbol.rt", "enum Marker"),
    (obj / "symbol.rt", "enum Symbol"),
    (obj / "relocation.rt", "enum Field"),
    (obj / "relocation.rt", "struct Relocation<Target>"),
]:
    print("#[derive(Clone, Copy)]")
    print(block(file, "pub " + decl + " "))

impl = block(obj / "relocation.rt", "impl<Target: Copy> Relocation<Target>")
print(impl[:impl.index("    #[inline]")].rstrip(), "}", sep="\n")
code = block(compiler / "backend/arm64/assembler/src/assembler.rt", r"fn push_shifted\(")
sig, body = code.split(" {", 1)
print(sig)
print("""    requires { specs.Fits start relocations.now }
    ensures { out.new ≡ out.old ++ specs.shift_all start relocations.now }""")
print("{" + body)
print((Path(__file__).parent / "smoke.rt").read_text())
