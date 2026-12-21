# SPDX-License-Identifier: Apache-2.0
"""Check against the same slide model used in the native Mach-O fixture."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

here = Path(__file__).resolve().parent
steps = here.parent / "M7-steps"
config = json.loads((steps / "antt-project.json").read_text())
config["name"] = "RelocCompose"
config["mounts"]["A64Steps"] = "."
config["mounts"] = {k: str((steps / v).resolve()) for k, v in config["mounts"].items()}
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    (folder / "antt-project.json").write_text(json.dumps(config))
    src = folder / "src"
    src.mkdir()
    shutil.copyfile(here.parent / "M7-path/slide.antt", src / "Slide.antt")
    shutil.copyfile(here / "Lib.antt", src / "Lib.antt")
    subprocess.run([os.environ["ANTT"], "check", "--no-cache", "-j", "1", src], check=True)
