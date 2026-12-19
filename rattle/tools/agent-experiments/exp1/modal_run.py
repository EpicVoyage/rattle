"""exp1: run one x86-64 Linux ELF (the linked kvmap test program) on Modal and return how it ended.

Only the ELF goes up; stdout, stderr and the exit status come back. A tiny CPU function on debian-slim.

    MODAL_PROFILE=rattle modal run modal_run.py --elf PROG --out RESULT.json [--tag TAG]

Appends one line to ledger.tsv (beside this file) with an upper-bound cost estimate.
"""

import json
import pathlib
import time

import modal

CPU = 0.25
MEMORY = 512  # MiB
CORE_RATE = 0.0473 / 3600  # $ per physical core second (as tools/modal/stage0_modal.py)
GIB_RATE = 0.008 / 3600
OVERHEAD_S = 30  # container start and teardown, billed on top of the run (generous)

image = modal.Image.debian_slim(python_version="3.12")
app = modal.App("rattle-exp1-eval", image=image)


@app.function(cpu=CPU, memory=MEMORY, timeout=300, retries=0)
def run(elf: bytes, timeout_s: int) -> dict:
    import hashlib
    import os
    import platform
    import signal
    import subprocess

    t0 = time.time()
    path = pathlib.Path("/tmp/kvtests")
    path.write_bytes(elf)
    path.chmod(0o755)
    out = {"sha256": hashlib.sha256(elf).hexdigest(), "machine": platform.machine(), "kernel": platform.release()}
    try:
        p = subprocess.run([str(path)], capture_output=True, timeout=timeout_s, cwd="/tmp")
        out["status"] = p.returncode
        out["stdout"] = p.stdout.decode("utf-8", "replace")[-200000:]
        out["stderr"] = p.stderr.decode("utf-8", "replace")[-50000:]
        if p.returncode < 0:
            out["signal"] = signal.Signals(-p.returncode).name
    except subprocess.TimeoutExpired as e:
        out["status"] = None
        out["timeout"] = timeout_s
        out["stdout"] = (e.stdout or b"").decode("utf-8", "replace")[-200000:]
        out["stderr"] = (e.stderr or b"").decode("utf-8", "replace")[-50000:]
    out["run_s"] = round(time.time() - t0, 3)
    return out


@app.local_entrypoint()
def main(elf: str, out: str, tag: str = "eval", timeout_s: int = 60):
    here = pathlib.Path(__file__).resolve().parent
    start = time.time()
    result = run.remote(pathlib.Path(elf).read_bytes(), timeout_s)
    wall = time.time() - start
    billed = max(result.get("run_s", 0), 1) + OVERHEAD_S
    dollars = CPU * billed * CORE_RATE + MEMORY / 1024 * billed * GIB_RATE
    result["estimate_dollars"] = round(dollars, 5)
    result["local_wall_s"] = round(wall, 1)
    pathlib.Path(out).write_text(json.dumps(result, indent=1))
    ledger = here / "ledger.tsv"
    if not ledger.exists():
        ledger.write_text("when\ttag\tcpu\tmem_mib\trun_s\tlocal_wall_s\tdollars\n")
    with open(ledger, "a") as f:
        f.write("\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), tag, str(CPU), str(MEMORY),
                           str(result.get("run_s")), str(round(wall, 1)), "%.5f" % dollars]) + "\n")
