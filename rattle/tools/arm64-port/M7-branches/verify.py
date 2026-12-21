#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the kernel, compare emitted words to Apple clang, and reject seeded faults."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ANTT = os.environ.get("ANTT", str(ROOT / "build/cargo-mac/release/antt"))
BACKEND = ROOT / "bootstrap/backend-a64"


def check(directory, fault=None):
    result = subprocess.run([ANTT, "check", "-j", "1", "--no-cache", "src"],
                            cwd=directory, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if fault is None:
        print(result.stdout, end="")
        result.check_returncode()
    elif result.returncode == 1 and re.search(r"src/(Lib|Header)\.antt:\d+:\d+: (TypeMismatch|Tactic|Rewrite|Unsolved|CannotInfer)", result.stdout):
        print("Rejected:", fault)
    else:
        raise RuntimeError(f"Unexpected result for {fault}: {result.stdout[:1400]}")


def oracle(tmp):
    cases = []
    for op, name in [("b", "B"), ("bl", "Bl")]:
        for d in [-134217728, -4096, -4, 0, 4, 4096, 134217724]:
            cases.append((f"{op} .{d:+}", f"emit ({name} ({integer(d)}))"))
    conditions = "Eq Ne Hs Lo Mi Pl Vs Vc Hi Ls Ge Lt Gt Le Al".split()
    for cc in conditions:
        for d in [-1048576, -4, 0, 8, 1048572]:
            cases.append((f"b.{cc.lower()} .{d:+}", f"emit (BCond {cc} ({integer(d)}))"))
    for rd in (0, 16, 30):
        for pc in (0, 4092, 4096, 16380, 16384, 16388, 4294967296):
            cases.append((f"adrp x{rd}, #{-(pc // 4096) * 4096}", f"image_base X{rd} {pc}"))
    asm = tmp / "test.s"
    obj = tmp / "test.o"
    asm.write_text(".text\n" + "".join(line + "\n" for line, _ in cases))
    subprocess.run(["clang", "-target", "arm64-apple-macos13", "-c", asm, "-o", obj], check=True)
    dump = subprocess.check_output(["otool", "-t", obj], text=True)
    words = [int(x, 16) for line in dump.splitlines() if re.match(r"^[0-9a-f]{16}\s", line)
             for x in line.split()[1:]]
    if len(words) != len(cases):
        raise RuntimeError("unexpected otool output: " + dump[:300])
    exe = tmp / "layout"
    subprocess.run(["clang", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
                    "-I", BACKEND / "container", "-I", ROOT / "compiler/backend/runtime/darwin",
                    HERE / "layout.c", "-o", exe], check=True)
    record = subprocess.check_output([exe])
    if len(record) != 56:
        raise RuntimeError("invalid C record length")
    prelude = """from RattleMiniA64.Linker.Header use header_page
from RattleMiniA64.Linker.Directory use Sizes
from native.List use take
from std.List use [], ◌∷◌
from RattleMiniA64.Code use bytes_of, emit, image_base, number_in, bytes_before
from RattleMiniA64.A64.Encoding use encode
from Rattle.object.specs.Code use little_endian
from RattleMiniA64.A64.Instructions use B, Bl, BCond, X0, X16, X30, Eq, Ne, Hs, Lo, Mi, Pl, Vs, Vc, Hi, Ls, Ge, Lt, Gt, Le, Al
from RattleIntegers.Integer use pos, negsuc
from std.Path use refl, ◌≡◌
"""
    prelude += """
abbrev pub fixture : Sizes
fixture = record { pointers = 24; rodata = 0; text = 4; variables = 8; bss = 0; locals = 0 }
pub agrees : take 56 (header_page fixture 49152) ≡ [ """ + ", ".join(map(str, record)) + """ ]
unfolding header_page
agrees = refl
"""
    (tmp / "src/Lib.antt").write_text(prelude + "".join(
        f"-- {line}\npub case-{i} : number_in (bytes_of ({expr})) ≡ {word}\n"
        f"unfolding emit image_base encode bytes_before little_endian\ncase-{i} = refl\n"
        for i, ((line, expr), word) in enumerate(zip(cases, words))))
    check(tmp)
    print(f"Apple clang: {len(cases)} matches. Darwin loader fixture: 56 bytes matched.")


def integer(d):
    return f"pos {d}" if d >= 0 else f"negsuc {-d-1}"


def main():
    check(HERE)
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name).resolve()
        project = json.loads((HERE / "antt-project.json").read_text())
        project["mounts"] = {k: str((HERE / p).resolve()) for k, p in project["mounts"].items()}
        config = tmp / "antt-project.json"
        config.write_text(json.dumps(project))
        (tmp / "src").mkdir()
        oracle(tmp)
        shutil.copytree(HERE / "src", tmp / "src", dirs_exist_ok=True)
        copy = tmp / "backend-a64"
        shutil.copytree(BACKEND / "src", copy / "src")
        backend_config = json.loads((BACKEND / "antt-project.json").read_text())
        backend_config["mounts"] = {k: str((BACKEND / p).resolve()) for k, p in backend_config["mounts"].items()}
        (copy / "antt-project.json").write_text(json.dumps(backend_config))
        project["mounts"]["RattleMiniA64"] = str(copy)
        config.write_text(json.dumps(project))
        check(tmp)
        for path, old, new in [
            ("A64/Encoding", "0x9400_0000 + imm", "0x1400_0000 + imm"),
            ("Code", "difference target (here + 4)", "difference target here"),
            ("Code", "negative (here / 4096)", "negative (here / 16384)"),
            ("Linker/Header", "header_bytes - 56", "header_bytes - 48"),
            ("Linker/Slots", "pointer.offset, 8,", "pointer.offset, 8, 8,"),
        ]:
            file = copy / "src" / (path + ".antt")
            good = file.read_text()
            if good.count(old) != 1:
                raise RuntimeError("Update mutation for " + old)
            file.write_text(good.replace(old, new))
            check(tmp, old + " -> " + new)
            file.write_text(good)


if __name__ == "__main__":
    main()
