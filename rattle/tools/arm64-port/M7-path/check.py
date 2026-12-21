# SPDX-License-Identifier: Apache-2.0
"""Trace a verified source example through two MIR paths and a native link."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
root = here.parents[2]
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section
from relocations import verify


def trace(path):
    symbols = subprocess.check_output(["nm", path], text=True)
    addresses = {s: int(a, 16) for a, s in re.findall(r"^([0-9a-f]+) [tT] (\S+)$", symbols, re.M)}
    layout = subprocess.check_output(["otool", "-l", path], text=True)
    base = int(re.search(r"sectname __text\s+segname __TEXT\s+addr (0x\w+)", layout)[1], 16)
    text = section(path.read_bytes())
    start = addresses["app::main.thunk"]
    words = struct.unpack_from("<9I", text, start-base)
    if words[7] != 0xd2800520:
        raise ValueError(f"expected mov x0,#41, got {words[7]:#x}")
    return start+32, addresses["mylib::next.thunk"], words[8], addresses, text, base


def prove(folder, samples):
    source = here.parent / "M7-branches"
    config = json.loads((source / "antt-project.json").read_text())
    config["mounts"] = {k: str((source/v).resolve()) for k,v in config["mounts"].items()}
    (folder / "antt-project.json").write_text(json.dumps(config))
    src = folder / "src"
    shutil.copytree(source / "src", src)
    with (src / "Lib.antt").open("a") as out:
        for name, pc, target, word in samples:
            direction = "forward" if target >= pc else "backward"
            n = (target-pc)//4 if target >= pc else (pc-target)//4-1
            arg = min(pc, target)
            print(f"""
pub {name}-bytes : call_at {pc} {target} ≡ piece 4 {word}
{name}-bytes = call-code {pc} {target} {word % 67108864} (field-{direction} {arg} {n} omega)

pub {name}-reaches : Reaches 37 {pc} {target} (piece 4 {word})
unfolding call_at emit encode
{name}-reaches = rw (← {name}-bytes) (direct-{direction} {arg} {n} omega).1
""", file=out)
    subprocess.run([os.environ["ANTT"], "check", "--no-cache", "-j", "1", src], check=True)


def replay_arg(word):
    # A copied proof cache records paths from the original checkout.
    cache = os.getenv("RATTLE_PROVE_CACHE") or Path(os.getenv("XDG_CACHE_HOME") or Path.home()/".cache")/"rattle-prove"
    for key, actual in (("RATTLE_PROVE_KEY_CACHE", cache),
                        ("RATTLE_PROVE_KEY_SOURCE", os.getenv("RATTLE_SOURCE") or root)):
        old = os.getenv(key)
        if old and Path(word).is_relative_to(old):
            return str(Path(actual).resolve() / Path(word).relative_to(old))
    return word


def check(work):
    compiler = os.environ["RATTLE_BIN"]
    exe = work/"p"
    proof = work/"p.build/prove"
    if not exe.exists():
        subprocess.run(["/opt/homebrew/bin/bash", root/"tools/rattle-mac/build.sh",
                        root/"tests/rattle-mac/prove-std.crates", "--prove", "-o", exe], check=True)
    if exe.read_bytes() != (proof/"p").read_bytes() or not (proof/"p.mir").stat().st_size:
        raise ValueError("missing verdict MIR or changed driver executable")
    roots, objects = [], []
    for line in (proof/"objects.tsv").read_text().splitlines():
        if line.startswith("crate\t"):
            _, name, directory = line.split("\t")
            args = (Path(directory)/f"{name}.object.words").read_text().splitlines()
            args.remove("--baseline")
            args = [replay_arg(arg) for arg in args]
            roots.append(work/f"{name}.mir")
            args[args.index("--output")+1] = roots[-1]
            subprocess.run([compiler, "mir", *args], check=True)
            objects.append(Path(directory)/f"{name}.rto")
    end = work/"end"
    subprocess.run([compiler, "interpret", "--crate-name", "app", "--output", end, *roots], check=True)
    obj = work/"linked.o"
    subprocess.run([compiler, "link", "--unproved", "--crate-name", "app", "--target",
                    "aarch64-macos", "--output", obj, *objects], check=True)
    before, after = trace(obj), trace(exe)
    if before[2] != after[2]:
        raise ValueError("internal BL changed")
    reloc = subprocess.check_output(["otool", "-rv", obj], text=True)
    verify(reloc, before, after)
    at = int(re.search(r"^([0-9a-f]+)\s+True\s+long\s+True\s+BR26\s+False\s+_rattle_linux_call$", reloc, re.M)[1], 16)
    if struct.unpack_from("<I", before[4], at)[0] != 0x94000000:
        raise ValueError("missing unresolved BL")
    foreign = struct.unpack_from("<I", after[4], at)[0]
    prove(work, [("object-call", *before[:3]), ("linked-call", *after[:3]),
                 ("shim-call", after[5]+at, after[3]["_rattle_linux_call"], foreign)])
    subprocess.run(["codesign", "-v", exe], check=True)
    subprocess.run([sys.executable, "-B", here.parent/"M7-mir-step/check.py",
                    "--artifacts", work/"mylib.mir", proof/"p.mir", obj, exe], check=True)
    subprocess.run([sys.executable, "-B", here.parent/"M7-compose/check.py", exe], check=True)
    check_execution(exe, end)


def check_execution(exe, end):
    if subprocess.run([exe], env=dict(os.environ, RATTLE_STACK_BYTES="262144"),
                      timeout=20).returncode != 42 or end.read_text() != "returned 42\n":
        raise ValueError("expected 42 from both paths")
    invalid = subprocess.run([exe], env=dict(os.environ, RATTLE_STACK_BYTES="lots"),
                             stderr=subprocess.PIPE, timeout=20)
    if invalid.returncode != -signal.SIGTRAP or b"RATTLE_STACK_BYTES is not a number" not in invalid.stderr:
        raise ValueError(f"unexpected stack configuration failure: {invalid.returncode}, {invalid.stderr!r}")
    print("Invalid stack configuration produced the expected diagnostic and SIGTRAP")
    print("Interpreter and signed executable returned 42. Checked three branch encodings plus the relocated calls.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
