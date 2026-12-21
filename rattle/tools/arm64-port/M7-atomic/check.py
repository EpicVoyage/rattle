# SPDX-License-Identifier: Apache-2.0
"""Check the local byte-CAS model and, optionally, a native Quick fixture."""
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

model = (here / "src/Lib.antt").read_text()
command = [os.environ["ANTT"], "check", "-j", "1", "--no-cache"]
subprocess.run(command + [here / "src"], check=True)
project = json.loads((here / "antt-project.json").read_text())
project["mounts"] = {k: str((here/v).resolve()) for k, v in project["mounts"].items()}


def check(text, name):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "antt-project.json").write_text(json.dumps(project))
        src = root / "src"
        src.mkdir()
        (src / "Lib.antt").write_text(text)
        if name is None:
            subprocess.run(command + [src], check=True)
            return
        p = subprocess.run(command + [src], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if p.returncode != 1 or not re.search(r"[1-9][0-9]* rejected", p.stdout):
            raise SystemExit(f"expected rejection of {name}\n{p.stdout}")
        print("Rejected", name)


for original, changed in [
    ("0x08F0FC03", "0x08F07C03"),
    ("(old s) (s.regs i)", "(s.regs 3) (s.regs i)"),
    ("(byte (s.regs 3)) (s.mem p)", "(byte (s.regs 3)) (byte (s.regs 3))"),
]:
    check(model.replace(original, changed, 1), changed)

if len(sys.argv) == 2:
    obj = Path(sys.argv[1])
    code = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    entries = [(int(addr, 16), name) for addr, name in re.findall(
        r"^([0-9a-fA-F]+) [tT] (.+)$", symbols, re.M)]
    start = next(a for a, name in entries if name == "atomic::attempt")
    end = min((a for a, _ in entries if a > start), default=len(code))
    words = [x for x, in struct.iter_unpack("<I", code[start:end])]
    # MOV x3,#17; MOV x16,x6; CASALB; LSL; CMP; BFXIL.
    hits = [i for i in range(2, len(words)-3)
            if words[i-2:i] == [0xd2800223, 0xaa0603f0]
            and words[i+1:i+4] == [0xd3481cd1, 0xeb10e23f, 0xb3401e06]]
    if len(hits) != 1:
        raise SystemExit("review atomic::attempt instruction sequence")
    actual = words[hits[0]]
    check(model + f"\npub emitted : {actual} ≡ bits\nemitted = refl\n", None)
    print(f"Checked atomic::attempt CASALB {actual:#010x}")
