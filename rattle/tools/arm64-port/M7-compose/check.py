# SPDX-License-Identifier: Apache-2.0
"""Check against the same slide model used in the native Mach-O fixture."""
import json
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import subprocess
import tempfile

here = Path(__file__).resolve().parent
if len(sys.argv) > 2:
    raise SystemExit("usage: check.py [executable]")
if len(sys.argv) == 2:
    sys.path.insert(0, str(here.parent / "M7-writes"))
    from measure import section

    exe = Path(sys.argv[1])
    model = (here / "Trace.antt").read_text()
    fields = {name: int(n, 16) for name, n in
              re.findall(r"^([a-z-]+) = (0x[0-9A-F]+)$", model, re.M)}
    syms = subprocess.check_output(["nm", exe], text=True)
    layout = subprocess.check_output(["otool", "-l", exe], text=True)
    base = int(re.search(r"sectname __text\s+segname __TEXT\s+addr (0x\w+)", layout)[1], 16)
    code = section(exe.read_bytes())
    for name, start in [("app::main.thunk", fields["call-pc"] - 32),
                        ("mylib::next.thunk", fields["entry"])]:
        addr, = re.findall(r"^([0-9a-f]+) [tT] " + re.escape(name) + "$", syms, re.M)
        if int(addr, 16) != start:
            raise ValueError(f"unexpected address of {name}")
    for pc, word in [(fields["call-pc"] - 4, 0xD2800520),
                     (fields["call-pc"], fields["bl"]),
                     (fields["entry"] + 44, fields["adds"]),
                     (fields["entry"] + 64, fields["ret"])]:
        if pc < base or struct.unpack_from("<I", code, pc-base)[0] != word:
            raise ValueError(f"unexpected instruction at {pc:#x}")
    print("Matched MOV 41, BL, ADDS and RET at the recorded native sites", flush=True)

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

    common = (here.parent / "M7-reloc-compose/Lib.antt").read_text()
    body = (here / "Trace.antt").read_text()
    (src / "Lib.antt").write_text(common)
    config["mounts"]["RelocCompose"] = str(folder)
    config["name"] = "Composed"
    project = folder / "trace"
    project.mkdir()
    (project / "antt-project.json").write_text(json.dumps(config))
    src = project / "src"
    src.mkdir()
    shutil.copyfile(here.parent / "M7-mir-step/Lib.antt", src / "Increment.antt")
    path = src / "Lib.antt"
    path.write_text(body)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    path.write_text(body.replace("lr = s.lr;", "lr = s.lr + 4;"))
    bad = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if bad.returncode != 1 or "in `composed`" not in bad.stdout:
        raise ValueError(f"expected rejection of incorrect LR: {bad.stdout[:500]}")
    print("Rejected a callee returning four bytes past its continuation")
