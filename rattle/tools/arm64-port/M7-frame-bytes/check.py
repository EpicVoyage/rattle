# SPDX-License-Identifier: Apache-2.0
"""Check the native layout guard, byte refinement and three negative controls."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

os.chdir(Path(__file__).resolve().parent)
antt = Path(os.getenv("ANTT", "../../../build/cargo-mac/release/antt")).resolve()
os.environ["ANTT"] = str(antt)
subprocess.run([sys.executable, "-B", "../M7-frame-preservation/check.py"], check=True)
os.nice(10)
command = [antt, "check", "-j", "1", "--no-cache", "src"]
subprocess.run(command, check=True)
model = Path("src/Lib.antt").read_text()
project = json.loads(Path("antt-project.json").read_text())
project["mounts"] = {k: str(Path(v).resolve()) for k, v in project["mounts"].items()}
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "src").mkdir()
    (root / "antt-project.json").write_text(json.dumps(project))
    for old, new, lemma in [
        ("step v22 184", "step v22 176", "spill"),
        ("i < slot r + 8", "i < slot r + 7", "preserved"),
        ("256 ^ 8 * load 8", "256 ^ 7 * load 8", "reassemble"),
    ]:
        if model.count(old) != 1:
            raise SystemExit(f"Review mutation {old}")
        (root / "src/Lib.antt").write_text(model.replace(old, new))
        run = subprocess.run(command, cwd=root, capture_output=True, text=True)
        log = run.stdout + run.stderr
        if run.returncode != 1 or f"in `{lemma}`" not in log:
            raise SystemExit(f"Expected rejection in {lemma}: {log[:400]}")
        print("Rejected mutation in", lemma)
