# SPDX-License-Identifier: Apache-2.0
"""Extract the nine ARM64 distance functions, failing on missing or duplicate definitions."""

from pathlib import Path
import re
src = Path(__file__).resolve().parents[3] / "compiler/backend/arm64/encode/src/imm.rt"
text = src.read_text()
def emit(name, spec, domain=None):
    (sig, body), = re.findall(r"^((?:pub )?fn " + name + r"\([^\n]+?) (\{\n.*?^\})", text, re.M | re.S)
    print(sig)
    if domain:
        print("    requires { " + domain + " }")
    print("    ensures { result ≡ " + spec + " }")
    print(body)
print('#![targets("aarch64-macos")]')
emit("ones", "cond (leb 64 bits) (2 ^ 64 - 1) (2 ^ bits - 1)")
emit("fits_signed", "specs.fits value bits", "1 ≤ bits × bits ≤ 63")
emit("signed_field", "specs.field value bits", "1 ≤ bits × bits ≤ 32")
emit("words", "specs.words offset bits", "1 ≤ bits × bits ≤ 32")
for k in (14, 19, 26):
    emit(f"branch{k}", f"specs.words offset {k}")
emit("adr", "specs.immediate offset 21")
emit("adrp", "specs.immediate (pos (to / 4096) -ℤ pos (from / 4096)) 21")
print("fn main() -> u8 { 0 }")
