# SPDX-License-Identifier: Apache-2.0
"""Time one native macOS build. Each invocation starts a fresh process."""
import os
from pathlib import Path
import resource
import subprocess
import sys
import time

temp = Path(os.environ["RUNNER_TEMP"])
mode = sys.argv[1]
work = temp / mode
start = time.monotonic()
subprocess.run(["nice", "-n", "10", "/opt/homebrew/bin/bash", "rattle/tools/release/build-native.sh",
                "--work", work, "--compiler", temp / "stage1b-bootstrap-arm64-macos",
                "--cache", temp / "quick-cache", "--quick-arm64", "--no-bundle", "--jobs", "3"],
               check=True)
elapsed = time.monotonic() - start
rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
size = (work / "dist/rattle-aarch64-macos").stat().st_size
summary = (f"{mode} build took {elapsed:.1f} s. Peak child RSS was {rss/2**20:.1f} MiB. "
           f"The compiler is {size:,} bytes.")
print(summary)
with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as report:
    print(summary, file=report)
