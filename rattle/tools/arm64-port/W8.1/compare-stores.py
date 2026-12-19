#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""compare-stores.py A B: compares two selfbuild stores' last builds crate by crate and step by step
(interface, codegen-interface, object) by sha256, then the link step's objects (store/link/*/NAME) and what last-build.json says was linked (with
--mac-link, the executable). The stores' keys differ when
the compilers differ, so outputs are matched by crate name. Prints one line per crate and a summary;
exit 0 only if every output and the link are byte for byte the same."""
import hashlib, json, os, sys

STEPS = ("interface", "codegen-interface", "object")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load(store):
    d = json.load(open(os.path.join(store, "last-build.json")))
    out = {}
    for n, k in d["keys"].items():
        out[n] = {}
        for s in STEPS:
            p = os.path.join(store, "crates", n, k or "-", "%s.%s" % (n, s))
            out[n][s] = (sha(p), os.path.getsize(p)) if os.path.exists(p) else None
    link = d.get("linked")
    if link:
        # a store copied from elsewhere: find the link under this store
        rel = link.split("/store/", 1)[-1] if "/store/" in link else None
        cand = os.path.join(store, rel) if rel else link
        if not os.path.exists(cand) and os.path.isdir(os.path.join(store, "link")):
            name = os.path.basename(link)
            c = [os.path.join(store, "link", h, name) for h in os.listdir(os.path.join(store, "link"))
                 if os.path.exists(os.path.join(store, "link", h, name))]
            cand = c[0] if len(c) == 1 else cand
        link = cand
    return d, out, link


def main():
    a, b = sys.argv[1], sys.argv[2]
    da, oa, la = load(a)
    db, ob, lb = load(b)
    print("A %s (compiler %s)\nB %s (compiler %s)" % (a, da["stage1_sha256"][:16], b, db["stage1_sha256"][:16]))
    same = diff = missing = 0
    for n in sorted(set(oa) | set(ob)):
        row = []
        for s in STEPS:
            x, y = oa.get(n, {}).get(s), ob.get(n, {}).get(s)
            if x is None or y is None:
                row.append("%s:missing" % s); missing += 1
            elif x[0] == y[0]:
                row.append("%s:same" % s); same += 1
            else:
                row.append("%s:DIFF(%d/%d)" % (s, x[1], y[1])); diff += 1
        print("%-22s %s" % (n, " ".join(row)))
    ok = diff == 0 and missing == 0
    objs = []
    for store in (a, b):  # the link step's object(s) in the store: link/*/NAME, the newest one
        top = os.path.join(store, "link")
        c = [os.path.join(top, h, f) for h in (os.listdir(top) if os.path.isdir(top) else [])
             for f in os.listdir(os.path.join(top, h)) if not f.endswith((".log", ".tmp"))]
        objs.append(max(c, key=os.path.getmtime) if c else None)
    if objs[0] and objs[1]:
        x, y = sha(objs[0]), sha(objs[1])
        print("link object A %s %s\nlink object B %s %s\nlink object %s" % (
            x, objs[0], y, objs[1], "same" if x == y else "DIFF"))
        ok = ok and x == y
    if la and lb and os.path.exists(la) and os.path.exists(lb):
        x, y = sha(la), sha(lb)
        print("link A %s %s\nlink B %s %s\nlink %s" % (x, la, y, lb, "same" if x == y else "DIFF"))
        ok = ok and x == y
    else:
        print("link: missing (%s, %s)" % (la, lb)); ok = False
    print("outputs: %d same, %d differ, %d missing" % (same, diff, missing))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
