# SPDX-License-Identifier: Apache-2.0
"""Cross-check the Quick NEON opcode table with clang, including high registers."""
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, "../M7-writes")
from measure import section

ops = {
    "UNPACK_LOW": "zip1", "UNPACK_HIGH": "zip2",
    "ADD_CLAMPED": "uqadd", "SUB_CLAMPED": "uqsub",
    "ADD_CLAMPED_SIGNED": "sqadd", "SUB_CLAMPED_SIGNED": "sqsub",
    "ADD": "add", "SUB": "sub", "MULTIPLY": "mul", "EQUAL": "cmeq",
    "GREATER": "cmgt", "MIN_SIGNED": "smin", "MAX_SIGNED": "smax",
    "MIN": "umin", "MAX": "umax", "AND": "and", "OR": "orr", "XOR": "eor",
}
text = Path("neon.rt").read_text()
rows = re.findall(r"LANE_(\w+)( if width < 8)? => (return Some\()?(0x[0-9A-F]+)", text)
if {row[0] for row in rows} != set(ops):
    raise SystemExit("unexpected NEON table")
cases = []
for name, restricted, bitwise, base in rows:
    for shift, lanes in enumerate(("16b", "8h", "4s", "2d")):
        if (shift == 3 and restricted) or (bitwise and shift):
            continue
        for d, m in ((0, 1), (23, 16)):
            operation = f"{ops[name]} v{d}.{lanes}, v{d}.{lanes}, v{m}.{lanes}"
            cases.append((operation, int(base, 16) | shift << 22 | m << 16 | d << 5 | d))
with tempfile.TemporaryDirectory() as tmp:
    obj = Path(tmp) / "neon.o"
    subprocess.run(["clang", "-arch", "arm64", "-x", "assembler", "-c", "-", "-o", obj],
                   input=".text\n" + "".join(op + "\n" for op, _ in cases), text=True, check=True)
    code = section(obj.read_bytes())
if len(code) != 4 * len(cases):
    raise SystemExit("wrong code length")
for (operation, expected), (actual,) in zip(cases, struct.iter_unpack("<I", code)):
    if expected != actual:
        raise SystemExit(f"{operation} expected {expected:#x}, clang emitted {actual:#x}")
print(f"Matched {len(cases)} NEON instructions with clang")

assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
for name, instructions in {
    "packed": ["fadd.4s", "fmul.4s", "fdiv.4s"],
    "flip": ["mov.s", "v24[0]", "v24[3]"],
    "shift": ["shl.4s"],
    "fused": ["fmla.4s"],
    "clamp": ["uqadd.16b"],
    "lanes": ["add.4s", "dup.4s", "mul.4s"],
    "toggle": ["dup.16b", "eor.16b"],
    "subtract": ["sub.2d"],
}.items():
    body, = re.findall(rf"^app::{name}:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
    if not (re.search(r"ldr\s+q", body) and re.search(r"str\s+q", body)
            and all(op in body for op in instructions)):
        raise SystemExit(f"missing Quick NEON sequence in {name}")
body, = re.findall(r"^app::signs:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
if "cmeq.16b" not in body or not re.search(r"ubfx\s+x", body):
    raise SystemExit("missing Quick sign mask")
