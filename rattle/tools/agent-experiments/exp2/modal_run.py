"""exp2: run the x86-64 Linux ELFs of the hidden test apps on Modal and return every check's verdict.

Only the ELFs (and runapps.py) go up; the verdicts, statuses and stderr tails come back. A tiny CPU function
on debian-slim (exp1's modal_run.py, for several apps, with runapps.py's resume-after-crash).

    MODAL_PROFILE=rattle modal run modal_run.py --elfs DIR --apps apps.json --out RESULT.json [--tag TAG]

DIR holds one ELF per app, named as the app. Appends one line to ledger.tsv (beside this file) with an
upper-bound cost estimate.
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

image = modal.Image.debian_slim(python_version="3.12").add_local_python_source("runapps")
app = modal.App("rattle-exp2-eval", image=image)


@app.function(cpu=CPU, memory=MEMORY, timeout=600, retries=0)
def run(elfs: dict, apps: dict, timeout_s: int) -> dict:
    import hashlib
    import os
    import platform

    import runapps

    t0 = time.time()
    paths = {}
    for name, data in elfs.items():
        p = pathlib.Path("/tmp") / name
        p.write_bytes(data)
        p.chmod(0o755)
        paths[name] = str(p)
    os.chdir("/tmp")
    out = {"machine": platform.machine(), "kernel": platform.release(),
           "sha256": {n: hashlib.sha256(d).hexdigest() for n, d in elfs.items()}}
    out["apps"] = runapps.run_all(paths, apps, timeout_s)
    out["run_s"] = round(time.time() - t0, 3)
    return out


@app.local_entrypoint()
def main(elfs: str, apps: str, out: str, tag: str = "eval", timeout_s: int = 20):
    here = pathlib.Path(__file__).resolve().parent
    a = json.loads(pathlib.Path(apps).read_text())
    data = {n: (pathlib.Path(elfs) / n).read_bytes() for n in a}
    start = time.time()
    result = run.remote(data, a, timeout_s)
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
