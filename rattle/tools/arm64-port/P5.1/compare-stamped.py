#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""compare-stamped.py A B: like W8.1's compare-stores.py, for two selfbuild stores whose compilers were
built from different sources. Each output starts `rattle HASH STEP\\n`, HASH being the compiler's
source hash, so it compares the outputs with that first line's HASH set aside. Prints one line per
output that still differs and a summary; exit 0 only if every output matches past the stamp."""
import json, os, sys

STEPS = ("interface", "codegen-interface", "object")


def outputs(store):
    keys = json.load(open(os.path.join(store, "last-build.json")))["keys"]
    return {(n, s): os.path.join(store, "crates", n, k, "%s.%s" % (n, s)) for n, k in keys.items() for s in STEPS}


def split(data):
    line, _, rest = data.partition(b"\n")
    words = line.split(b" ")
    if len(words) != 3 or words[0] != b"rattle":
        return None, data
    return words[1], words[2] + b"\n" + rest


a, b = outputs(sys.argv[1]), outputs(sys.argv[2])
same = differ = missing = 0
stamps = set()
for key in sorted(set(a) | set(b)):
    if key not in a or key not in b or not os.path.exists(a.get(key, "")) or not os.path.exists(b.get(key, "")):
        missing += 1
        print("%s %s missing" % key)
        continue
    sa, ra = split(open(a[key], "rb").read())
    sb, rb = split(open(b[key], "rb").read())
    stamps.add((sa, sb))
    if ra == rb:
        same += 1
    else:
        differ += 1
        print("%s %s DIFF past the stamp" % key)
print("stamps:", ", ".join("%s -> %s" % (x.decode() if x else None, y.decode() if y else None) for x, y in sorted(stamps, key=str)))
print("outputs: %d same past the stamp, %d differ, %d missing" % (same, differ, missing))
sys.exit(0 if differ == 0 and missing == 0 else 1)
