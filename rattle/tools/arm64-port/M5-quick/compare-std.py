# SPDX-License-Identifier: Apache-2.0
"""Exercise the actual assembler and std, including C-only thread cleanup roots."""
from pathlib import Path
import subprocess
import sys
import tempfile
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "M7-writes"))
from measure import section

root = Path(__file__).resolve().parents[3]
runtime = root / "compiler/backend/runtime/darwin"
work = Path(tempfile.mkdtemp(prefix="quick-std."))
print(work, flush=True)
subprocess.run([sys.executable, root / "tools/rattle-mac/crates.py", "plan",
                root / "tools/arm64-port/M7-compact/test.crates", root / "library", work], check=True)
lines = (work / "rattle.crates").read_text().splitlines()
roots = [name + "=" + ",".join(rest) for name, *rest in (line.split() for line in lines)]
outputs = []
for mode in ("quick", "baseline"):
    obj = work / (mode + ".o")
    flags = ["--baseline"] if mode == "baseline" else ["--notes"]
    built = subprocess.run([sys.argv[1], "build", "--unproved", "--threads", "3", "--target", "aarch64-macos",
                    "--crate-name", "compact", "--output", obj, "--library-crates",
                    "core,os,access,heap,global,alloc,std", *flags, *roots],
                   stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    (work / (mode + ".log")).write_text(built.stderr)
    if built.returncode:
        sys.stderr.write(built.stderr)
        built.check_returncode()
    if mode == "quick":
        marker = " is left to the baseline generator ("
        counts = Counter(line.split(marker, 1)[1].removesuffix(")")
                         for line in built.stderr.splitlines() if marker in line)
        print(sum(counts.values()), "fallback notes")
        for reason, count in counts.most_common():
            print(f"  {count:4d}  {reason}")
    subprocess.run(["cc", "-arch", "arm64", obj, runtime / "shim.c", runtime / "threads.c",
                    "-o", work / mode], check=True)
    result = subprocess.run([work / mode], check=True, timeout=30, capture_output=True)
    outputs.append((result.stdout, result.stderr))
    size = len(section((work / mode).read_bytes()))
    print(mode, len(roots), "crates passed,", size, "__text bytes", flush=True)
if outputs[0] != outputs[1]:
    raise SystemExit("program output differs")
