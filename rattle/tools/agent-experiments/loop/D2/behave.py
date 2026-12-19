"""D2: generated behaviour tests. The model writes small test cases from the doc comments alone; they
are compiled INTO the crate (so private functions can be tested) as `fn bt_N() -> bool`, with a `main`
that runs tests BT_START..BT_STOP and prints `ok N` / `FAIL N`. A candidate assembly (one body per
function) is built into a program and run; a panic (SIGILL) or a hang ends a process, and the run
restarts after the test that died.

Two targets:
  arm64  the native arm64-emitting compiler (tools/arm64-port/W8.4/READY: w85/native5/bootstrap) and
         the aarch64 library it built (w85/native5-std/store, cloned to arms/D2/arm64/lib), then
         P3.9/link.sh with prebuilt shim.o/threads.o; the program runs here on the Mac.
  x86    exp1's stage1/bootstrap and lib/ (x86_64-linux), and the ELF runs in the warm Modal
         container (Coder.run_elves), one process per test.

The hidden tests (exp1/private) are never read: these tests come only from the model.
"""

import concurrent.futures as cf
import os
import pathlib
import re
import shutil
import subprocess
import time

HERE = pathlib.Path(__file__).resolve().parent
# EXP1_DIR: exp1's harness (its stage1/ and lib/ are the x86 path; originally scratch/exp1).
# RATTLE_TREE: the tree whose P3.9/link.sh and darwin runtime shim.c/threads.c are used (W8.5's tree).
# ARM64_STAGE1, ARM64_LIB: the arm64-emitting compiler (release stage1b-arm64-macos-2026-12-19, sha256
# ed04ae30...) and the aarch64 core..std it built; X86_STAGE1, X86_LIB: exp1's x86 path.
EXP = pathlib.Path(os.environ.get("EXP1_DIR", HERE.parent.parent / "exp1"))
R = pathlib.Path(os.environ.get("RATTLE_TREE", "/Volumes/StorSSD/rattle/scratch/w8-W8.4/w85/tree/rattle"))
LINK_SH = R / "tools/arm64-port/P3.9/link.sh"
LIBS = "core,os,access,heap,global,alloc,std"
OBJS = ["access", "alloc", "core", "global", "heap", "os", "std"]

TARGETS = {
    "arm64": {"cc": pathlib.Path(os.environ.get("ARM64_STAGE1", HERE / "arm64/bootstrap")),
              "lib": pathlib.Path(os.environ.get("ARM64_LIB", HERE / "arm64/lib")), "target": "aarch64-macos"},
    "x86": {"cc": pathlib.Path(os.environ.get("X86_STAGE1", EXP / "stage1/bootstrap")),
            "lib": pathlib.Path(os.environ.get("X86_LIB", EXP / "lib")), "target": "x86_64-linux"},
}

MAIN = """
fn bt_env_index(name: &str, default: usize) -> usize {
    match std::env::var(name) {
        Ok(v) => {
            let mut n: usize = 0;
            for b in v.as_bytes() {
                let b = *b;
                if b < b'0' || b > b'9' {
                    return default;
                }
                n = n.saturating_mul(10).saturating_add((b - b'0') as usize);
            }
            n
        }
        Err(_) => default,
    }
}

fn main() -> u8 {
    let n: usize = __N__;
    let mut i = bt_env_index("BT_START", 0);
    let stop = bt_env_index("BT_STOP", n);
    while i < n && i < stop {
        if bt_run(i) {
            println!("ok {}", i);
        } else {
            println!("FAIL {}", i);
        }
        i = i + 1;
    }
    println!("done");
    0
}
"""


def _env():
    e = dict(os.environ)
    e["MACOSX_DEPLOYMENT_TARGET"] = "13.0"
    return e


class Builder:
    def __init__(self, task, target, workdir):
        self.task, self.target = task, target
        self.t = TARGETS[target]
        self.work = pathlib.Path(workdir)
        self.work.mkdir(parents=True, exist_ok=True)
        self.shim = self.threads = None
        if target == "arm64":
            d = self.work / "linkobj"
            d.mkdir(exist_ok=True)
            for name in ("shim", "threads"):
                src = R / f"compiler/backend/runtime/darwin/{name}.c"
                out = d / f"{name}.o"
                if not out.exists():
                    subprocess.run(["clang", "-arch", "arm64", "-Wall", "-Werror", "-O2", "-c", str(src), "-o", str(out)],
                                   check=True)
            self.shim, self.threads = d / "shim.o", d / "threads.o"

    # ------------------------------------------------------------------------------------ sources
    def write_program(self, d, bodies, tests):
        """d/src/main.rt (+ modules): the concept with `bodies` spliced in, the tests (list of
        (index, function name, block)) appended to the file of the function they test, and main."""
        d = pathlib.Path(d)
        if d.exists():
            shutil.rmtree(d)
        files = self.task.splice(bodies)
        lines_of = {}  # test index -> (file, first line, last line) for error mapping
        extra = {f: [] for f in files}
        calls = []
        for pos, (idx, fname, block) in enumerate(tests):
            file = self.task.by_name[fname]["file"]
            extra[file].append((idx, block))
            calls.append(f"        {pos} => {self.task.module_path(file)}bt_{idx}(),")
        out = {}
        for f, text in files.items():
            text = text.rstrip("\n") + "\n"
            for idx, block in extra[f]:
                head = f"\n{'pub ' if self.task.module_path(f) else ''}fn bt_{idx}() -> bool\n"
                first = text.count("\n") + 2
                text += head + block + "\n"
                lines_of[idx] = (f, first, text.count("\n"))
            out[f] = text
        root = "src/lib.rt"
        out[root] = (out[root] + "\nfn bt_run(i: usize) -> bool {\n    match i {\n" + "\n".join(calls)
                     + "\n        _ => false,\n    }\n}\n" + MAIN.replace("__N__", str(len(tests))))
        for f, text in out.items():
            name = "src/main.rt" if f == root else f
            (d / name).parent.mkdir(parents=True, exist_ok=True)
            (d / name).write_text(text)
        return lines_of

    # ------------------------------------------------------------------------------------- compile
    def _cc(self, step, d, out, *args):
        t, L = self.t, self.t["lib"]
        deps = ["--interface", f"{L}/core.interface", "--codegen-interface", f"{L}/core.codegen-interface",
                "--interface", f"{L}/std.interface", "--codegen-interface", f"{L}/std.codegen-interface"]
        cmd = ["nice", "-n", "10", str(t["cc"]), step, "--library-crates", LIBS, "--target", t["target"],
               "--crate-name", "bt", "--output", str(out)]
        if step == "object":
            cmd += deps + ["--baseline", "src/main.rt"]
        else:
            cmd += ["--unproved"] + [f"{L}/{o}.object" for o in OBJS] + list(args)
        return subprocess.run(cmd, capture_output=True, text=True, cwd=str(d))

    def compile_only(self, d):
        """The object step: (ok, messages)."""
        p = self._cc("object", d, pathlib.Path(d) / "bt.object")
        return p.returncode == 0, p.stdout + p.stderr

    def build(self, d):
        """object + link (+ Mac link): (path of the program or None, log, seconds per step)."""
        d = pathlib.Path(d)
        times = {}
        t0 = time.time()
        p = self._cc("object", d, d / "bt.object")
        times["object"] = round(time.time() - t0, 3)
        log = p.stdout + p.stderr
        if p.returncode != 0:
            return None, log, times
        t0 = time.time()
        p = self._cc("link", d, d / "bt.linked", str(d / "bt.object"))
        times["link"] = round(time.time() - t0, 3)
        log += p.stdout + p.stderr
        if p.returncode != 0:
            return None, log, times
        if self.target == "x86":
            return d / "bt.linked", log, times
        t0 = time.time()
        p = subprocess.run([str(LINK_SH), str(d / "bt.linked"), str(d / "bt")], capture_output=True, text=True,
                           env={**_env(), "SHIM_O": str(self.shim), "THREADS_O": str(self.threads),
                                "LINK_DIR": str(d / "link")})
        times["maclink"] = round(time.time() - t0, 3)
        log += p.stdout + p.stderr
        return (d / "bt" if p.returncode == 0 else None), log, times


def parse_run(stdout):
    res = {}
    done = False
    for l in stdout.splitlines():
        m = re.match(r"(ok|FAIL) (\d+)$", l.strip())
        if m:
            res[int(m.group(2))] = m.group(1) == "ok"
        elif l.strip() == "done":
            done = True
    return res, done


def run_local(prog, n, timeout_s=5):
    """Run tests 0..n-1 of a local program, restarting after a test that crashed or hung.
    Returns ({index: True/False}, {index: 'crash'|'hang'}, processes)."""
    res, dead = {}, {}
    start, procs = 0, 0
    while start < n:
        procs += 1
        try:
            p = subprocess.run([str(prog)], capture_output=True, timeout=timeout_s,
                               env={"BT_START": str(start), "PATH": "/usr/bin:/bin"})
            out, status = p.stdout.decode("utf-8", "replace"), p.returncode
        except subprocess.TimeoutExpired as e:
            out, status = (e.stdout or b"").decode("utf-8", "replace"), None
        got, done = parse_run(out)
        res.update(got)
        if done:
            break
        last = max([i for i in got] + [start - 1])
        bad = last + 1
        if bad >= n:
            break
        res[bad] = False
        dead[bad] = "hang" if status is None else "crash"
        start = bad + 1
    return res, dead, procs


def filter_tests(builder, d, tests, bodies=None, max_iter=6):
    """Drop the tests that do not compile against the concept (stub bodies, or `bodies`).
    Returns (kept tests, dropped {index: reason}, compiles)."""
    keep = list(tests)
    dropped = {}
    compiles = 0
    for _ in range(max_iter):
        lines_of = builder.write_program(d, bodies or {}, keep)
        ok, msg = builder.compile_only(d)
        compiles += 1
        if ok:
            return keep, dropped, compiles
        bad = set()
        for m in re.finditer(r"--> (src/[\w/]+\.rt):(\d+):\d+", msg):
            f, line = m.group(1), int(m.group(2))
            f = "src/lib.rt" if f == "src/main.rt" else f
            for idx, (tf, a, b) in lines_of.items():
                if tf == f and a <= line <= b:
                    bad.add(idx)
        if not bad:
            break
        for idx in bad:
            dropped[idx] = "compile"
        keep = [t for t in keep if t[0] not in bad]
    # Fallback: one compile per test (a parse error, or errors outside the tests).
    def one(t):
        dd = pathlib.Path(str(d) + f"-t{t[0]}")
        builder.write_program(dd, bodies or {}, [t])
        ok, _ = builder.compile_only(dd)
        shutil.rmtree(dd, ignore_errors=True)
        return ok
    with cf.ThreadPoolExecutor(4) as ex:
        oks = list(ex.map(one, keep))
    compiles += len(keep)
    for t, ok in zip(keep, oks):
        if not ok:
            dropped[t[0]] = "compile (alone)"
    keep = [t for t, ok in zip(keep, oks) if ok]
    lines_of = builder.write_program(d, bodies or {}, keep)
    ok, _ = builder.compile_only(d)
    compiles += 1
    if not ok:
        return [], {**dropped, **{t[0]: "together" for t in keep}}, compiles
    return keep, dropped, compiles


def run_tests(builder, d, bodies, tests, timeout_s=5):
    """Build the assembly `bodies` with `tests` in d and run them locally (arm64) or return the
    program for a remote run (x86). Returns a dict: built, passed {test index: bool}, dead, times."""
    t0 = time.time()
    builder.write_program(d, bodies, tests)
    prog, log, times = builder.build(d)
    out = {"built": prog is not None, "times": times, "passed": {}, "dead": {}, "procs": 0}
    if prog is None:
        out["log"] = log[-2000:]
        out["passed"] = {t[0]: False for t in tests}
        return out
    out["prog"] = str(prog)
    if builder.target == "arm64":
        t1 = time.time()
        res, dead, procs = run_local(prog, len(tests), timeout_s)
        out["times"]["run"] = round(time.time() - t1, 3)
        out["passed"] = {tests[p][0]: res.get(p, False) for p in range(len(tests))}
        out["dead"] = {tests[p][0]: v for p, v in dead.items()}
        out["procs"] = procs
    out["times"]["total"] = round(time.time() - t0, 3)
    return out


def read_remote(tests, runs):
    """x86: one process per test (BT_START=p, BT_STOP=p+1) in the container; runs = its results."""
    passed, dead = {}, {}
    for p, r in enumerate(runs):
        got, done = parse_run(r["stdout"])
        idx = tests[p][0]
        passed[idx] = bool(got.get(p)) and done
        if not done:
            dead[idx] = "hang" if r["status"] is None else "crash"
    return passed, dead
