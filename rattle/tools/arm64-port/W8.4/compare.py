#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""compare.py A B: W8.4 step 4. Compares two builds of the same crates, file by file and byte for byte.

A and B are each a selfbuild store (a folder with crates/NAME/KEY/NAME.STEP, as last-build.json names
them) or a plain folder of NAME.interface, NAME.codegen-interface, NAME.object files (searched
recursively). Extra files (for example the linked program) are given as --file A_PATH=B_PATH. For every
file it prints the sha256 of both sides; for the first difference of each pair, the offset and the bytes
around it. Exits 0 only if every common file is identical and both sides have the same set.
"""
import argparse
import hashlib
import json
import os
import sys

STEPS = ("interface", "codegen-interface", "object")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def outputs(root):
    """name.step -> path"""
    found = {}
    last = os.path.join(root, "last-build.json")
    if os.path.exists(last):
        with open(last) as f:
            data = json.load(f)
        for row in data.get("crates", []):
            key = row.get("key")
            if not key:
                continue
            for step in STEPS:
                p = os.path.join(root, "crates", row["crate"], key, "%s.%s" % (row["crate"], step))
                if os.path.exists(p):
                    found["%s.%s" % (row["crate"], step)] = p
        return found
    for d, _, files in os.walk(root):
        for fn in files:
            for step in STEPS:
                if fn.endswith("." + step) and fn[: -len(step) - 1]:
                    found.setdefault(fn, os.path.join(d, fn))
    return found


def first_difference(a, b):
    with open(a, "rb") as fa, open(b, "rb") as fb:
        da, db = fa.read(), fb.read()
    n = min(len(da), len(db))
    for i in range(n):
        if da[i] != db[i]:
            lo = max(0, i - 16)
            return i, len(da), len(db), da[lo:i + 32].hex(), db[lo:i + 32].hex(), lo
    return n, len(da), len(db), "", "", n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--file", action="append", default=[], metavar="A=B")
    ap.add_argument("--json", help="write the per-file result here")
    args = ap.parse_args()
    oa, ob = outputs(args.a), outputs(args.b)
    pairs = [(k, oa[k], ob[k]) for k in sorted(set(oa) & set(ob))]
    pairs += [(os.path.basename(x.split("=", 1)[0]), *x.split("=", 1)) for x in args.file]
    only = sorted(set(oa) ^ set(ob))
    rows, same, diff = [], 0, 0
    for name, pa, pb in pairs:
        ha, hb = sha(pa), sha(pb)
        row = {"file": name, "a": ha, "b": hb, "same": ha == hb, "bytes_a": os.path.getsize(pa),
               "bytes_b": os.path.getsize(pb)}
        if ha == hb:
            same += 1
            print("same  %s %s" % (ha, name))
        else:
            diff += 1
            off, la, lb, ctxa, ctxb, lo = first_difference(pa, pb)
            row.update(first_difference=off, context_from=lo, context_a=ctxa, context_b=ctxb)
            print("DIFF  %s %s %s: first difference at byte %d (sizes %d, %d)\n      a[%d..]: %s\n      b[%d..]: %s"
                  % (ha[:16], hb[:16], name, off, la, lb, lo, ctxa, lo, ctxb))
        rows.append(row)
    for k in only:
        print("ONLY  %s in %s" % (k, "a" if k in oa else "b"))
    print("%d same, %d different, %d on one side only" % (same, diff, len(only)))
    if args.json:
        with open(args.json, "w") as f:
            json.dump({"rows": rows, "only": only}, f, indent=1)
    sys.exit(0 if diff == 0 and not only and pairs else 1)


if __name__ == "__main__":
    main()
