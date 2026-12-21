# SPDX-License-Identifier: Apache-2.0
"""Require the standalone verifier to reject four local changes to the selector."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent
antt = Path(os.environ.get("ANTT", here.parents[2] / "build/cargo-mac/release/antt")).resolve()
project = json.loads((here / "antt-project.json").read_text())
project["mounts"] = {k: str((here / v).resolve()) for k, v in project["mounts"].items()}
selector = (here / "src/Selector.antt").read_text()
cases = [
    ("cond slot 2 1", "cond slot 1 2", "short-words"),
    ("0x5400_0040 inv", "0x5400_0040 cc", "long-words"),
    ("0x1400_0000", "0x9400_0000", "long-words"),
    ("2, false", "2, true", "unreachable"),
]
with tempfile.TemporaryDirectory(prefix="m7-conditions-") as temp:
    root = Path(temp)
    (root / "antt-project.json").write_text(json.dumps(project))
    (root / "src").mkdir()
    (root / "src/Lib.antt").write_bytes((here / "src/Lib.antt").read_bytes())
    for old, new, goal in cases:
        if selector.count(old) != 1:
            raise ValueError(old)
        (root / "src/Selector.antt").write_text(selector.replace(old, new))
        result = subprocess.run([antt, "check", "-j", "1", "--no-cache", "src"], cwd=root,
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if result.returncode != 1 or f"in `{goal}`" not in result.stdout:
            raise SystemExit(result.stdout[:1200])
        print(f"Rejected {old} -> {new} at {goal}", flush=True)
