# SPDX-License-Identifier: Apache-2.0
"""Compare the expected AnTT bytes for all Darwin shim numbers to Apple's assembler."""
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path("../M7-writes").resolve()))
from measure import section

header = Path("../../../compiler/backend/runtime/darwin/shim.h").read_text()
table = header.split("#define RATTLE_LINUX_CALLS(X)", 1)[1].split("\n\n", 1)[0]
numbers = [int(n) for n in re.findall(r"X\((\d+),", table)]
if not numbers or len(set(numbers)) != len(numbers) or max(numbers) > 65535:
    raise SystemExit("invalid call table")
model = Path("src/Lib.antt").read_text().split("expected n =", 1)[1].split("pub call-bytes", 1)[0]
if "0xD2800000 + 32 * n + 6" not in model:
    raise SystemExit("unexpected MOVZ model")
base, *tail = [int(word, 16) for word in re.findall(r"0x[0-9A-F]+", model)]
cases = sorted(set(numbers + [0, 65535]))
source = ".text\n" + "".join(f"""
    movz x6, #{n}
    adr x16, L{n}
    ldrsw x17, [x16]
    add x16, x16, x17
    ldr x16, [x16, #64]
    ldr x16, [x16]
    blr x16
L{n}: .long 0
""" for n in cases)
with tempfile.TemporaryDirectory() as tmp:
    obj = Path(tmp) / "calls.o"
    subprocess.run(["clang", "-arch", "arm64", "-x", "assembler", "-c", "-", "-o", obj],
                   input=source, text=True, check=True)
    code = section(obj.read_bytes())
if len(code) != 32 * len(cases):
    raise SystemExit("unexpected assembly length")
for i, n in enumerate(cases):
    if code[32*i:32*i+32] != struct.pack("<8I", base + 32*n + 6, *tail, 0):
        raise SystemExit(f"unexpected encoding for call {n}")
print(f"Apple assembler matches {len(numbers)} Darwin shim numbers and MOVZ limits")
