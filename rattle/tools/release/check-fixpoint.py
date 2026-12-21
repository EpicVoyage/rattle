# SPDX-License-Identifier: Apache-2.0
"""Compare consecutive native full-CLI builds in independent stores."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def require(test, message):
    if not test:
        raise SystemExit(message)


def inventory(store, compiler, expected):
    report = json.loads((store / "last-build.json").read_text())
    require(report["stage1_sha256"] == digest(compiler), "wrong compiler in build report")
    require(not report["problems"] and not report["adopted"], "failed or adopted build")
    result = {}
    for row in report["crates"]:
        name = row["crate"]
        require(row["verdict"] == "ok" and name not in result and name in expected,
                f"unexpected build record for {name}")
        result[name] = store / "crates" / name / row["key"]
    require(result.keys() == expected, "incomplete build")
    obj = Path(report["linked"]).resolve()
    require(obj.is_relative_to(store / "link"), "linked object outside store")
    return result, obj


def link(work, image, obj, folder):
    folder.mkdir()
    exe = folder / "rattle"
    subprocess.run(["cc", "-arch", "arm64", "-mmacosx-version-min=13.0", "-o", exe,
                    obj, work/"out/shim.o", work/"out/threads.o", image,
                    "-liconv", "-lc", "-lm", "-Wl,-dead_strip", "-Wl,-S"], check=True)
    subprocess.run(["codesign", "-v", exe], check=True)
    subprocess.run([exe, "--help"], check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.STDOUT, timeout=60)
    print(folder.name, "signed CLI", digest(exe), flush=True)
    return exe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work", "cache", "replay", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--object-sha256", required=True)
    args = parser.parse_args()
    work, cache, replay, output = [p.resolve() for p in
                                   (args.work, args.cache, args.replay, args.output)]
    info = dict(line.split(" ", 1) for line in (work/"dist/BUILDINFO").read_text().splitlines() if " " in line)
    image = cache / "image" / info["image_key"] / "librattle_image.a"
    require(digest(image) == info["librattle_image_sha256"], "wrong runtime image")
    manifest = work / "tree.crates"
    expected = {line.split()[0] for line in manifest.read_text().splitlines()
                if line.strip() and not line.lstrip().startswith("#")}
    require(expected, "empty manifest")
    left, obj = inventory(replay, work/"dist/rattle-aarch64-macos", expected)
    require(digest(obj) == args.object_sha256, "unexpected stage 2 object digest")
    output.mkdir()
    compiler = link(work, image, obj, output/"stage2")
    tree = work / "tree/rattle"
    store = output / "store"
    subprocess.run([sys.executable, tree/"tools/arm64-port/W6.3/selfbuild.py", "build",
                    "--rattle", tree, "--crates", manifest, "--stage1", compiler,
                    "--store", store, "--compile-target", "aarch64-macos",
                    "--jobs", "2", "--link"], check=True)
    right, rebuilt = inventory(store, compiler, expected)
    final = link(work, image, rebuilt, output/"stage3")
    bad = []
    for name in sorted(expected):
        for suffix in ("interface", "codegen-interface", "object"):
            file = f"{name}.{suffix}"
            if digest(left[name]/file) != digest(right[name]/file):
                bad.append(file)
    print(f"{3*len(expected)-len(bad)}/{3*len(expected)} matching crate outputs")
    if digest(rebuilt) != args.object_sha256:
        bad.append("rattle.o")
    if digest(compiler) != digest(final):
        bad.append("signed CLI")
    require(not bad, "different outputs: " + ", ".join(bad))
    print("Stage 2 and stage 3 match byte for byte.")


if __name__ == "__main__":
    main()
