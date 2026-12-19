# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""Links and runs variant B's x86-64 Linux objects on a real x86-64 Linux machine (Modal, Debian's
toolchain). Only a tarball goes up: the programs' objects (compiled from LLVM IR on the Mac with
Homebrew's clang, -target x86_64-unknown-linux-gnu), their generated system-call wrappers (.sys.c) and
rt/. Debian's gcc compiles the C runtime and links. Each program runs with a timeout; its exit status
and output come back as JSON. No GitHub, no secrets.

    MODAL_PROFILE=rattle modal run linux_modal.py --bundle BUNDLE.tar.gz --out RESULT.json
"""

import json
import pathlib
import subprocess
import tarfile
import time

import modal

CORE_RATE = 0.0473 / 3600  # $ per physical core second (as tools/modal/stage0_modal.py)
MEM_RATE = 0.00000222      # $ per GiB second, roughly

image = modal.Image.debian_slim(python_version="3.12").apt_install("gcc", "libc6-dev", "file", "binutils")
app = modal.App("rattle-variant-b", image=image)


@app.function(timeout=900, retries=0, cpu=1.0, memory=1024)
def run(bundle: bytes) -> dict:
    t0 = time.time()
    work = pathlib.Path("/tmp/vb")
    work.mkdir(parents=True, exist_ok=True)
    (work / "b.tar.gz").write_bytes(bundle)
    with tarfile.open(work / "b.tar.gz") as t:
        t.extractall(work, filter="data")
    out = {"uname": subprocess.run(["uname", "-a"], capture_output=True, text=True).stdout.strip(),
           "gcc": subprocess.run(["gcc", "--version"], capture_output=True, text=True).stdout.splitlines()[0],
           "programs": {}}
    rt = work / "rt"

    def sh(cmd, **kw):
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", **kw)
        return p.returncode, (p.stdout + p.stderr)[-4000:]

    for name in ("rt.c", "sys_linux_x86_64.c"):
        code, log = sh(["gcc", "-O2", "-c", str(rt / name), "-o", str(work / (name + ".o"))])
        out["compile " + name] = [code, log]
    for obj in sorted((work / "progs").glob("*.o")):
        prog = obj.stem
        r = {}
        code, log = sh(["gcc", "-O2", "-c", str(obj.with_suffix(".sys.c")), "-o", str(work / (prog + ".wrap.o"))])
        r["wrap"] = [code, log]
        exe = work / prog
        code, log = sh(["gcc", "-o", str(exe), str(obj), str(work / (prog + ".wrap.o")), str(work / "rt.c.o"),
                        str(work / "sys_linux_x86_64.c.o"), "-lpthread"])
        r["link"] = [code, log]
        if code == 0:
            r["file"] = sh(["file", str(exe)])[1].strip()
            try:
                p = subprocess.run([str(exe)], capture_output=True, timeout=20)
                r["status"] = p.returncode if p.returncode >= 0 else 128 - p.returncode
                r["stdout"] = p.stdout.decode(errors="replace")[-2000:]
                r["stderr"] = p.stderr.decode(errors="replace")[-2000:]
            except subprocess.TimeoutExpired:
                r["status"] = "timeout"
        out["programs"][prog] = r
    wall = time.time() - t0
    out["wall"] = wall
    out["cost_estimate_usd"] = round(wall * (1.0 * CORE_RATE + 1.0 * MEM_RATE), 5)
    return out


@app.local_entrypoint()
def main(bundle: str, out: str):
    result = run.remote(pathlib.Path(bundle).read_bytes())
    pathlib.Path(out).write_text(json.dumps(result, indent=1))
    for k, v in result["programs"].items():
        print(k, v.get("status"), repr(v.get("stdout", ""))[:100], v["link"][0])
    print("wall %.1f s, estimated $%s" % (result["wall"], result["cost_estimate_usd"]))
