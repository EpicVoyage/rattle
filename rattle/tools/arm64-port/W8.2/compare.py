#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""compare.py NATIVE_RESULTS STAGE0_RESULTS...: joins run.sh's results.tsv files by program id and prints,
per program, stage0's verdict and build time beside the native compiler's, then counts and sums."""
import collections, sys

def load(paths):
    rows = {}
    for p in paths:
        with open(p) as f:
            head = f.readline().rstrip("\n").split("\t")
            for line in f:
                r = dict(zip(head, line.rstrip("\n").split("\t")))
                rows[r["id"]] = r
    return rows

def num(x):
    try:
        return float(x)
    except ValueError:
        return 0.0

native = load([sys.argv[1]])
stage0 = load(sys.argv[2:])
pairs = collections.Counter()
print("order\trung\tstage0\tnative\ts0_build_s\tnative_build_s\tid\tnative_detail")
for i, r in sorted(native.items(), key=lambda kv: int(kv[1]["order"])):
    s = stage0.get(i, {"verdict": "-", "build_s": "-"})
    pairs[(s["verdict"], r["verdict"])] += 1
    print("\t".join([r["order"], r["rung"], s["verdict"], r["verdict"], s["build_s"], r["build_s"], i, r["detail"][:120]]))
print()
for k in ("PASS", "FAIL", "TIMEOUT", "BUILD-FAIL", "BUILD-TIMEOUT", "SKIP"):
    print("%-14s stage0 %3d  native %3d" % (k, sum(r["verdict"] == k for r in stage0.values() if r["id"] in native),
                                           sum(r["verdict"] == k for r in native.values())))
print("stage0 -> native:")
for (a, b), n in sorted(pairs.items()):
    print("  %-14s -> %-14s %3d" % (a, b, n))
nb = [num(r["build_s"]) for r in native.values() if r["build_s"] != "-"]
sb = [num(s["build_s"]) for i, s in stage0.items() if i in native and s["build_s"] != "-"]
nb.sort(); sb.sort()
for name, b in (("stage0", sb), ("native", nb)):
    if b:
        print("%s build: %d programs, sum %.0f s, median %.1f s, max %.1f s" % (name, len(b), sum(b), b[len(b) // 2], b[-1]))
