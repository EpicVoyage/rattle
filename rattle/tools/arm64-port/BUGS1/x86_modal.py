# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""x86_modal.py: the two x86-64 Linux steps of BUGS1's check that need Linux, on Modal (one small container).

    MODAL_PROFILE=rattle modal run x86_modal.py::images --folder DIR     # DIR/NAME.imports.o + C -> DIR/NAME.image
    MODAL_PROFILE=rattle modal run x86_modal.py::runs --folder DIR       # runs DIR/run/* and writes DIR/run.tsv

`images` links each NAME.imports.o (from `rattle imports --target x86_64-linux`) with the C files listed in
NAME.c.txt, as Bazel's link_image does for a program with only C deps: the system's linker over the imports
object (which has `main`) and the C objects, with libc. gcc -O0, as Bazel's fastbuild, or the flags in
NAME.cflags.txt. `runs` runs each
executable under `ulimit -s 8192` (program_test's default), with no input, and records status and stdout.
"""
import base64, json, os, pathlib, subprocess, tempfile

import modal

app = modal.App("bugs1-x86")
image = modal.Image.debian_slim().apt_install("gcc", "libc6-dev")


@app.function(image=image, cpu=1, memory=1024, timeout=600, retries=0)
def link_images(jobs, flags):
    out = {}
    with tempfile.TemporaryDirectory() as d:
        for name, (imports, sources) in jobs.items():
            paths = []
            for i, (fname, data) in enumerate(sources):
                p = os.path.join(d, "%s-%d-%s" % (name, i, fname))
                open(p, "wb").write(base64.b64decode(data))
                paths.append(p)
            o = os.path.join(d, name + ".imports.o")
            open(o, "wb").write(base64.b64decode(imports))
            exe = os.path.join(d, name + ".image")
            r = subprocess.run(["gcc"] + flags.get(name, ["-O0"]) + ["-o", exe, o] + paths, capture_output=True, text=True)
            out[name] = {"status": r.returncode, "log": r.stdout + r.stderr,
                         "image": base64.b64encode(open(exe, "rb").read()).decode() if r.returncode == 0 else None}
    out["_uname"] = subprocess.run(["uname", "-a"], capture_output=True, text=True).stdout
    out["_gcc"] = subprocess.run(["gcc", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    return out


@app.function(image=image, cpu=1, memory=2048, timeout=600, retries=0)
def run_all(programs):
    out = {}
    with tempfile.TemporaryDirectory() as d:
        for name, data in programs.items():
            p = os.path.join(d, name)
            open(p, "wb").write(base64.b64decode(data))
            os.chmod(p, 0o755)
            work = os.path.join(d, name + ".dir")
            os.mkdir(work)
            r = subprocess.run(["sh", "-c", 'ulimit -s 8192 && exec "$0" < /dev/null', p], cwd=work,
                               capture_output=True, timeout=120)
            status = r.returncode if r.returncode >= 0 else 128 - r.returncode
            out[name] = {"status": status, "stdout": r.stdout.decode(errors="replace"),
                         "stderr": r.stderr.decode(errors="replace")[-400:]}
    return out


@app.local_entrypoint()
def images(folder: str):
    f = pathlib.Path(folder)
    jobs = {}
    for imports in sorted(f.glob("*.imports.o")):
        name = imports.name[: -len(".imports.o")]
        cs = (f / (name + ".c.txt")).read_text().split() if (f / (name + ".c.txt")).exists() else []
        jobs[name] = (base64.b64encode(imports.read_bytes()).decode(),
                      [(os.path.basename(c), base64.b64encode(open(c, "rb").read()).decode()) for c in cs])
    flags = {n: (f / (n + ".cflags.txt")).read_text().split() for n in jobs if (f / (n + ".cflags.txt")).exists()}
    out = link_images.remote(jobs, flags)
    print(out.pop("_uname").strip(), "|", out.pop("_gcc"))
    for name, r in out.items():
        print(name, "gcc status", r["status"], r["log"].strip()[:300])
        if r["image"]:
            (f / (name + ".image")).write_bytes(base64.b64decode(r["image"]))


@app.local_entrypoint()
def runs(folder: str):
    f = pathlib.Path(folder) / "run"
    programs = {p.name: base64.b64encode(p.read_bytes()).decode() for p in sorted(f.iterdir()) if p.is_file()}
    out = run_all.remote(programs)
    lines = []
    for name, r in sorted(out.items()):
        lines.append("%s\t%d\t%s" % (name, r["status"], json.dumps(r["stdout"])))
        print(lines[-1], ("stderr: " + r["stderr"].strip()) if r["stderr"].strip() else "")
    (pathlib.Path(folder) / "run.tsv").write_text("\n".join(lines) + "\n")
