# SPDX-License-Identifier: Apache-2.0
"""Check W-immediate semantics, mutations and optional native M6 object bytes."""
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section

command = [os.environ["ANTT"], "check", "-j", "1", "--no-cache"]
subprocess.run([sys.executable, "-B", here.parent / "M7-offset/check.py"], check=True)
subprocess.run(command + [here / "src"], check=True)
project = json.loads((here / "antt-project.json").read_text())
project["mounts"] = {k: str((here/v).resolve()) for k, v in project["mounts"].items()}
model = (here / "src/Lib.antt").read_text()


def check(source, mutation=None):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "antt-project.json").write_text(json.dumps(project))
        src = root / "src"
        src.mkdir()
        (src / "Lib.antt").write_text(source)
        if mutation is None:
            subprocess.run(command + [src], check=True)
            return
        p = subprocess.run(command + [src], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if p.returncode != 1 or not re.search(r"[1-9][0-9]* rejected", p.stdout):
            raise SystemExit(f"expected AnTT rejection of {mutation}\n{p.stdout}")
        print("Rejected", mutation)


for old, new in [("eqb k (dst bits)", "eqb k (base bits)"),
                 ("s.pc + 4", "s.pc + 8"),
                 ("w (w x + imm bits)", "w x + imm bits")]:
    check(model.replace(old, new, 1), new)

if len(sys.argv) == 2:
    obj = Path(sys.argv[1])
    code = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    entries = [(int(addr, 16), name) for addr, name in re.findall(
        r"^([0-9a-fA-F]+) [tT] (.+)$", symbols, re.M)]
    start = next(a for a, name in entries if name == "app::offsets")
    end = min((a for a, _ in entries if a > start), default=len(code))
    seen = set()
    for (bits,) in struct.iter_unpack("<I", code[start:end]):
        kind, field = bits >> 23, (bits >> 10) & 8191
        if (kind, field) not in {(34, 4095), (162, 4099)}:
            continue
        n, d = (bits >> 5) & 31, bits & 31
        if 31 in (n, d) or kind in seen:
            raise SystemExit("unexpected register or duplicate offset")
        seen.add(kind)
        op = (kind - 34) // 128
        model += f"""
pub emitted-{op} : {bits} ≡ raw {op} {field} {n} {d}
emitted-{op} = refl
"""
    if seen != {34, 162}:
        raise SystemExit("missing M6 W ADD or SUB in app::offsets")
    check(model)
