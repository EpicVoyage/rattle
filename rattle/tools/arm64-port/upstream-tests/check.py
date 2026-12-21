# SPDX-License-Identifier: Apache-2.0
"""Count upstream test declaration sites and run selected baseline programs."""
import argparse
import ast
import collections
import csv
import os
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
UPSTREAM = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
SELECTED = {
    "arrays/cloned:cloned", "arrays/filled:filled", "language/comparisons:comparisons",
    "first_programs/bank:bank", "first_programs/game_of_life:game_of_life",
    "first_programs/word_frequency:word_frequency", "dialect/boxes:boxes",
    "library/formatting:opaque", "files:files", "buffer_lists:buffer_lists",
}


def execute(folder, attrs, work):
    source = folder / attrs.get("root", "src/main.rt")
    expected = (folder / attrs["output"]).read_bytes() if "output" in attrs else b""
    data = (folder / attrs["input"]).read_bytes() if "input" in attrs else b""
    work.mkdir()
    run = work / "scratch"
    run.mkdir()
    manifest = work / "case.crates"
    manifest.write_text(f'{attrs["name"]} {source} std\n')
    exe = work / "program"
    with (work / "build.log").open("wb") as log:
        build = subprocess.run(["/opt/homebrew/bin/bash", ROOT / "tools/rattle-mac/build.sh",
                                manifest, "--jobs", "1", "-o", exe],
                               cwd=work, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    if build.returncode:
        return "fail", f"build exited {build.returncode}"
    subprocess.run(["lipo", "-verify_arch", "arm64", exe], check=True)
    (work / "expected").write_bytes(expected)
    try:
        result = subprocess.run([exe, run], input=data, capture_output=True, cwd=work, timeout=30)
    except subprocess.TimeoutExpired:
        return "fail", "timeout"
    (work / "stdout").write_bytes(result.stdout)
    (work / "stderr").write_bytes(result.stderr)
    if result.returncode != attrs.get("status", 0):
        return "fail", f"exit {result.returncode}"
    if result.stdout != expected:
        return "fail", "stdout differs"
    return "pass", f"exit {result.returncode}, stdout {len(expected)} bytes"


def declarations(tests):
    for build in sorted(tests.rglob("BUILD.bazel")):
        folder = build.parent
        rel = folder.relative_to(tests)
        for node in ast.walk(ast.parse(build.read_text())):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id.endswith("_test")):
                continue
            kw = {k.arg: k.value for k in node.keywords}

            def literal(key):
                item = kw.get(key)
                return item.value if isinstance(item, ast.Constant) else None

            name = literal("name") or f"line-{node.lineno}"
            label = f"{rel}:{name}"
            yield rel.parts[0], label, node.func.id, folder, node.lineno, kw, literal("processor")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new folder for sources, logs and results")
    parser.add_argument("--inventory", action="store_true")
    args = parser.parse_args()
    if not args.inventory and (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        parser.error("run natively on Apple Silicon")
    os.nice(10)
    out = args.output.resolve()
    out.mkdir()
    archive = out / "source.tar"
    subprocess.run(["git", "archive", "-o", archive, UPSTREAM, "tests"], cwd=ROOT, check=True)
    subprocess.run(["tar", "-xf", archive], cwd=out, check=True)
    archive.unlink()
    rows = list(declarations(out / "tests"))
    targets = {label for _, label, kind, *_ in rows if kind == "program_test"}
    if SELECTED - targets:
        sys.exit(f"missing tests: {SELECTED - targets}")
    counts = collections.defaultdict(collections.Counter)
    for directory in (out / "tests").iterdir():
        if directory.is_dir():
            counts[directory.name] = collections.Counter()
    with (out / "cases.tsv").open("w", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["suite", "label", "rule", "line", "status", "detail"])
        for suite, label, kind, folder, line, kw, processor in rows:
            status, detail = "unrun", ""
            if kind == "program_test" and processor and processor.startswith("x86-64"):
                status, detail = "skip", f"requires {processor}"
            elif kind == "program_test" and label in SELECTED and not args.inventory:
                attrs = {k: ast.literal_eval(v) for k, v in kw.items()}
                if attrs.get("deps") != ["//library/std"] or set(attrs) - {
                    "name", "srcs", "root", "input", "output", "status", "deps", "proved",
                    "optimize_too", "interpret"
                }:
                    sys.exit(f"review upstream options for {label}")
                status, detail = execute(folder, attrs, out / label.replace("/", "-").replace(":", "-"))
                print(label, status, detail, flush=True)
            counts[suite][status] += 1
            writer.writerow([suite, label, kind, line, status, detail])
            stream.flush()
    print("suite pass fail skip unrun")
    for suite, count in sorted(counts.items()):
        print(suite, count["pass"], count["fail"], count["skip"], count["unrun"])
    totals = sum(counts.values(), collections.Counter())
    print("total", totals["pass"], totals["fail"], totals["skip"], totals["unrun"])
    return int(bool(totals["fail"]))


if __name__ == "__main__":
    sys.exit(main())
