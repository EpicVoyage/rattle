# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

"""compare.py A.hashes.json B.hashes.json: compares two stage0 WORK folders by the sha256 of each file.

Logs (*.log, errors, calls, timings) and antt-project.json (absolute paths) are expected to differ, so
they are counted apart. Everything else is a step's result or a module made from one, and should be equal.
"""

import json
import re
import sys

NOISE = re.compile(r"(\.log$|^errors$|^calls$|^again$|^antt-project\.json$|^sums$|\.new$|^link/)")


def main(a_path, b_path):
    a, b = json.load(open(a_path)), json.load(open(b_path))
    common = sorted(set(a) & set(b))
    data = [p for p in common if not NOISE.search(p)]
    same = [p for p in data if a[p] == b[p]]
    diff = [p for p in data if a[p] != b[p]]
    noise_diff = [p for p in common if NOISE.search(p) and a[p] != b[p]]
    only_a, only_b = sorted(set(a) - set(b)), sorted(set(b) - set(a))
    print(f"files: {len(a)} and {len(b)}; in both {len(common)}")
    print(f"data files in both: {len(data)}; identical {len(same)}; different {len(diff)}")
    print(f"logs and paths that differ (expected): {len(noise_diff)}")
    for p in ("executable", "Layout", "Whole", "Ends", "Crate_core", "items", "stubs", "statics"):
        if p in a and p in b:
            print(f"  {p}: {'identical' if a[p] == b[p] else 'DIFFERENT'} {a[p][:16]}")
    for p in diff[:40]:
        print("  DIFFERENT", p)
    print(f"only in {a_path}: {len(only_a)} {only_a[:10]}")
    print(f"only in {b_path}: {len(only_b)} {only_b[:10]}")
    return 1 if diff else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
