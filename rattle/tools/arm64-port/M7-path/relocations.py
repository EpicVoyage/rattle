# SPDX-License-Identifier: Apache-2.0
"""Prove linked BL encodings and their projected execution under a common slide."""
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

here = Path(__file__).resolve().parent


def verify(reloc, before, after):
    sites = re.findall(r"^([0-9a-f]+)\s+True\s+long\s+True\s+BR26\s+False\s+_rattle_linux_call$", reloc, re.M)
    if not sites or len(set(sites)) != len(sites):
        raise ValueError("missing or duplicate shim relocations")
    dst = after[3]["_rattle_linux_call"]
    text = (here / "slide.antt").read_text()
    for address in sites:
        offset = int(address, 16)
        old = struct.unpack_from("<I", before[4], offset)[0]
        word = struct.unpack_from("<I", after[4], offset)[0]
        pc = after[5] + offset
        text += f"""
pub link-{address} : (A : Type 0) → Linked A {old} {pc} {dst} {word}
link-{address} A = (refl, omega, omega, refl, refl,
    λ s slide. slide-step s {pc} {dst} {word} slide refl refl)
"""
    pc, target, word = after[:3]
    text += f"""
pub internal : (A : Type 0) (s : State A) (slide : ℕ) → s.pc ≡ {pc} + slide →
    {target} + slide < 2 ^ 64 → execute s {word} ≡ some (at s ({target} + slide) ((s.pc + 4) % 2 ^ 64))
internal A s slide = slide-step s {pc} {target} {word} slide refl refl
"""
    steps = here.parent / "M7-steps"
    config = json.loads((steps / "antt-project.json").read_text())
    config["name"] = "RelocatedCalls"
    config["mounts"]["A64Steps"] = "."
    config["mounts"] = {k: str((steps/v).resolve()) for k,v in config["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder/"antt-project.json").write_text(json.dumps(config))
        src = folder/"src"
        src.mkdir()
        (src/"Lib.antt").write_text(text)
        subprocess.run([os.environ["ANTT"], "check", "--no-cache", "-j", "1", src], check=True)
    print(f"Checked {len(sites)} native shim BL relocations and one internal BL under image slide")
