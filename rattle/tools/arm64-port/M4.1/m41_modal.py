"""M4.1: run W9.1's stage-2 `rattle` (an x86-64 Linux ELF) on Modal's x86-64 Linux, through tests.sh.

    MODAL_PROFILE=rattle modal run m41_modal.py --test a --tag a1 [--size s|m|l] [--timeout-s 1800] [--upstream "recorded linking"]

The image is plain Debian (debian_slim) with GNU time, file and binutils. It holds the ELF (UP/rattle) and
a `git archive` of HEAD (UP/src.tar.gz: rattle, antt/lib, antt/port, antt/third_party, x86-model), unpacked
at /src; this folder's scripts are mounted at /opt/m41/scripts. UP is $M41_UP (default
scratch/m4-M4.1/up). The run's folder comes back as results/TAG/ (beside UP), with out.txt; one line goes to
ledger.tsv (beside this file), with an upper-bound cost estimate.
"""

import io
import json
import os
import pathlib
import subprocess
import tarfile
import time

import modal

HERE = pathlib.Path(__file__).resolve().parent
UP = pathlib.Path(os.environ.get("M41_UP", "/Volumes/StorSSD/rattle/scratch/m4-M4.1/up"))
CORE_RATE = 0.0473 / 3600  # $ per physical core second (tools/modal/stage0_modal.py)
GIB_RATE = 0.008 / 3600  # $ per GiB second
OVERHEAD_S = 60  # container start and teardown (generous)
SIZES = {"s": (2.0, 4096), "m": (8.0, 16384), "l": (16.0, 49152)}  # physical cores, MiB

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("bash", "coreutils", "findutils", "sed", "gawk", "grep", "time", "file", "binutils", "procps")
    .add_local_file(UP / "rattle", "/opt/m41/rattle", copy=True)
    .add_local_file(UP / "src.tar.gz", "/opt/m41/src.tar.gz", copy=True)
    .run_commands(
        "chmod 755 /opt/m41/rattle && sha256sum /opt/m41/rattle",
        "mkdir -p /src && tar -xzf /opt/m41/src.tar.gz -C /src && rm /opt/m41/src.tar.gz && ls /src",
    )
    .add_local_dir(HERE, "/opt/m41/scripts", ignore=["results", "*.tsv", "__pycache__"])
)
app = modal.App(os.environ.get("M41_APP", "rattle-m41"), image=image)


def _run(test: str, upstream: str, timeout_s: int) -> dict:
    out = pathlib.Path("/tmp/out")
    env = dict(os.environ, RATTLE="/opt/m41/rattle", SRC="/src/rattle")
    if upstream:
        env["UPSTREAM"] = upstream
    start = time.time()
    try:
        p = subprocess.run(["bash", "/opt/m41/scripts/tests.sh", test, str(out)], env=env, capture_output=True,
                           timeout=timeout_s)
        status, stdout, stderr = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        status, stdout, stderr = None, e.stdout or b"", e.stderr or b""
    wall = time.time() - start
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path in sorted(out.rglob("*")):
            if path.is_file() and "/work/" not in str(path) and path.stat().st_size < 4 << 20:
                tar.add(path, arcname=str(path.relative_to(out)))
        # The small results of the proof steps, for later comparison with the Mac's.
        for path in sorted((out / "work").glob("*")):
            if path.is_file() and path.stat().st_size < 8 << 20 and path.suffix in (
                    ".theorem", ".typing", ".contracts", ".interface", ".records", ".layouts", ".below", ".rt"):
                tar.add(path, arcname="work/" + path.name)
    return {"status": status, "wall_s": round(wall, 1), "stdout": stdout.decode("utf-8", "replace"),
            "stderr": stderr.decode("utf-8", "replace")[-20000:], "tar": buffer.getvalue()}


@app.function(cpu=SIZES["s"][0], memory=SIZES["s"][1], timeout=3600, retries=0)
def run_s(test: str, upstream: str, timeout_s: int) -> dict:
    return _run(test, upstream, timeout_s)


@app.function(cpu=SIZES["m"][0], memory=SIZES["m"][1], timeout=3 * 3600, retries=0)
def run_m(test: str, upstream: str, timeout_s: int) -> dict:
    return _run(test, upstream, timeout_s)


@app.function(cpu=SIZES["l"][0], memory=SIZES["l"][1], timeout=3 * 3600, retries=0)
def run_l(test: str, upstream: str, timeout_s: int) -> dict:
    return _run(test, upstream, timeout_s)


@app.local_entrypoint()
def main(test: str, tag: str, size: str = "m", timeout_s: int = 1800, upstream: str = ""):
    function = {"s": run_s, "m": run_m, "l": run_l}[size]
    cpu, mib = SIZES[size]
    start = time.time()
    result = function.remote(test, upstream, timeout_s)
    local_wall = time.time() - start
    folder = UP.parent / "results" / tag
    folder.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(result.pop("tar")), mode="r:gz") as tar:
        tar.extractall(folder, filter="data")
    (folder / "out.txt").write_text(result["stdout"] + "\n--- stderr ---\n" + result["stderr"])
    billed = result["wall_s"] + OVERHEAD_S
    dollars = cpu * billed * CORE_RATE + mib / 1024 * billed * GIB_RATE
    meta = {k: v for k, v in result.items() if k not in ("stdout", "stderr")}
    meta |= {"test": test, "size": size, "cpu": cpu, "memory_mib": mib, "local_wall_s": round(local_wall, 1),
             "estimate_dollars": round(dollars, 4)}
    (folder / "result.json").write_text(json.dumps(meta, indent=1))
    ledger = HERE / "ledger.tsv"
    if not ledger.exists():
        ledger.write_text("when\ttag\ttest\tcpu\tmem_mib\trun_s\tlocal_wall_s\tstatus\tdollars\n")
    with open(ledger, "a") as f:
        f.write("\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), tag, test, str(cpu), str(mib), str(result["wall_s"]),
                           str(round(local_wall, 1)), str(result["status"]), "%.4f" % dollars]) + "\n")
    print(result["stdout"][-6000:])
    print("status", result["status"], "wall", result["wall_s"], "s, estimate $%.4f" % dollars)
