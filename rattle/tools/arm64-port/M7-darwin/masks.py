# SPDX-License-Identifier: Apache-2.0
"""Produce closed AnTT obligations for the other six-bit argument masks."""
import json
import os
import subprocess
import tempfile
from pathlib import Path


def generate(out):
    print(Path("src/Lib.antt").read_text(), file=out)
    for mask in range(64):
        if mask in (0, 21, 63):  # These three are already in Lib.antt.
            continue
        regs = [r for r in range(6) if mask & (1 << r)]
        result = f"(stub n {48 + 4 * len(regs)})"
        for r in reversed(regs):
            result = f"(with_word 0x{0x2A0003E0 + (r << 16) + r:08X} {result})"
        print(f"""
pub mask-{mask} : (n : ℕ) → n < 65536 →
    assembled (system_call n {mask}) ≡ some {result}
unfolding encoded label_in encode transfer_fields offset_bits pair_bits
mask-{mask} n h =
    let small : below_limit n 65536 ≡ some n = grind in
    rw small refl""", file=out)


project = json.loads(Path("antt-project.json").read_text())
project["mounts"] = {name: str(Path(path).resolve()) for name, path in project["mounts"].items()}
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "antt-project.json").write_text(json.dumps(project))
    src = root / "src"
    src.mkdir()
    with (src / "Lib.antt").open("w") as out:
        generate(out)
    subprocess.run([os.environ["ANTT"], "check", "-j", "1", "--no-cache", src], check=True)
