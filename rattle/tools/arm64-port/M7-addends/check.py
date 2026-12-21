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
    (folder / "caller.s").write_text(".text\n.globl _main\n_main:\n bl _other+12\n ret\n")
    (folder / "callee.s").write_text(".text\n.globl _other\n_other:\n nop\n nop\n nop\n ret\n")
    subprocess.run(["clang", "-arch", "arm64", "-c", "caller.s"], cwd=folder, check=True)
    subprocess.run(["clang", "-arch", "arm64", "caller.o", "callee.s", "-o", "p"], cwd=folder, check=True)

    def output(*args):
        return subprocess.check_output(args, cwd=folder, text=True)

    rel = output("otool", "-rv", "caller.o")
    if not re.search(r"^00000000 .*ADDEND.*addend = 0x0*c\s+00000000 .*BR26.*_other$", rel, re.M):
        raise ValueError(rel)
    symbols = dict((name, int(addr, 16)) for addr, name in re.findall(
        r"^([a-f0-9]+) T (_main|_other)$", output("nm", "p"), re.M))
    pc, sym = symbols["_main"], symbols["_other"]

    def word(file, address):
        row = re.search(rf"^0*{address:x}\s+([a-f0-9]{{8}})\b", output("otool", "-t", file), re.M)
        return int(row[1], 16)

    if word("caller.o", 0) != 0x94000000:
        raise ValueError("unexpected BL placeholder")
    observed = word("p", pc)
    common = (here.parent / "M7-reloc-compose/Lib.antt").read_text()
    body = (here / "Addends.antt").read_text()
    body += f"""
pub native-call : (A : Type 0) → Linked A 0x94000000 {pc} ({sym} + 12) {observed}
native-call A = positive-call A {pc} {sym} 12 omega omega refl refl omega omega
"""
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    path = src / "Lib.antt"
    path.write_text(common + "\n" + body)
    subprocess.run(cmd, check=True)
    for term in ["sym", "sym + 2 * extra"]:
        altered = body.replace("pc (sym + extra)", f"pc ({term})", 1)
        path.write_text(common + "\n" + altered)
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 1 or "in `positive-call`" not in result.stdout + result.stderr:
            raise ValueError((result.stdout + result.stderr)[:700])
        print("Rejected", term)
