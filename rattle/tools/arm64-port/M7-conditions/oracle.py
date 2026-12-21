# SPDX-License-Identifier: Apache-2.0
"""Cross-check the runtime fixture against Apple clang, including unused NOP slots."""
from pathlib import Path
import re
import subprocess
import tempfile

source = Path(__file__).with_name("smoke.rt").read_text()
nop, = re.findall(r"let nop: u32 = (0x[\dA-F_]+);", source)
cases = re.findall(r"if !matches_words\(([^)]+)\)", source)
if len(cases) != 11:
    raise ValueError("expected eleven boundary cases")
instructions, expected = [], []
for case in cases:
    pc, dst, slot, first, second, count, reaches = case.split(", ")
    d = int(dst) - int(pc)
    near = d % 4 == 0 and -(1 << 20) <= d < 1 << 20
    far = d % 4 == 0 and -(1 << 27) <= d - 4 < 1 << 27
    if reaches != str(near or far).lower() or int(count) != (1 if near and slot == "false" else 2):
        raise ValueError(case)
    expected.extend(int(nop if x == "nop" else x, 16) for x in (first, second))
    if near:
        instructions += [f"b.eq .{d:+}", "nop"]
    elif far:
        instructions += ["b.ne .+8", f"b .{d - 4:+}"]
    else:
        instructions += ["nop", "nop"]

with tempfile.TemporaryDirectory() as tmp:
    asm, obj = Path(tmp) / "fixture.s", Path(tmp) / "fixture.o"
    asm.write_text(".text\n" + "\n".join(instructions) + "\n")
    subprocess.run(["clang", "-target", "arm64-apple-macos13", "-c", asm, "-o", obj], check=True)
    dump = subprocess.check_output(["otool", "-t", obj], text=True)
    actual = [int(x, 16) for line in dump.splitlines() if re.match(r"^[0-9a-f]{16}\s", line)
              for x in line.split()[1:]]
    for insn, want, got in zip(instructions, expected, actual, strict=True):
        if want != got:
            raise ValueError(f"{insn}: expected {want:#x}, clang gave {got:#x}")
print(f"Apple clang matched {len(actual)} words across {len(cases)} cases")
