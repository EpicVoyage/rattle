# SPDX-License-Identifier: Apache-2.0
"""Compare a bootstrap build and a separate full-CLI selfbuild of the same tree."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def digest(path):
    with path.open("rb") as file:
        h = hashlib.sha256()
        for block in iter(lambda: file.read(1024 * 1024), b""):
            h.update(block)
        return h.hexdigest()


def inventory(report, store):
    result = {}
    for item in report["crates"]:
        name = item["crate"]
        if item["verdict"] != "ok" or name in result:
            raise SystemExit(f"invalid build record for {name}")
        result[name] = store / "crates" / name / item["key"]
    return result


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("work", type=Path, help="build-native.sh --work")
parser.add_argument("cache", type=Path, help="build-native.sh --cache")
parser.add_argument("replay", type=Path, help="new directory for the full compiler's outputs")
parser.add_argument("--compare-only", action="store_true")
args = parser.parse_args()
tree = args.work.resolve() / "tree/rattle"
compiler = args.work.resolve() / "dist/rattle-aarch64-macos"
if not args.compare_only:
    args.replay.mkdir(parents=True, exist_ok=False)
    subprocess.run(["python3", tree/"tools/arm64-port/W6.3/selfbuild.py", "build",
                    "--rattle", tree, "--crates", args.work.resolve()/"tree.crates",
                    "--stage1", compiler, "--store", args.replay.resolve(),
                    "--compile-target", "aarch64-macos", "--jobs", "2", "--link"], check=True)
first, second = [json.loads((p/"last-build.json").read_text()) for p in (args.work, args.replay)]
if second["stage1_sha256"] != digest(compiler) or first["stage1_sha256"] == second["stage1_sha256"]:
    raise SystemExit("expected a distinct full CLI to reproduce the bootstrap outputs")
left = inventory(first, args.cache/"store")
right = inventory(second, args.replay)
expected = {line.split()[0] for line in (args.work/"tree.crates").read_text().splitlines()
            if line.strip() and not line.lstrip().startswith("#")}
if not expected or left.keys() != expected or right.keys() != expected:
    raise SystemExit("crate set differs from manifest")
bad = []
header_only = 0
for name in sorted(expected):
    for suffix in ("interface", "codegen-interface", "object"):
        file = f"{name}.{suffix}"
        if digest(left[name]/file) != digest(right[name]/file):
            # Keep byte equality mandatory, even across compiler format changes.
            with (left[name]/file).open("rb") as a, (right[name]/file).open("rb") as b:
                x, y = a.readline(128), b.readline(128)
                if (x.startswith(b"rattle ") and y.startswith(b"rattle ")
                        and x.endswith(b"\n") and y.endswith(b"\n") and x != y
                        and a.read() == b.read()):
                    header_only += 1
                else:
                    bad.append(file)
linked = Path(second["linked"])
print(f"{len(expected)} crates, {3*len(expected)-len(bad)-header_only} matching outputs")
print(f"Rebuilt Mach-O object SHA-256 {digest(linked)}")
if digest(linked) != digest(args.work/"out/rattle.o"):
    bad.append("rattle.o")
if header_only:
    print(f"{header_only} outputs differ only in the first Rattle header line")
if bad or header_only:
    raise SystemExit("different payloads or linked objects: " + (", ".join(bad) or "none"))
print("All crate outputs and the linked compiler object match.")
