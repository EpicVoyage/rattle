"""M4.3: run tests.sh (rattle-prove, the proof driver without Bazel) on Modal's x86-64 Linux, with M4.1's binary.

    MODAL_PROFILE=rattle modal run m43_modal.py --tests "same refusals library recorded" --tag x1 [--size m|l] [--timeout-s 3000]

As M4.1's m41_modal.py: plain Debian with GNU time, file and perl; the x86-64 ELF (UP/rattle, W9.1's stage 2,
sha256 94eab04d...187b) and the tree (UP/src.tar.gz: HEAD a46483a4d with patch.diff applied, so rattle/,
antt/lib, antt/port, antt/third_party, x86-model) in the image; this folder (scripts, crates, M4.1's c4 results)
mounted at /opt/m43. UP is $M43_UP (default scratch/m4-3/up). Results come back to results/TAG/ beside UP;
one line goes to ledger.tsv (beside this file), with an upper-bound cost estimate.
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
UP = pathlib.Path(os.environ.get("M43_UP", "/Volumes/StorSSD/rattle/scratch/m4-3/up"))
M41 = HERE.parent / "M4.1" / "results" / "c4"
CORE_RATE = 0.0473 / 3600  # $ per physical core second (as M4.1)
GIB_RATE = 0.008 / 3600  # $ per GiB second
OVERHEAD_S = 60
SIZES = {"s": (2.0, 4096), "m": (8.0, 24576), "l": (16.0, 49152)}

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("bash", "coreutils", "findutils", "sed", "gawk", "grep", "time", "file", "binutils", "procps", "perl")
    .add_local_file(UP / "rattle", "/opt/m43/rattle", copy=True)
    .add_local_file(UP / "src.tar.gz", "/opt/m43/src.tar.gz", copy=True)
    .run_commands(
        "chmod 755 /opt/m43/rattle && sha256sum /opt/m43/rattle",
        "mkdir -p /src && tar -xzf /opt/m43/src.tar.gz -C /src && rm /opt/m43/src.tar.gz && ls /src",
    )
    .add_local_dir(HERE, "/opt/m43/scripts", ignore=["results", "*.tsv", "__pycache__"])
    .add_local_dir(M41, "/opt/m43/ref/c4")
)
app = modal.App(os.environ.get("M43_APP", "rattle-m43"), image=image)


def _run(tests: str, timeout_s: int) -> dict:
    out = pathlib.Path("/tmp/m43")
    env = dict(os.environ, SRC="/src/rattle", REF="/opt/m43/ref", THREADS=str(len(os.sched_getaffinity(0))),
               CRATES="/opt/m43/scripts/crates", SAME_EXACT="1")
    start = time.time()
    try:
        p = subprocess.run(["bash", "/opt/m43/scripts/tests.sh", "/opt/m43/rattle", str(out)] + tests.split(),
                           env=env, capture_output=True, timeout=timeout_s)
        status, stdout, stderr = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        status, stdout, stderr = None, e.stdout or b"", e.stderr or b""
    wall = time.time() - start
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path in sorted(out.rglob("*")):
            rel = str(path.relative_to(out))
            if path.is_file() and not rel.startswith(("cache/", "recorded/", "library/work/")) and path.stat().st_size < 4 << 20:
                tar.add(path, arcname=rel)
        work = pathlib.Path("/tmp/out/work")
        for path in sorted(work.glob("*")):
            if path.is_file() and path.stat().st_size < 8 << 20 and not path.name.endswith(".cache"):
                tar.add(path, arcname="work/" + path.name)
    return {"status": status, "wall_s": round(wall, 1), "stdout": stdout.decode("utf-8", "replace"),
            "stderr": stderr.decode("utf-8", "replace")[-20000:], "tar": buffer.getvalue()}


@app.function(cpu=SIZES["s"][0], memory=SIZES["s"][1], timeout=3600, retries=0)
def run_s(tests: str, timeout_s: int) -> dict:
    return _run(tests, timeout_s)


@app.function(cpu=SIZES["m"][0], memory=SIZES["m"][1], timeout=3 * 3600, retries=0)
def run_m(tests: str, timeout_s: int) -> dict:
    return _run(tests, timeout_s)


@app.function(cpu=SIZES["l"][0], memory=SIZES["l"][1], timeout=3 * 3600, retries=0)
def run_l(tests: str, timeout_s: int) -> dict:
    return _run(tests, timeout_s)


@app.local_entrypoint()
def main(tests: str, tag: str, size: str = "m", timeout_s: int = 3000):
    function = {"s": run_s, "m": run_m, "l": run_l}[size]
    cpu, mib = SIZES[size]
    start = time.time()
    result = function.remote(tests, timeout_s)
    local_wall = time.time() - start
    folder = UP.parent / "results" / tag
    folder.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(result.pop("tar")), mode="r:gz") as tar:
        tar.extractall(folder, filter="data")
    (folder / "out.txt").write_text(result["stdout"] + "\n--- stderr ---\n" + result["stderr"])
    billed = result["wall_s"] + OVERHEAD_S
    dollars = cpu * billed * CORE_RATE + mib / 1024 * billed * GIB_RATE
    meta = {k: v for k, v in result.items() if k not in ("stdout", "stderr")}
    meta |= {"tests": tests, "size": size, "cpu": cpu, "memory_mib": mib, "local_wall_s": round(local_wall, 1),
             "estimate_dollars": round(dollars, 4)}
    (folder / "result.json").write_text(json.dumps(meta, indent=1))
    ledger = HERE / "ledger.tsv"
    if not ledger.exists():
        ledger.write_text("when\ttag\ttests\tcpu\tmem_mib\trun_s\tlocal_wall_s\tstatus\tdollars\n")
    with open(ledger, "a") as f:
        f.write("\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), tag, tests, str(cpu), str(mib), str(result["wall_s"]),
                           str(round(local_wall, 1)), str(result["status"]), "%.4f" % dollars]) + "\n")
    print(result["stdout"][-8000:])
    print("status", result["status"], "wall", result["wall_s"], "s, estimate $%.4f" % dollars)
