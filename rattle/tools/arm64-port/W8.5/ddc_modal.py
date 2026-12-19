# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

"""W8.5's copy of W8.4's step 2 on Modal (the tree's parent is now an option, --tree-parent, and
the ledger is W8.5's): run C2 (x86-64 Linux ELF of the arm64-emitting compiler) on a real x86-64 Linux
machine, and compile the shared tree's compiler crates for --compile-target aarch64-macos with selfbuild.py.

Only three things go up: C2, a tarball of the public source tree (rattle/{compiler,library,third_party,build}
of the W8.4 tree, see TREE.md) and selfbuild.py, with the .crates list (names, roots, dependencies). The tree is
unpacked at the same absolute path as on the Mac, so the crate list and every path a step sees are the Mac's.
What comes back is a tarball of the selfbuild store (interfaces, codegen interfaces, objects, the linked
Mach-O object, logs). No GitHub, no secrets.

    MODAL_PROFILE=rattle modal run ddc_modal.py --c2 C2 --tree TREE.tar.gz --crates LIST --out OUT.tar.gz
"""

import hashlib
import json
import os
import pathlib
import time

import modal

TREE_PARENT = "/Volumes/StorSSD/rattle/scratch/w8-W8.4/w85/tree"  # the default: same path as on the Mac
CORE_RATE = 0.0473 / 3600  # $ per physical core second (as tools/modal/stage0_modal.py)
GIB_RATE = 0.008 / 3600
CPU = 8.0
MEMORY = (8192, 16384)

image = modal.Image.debian_slim(python_version="3.12").apt_install("file", "procps", "time")
app = modal.App("rattle-w85", image=image)


@app.function(cpu=CPU, memory=MEMORY, timeout=3600, retries=0)
def build(c2: bytes, tree_tgz: bytes, selfbuild: bytes, crates: str, jobs: int, extra: list,
          tree_parent: str = TREE_PARENT, rattle: str = "") -> dict:
    import platform
    import subprocess
    import tarfile
    import io

    t0 = time.time()
    info = {"uname": platform.uname()._asdict(), "nproc": os.cpu_count()}
    try:
        info["cpu"] = [l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")][0]
    except Exception:
        pass
    os.makedirs(tree_parent, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(tree_tgz), mode="r:gz") as t:
        t.extractall(tree_parent)
    work = pathlib.Path("/work")
    (work / "stage1").mkdir(parents=True, exist_ok=True)
    c2_path = work / "stage1" / "bootstrap"
    c2_path.write_bytes(c2)
    c2_path.chmod(0o755)
    (work / "selfbuild.py").write_bytes(selfbuild)
    (work / "tree.crates").write_text(crates)
    info["c2_sha256"] = hashlib.sha256(c2).hexdigest()
    info["file_c2"] = subprocess.run(["file", str(c2_path)], capture_output=True, text=True).stdout.strip()
    info["unpack_s"] = round(time.time() - t0, 1)

    cmd = ["python3", str(work / "selfbuild.py"), "build", "--rattle", rattle or tree_parent + "/rattle",
           "--crates", str(work / "tree.crates"), "--stage1", str(c2_path), "--store", str(work / "store"),
           "--compile-target", "aarch64-macos", "--jobs", str(jobs), "--link"] + list(extra)
    info["cmd"] = cmd
    t1 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    info["build_s"] = round(time.time() - t1, 1)
    info["status"] = p.returncode
    info["stdout_tail"] = p.stdout[-20000:]
    info["stderr_tail"] = p.stderr[-60000:]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        t.add(str(work / "store"), arcname="store")
    info["store_tgz"] = buf.getvalue()
    info["wall_s"] = round(time.time() - t0, 1)
    return info


@app.local_entrypoint()
def main(c2: str, tree: str, crates: str, out: str, selfbuild: str = "", jobs: int = 8, tag: str = "ddc",
         extra: str = "", tree_parent: str = TREE_PARENT, rattle: str = ""):
    here = pathlib.Path(__file__).resolve().parent
    selfbuild = selfbuild or str(here.parent / "W8.4" / "selfbuild.py")
    start = time.time()
    result = build.remote(pathlib.Path(c2).read_bytes(), pathlib.Path(tree).read_bytes(),
                          pathlib.Path(selfbuild).read_bytes(), pathlib.Path(crates).read_text(), jobs,
                          extra.split() if extra else [], tree_parent, rattle)
    wall = time.time() - start
    store = result.pop("store_tgz")
    pathlib.Path(out).write_bytes(store)
    billed = max(result.get("wall_s", wall), 1) + 30
    dollars = CPU * billed * CORE_RATE + MEMORY[0] / 1024 * billed * GIB_RATE
    result["estimate_dollars"] = round(dollars, 4)
    result["local_wall_s"] = round(wall, 1)
    pathlib.Path(out + ".json").write_text(json.dumps(result, indent=1))
    with open(here / "ledger.tsv", "a") as f:
        f.write("\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), tag, str(CPU), str(MEMORY[0]),
                           str(result.get("wall_s")), str(round(dollars, 4))]) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("stdout_tail", "stderr_tail")}, indent=1))
    print(result["stderr_tail"][-3000:])


@app.function(cpu=2.0, memory=(2048, 8192), timeout=1200, retries=0)
def link_remote(c2: bytes, objects_tgz: bytes, names: list, crate_name: str = "bootstrap") -> dict:
    """C2's link step alone (--target aarch64-macos --unproved) over objects given as a tarball, in the
    order of NAMES (selfbuild.py's: by name)."""
    import io
    import subprocess
    import tarfile

    work = pathlib.Path("/work")
    (work / "stage1").mkdir(parents=True, exist_ok=True)
    c2_path = work / "stage1" / "bootstrap"
    c2_path.write_bytes(c2)
    c2_path.chmod(0o755)
    with tarfile.open(fileobj=io.BytesIO(objects_tgz), mode="r:gz") as t:
        t.extractall(work / "objects")
    cmd = [str(c2_path), "link", "--library-crates", "core,os,access,heap,global,alloc,std", "--crate-name",
           crate_name, "--output", str(work / "bootstrap"), "--unproved", "--target", "aarch64-macos"] + \
        [str(work / "objects" / ("%s.object" % n)) for n in names]
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    out = {"status": p.returncode, "stdout": p.stdout[-20000:], "stderr": p.stderr[-20000:],
           "wall_s": round(time.time() - t0, 1), "c2_sha256": hashlib.sha256(c2).hexdigest()}
    if (work / "bootstrap").exists():
        out["output"] = (work / "bootstrap").read_bytes()
    return out


@app.local_entrypoint()
def link(c2: str, store: str, out: str, tag: str = "link", crate_name: str = "bootstrap"):
    """Links a local selfbuild store's last build with C2 on Modal: OUT is the Mach-O object."""
    import io
    import tarfile

    keys = json.load(open(os.path.join(store, "last-build.json")))["keys"]
    names = sorted(keys, key=lambda n: n + ".object")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for n in names:
            t.add(os.path.join(store, "crates", n, keys[n], n + ".object"), arcname=n + ".object")
    start = time.time()
    result = link_remote.remote(pathlib.Path(c2).read_bytes(), buf.getvalue(), names, crate_name)
    wall = time.time() - start
    data = result.pop("output", None)
    if data is not None:
        pathlib.Path(out).write_bytes(data)
        result["output_sha256"] = hashlib.sha256(data).hexdigest()
    billed = wall + 30
    dollars = 2 * billed * CORE_RATE + 2 * billed * GIB_RATE
    result["estimate_dollars"] = round(dollars, 4)
    with open(pathlib.Path(__file__).resolve().parent / "ledger.tsv", "a") as f:
        f.write("\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), tag, "2.0", "2048", str(round(wall, 1)),
                           str(round(dollars, 4))]) + "\n")
    pathlib.Path(out + ".json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))


@app.function(cpu=1.0, memory=(1024, 4096), timeout=600, retries=0)
def run_remote(program: bytes, args: list) -> dict:
    """Runs an x86-64 Linux program with ARGS and gives its status, stdout and stderr."""
    import subprocess

    path = pathlib.Path("/work/program")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(program)
    path.chmod(0o755)
    t0 = time.time()
    p = subprocess.run([str(path)] + list(args), capture_output=True)
    return {"status": p.returncode, "stdout": p.stdout.decode("utf-8", "replace"),
            "stderr": p.stderr.decode("utf-8", "replace")[-20000:], "wall_s": round(time.time() - t0, 2),
            "program_sha256": hashlib.sha256(program).hexdigest()}


@app.local_entrypoint()
def run(program: str, out: str, tag: str = "run", args: str = ""):
    """Runs PROGRAM (an x86-64 Linux ELF) on Modal; OUT gets its stdout, OUT.json the rest."""
    start = time.time()
    result = run_remote.remote(pathlib.Path(program).read_bytes(), args.split() if args else [])
    wall = time.time() - start
    pathlib.Path(out).write_text(result.pop("stdout"))
    billed = wall + 30
    dollars = billed * CORE_RATE + 1 * billed * GIB_RATE
    result["estimate_dollars"] = round(dollars, 4)
    with open(pathlib.Path(__file__).resolve().parent / "ledger.tsv", "a") as f:
        f.write("\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), tag, "1.0", "1024", str(round(wall, 1)),
                           str(round(dollars, 4))]) + "\n")
    pathlib.Path(out + ".json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))
