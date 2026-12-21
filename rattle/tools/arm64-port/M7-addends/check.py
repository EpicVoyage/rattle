# SPDX-License-Identifier: Apache-2.0
"""Check against the same slide model used in the native Mach-O fixture."""
import json
import re
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

here = Path(__file__).resolve().parent
steps = here.parent / "M7-steps"
config = json.loads((steps / "antt-project.json").read_text())
config["name"] = "RelocCompose"
config["mounts"]["A64Steps"] = "."
config["mounts"] = {k: str((steps / v).resolve()) for k, v in config["mounts"].items()}
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    (folder / "antt-project.json").write_text(json.dumps(config))
    src = folder / "src"
    src.mkdir()
    shutil.copyfile(here.parent / "M7-path/slide.antt", src / "Slide.antt")
    (folder / "caller.s").write_text(".text\n.globl _main\n_main:\n bl _other+12\n bl _other+8\n ret\n")
    (folder / "callee.s").write_text(".text\n.globl _before\n_before:\n nop\n nop\n.globl _other\n_other:\n nop\n nop\n nop\n ret\n")
    subprocess.run(["clang", "-arch", "arm64", "-c", "caller.s"], cwd=folder, check=True)
    # Some Apple assemblers encode -8 as a malformed type 15 relocation.
    # Replace only the 24-bit payload in the +8 ADDEND at call offset 4.
    obj = folder / "caller.o"
    data = obj.read_bytes()
    record = bytes.fromhex("04000000 080000a4 04000000")
    if data.count(record) != 1:
        raise ValueError("unexpected +8 relocation layout")
    obj.write_bytes(data.replace(record, bytes.fromhex("04000000 f8ffffa4 04000000")))
    subprocess.run(["clang", "-arch", "arm64", "caller.o", "callee.s", "-o", "p"], cwd=folder, check=True)

    def output(*args):
        return subprocess.check_output(args, cwd=folder, text=True)

    rel = output("otool", "-rv", "caller.o")
    if not re.search(r"^00000000 .*ADDEND.*addend = 0x0*c\s+00000000 .*BR26.*_other$", rel, re.M):
        raise ValueError(rel)
    if not re.search(r"^00000004 .*ADDEND.*addend = 0xfffff8\s+00000004 .*BR26.*_other$", rel, re.M):
        raise ValueError(rel)
    symbols = dict((name, int(addr, 16)) for addr, name in re.findall(
        r"^([a-f0-9]+) T (_main|_other)$", output("nm", "p"), re.M))
    pc, sym = symbols["_main"], symbols["_other"]

    def word(file, address):
        for line in output("otool", "-t", file).splitlines()[2:]:
            start, *words = line.split()
            offset = address - int(start, 16)
            if offset % 4 == 0 and 0 <= offset // 4 < len(words):
                return int(words[offset // 4], 16)
        raise ValueError((file, address))

    if any(word("caller.o", offset) != 0x94000000 for offset in (0, 4)):
        raise ValueError("unexpected BL placeholder")
    observed = word("p", pc)
    negative = word("p", pc + 4)
    common = (here.parent / "M7-reloc-compose/Lib.antt").read_text()
    body = (here / "Addends.antt").read_text()
    body += f"""
pub native-call : (A : Type 0) → Linked A 0x94000000 {pc} ({sym} + 12) {observed}
native-call A = positive-call A {pc} {sym} 12 omega omega refl refl omega omega

pub native-negative : (A : Type 0) → Linked A 0x94000000 {pc + 4} ({sym} - 8) {negative}
native-negative A = negative-call A {pc + 4} {sym} 16777208 omega omega omega refl refl omega omega
"""
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    path = src / "Lib.antt"
    path.write_text(common + "\n" + body)
    subprocess.run(cmd, check=True)
    for old, new, claim in [
        ("pc (sym + extra)", "pc sym", "positive-call"),
        ("pc (sym + extra)", "pc (sym + 2 * extra)", "positive-call"),
        ("pc (sym - magnitude field)", "pc (sym + magnitude field)", "negative-call"),
        ("magnitude field < sym + 1", "magnitude field < sym + 2", "exact-subtraction"),
        ("pc + magnitude field < sym + 134217729", "pc + magnitude field < sym + 134217733", "negative-call"),
    ]:
        if old not in body:
            raise ValueError(old)
        altered = body.replace(old, new, 1)
        path.write_text(common + "\n" + altered)
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 1 or f"in `{claim}`" not in result.stdout + result.stderr:
            raise ValueError((result.stdout + result.stderr)[:700])
        print("Rejected", new, flush=True)
