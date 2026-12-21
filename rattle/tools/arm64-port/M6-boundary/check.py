# SPDX-License-Identifier: Apache-2.0
"""Compare native wrapping products with a Python oracle and inspect ARM64."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[3]
runtime = root / "compiler/backend/runtime/darwin"
compiler = Path(sys.argv[1]).resolve()


def literal(value, typ):
    bits = int(typ[1:])
    value %= 1 << bits
    if typ.startswith("i") and value >= 1 << (bits - 1):
        value -= 1 << bits
        if value == -(1 << (bits - 1)):
            return typ + "::MIN"
    return str(value)


def fixture(path):
    lines = ['#![targets("aarch64-macos")]']
    checks = []
    tests = {}
    for typ in ("i32", "u32", "i64", "u64"):
        bits = int(typ[1:])
        sign = 1 << (bits - 1)
        inputs = [0, 1, -1, 2, -2, sign, sign-1, sign+1, 0x5555555555555555,
                  0xAAAAAAAAAAAAAAAA, 0x89ABCDEF01234567]
        factors = [0, 1, 2, 3, -1, -3, 5, 23, -23, (1 << 30)+1, 1-(1 << 30),
                   1-(1 << 31), (1 << 31)-1, (1 << 30)+3, sign+1, sign-1]
        xs = ", ".join(literal(x, typ) for x in inputs)
        group = [f"    let xs: [{typ}; {len(inputs)}] = [{xs}];", "    let mut j = 0usize;",
                 f"    while j < {len(inputs)} {{"]
        for factor in dict.fromkeys(literal(f, typ) for f in factors):
            name = f"case_{typ}_{len(tests)}"
            tests[name] = factor
            lines += ["#[inline(never)]", f"fn {name}(x: {typ}) -> {typ} {{ x.wrapping_mul({factor}) }}"]
            expected = ", ".join(literal(x * int(factor), typ) for x in inputs)
            group.append(f"        let ys: [{typ}; {len(inputs)}] = [{expected}];")
            group.append(f"        if {name}(xs[j]) != ys[j] {{ return {len(tests)}; }}")
        lines += ["#[inline(never)]", f"fn group_{typ}() -> u8 {{"] + group + ["        j += 1;", "    }", "    0", "}"]
        checks.append(f"    let r = group_{typ}(); if r != 0 {{ return r; }}")
    path.write_text("\n".join(lines + ["fn main() -> u8 {"] + checks + ["    0", "}"]) + "\n")
    print(len(tests), "factors across four types,", len(inputs)*len(tests), "products", flush=True)
    return tests


with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp) / "main.rt"
    cases = fixture(source)
    outputs = []
    for mode, flag in (("baseline", "--baseline"), ("optimized", "--notes")):
        exe = Path(tmp) / mode
        obj = exe.with_suffix(".o")
        build = subprocess.run([compiler, "build", "--unproved", "--threads", "2",
                                "--target", "aarch64-macos", "--crate-name", "app",
                                "--output", obj, "--library-crates", "core",
                                f"core={root}/library/core/src/lib.rt", f"app={source},core", flag],
                               stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if build.returncode or "is left to the baseline generator" in build.stderr:
            raise SystemExit(build.stderr)
        subprocess.run(["cc", "-arch", "arm64", obj, runtime/"shim.c", runtime/"threads.c",
                        "-o", exe], check=True)
        result = subprocess.run([exe], timeout=30, capture_output=True)
        if result.returncode:
            i = result.returncode
            if 1 <= i <= len(cases):
                name = list(cases)[i-1]
                raise SystemExit(f"{mode}: {name}, multiplier {cases[name]} failed")
            raise SystemExit(f"{mode}: exit {i}: {result.stderr!r}")
        outputs.append((result.stdout, result.stderr))
    if outputs[0] != outputs[1]:
        raise SystemExit("output streams differ")
    assembly = subprocess.check_output(["otool", "-tv", obj], text=True)
    shifted = controls = 0
    for name, literal_factor in cases.items():
        typ = name.split("_")[1]
        bits = int(typ[1:])
        factor = int(literal_factor)
        if factor >= 1 << (bits-1):
            factor -= 1 << bits
        shift = {-1: 1, -3: 2, 1+(1 << 30): 30, 1-(1 << 30): 30, 1-(1 << 31): 31}.get(factor)
        control = factor in (23, -23, (1 << 30)+3, (1 << 31)-1, (1 << 63)-1, 1-(1 << 63))
        if not shift and not control:
            continue
        match = re.search(rf"^app::{name}:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
        if not match:
            raise SystemExit(f"Missing {name}")
        body = match[1]
        if shift:
            reg = {"u32": "w", "i32": "[wx]"}.get(typ, "x")
            op = "add" if factor > 0 else "sub"
            pattern = rf"\s{op}\s+{reg}\d+, ({reg}\d+), \1, lsl #{shift}\b"
            if not re.search(pattern, body) or "\tmul\t" in body:
                raise SystemExit(f"Unexpected shifted product in {name}: {body}")
            shifted += 1
        else:
            if "\tmul\t" not in body:
                raise SystemExit(f"Missing control MUL in {name}: {body}")
            controls += 1
    print(f"Both builds passed. Checked {shifted} shifted products and {controls} controls.")
